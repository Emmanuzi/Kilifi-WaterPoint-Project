# Kilifi WaterPoint

A mobile-first web application for mapping water points and managing fault reports in the Misufini pilot locality in Kibarani Ward, Kilifi North Constituency, Kilifi County, Kenya.

**Project status:** Prototype in development  
**Scope authority:** [`PRD.md`](PRD.md)

> The PRD is the authoritative source for product scope and business rules. This README explains the project, architecture, setup and development workflow. If the two documents conflict, raise the discrepancy and update the relevant document rather than making an undocumented assumption.

## 1. Overview

Residents need a way to find water points, report faults and follow repair progress. Staff need a shared workflow for reviewing reports, assigning technicians and recording repairs.

Kilifi WaterPoint supports three user groups:

- **Residents:** browse the public map, find nearby water points, report faults and track reports without an account.
- **Administrators:** manage water points, verify or reject reports, assign technicians, close resolved reports and publish shortage advisories.
- **Technicians:** view their assigned jobs, start work and record repair notes.

The application complements existing water service providers; it does not replace them.

## 2. MVP scope

The core demonstration is:

`Find water point → Submit report → Verify → Assign → Start work → Resolve → Close → Track status`

The pilot covers Misufini, within Kibarani Ward, Kilifi North Constituency, Kilifi County. The `Ward` record represents Kibarani; Misufini is the locality within it.

The MVP also includes:

- A public Leaflet map.
- Nearby water point search using MySQL spatial functions.
- Public report tracking using a reference and phone number.
- Kibarani Ward shortage advisories, with messages able to identify Misufini specifically.
- Sample data and a repeatable local setup.

Outbound SMS through the Africa's Talking sandbox is optional and must not delay the core workflow.

### Out of scope

Inbound SMS, USSD, resident accounts, duplicate detection, offline mode, real-time push updates, county-wide coverage, analytics, background job queues and production deployment are not part of this prototype.

## 3. Technology stack

| Area                    | Technology                                         |
| ----------------------- | -------------------------------------------------- |
| Runtime                 | Python 3.12+                                       |
| Backend                 | Django 6.1.3 and Django REST Framework              |
| Database                | MySQL 8.4+                                         |
| Frontend                | Django Templates, HTML, CSS and vanilla JavaScript |
| Mapping                 | Leaflet.js with OpenStreetMap tiles                |
| Nearby search           | MySQL `ST_Distance_Sphere`                         |
| Optional messaging      | Africa's Talking sandbox                           |
| Version control         | Git and GitHub                                     |
| AI-assisted development | OpenCode; all changes reviewed by a teammate       |

React, Node.js and Celery are not part of the approved MVP stack.

## 4. Architecture

The application is a single Django project.

```mermaid
flowchart TB
    Resident["Resident browser"]
    Staff["Administrator / technician browser"]
    Map["Leaflet map"]
    App["Django application"]
    API["Django REST Framework endpoints"]
    Templates["Django templates"]
    Services["Application service functions"]
    DB[("MySQL 8.4+")]
    OSM["OpenStreetMap tile service"]
    AT["Africa's Talking sandbox (optional)"]

    Resident --> Templates
    Staff --> Templates
    Resident --> Map
    Map --> API
    Map --> OSM
    Templates --> API
    API --> Services
    Templates --> Services
    Services --> DB
    Services -. optional outbound SMS .-> AT
```

- Django Templates render the public and staff pages.
- Django REST Framework provides JSON endpoints used by the map and interactive forms.
- Leaflet renders water point markers and loads map tiles from OpenStreetMap.
- MySQL stores application data and supports proximity calculations.
- Business rules such as report transitions and water point status reconciliation belong in service functions, not directly in views.
- The optional SMS integration sends outbound messages only. Inbound SMS and USSD are excluded from the MVP.

## 5. Report lifecycle

```mermaid
flowchart LR
    A["Reported"] --> B["Verified"]
    A --> R["Rejected"]
    B --> C["Assigned"]
    C --> D["In Progress"]
    D --> E["Resolved"]
    E --> F["Closed"]
```

Only valid transitions are allowed. Each successful transition is recorded in report history. Rejection requires a reason, resolution requires a repair note, and an administrator closes a resolved report.

### Water point status policy

The team has approved the following MVP policy (PRD FR-08):

- A water point is faulty while it has at least one linked report in `verified`, `assigned`, `in_progress` or `resolved`.
- It is working when it has no linked reports in those states.
- `reported` and `rejected` reports do not independently change its operational status.

A `resolved` report still counts as faulty until an administrator closes it. If multiple qualifying reports exist, the water point remains faulty until all have left those states. This status is derived from workflow records and is not proof of a physical inspection. Implement and test the rule in a service function. See FR-08 in the PRD.

## 6. Shortage advisories

Advisories are public notices published by administrators; they are separate from fault reports and do not enter the repair workflow.

- The pilot administrative ward is **Kibarani Ward**. The pilot locality is **Misufini**, within Kibarani Ward.
- An advisory is linked to Kibarani Ward and contains a message, creator, publication/creation date and active/inactive state.
- The message can name Misufini when a notice applies only to that locality.
- Active advisories for Kibarani Ward appear on the public home page; inactive advisories are hidden from residents.
- The home page at `/` (URL name `home`) is public and lists active Kibarani Ward advisories newest first, with each message and its publication date. Inactive advisories and advisories for other wards are not shown, creator details and management controls are omitted, and an empty-state message appears when no active Kibarani Ward advisories exist. Public rendering does not depend on SMS.
- Administrators control deactivation. Automatic expiry is not part of the MVP.
- Publishing and reading advisories must work without SMS. Outbound SMS broadcast is optional.
- The application must not independently make water-safety claims; health or water-quality warnings need an authoritative basis.

## 7. Project structure

The following is the intended structure. Keep it consistent as the project is scaffolded.

```text
kilifi-waterpoint/
├── config/                  # Django settings and root URLs
├── apps/
│   ├── accounts/             # Custom user model, roles and authentication
│   ├── waterpoints/          # Ward/water point models, map data and proximity
│   ├── reports/              # Reports, assignments, status history and services
│   ├── dashboard/            # Administrator and technician pages
│   └── notifications/         # Ward shortage advisories and optional outbound SMS
├── templates/
│   ├── base.html
│   ├── public/
│   └── dashboard/
├── static/
│   ├── css/
│   ├── js/
│   └── images/
├── media/                    # Local uploaded photos; never commit
├── docs/
│   ├── data-model.md          # Data model reference derived from the PRD
│   └── diagrams/              # Editable diagrams and exports
├── tests/                     # Shared integration/acceptance tests if needed
├── .env.example
├── .gitignore
├── AGENTS.md
├── manage.py
├── requirements.txt
├── PRD.md
└── README.md
```

Each Django app should contain only the modules it needs. For example, create serializers and API URL modules where that app actually exposes API functionality; do not create empty placeholder files solely for uniformity.

## 8. Prerequisites

- Python 3.12 or newer.
- MySQL 8.4 or newer.
- Git.
- A GitHub account and GitHub CLI (`gh`) if managing issues from the terminal.
- Africa's Talking sandbox account only if implementing optional SMS.

On Debian/Ubuntu, installing `mysqlclient` may require system packages such as:

```bash
sudo apt update
sudo apt install build-essential pkg-config default-libmysqlclient-dev
```

The exact package may vary by distribution.

## 9. Local setup

### 9.1 Clone the repository

```bash
git clone <REPOSITORY_URL>
cd kilifi-waterpoint
```

Replace `<REPOSITORY_URL>` with the team's actual GitHub repository URL.

### 9.2 Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

### 9.3 Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 9.4 Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` with local settings. Never commit this file.

### 9.5 Create the MySQL database

Example:

```sql
CREATE DATABASE kilifi_waterpoint
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

Create a dedicated local database user where practical rather than using the MySQL root account for application development.

### 9.6 Apply migrations

```bash
python manage.py check
python manage.py migrate
```

Create a staff superuser:

```bash
python manage.py createsuperuser
```

### 9.7 Load sample data

Load the repeatable demo dataset (Kibarani ward, six Misufini demo water points and two demo staff accounts):

```bash
python manage.py seed_demo_data
```

The command is safe to run more than once: it creates no duplicates and does not delete unrelated records. It creates:

- `demo_admin` — administrator
- `demo_technician` — technician

Default local demo passwords are `DemoAdminPass123!` and `DemoTechPass123!`. Override them with `--admin-password` / `--technician-password` or the `DEMO_ADMIN_PASSWORD` / `DEMO_TECHNICIAN_PASSWORD` environment variables. These credentials are for local development and demos only; never use them for a real deployment.

The mock data includes active working and faulty points plus one inactive point so public filtering can be checked. Real pilot data is imported separately later (see PRD FR-12).

### 9.8 Start the server

```bash
python manage.py runserver
```

Open the local development URL printed by Django. The public water point map is at `/map/` and loads active water points from `/api/waterpoints/`. The map's **Near me** button requests browser geolocation and loads the closest active points from `/api/waterpoints/nearby/?latitude=<lat>&longitude=<lon>` (up to 5 neighbours, with `distance_m` in metres). Browsers only allow geolocation on `localhost` or HTTPS.

Manual geolocation checks on `/map/`:

- **Allowed:** allow the location prompt → up to 5 nearest active points appear with name, ward, status, distance and detail links, plus one blue “Your location” marker. Clicking **Near me** again replaces the results and marker instead of duplicating them.
- **Denied:** choose **Block** in the permission prompt → an explanatory denied message appears and the base map remains usable.
- **Unavailable/unsupported/timeout:** disable location services, use a browser without geolocation, or let the request time out → an explanatory message appears without breaking the map. If the nearby API fails, use the **Try again** action in the results panel.

Residents can submit a fault report without logging in via `POST /api/reports/` using JSON or multipart form data. Required fields are `water_point` (active water point ID), `category` (`no_water`, `broken_pump`, `contaminated` or `other`), `description` and `reporter_phone`; `photo` is optional. A `201` response returns `reference`, `status`, `category`, `water_point` (`id` and `name`) and `created_at`. Reporter phone numbers are never returned by the API.

The public report form is available at `/reports/new/`. It lists active water points, can prefill the water point from `?water_point=<id>`, and submits through JavaScript to the API above. Water point detail pages link directly to the prefilled form.

After a successful submission the resident is redirected to `/reports/submitted/<reference>/`, which confirms receipt, displays the reference to keep and links to tracking without exposing reporter or staff-only data.

Residents can track a report at `/reports/track/` using the reference and the same phone number they supplied. The page calls `POST /api/reports/track/` with JSON `{"reference": "KWP-XXXXXXXX", "reporter_phone": "0712345678"}`. A matching request returns `200` with only `reference`, `status`, `category`, `water_point` (`id` and `name`), `created_at`, `updated_at` and ordered `updates` (`from_status`, `to_status`, `created_at`). Invalid or mismatched input returns one generic `400` message. Reporter phone numbers, descriptions, photos, rejection reasons, staff identities and internal notes are never returned. Tracking requests are limited to 10 per minute per client IP and return `429` when exceeded.

Staff can sign in at `/accounts/login/` using their Django username and password and log out from the header. Anonymous visitors see a **Staff login** link; signed-in staff see their full name (falling back to username), a **Dashboard** link for their role and a **Logout** control. Logout accepts POST only and is protected by CSRF. Successful login returns to a safe local `next` URL when present; unsafe/external targets are ignored. Without a safe `next`, administrators and superusers land on `/dashboard/reports/` and technicians land on `/dashboard/jobs/`.

Administrators can view the report queue at `/dashboard/reports/` (URL name `admin-report-queue`). The queue is administrator-only, lists reports newest first, paginates at 20 per page and supports `?status=<value>` filtering by report status; missing, blank or unknown status values show all reports. Pagination preserves the active status filter.

Technicians can view their current `assigned` and `in_progress` jobs at `/dashboard/jobs/` (URL name `technician-jobs`). The list is technician-only, includes only reports whose most recent assignment belongs to the signed-in technician, orders newest assignment first and paginates at 20 per page.

Technicians can open one of their current jobs at `/dashboard/jobs/<reference>/` (URL name `technician-job-detail`). The page is technician-only and returns `404` unless the signed-in technician is the current assignee and the report is `assigned` or `in_progress`. It shows the report reference, status, category, description, assignment timestamp, optional photo, water point details and a single-marker Leaflet/OpenStreetMap map with a no-JavaScript fallback. Reporter phone numbers and administrator-only status history are not displayed. My jobs references link to this page.

Technicians can start an `assigned` job from its detail page via `POST /dashboard/jobs/<reference>/start/` (URL name `technician-job-start`). The action is technician-only and POST-only, moves the report from `assigned` to `in_progress` through the workflow service, records the status history and redirects to the job detail page with a success message. The Start work control is shown only while the job is `assigned`; invalid transitions re-render the job detail page with a clear error and leave the report unchanged. Other technicians, unassigned reports and non-current statuses return `404`.

Technicians can resolve an `in_progress` job from its detail page via `POST /dashboard/jobs/<reference>/resolve/` (URL name `technician-job-resolve`) with a required repair note. The action is technician-only and POST-only, moves the report from `in_progress` to `resolved` through the workflow service with the trimmed note stored in status history, and redirects to My jobs with a confirmation message because the resolved job leaves the current jobs list. The Resolve job form appears only while the job is `in_progress`; invalid forms or workflow errors re-render the job detail page with clear errors and preserve the submitted note without changing the report. Other technicians, unassigned reports and non-current statuses return `404`.

Administrators can open a report at `/dashboard/reports/<reference>/` (URL name `admin-report-detail`). The page is administrator-only and shows report data, reporter phone, water point details, photo, rejection reason and chronological status history. Queue references link to this page.

Reports in the `reported` state show Verify and Reject controls on the detail page. Both actions accept `POST` only, are administrator-only and go through the report workflow service: Verify posts to `/dashboard/reports/<reference>/verify/` (URL name `admin-report-verify`) and Reject posts to `/dashboard/reports/<reference>/reject/` (URL name `admin-report-reject`) with a required rejection reason. Successful actions redirect to the report detail page with a message and record status history; invalid form or workflow errors re-render the detail page with a clear error.

Administrators can assign or reassign an active technician on `verified` and `assigned` reports from the detail page via `POST /dashboard/reports/<reference>/assign/` (URL name `admin-report-assign`). The assignment service accepts only an active administrator actor and an active technician account, moves a `verified` report to `assigned` atomically with its first assignment, and lets `assigned` reports be reassigned before work starts while preserving previous assignment history. Reports in other states, including when work has already started, are rejected without partial changes. The detail page shows the current assignment and full assignment history with technician, assigning administrator and timestamp.

Administrators can close a `resolved` report from the detail page via `POST /dashboard/reports/<reference>/close/` (URL name `admin-report-close`). The action is administrator-only and POST-only, records `resolved -> closed` history through the workflow service and reconciles the water point to `working` when no qualifying reports remain. Invalid transitions re-render the detail page with a clear error and leave the report unchanged.

Administrators can manage Kibarani Ward shortage advisories at `/dashboard/advisories/` (URL name `admin-advisory-list`), linked from the report queue. The list is administrator-only, shows active and inactive advisories newest first with ward, creator, created time and status, and links to create or edit notices. New advisories are created at `/dashboard/advisories/new/` (URL name `admin-advisory-create`) from a ward and message, are active by default and record the signed-in administrator as creator. Existing advisories can be edited at `/dashboard/advisories/<id>/edit/` (URL name `admin-advisory-edit`), preserving the original creator and creation time. Blank messages are rejected and messages are trimmed. Advisory management works without SMS; advisories do not affect report status or water point operational status.

Administrators can deactivate an active advisory via `POST /dashboard/advisories/<id>/deactivate/` (URL name `admin-advisory-deactivate`) and reactivate an inactive advisory via `POST /dashboard/advisories/<id>/reactivate/` (URL name `admin-advisory-reactivate`). Both actions are administrator-only and POST-only, change only `is_active`, preserve the advisory record and redirect to the management list with a message. Technicians receive `403` and anonymous visitors redirect to login; GET requests to the action routes return `405`.

Administrators can manage water points at `/dashboard/water-points/` (URL name `admin-waterpoint-list`), linked from the report queue. The list is administrator-only and shows active and inactive water points ordered by name with ward, coordinates, derived operational status and visibility state. New water points are created at `/dashboard/water-points/new/` (URL name `admin-waterpoint-create`) and existing points edited at `/dashboard/water-points/<id>/edit/` (URL name `admin-waterpoint-edit`) using `name`, `ward`, `latitude`, `longitude`, `is_active` and an optional `photo`. New points start with `status=working`; editing preserves the derived `status`, which is never accepted from the form. Names are trimmed and required, and coordinates must be within -90..90 latitude and -180..180 longitude. Photo uploads use multipart forms and server-side content validation for JPEG, PNG or WebP images up to 5 MB and 24 million pixels; editing without a new upload preserves the current photo and the clear control removes it. Success redirects to the list with a message, while invalid forms re-render with clear errors.

Administrators can deactivate a water point via `POST /dashboard/water-points/<id>/deactivate/` (URL name `admin-waterpoint-deactivate`) and reactivate it via `POST /dashboard/water-points/<id>/reactivate/` (URL name `admin-waterpoint-reactivate`). Both actions are administrator-only and POST-only, change only `is_active` and redirect to the list with a message without deleting the point or changing its details, photo, derived status, linked reports, assignments or status history. Inactive points remain available to staff but are hidden from public map, search, detail and reporting surfaces. Technicians receive `403`, anonymous visitors redirect to login, GET requests to the actions return `405`, and unknown ids return `404`.

## 10. Environment configuration

The `.env.example` file should document every required variable. Expected configuration includes:

| Variable        | Purpose                                   |
| --------------- | ----------------------------------------- |
| `SECRET_KEY`    | Django secret key                         |
| `DEBUG`         | Local development debug setting           |
| `ALLOWED_HOSTS` | Comma-separated allowed hostnames         |
| `DB_NAME`       | MySQL database name                       |
| `DB_USER`       | MySQL application user                    |
| `DB_PASSWORD`   | MySQL application password                |
| `DB_HOST`       | MySQL host                                |
| `DB_PORT`       | MySQL port                                |
| `AT_USERNAME`   | Optional Africa's Talking username        |
| `AT_API_KEY`    | Optional Africa's Talking sandbox API key |
| `AT_SENDER_ID`  | Optional Africa's Talking sender ID       |

Optional SMS variables should not be required to run the core application.

## 11. Tests

Run the automated test suite with:

```bash
python manage.py test
```

At minimum, automated tests should cover:

- Valid and invalid report status transitions.
- Status history creation.
- Staff authentication, login/logout and role access helpers.
- Role and assignment permissions.
- Public report submission and tracking.
- Phone-number validation.
- Photo upload validation.
- Nearby search distance and ordering.
- Water point status reconciliation when multiple reports exist.
- Advisory publication and visibility.

A manual end-to-end test must also demonstrate the complete report-to-closure workflow using seeded data.

## 12. Git and pull request workflow

- `main` must remain in a working state.
- Do not commit directly to `main`.
- Create one branch per issue, for example `feature/waterpoint-map` or `fix/report-tracking-validation`.
- Keep changes focused on the assigned issue.
- Use clear imperative commit messages, for example `Add report status history model`.
- Open a pull request for each completed issue or coherent group of small issues.
- At least one teammate must review each pull request before merging.
- Run relevant tests before requesting review.
- Update documentation when behaviour, setup or architecture changes.
- Never commit `.env`, credentials, database dumps or uploaded media.

## 13. Working with OpenCode and AI agents

AI-generated changes are contributions, not automatically approved code.

Before implementation, read:

- `PRD.md`
- `AGENTS.md`
- The relevant GitHub issue
- Relevant models, services and tests already in the repository

Agents must:

- Follow the approved stack and project structure.
- Implement only the scope of the assigned issue.
- Keep business rules in service functions.
- Add or update tests for changed behaviour.
- Avoid unrelated refactoring and unapproved dependencies.
- Never invent requirements when the PRD is silent; raise the question for team clarification.
- Summarise changed files, tests run and any assumptions.

A teammate must review the diff and test results before merging.

## 14. Data protection

The application stores reporter phone numbers and may store water point and fault photos. Collect only what the prototype needs, restrict staff access, avoid exposing phone numbers on public pages and handle data in line with Kenya's Data Protection Act, 2019.

## 15. Team and academic context

Developed by four BSc Computer Science students at Pwani University for the course _Event Project in Software Engineering Concepts_.

## 16. Project documents

- [`PRD.md`](PRD.md) — authoritative product requirements and acceptance criteria.
- `docs/data-model.md` — entities, relationships and service-owned rules.
- `docs/diagrams/` — architecture, ERD and UML diagrams.
- `AGENTS.md` — repository-level instructions for contributors and coding agents.

## 17. License

No license has been selected. Until the team adds one, all rights are reserved by the authors.
