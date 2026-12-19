# Security

This platform is designed to hold student grades, so it is built as if it will hold real personal data, even though the demo uses only synthetic data. This file is the security reference for contributors and the evidence for the pitch. Fill in the "Result" columns at M8.

## Reporting a vulnerability

Email the maintainers privately (addresses in the README) or open a GitHub private security advisory. Don't open a public issue. We aim to reply within 7 days.

## Threat model (short)

| Asset | Threat | Main control |
|---|---|---|
| Grades | A student reads or changes another student's grades (IDOR) | Scoped queries, permission helper, access matrix + IDOR tests |
| Grades | A professor or admin edits grades silently | Insert-only audit log with before/after values |
| Accounts | Password guessing, credential stuffing | Argon2id, 12+ char passwords, django-axes lockout, MFA |
| Professor/admin accounts | Stolen password | TOTP MFA required for these roles |
| Sessions | Session theft or fixation | Secure/HttpOnly/SameSite cookies, rotation at login, 30 min idle timeout, HTTPS only |
| Materials | Unenrolled users or the public download files | Enrolment check + short-lived signed URLs |
| Server | Malicious upload | Type and size allow-list, random names, files stored outside the code and static folders and never executed |
| Users' browsers | XSS | Autoescaping, strict CSP, no inline scripts |
| Source code | Leaked secrets | `.env` gitignored, gitleaks in CI and pre-commit |
| Dependencies | Known-vulnerable packages | pip-audit in CI, Dependabot |
| Privacy | Data leaving the university | No outside calls at runtime, self-hosting, no analytics |

## Controls

### Authentication
- Passwords hashed with Argon2id (`PASSWORD_HASHERS` puts `Argon2PasswordHasher` first). Minimum length 12, checked against Django's common-password list. No composition rules.
- django-axes: lock account+IP after 5 failed logins for 15 minutes. Login errors never reveal whether an account exists.
- Password reset links are single-use and expire (Django's token generator, `PASSWORD_RESET_TIMEOUT` = 1 hour). The reset form gives the same response for unknown emails.

### MFA
- TOTP via django-otp; works offline. Never SMS.
- Optional for students, required for professors and admins: middleware sends them to MFA setup/verify before any other page.
- 10 one-time recovery codes, stored hashed, shown once. Admin MFA reset is audit logged.

### Sessions and cookies
- Server-side Django sessions. `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE="Lax"`, `CSRF_COOKIE_SECURE`.
- Session key rotated on login (Django default) and on privilege change. Idle timeout 30 minutes.

### Authorization (RBAC + ownership)
- Three roles: student, professor, admin. One permission helper in `apps/core/permissions.py`; no role checks elsewhere.
- Deny by default. Every queryset scoped to the requester; objects fetched with `get_object_or_404` on the scoped queryset.
- Proven by the access-matrix test (every URL x six user types) and IDOR tests. CI fails if a URL has no matrix row.

### Audit log
- Append-only `AuditLog`: actor, action, target, before, after, IP, time. Model refuses update/delete; no admin edit permission.
- Logged: login success/failure, lockouts, MFA enable/disable/reset, password reset, grade create/edit, role change, user create/deactivate, file upload/delete.
- Never logs passwords, TOTP codes, recovery codes or session ids.

### Uploads
- Allow-list: PDF, PPTX, DOCX, PNG, JPG. Max 20 MB. Extension and detected content type must both match.
- Stored under random names outside the static root; served only via short-lived signed URLs after an enrolment check.

### HTTP headers and configuration
- HTTPS only, HSTS (start with a short max-age, raise after testing), `SECURE_SSL_REDIRECT`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`.
- Content-Security-Policy: `default-src 'self'`, no `unsafe-inline` for scripts, no external hosts.
- `DEBUG=False` and a strict `ALLOWED_HOSTS` outside dev. `manage.py check --deploy` passes in CI.
- All secrets from environment variables. `.env.example` has names and dummy values only.

### Data
- Demo data is synthetic only (`seed_demo`), labelled DEMO, with `.example` email domains.
- No real student data in the repo, tests, screenshots, issues or demo, ever.
- On-premises: nightly encrypted `pg_dump` and file backups to a university server; restore tested at M9.

## Automated checks

| Check | Tool | Where | Result |
|---|---|---|---|
| Lint and format | Ruff | CI, every PR | |
| Django deployment checks | `manage.py check --deploy` | CI | |
| Missing migrations | `makemigrations --check` | CI | |
| Unit, access-matrix, IDOR tests | pytest | CI | |
| Python security lint | Bandit | CI | |
| Vulnerable dependencies | pip-audit, Dependabot | CI, weekly | |
| Committed secrets | gitleaks | CI + pre-commit | |
| Live site scan | OWASP ZAP baseline | Before the pitch (M8) | |

## OWASP Top 10 mapping

Map each category of the current OWASP Top 10 (check https://owasp.org/Top10/ for the latest edition at M8) to the code and tests that cover it.

| OWASP category | How we address it | Code | Test | Result |
|---|---|---|---|---|
| Broken Access Control | Permission helper, scoped queries, deny by default | `apps/core/permissions.py` | `tests/security/` | |
| Cryptographic Failures | HTTPS/HSTS, Argon2id, no secrets in code | settings | `check --deploy` | |
| Injection | ORM only, parameterised raw SQL, autoescaping | | Bandit | |
| Insecure Design | Threat model above, audit log, MFA for staff | | | |
| Security Misconfiguration | `check --deploy`, headers, CSP, DEBUG off | settings | | |
| Vulnerable Components | pip-audit, Dependabot | CI | | |
| Identification & Authentication Failures | axes lockout, MFA, session rotation | `apps/accounts/` | auth tests | |
| Software & Data Integrity Failures | Pinned deps (`uv.lock`), protected branches, reviewed PRs | | | |
| Logging & Monitoring Failures | Audit log, login failure logging | `apps/core/audit.py` | audit tests | |
| SSRF / other | No server-side fetching of user-supplied URLs | | | |

## Known limitations

- Free demo hosting is outside Albania and is used only with synthetic data.
- No penetration test by an independent party yet.
- Single-professor courses in v1; co-teaching permissions are not designed yet.
