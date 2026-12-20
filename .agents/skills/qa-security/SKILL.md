---
name: qa-security
description: Review ERP changes for correctness, access control, data integrity, and security.
---

# QA and security

- Run Django system checks and relevant focused tests. Review authentication and role authorization at both view and service boundaries.
- Check CSRF, output escaping/XSS, input validation, and safe error handling for changed paths.
- Check database constraints and transaction behavior, including SQLite/PostgreSQL compatibility.
- Review finance and attendance calculations against existing business rules and tests.
- Do not print, commit, or expose secrets, credentials, or private user data. Never use Render production data for local checks.
- Report concrete findings with file and line references; distinguish confirmed issues from risks that need follow-up.
