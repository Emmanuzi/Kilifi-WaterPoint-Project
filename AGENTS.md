# AGENTS.md

## Project authority and scope
- Read `PRD.md` before implementing a feature; it is the authoritative source for MVP requirements and business rules.
- Read `README.md` for setup, architecture and workflow context.
- Do not implement features listed in PRD Section 9 (Out of scope) unless the team explicitly changes the PRD.
- Pilot locality: Misufini, within Kibarani Ward, Kilifi North Constituency, Kilifi County. The `Ward` entity represents Kibarani; Misufini is the pilot locality within it.

## Approved stack and constraints
- Django 6.1.3 and Django REST Framework.
- Python 3.12+.
- MySQL 8.4+.
- Django Templates with plain HTML, CSS and vanilla JavaScript.
- Leaflet.js with OpenStreetMap tiles and attribution.
- Africa's Talking is optional for outbound sandbox SMS only; the core MVP must work without it.
- Do not add React, Node.js, Celery, inbound SMS, USSD or extra frameworks/dependencies without explicit team approval and a PRD update.

## Architecture and conventions
- Django apps live under `apps/` and use `AppConfig.name = "apps.<app_name>"`.
- Keep views thin. Put business rules in the relevant app's `services.py`.
- Report status transitions must go through `apps.reports.services` (or the agreed reports service module); do not change report statuses directly in views, serializers, templates or signals.
- Water point operational status must be reconciled through a service whenever a linked report enters or leaves an FR-08 qualifying state.
- Use Django Templates for rendered pages. Use DRF for JSON endpoints.
- Keep app responsibilities aligned with the README and PRD: accounts, waterpoints, reports, dashboard, advisories and optional notifications.
- Do not create placeholder modules or abstractions without a concrete requirement.

## Approved business rules
- Residents do not create accounts. Public report tracking requires both the non-guessable report reference and the phone number supplied with the report.
- Reporter phone numbers are private and visible only to authorised staff; never return them in public API responses or pages.
- Report lifecycle: `reported -> verified -> assigned -> in_progress -> resolved -> closed`, or `reported -> rejected`. Enforce valid transitions and preserve status history.
- FR-08 is approved: a water point is `faulty` if at least one linked report is `verified`, `assigned`, `in_progress` or `resolved`; otherwise it is `working`. `reported` and `rejected` do not independently make it faulty. In particular, `resolved` remains qualifying until administrator closure. Consider all linked reports, not only the latest report.
- Advisories are administrator-published public notices linked to Kibarani Ward. A message may refer specifically to Misufini. Advisories have an explicit active/inactive state; administrators control deactivation. No automatic expiry is required. Advisory publishing and display must not depend on SMS.
- Preserve assignment history. Reassignment after work starts is out of scope for the MVP.

## Security and data handling
- Read secrets from environment variables; never hard-code credentials or commit `.env`.
- Enforce authentication, role checks and assignment ownership server-side on every staff page and endpoint.
- Validate all user input and uploaded images server-side; do not trust filenames or client MIME types.
- Apply CSRF protection to applicable browser forms.
- Avoid exposing private reporter data, credentials, stack traces or internal identifiers unnecessarily.

## Tests and commands
- Add or update tests for every changed business rule, permission boundary and important endpoint.
- Specifically test FR-08 with multiple reports linked to one water point, including one resolved report alongside another active qualifying report.
- Test advisory visibility for active versus inactive records and administrator-only management.
- Run relevant tests, then the full suite before requesting review.
- `python manage.py check`
- `python manage.py runserver`
- `python manage.py test`
- `python manage.py makemigrations`
- `python manage.py migrate`

## Git and AI-assisted workflow
- Make small, focused changes that address the assigned issue; avoid unrelated refactoring.
- Work on a feature/fix branch; do not commit directly to `main`.
- Whenever asked to verify an issue, run `gh issue view <number> --comments`.
- Ask before adding a dependency or changing the approved stack, data model, scope or business rules.
- Do not invent requirements where the PRD is silent; identify the gap and ask the team.
- Before finishing, report changed files, tests run and any assumptions or unresolved questions.
- A teammate must review the diff and test results before merging AI-generated changes.
