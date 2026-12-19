# Kilifi WaterPoint — Product Requirements Document

**Version:** 1.3 (team-approved baseline)  
**Updated:** 15 December 2026  
**Project type:** Academic software engineering prototype  
**Team:** Four BSc Computer Science students, Pwani University

> This PRD is the authoritative source for MVP scope and behaviour. If the README, GitHub issues or implementation notes conflict with it, update those artifacts to match this document after the team approves the change.

## 1. Product overview

Kilifi WaterPoint is a mobile-first web application that maps registered community water points in the Misufini pilot locality, within Kibarani Ward, Kilifi North Constituency, Kilifi County, and manages reported faults through verification, technician assignment, repair and closure.

The application complements existing water service providers; it does not replace them.

## 2. Problem statement

Residents may walk to a borehole, tap or other water point without knowing whether it is operational. When a water point breaks down, residents need a straightforward way to report the fault and follow its progress. Staff need a shared process for verifying reports, assigning repair work and recording outcomes. Residents should also be able to see active shortage advisories published for Kibarani Ward; an advisory message may describe a more specific affected locality such as Misufini.

## 3. MVP goal

Demonstrate, using sample data for the Misufini pilot locality, that:

1. A resident can find water points and submit a fault report without creating an account.
2. An administrator can review, verify or reject a report and assign a technician.
3. A technician can view assigned work, start it and record a resolution.
4. An administrator can close a resolved report.
5. The resident can track the report using its reference and the phone number supplied at submission.
6. The water point map reflects the team-approved FR-08 operational-status policy.
7. An administrator can publish, edit and deactivate a ward-level shortage advisory.

## 4. Target users and permissions

### 4.1 Resident (public user)

No account is required.

A resident can:
- Browse the public water point map.
- View water point details and operational status.
- Request nearby water points using browser geolocation.
- Submit a fault report with a phone number and optional photo.
- Track a report using its reference code and the submitted phone number.
- Read active shortage advisories.

A resident cannot access staff dashboards, private reporter information or staff-only actions.

### 4.2 Technician (authenticated staff user)

A technician can:
- Sign in and sign out.
- View jobs assigned to that technician.
- View the water point location, report description and permitted photo.
- Start an assigned job.
- Resolve an in-progress job by submitting a repair note.

A technician cannot access administrator-only functions or update another technician's assignment.

### 4.3 Administrator (authenticated staff user)

An administrator can:
- Sign in and sign out.
- View and filter the report queue.
- View report details and status history.
- Verify or reject submitted reports; rejection requires a reason.
- Assign a verified report to a technician.
- Close a resolved report.
- Create and edit water points.
- Deactivate or reactivate a water point without deleting it or its reports.
- Manage staff users through Django admin.
- Create, edit, deactivate and publish shortage advisories.

## 5. Functional requirements

### FR-01: Staff authentication and roles

- Use Django authentication.
- Use one custom user model with an explicit role: `administrator` or `technician`.
- Residents do not have accounts.
- Protect every staff page and staff API endpoint on the server.
- Redirect authenticated staff to the appropriate dashboard after login.
- A superuser must have administrator-level application access.

### FR-02: Water point catalogue and map

- Store each water point's name, ward, coordinates and operational status.
- Store an optional photo for each water point and display it on the public water point detail page when present.
- The MVP operational statuses are `working` and `faulty`.
- Store an `is_active` flag. Only active water points appear on the public map, in nearby results and on public water point pages, and only active water points can receive new reports.
- Deactivating a water point preserves its reports, assignments and status history; administrators can reactivate it at any time.
- Display registered water points on a Leaflet map using OpenStreetMap tiles.
- Use visibly distinct markers for working and faulty points.
- A marker popup displays the water point name, ward and status.
- Display OpenStreetMap attribution.
- Provide a water point detail view with a way to report a fault.
- The public map and read-only water point data must not require staff login.

### FR-03: Nearby water point search

- Provide a “Near me” action using browser geolocation.
- Validate latitude and longitude before querying.
- Use MySQL 8 spatial functions, including `ST_Distance_Sphere`, to calculate distances.
- Return the nearest water points ordered by distance.
- Return only active water points.
- Return distance in a documented unit and apply a documented result limit.
- Handle denied permission, unavailable location, timeout and unsupported geolocation without breaking the page.
- Coordinate handling must be consistent: geographic points use longitude as X and latitude as Y.

### FR-04: Fault reporting

A resident can submit:
- Water point.
- Category: `no_water`, `broken_pump`, `contaminated` or `other`.
- Description.
- Optional photo.
- Phone number.

Requirements:
- No resident account is required.
- The submitted water point must be active.
- Validate all fields on the server.
- Generate a unique, non-guessable report reference.
- New reports start in `reported`.
- Normalise accepted Kenyan phone numbers to one canonical format (E.164).
- Accept supported Kenyan mobile formats, including `07...`, `01...` and `+254...`, subject to validation.
- Validate uploaded image content, permitted image types and maximum file size.
- Do not trust the filename or client-supplied content type.
- Provide clear success and validation feedback.

### FR-05: Report tracking

- A resident supplies the report reference and the same phone number used during submission.
- The application verifies both values before returning report information.
- Display current status and status history.
- Do not expose the reporter's phone number or staff-only information.
- Do not allow report enumeration through predictable references or verbose error messages.
- Apply basic abuse protection/rate limiting to the public tracking endpoint.

### FR-06: Report lifecycle and status history

The report lifecycle is:

`reported → verified → assigned → in_progress → resolved → closed`

Alternative outcome:

`reported → rejected`

Rules:
- Only an administrator can verify or reject a newly reported item.
- Rejection requires a reason.
- Only a verified report can be assigned.
- Only the assigned technician can start the job.
- Only the assigned technician can resolve an in-progress job.
- Resolution requires a repair note.
- Only an administrator can close a resolved report.
- Invalid transitions must be rejected by the business-logic service, not merely hidden in the UI.
- Every successful status transition creates a history record containing the report, previous status, new status, actor (nullable for system-generated events), timestamp and optional note.
- Related changes must be performed atomically where consistency requires it.

### FR-07: Assignment management

- An administrator assigns a verified report to one technician.
- Store who assigned the work and when.
- Preserve assignment history rather than overwriting the record of a previous assignment.
- The report status remains the authoritative lifecycle status.
- For the first MVP, reassignment after work has started is not supported. If reassignment is needed before work starts, the administrator must retain the previous assignment record and create a new assignment record.
- Enforce that a technician can only act on their own current assignment.

### FR-08: Water point operational-status policy

To avoid one resolved report incorrectly marking a water point as working while another verified fault remains open, apply this policy:

- A water point is `faulty` when it has at least one linked report in `verified`, `assigned`, `in_progress` or `resolved`.
- A water point is `working` when it has no linked reports in those states.
- Reports in `reported` or `rejected` do not, by themselves, change the operational status.
- Recalculate the water point status when a linked report enters or leaves a status that affects this rule.
- Cover this rule with tests for multiple reports against the same water point.

This is the team-approved MVP business rule. A `resolved` report continues to keep the water point marked `faulty` until an administrator closes it. If several qualifying reports are linked to the same water point, it remains `faulty` until every one of them has left the qualifying states. This is a system status derived from the report workflow; it is not a substitute for a physical inspection.

### FR-09: Administrator dashboard

- Show a paginated report queue.
- Filter reports by status.
- Provide a report detail view containing the report data, photo where present, water point and status history.
- Provide verify, reject, assign and close actions according to the lifecycle rules.
- Display validation and permission errors clearly.
- Enforce all permissions server-side.

### FR-10: Technician dashboard

- Show only the authenticated technician's current assigned jobs.
- Provide a mobile-friendly job detail view.
- Show water point location, report description and optional photo.
- Provide a start-work action.
- Provide a resolve action requiring a repair note.
- Enforce assignment ownership and valid transitions server-side.

### FR-11: Shortage advisories

Advisories are administrator-published public notices about water-service conditions. They complement fault reports but do not enter the report verification, assignment or repair workflow.

- An administrator can create an advisory for **Kibarani Ward**, the administrative ward containing the Misufini pilot locality.
- An advisory contains a message, ward, creator, publication/creation date and an explicit active/inactive state.
- The message may describe the affected locality (for example, Misufini) when the notice does not apply to the whole ward.
- Typical notices include planned maintenance, temporary water-supply interruptions, reported shortages and service-restoration updates.
- Water-quality or public-health warnings must only be published when supported by information from a responsible/authoritative source; the application does not independently verify water safety.
- An administrator can edit an advisory and deactivate it when it is no longer relevant.
- Public pages display active advisories for Kibarani Ward without requiring resident login. Inactive advisories are hidden from the public view but remain available to authorised administrators.
- Use an explicit active/inactive flag. Automatic expiry and scheduled publishing are not required for the MVP; administrators decide when an advisory is deactivated.
- Advisory publication must work without SMS. Outbound SMS broadcast remains optional under SH-01.
- Advisories do not create, verify, assign or close fault reports and do not automatically change a water point's operational status.

### FR-12: Mock and pilot-ward data

- Provide a repeatable Django management command to load sample wards, the Kibarani Ward pilot context, water points, staff users and reports.
- Re-running the command must not create duplicate seed records.
- Keep mock data separate from collected pilot-ward data.
- Provide a documented import process for verified pilot-ward water point data.
- Do not delete unrelated database records as a side effect of importing data.

## 6. Should-have functionality

### SH-01: Outbound SMS through Africa's Talking sandbox

Only implement if the must-have workflow is complete and time remains.

Potential notifications:
- Report received, including reference.
- Report status changes.
- Shortage advisory broadcast to eligible phone numbers in the affected ward.

Requirements:
- Use sandbox credentials from environment variables.
- Isolate the provider integration behind a service wrapper.
- Log notification attempts and failures without exposing API credentials.
- SMS failure must not roll back or block the main application action.
- Do not implement inbound SMS, USSD or SMS callbacks in this MVP.

## 7. Non-functional requirements

### NFR-01: Usability and performance
- Mobile-first layouts for residents and technicians.
- Keep pages lightweight and avoid heavy JavaScript frameworks.
- Provide useful loading, empty, success and error states.
- Paginate staff queues and avoid unnecessary large queries.

### NFR-02: Security and privacy
- Use Django CSRF protection for applicable browser form submissions.
- Enforce authentication and role checks on every staff page and endpoint.
- Validate and safely handle uploaded files.
- Keep secrets in environment variables; never commit `.env`.
- Restrict reporter phone-number access to authorised staff.
- Protect public tracking against enumeration and abuse.
- Collect only the personal data needed for the stated purpose and handle it in line with Kenya's Data Protection Act, 2019.

### NFR-03: Data integrity
- Use database constraints where appropriate.
- Use transactions for status transitions and related updates.
- Preserve report status history and assignment history.
- Validate coordinates and unique report references.

### NFR-04: Maintainability
- Keep business rules in service functions, not directly in views or templates.
- Use readable, modular Django apps.
- Follow PEP 8 and the team's agreed naming conventions.
- Add automated tests for important business rules and endpoints.

### NFR-05: Portability and delivery
- The application must run locally using the README instructions.
- All four team members must be able to configure and run it.
- Deployment, production monitoring and load testing are not required.

## 8. Technology stack and constraints

| Area | Technology |
|---|---|
| Runtime | Python 3.12+ |
| Backend | Django 6.1.3 and Django REST Framework |
| Database | MySQL 8.4+ |
| Frontend | Django Templates, HTML, CSS and vanilla JavaScript |
| Mapping | Leaflet.js and OpenStreetMap tiles |
| Geospatial distance | MySQL `ST_Distance_Sphere` |
| Optional SMS | Africa's Talking sandbox |
| Version control | Git and GitHub |
| AI-assisted development | OpenCode, with human review |

Constraints:
- Do not introduce React, Node.js, Celery or additional frameworks without an explicit team decision.
- Use a custom Django user model from the beginning.
- Keep secrets outside version control.
- Use Git branches and pull requests; do not commit directly to `main`.

## 9. Out of scope

- Resident accounts or resident registration.
- Inbound SMS and USSD reporting.
- Mapping beyond the single pilot ward.
- Duplicate-report detection and crowd verification.
- Technician “return job” workflow.
- Analytics and resolution-time dashboards.
- Swahili or other language versions.
- Native mobile application and offline mode.
- Real-time push updates.
- Background job queues and large-scale bulk messaging.
- Integration with county, utility or WASREB systems.
- Advanced geospatial polygons or routing.
- Deployment, production monitoring, load testing and formal security audit.

## 10. Acceptance: MVP is complete when

Using a clean local setup and seeded sample data for Misufini in Kibarani Ward, the team can demonstrate:

1. A public user opens the map and sees working and faulty water points.
2. A public user can use nearby search or browse the map without staff login.
3. A resident submits a valid fault report and receives a unique reference.
4. Invalid fields and invalid photo uploads are rejected safely.
5. The resident can track the report with the reference and matching phone number.
6. An administrator logs in, reviews and verifies the report.
7. The administrator assigns it to a technician.
8. The technician logs in, sees only their own job, starts work and resolves it with a note.
9. The administrator closes the resolved report.
10. The resident can see the updated status history.
11. The water point operational status follows the approved status policy.
12. An administrator can publish an advisory and the public home page displays it.
13. Automated tests cover the critical workflow, permissions, tracking and proximity search.
14. Another team member can reproduce the setup by following the README.

## 11. Decisions and implementation details

The following product decisions have been approved by the team and are part of the working MVP baseline:

| Decision | Approved baseline |
|---|---|
| Pilot locality | Misufini, within Kibarani Ward, Kilifi North Constituency, Kilifi County |
| Administrative geography | The `Ward` record represents Kibarani; Misufini is the pilot locality within it |
| Water point status policy | FR-08 is approved and must be implemented as written |
| Water point visibility | A water point has an `is_active` flag. Inactive water points are hidden from the public map, nearby search and public detail pages, and reject new reports, while their reports, assignments and status history are preserved and remain visible to staff. Administrators control the flag. |
| Water point photo | A water point may have one optional photo stored as `photo`. It is shown on the public detail page when present, managed by administrators, and imported from pilot data when available. Uploads are validated server-side (content, type and size); filenames and client MIME types are never trusted. |
| Photo upload limits | Water point and report photos must be at most 5 MB, in JPEG, PNG or WebP format, and at most 24 megapixels. Uploads are validated by content, not filename or client MIME type. |
| Advisory behaviour | Ward-level Kibarani notices; explicit active/inactive state; administrator controls deactivation; no automatic expiry |
| Advisory and SMS relationship | Advisories must work on the website without SMS; outbound SMS is optional |
| Reassignment | Preserve assignment history; no reassignment after work starts in MVP |
| Runtime versions | Python 3.12+ and Django 6.1.3 |

The following implementation details still need to be selected and documented during development:

- Nearby search result limit and distance unit.
- Who is responsible for collecting and verifying the Misufini water point dataset.
- Final demonstration requirements and deadline from the lecturer/team.

## 12. Change control

Any proposed feature or technical change that affects scope, data model, workflow, privacy or stack must be discussed by the team. Update this PRD first, then update the README, diagrams, issues and implementation as necessary.
