# UPGRADE Languages Academy ERP

## Architecture and stack

- Preserve the current architecture. The ERP backend is Python 3.13 and Django 5.2, with SQLite for local work and PostgreSQL on Render.
- Django apps: `apps/users` (custom user and roles), `apps/crm`, `apps/academics`, `apps/finance`, and `apps/audit`. `apps/services.py` contains business operations; `apps/views.py` handles HTTP and role-aware presentation.
- Templates and frontend assets are in `templates/`, `public/ui/`, and `static/`. The repository also contains a Next.js/React frontend and API code under `src/`; preserve its existing boundaries and integrations.
- The UI uses HTML, Tailwind CSS 4, JavaScript, HTMX, and Chart.js. Reuse existing components and patterns.

## Business and coding rules

- The custom `apps.users.User` has `superadmin`, `admin`, `teacher`, and `student` roles. Saving an `is_superuser` user sets its role to `superadmin`.
- Keep authorization checks in the existing views/services. Inspect the affected workflow before changing finance, attendance, enrollment, or scheduling logic.
- Use Django ORM and existing service transactions for business writes. Keep currency in integer units and preserve existing date/time behavior.
- Keep SQLite/PostgreSQL compatibility. Make migrations minimal, inspect them, and protect existing data.
- Keep changes targeted, avoid unrelated formatting, and never expose secrets.

## Skills

Read only the relevant skill before work: `django-erp` for backend/business logic, `git-workflow` for repository operations, `qa-security` for validation/security review, and `frontend-design` for visual interface work. These skills add focused guidance; this file remains the project overview.

## Git and verification

- Never work on `main`. Before a new task, inspect status, fetch `origin/main`, and create a task branch. Preserve unrelated changes and stage only task files.
- Run relevant Django checks and tests; run frontend lint/type checks when frontend code changes. Review the diff, use a Conventional Commit, push the branch, and never force push or merge automatically.
- If the required runtime or network is unavailable, report the blocker and keep the work reviewable.

## Production safety

- Use local SQLite for local development and tests. Never modify or connect to the Render production database for a local task.
- Never deploy to production without explicit permission. Never delete user data or overwrite unrelated user changes.
