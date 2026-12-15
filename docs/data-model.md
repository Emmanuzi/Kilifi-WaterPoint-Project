# Data Model

Derived from `PRD.md` v1.3, which is the authoritative source. If this file and the PRD disagree, the PRD wins. Change the PRD first, then this file, the ERD, the issues and the code. Table names follow Django's pattern `<app>_<model>`.

## Overview

```mermaid
erDiagram
    WARD ||--o{ WATERPOINT : has
    WARD ||--o{ ADVISORY : "is the subject of"
    WATERPOINT ||--o{ REPORT : has
    REPORT ||--o{ REPORTUPDATE : logs
    REPORT ||--o{ ASSIGNMENT : has
    USER ||--o{ ASSIGNMENT : "is assigned (technician)"
    USER ||--o{ ASSIGNMENT : "assigns (administrator)"
    USER |o--o{ REPORTUPDATE : changes
    USER ||--o{ ADVISORY : creates
```

| App | Models |
|---|---|
| `accounts` | `User` (done) |
| `waterpoints` | `Ward`, `WaterPoint` |
| `reports` | `Report`, `ReportUpdate`, `Assignment` |
| `notifications` | `Advisory` |

Residents have no account. A resident is identified only by the phone number on each report.

Administrators and technicians are rows in `accounts_user`, told apart by the `role` column. There are no separate tables for them, and no technician profile in the MVP.

## Conventions

- Primary key: Django's default auto `id`.
- Foreign keys use `PROTECT` for reference data, `CASCADE` for history that belongs to a parent, and `SET_NULL` where an actor may be absent.
- Every model defines `__str__` and `Meta.ordering`.
- Choices use `models.TextChoices`. Stored values are lowercase snake_case.
- Timestamps: `created_at = DateTimeField(auto_now_add=True)`, and `updated_at = DateTimeField(auto_now=True)` where noted.
- `User.phone_number` uses `KENYAN_PHONE_VALIDATOR` from `apps.accounts.models` and is stored as entered. `Report.reporter_phone` uses the same validator and is normalised to E.164 (`+254XXXXXXXXX`) by the report creation service before saving.
- Coordinates: longitude is the X coordinate and latitude is the Y coordinate. In MySQL, build points as `POINT(longitude, latitude)`.
- `User` fields are `role` and `phone_number`. Use `phone_number` everywhere.

## Enumerations

| Name | Values |
|---|---|
| `User.Role` | `administrator`, `technician` |
| `WaterPoint.Status` | `working`, `faulty` |
| `Report.Category` | `no_water`, `broken_pump`, `contaminated`, `other` |
| `Report.Status` | `reported`, `verified`, `assigned`, `in_progress`, `resolved`, `closed`, `rejected` |

Allowed report transitions (PRD FR-06):

- `reported` to `verified` or `rejected`
- `verified` to `assigned`
- `assigned` to `in_progress`
- `in_progress` to `resolved`
- `resolved` to `closed`

Nothing else is allowed. The rules are enforced in `reports/services.py`, not only in the interface.

## accounts

### User (done)

Extends `AbstractUser`. Fields: `role` (default `technician`), `phone_number` (blank allowed, validated). A superuser has administrator-level application access.

## waterpoints

### Ward

| Field | Type | Notes |
|---|---|---|
| `name` | `CharField(100)` | unique |

Ordering: `name`. The pilot ward is Kibarani. Misufini is the pilot locality inside it and is not a model.

### WaterPoint

| Field | Type | Notes |
|---|---|---|
| `name` | `CharField(150)` | |
| `ward` | `ForeignKey(Ward)` | `PROTECT`, `related_name="water_points"` |
| `latitude` | `DecimalField(max_digits=9, decimal_places=6)` | between -90 and 90 |
| `longitude` | `DecimalField(max_digits=9, decimal_places=6)` | between -180 and 180 |
| `status` | `CharField(20)` | `working` or `faulty`. Default `working` |
| `is_active` | `BooleanField` | default `True`. Public-listing switch |
| `photo` | `ImageField(upload_to="water_point_photos/%Y/%m/", max_length=255)` | blank allowed. Optional water point photo shown on the public detail page. Validate content, type and size, and do not trust the filename |
| `created_at`, `updated_at` | `DateTimeField` | |

- Constraints: database `CheckConstraint`s for the latitude and longitude ranges, in addition to field validators. Water point names are not unique; two points in the same ward may share a name.
- Index: `(ward, status)`.
- Ordering: `name`.
- `status` is a derived value. It is recalculated by the status service (see FR-08 below) and is not edited by hand. The seed command must use the same service.
- `is_active` controls public visibility only; it is not an operational status. Inactive water points are hidden from the public map, nearby search and public detail pages, and reject new reports. Their reports, assignments and status history are preserved and remain visible to staff. Only administrators change the flag.
- There is no `description` field.
- `photo` is optional; it does not affect public visibility, operational status or report eligibility. Map popups show name, ward and status only (FR-02).

## reports

### Report

| Field | Type | Notes |
|---|---|---|
| `reference` | `CharField(12)` | unique, `editable=False`. Format `KWP-` plus 8 characters from an alphabet without look-alikes (no O, 0, I, 1), generated with Python's `secrets` module and retried on collision |
| `water_point` | `ForeignKey(WaterPoint)` | `PROTECT`, `related_name="reports"` |
| `category` | `CharField(20)` | see enumerations |
| `description` | `TextField` | |
| `photo` | `ImageField(upload_to="report_photos/%Y/%m/", max_length=255)` | blank allowed. Validate content, type and size, and do not trust the filename |
| `reporter_phone` | `CharField(20)` | validated, stored as E.164. Staff-only |
| `status` | `CharField(20)` | default `reported` |
| `rejection_reason` | `TextField` | blank allowed. Required when `status` is `rejected` |
| `created_at`, `updated_at` | `DateTimeField` | |

- Indexes: `status`, `created_at`, `reporter_phone`.
- Ordering: `-created_at`.
- Tracking (FR-05): a resident finds a report with `reference` plus `reporter_phone`, and both must match. Failures return one generic message, and the endpoint is rate limited. The phone number is never returned.

### ReportUpdate (status history)

| Field | Type | Notes |
|---|---|---|
| `report` | `ForeignKey(Report)` | `CASCADE`, `related_name="updates"` |
| `from_status` | `CharField(20)` | blank for the first record |
| `to_status` | `CharField(20)` | same choices as `Report.status` |
| `changed_by` | `ForeignKey(User)` | `SET_NULL`, null and blank allowed. Empty when a resident submits or the system acts. `related_name="report_updates"` |
| `note` | `TextField` | blank allowed |
| `created_at` | `DateTimeField` | |

- Append-only. Do not allow editing or deleting in the admin.
- Ordering: `created_at`.
- A row is created on submission (`reported`) and on every successful transition.
- The repair note (FR-10) is stored in `note` on the `in_progress` to `resolved` row. The service must refuse to resolve without it. There is no separate `repair_note` column.

### Assignment

| Field | Type | Notes |
|---|---|---|
| `report` | `ForeignKey(Report)` | `CASCADE`, `related_name="assignments"` |
| `technician` | `ForeignKey(User)` | `PROTECT`, `related_name="assignments"`. Must have role `technician` |
| `assigned_by` | `ForeignKey(User)` | `PROTECT`, `related_name="assignments_made"`. Must be an administrator |
| `assigned_at` | `DateTimeField` | `auto_now_add` |

- Ordering: `-assigned_at`, `-id`.
- There is no assignment status and no completion time. The report's status is the authoritative lifecycle status.
- Assignment history is preserved. Records are never edited or deleted.
- The current assignment of a report is its most recent one, by `assigned_at` and then `id`.
- A verified report can be assigned. Before work starts, an administrator can reassign by creating a new record. After the report is `in_progress`, reassignment is not supported.
- A technician can act only on a report whose current assignment is theirs. This is enforced in `reports/services.py`.

## notifications

### Advisory

| Field | Type | Notes |
|---|---|---|
| `ward` | `ForeignKey(Ward)` | `PROTECT`, `related_name="advisories"` |
| `message` | `TextField` | may name a locality such as Misufini |
| `created_by` | `ForeignKey(User)` | `PROTECT`, `related_name="advisories"`. Must be an administrator |
| `is_active` | `BooleanField` | default `True` |
| `created_at`, `updated_at` | `DateTimeField` | |

- Ordering: `-created_at`.
- Public pages show active advisories for the ward. Inactive ones are hidden from the public but stay available to administrators.
- Administrators create, edit and deactivate advisories. There is no automatic expiry and no scheduled publishing.
- There is no `title`, `starts_on` or `ends_on` field. The message is the notice, and `is_active` alone controls public visibility. A planned service window can be added later if a requirement appears.
- Advisories work without SMS. They do not enter the report workflow and do not change any water point's status.

## Rules that live in services, not models

- **Status transitions** and history rows live in `reports/services.py`, inside a transaction.
- **Water point status (FR-08):** a water point is `faulty` when it has at least one linked report in `verified`, `assigned`, `in_progress` or `resolved`, and `working` otherwise. Reports in `reported` or `rejected` do not change it. A `resolved` report keeps the water point `faulty` until an administrator closes it. Recalculate whenever a linked report enters or leaves one of those states.

  ```python
  FAULTY_STATES = {"verified", "assigned", "in_progress", "resolved"}
  # faulty if water_point.reports.filter(status__in=FAULTY_STATES).exists()
  ```
- **Reference generation** and **phone normalisation** live in `reports/services.py`.
- **Sending SMS** lives in `notifications/services.py` and must never block or roll back the main action.

## Traceability

| Model | PRD requirements |
|---|---|
| `User` | FR-01 |
| `Ward`, `WaterPoint` | FR-02, FR-03, FR-08, FR-12 |
| `Report` | FR-04, FR-05, FR-06 |
| `ReportUpdate` | FR-06, FR-10 |
| `Assignment` | FR-07, FR-09, FR-10 |
| `Advisory` | FR-11 |

## Suggested delivery order

1. `waterpoints`: `Ward`, `WaterPoint`, with migration and tests.
2. `reports`: `Report`, `ReportUpdate`, `Assignment`. Depends on step 1.
3. `notifications`: `Advisory`. Depends on step 1.

Commit each model's code and its migration together. Run `python manage.py makemigrations --check` before every pull request.
