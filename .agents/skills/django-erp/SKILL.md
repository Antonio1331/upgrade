---
name: django-erp
description: Work on this academy ERP's Django models, roles, workflows, persistence, or business rules.
---

# Django ERP

- Keep the existing app and service boundaries. Inspect only the models, views, services, and tests relevant to the request.
- `apps.users.User` is the custom `AbstractUser`. Roles are `superadmin`, `admin`, `teacher`, and `student`; a saved `is_superuser=True` user is assigned the `superadmin` role. Preserve this invariant and check role gates in views and services.
- Use `apps.services` for business operations and transactions. Read the relevant finance, attendance, enrollment, or scheduling rules before changing behavior; preserve integer currency amounts and existing date/time semantics.
- Optimize ORM access with scoped querysets and `select_related`/`prefetch_related` where appropriate. Keep writes atomic where a business operation spans records.
- Keep SQLite and PostgreSQL behavior compatible. Avoid backend-specific SQL unless the project already isolates it.
- Make migrations minimal and backward compatible where possible. Inspect generated operations and consider existing local and Render data before changing schema. Never connect to or mutate Render production data.
- Run the relevant Django checks and focused tests after changes.
