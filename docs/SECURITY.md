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
- django-axes: lock email+IP after 5 failed logins for 15 minutes (HTTP 429, generic page); a successful login resets the count. Emails are compared case-insensitively. Login errors never reveal whether an account exists or is inactive.
- Client IPs (lockouts and audit log) come from `apps/core/client_ip.py`. With `DJANGO_PROXY_COUNT=0` it uses `REMOTE_ADDR` and ignores `X-Forwarded-For`. With N proxies, each appending one entry, it takes the N-th entry from the right; anything further left was written by the client and is never trusted. If there are fewer than N entries it records no IP rather than guessing. Check the count against the real proxy chain on each host (Caddy/Nginx: 1; Render: confirm at M8).
- Password reset links are single-use and expire (Django's token generator, `PASSWORD_RESET_TIMEOUT` = 1 hour). The reset form gives the same response for unknown emails.

### MFA
- TOTP via django-otp; works offline. Never SMS. The QR code is drawn on our server (`qrcode`, SVG); the secret never leaves it except to the user's own browser. Setup and code pages are `never_cache`.
- Optional for students, required for professors and admins (and for students who switched it on). Enforced in the permission helper (`check_access`), so every view gets it: a signed-in user who hasn't entered a code this session is redirected to MFA setup (no authenticator yet) or the code page from every page except public ones, logout, and the two MFA steps (`mfa_pending_view`). A meta-test walks every URL as a professor and admin without MFA, and as users with MFA but no code this session; another checks that only the two MFA steps are exempt.
- Setup turns MFA on only after a code from the new secret is entered. The secret belongs to the session that opened setup: another session starting setup gets a fresh secret and deletes the old one, so a secret copied by someone with only the password can never be confirmed by the real user. Once MFA is on, the setup page never shows a new secret to a session that hasn't entered a code, so a stolen password can't replace the user's authenticator.
- Session key rotated again after a right code (as at password login). A code can be used only once (django-otp's `last_t`), and only within ±30 seconds. Codes are checked with the device row locked (`SELECT ... FOR UPDATE`), so parallel requests can't use one code twice or slip past the throttle and lock checks together.
- Wrong codes: django-otp waits 1, 2, 4, 8 ... seconds between tries per authenticator. After 5 wrong codes in a row the session ends and MFA is locked. Each lock is an `mfa.locked` row in the insert-only audit log, and the lock length doubles with every lock in the 24 hours before it (15, 30, 60 minutes ... up to 24 hours). A lock's length is fixed when it starts, so older locks ageing out don't shorten it. That keeps guessing to roughly 35 codes a day at most, while one typo after a lock never locks again. Logging in again resets nothing, and a right code is refused during a lock.
- Recovery codes: 10 one-time codes of 50 random bits each, made at setup and on request. They are shown once (never cached, never stored in the session) and kept only as SHA-256 hashes. One works on the code page in place of a TOTP code; a conditional update makes each work once, even under parallel requests; wrong ones count towards the same throttle and lock. Making new codes needs a fresh authenticator code (a recovery code won't do) and cancels the old ones. Use and creation are audited.
- Admin MFA reset (`/staff/users/mfa-reset/`, admin only, not your own account; or `manage.py reset_mfa <email>` on the server): deletes the authenticator and recovery codes, lifts the MFA lock and the password lockout for that email, and writes one `mfa.reset` audit row. The audit log stays insert-only: the lock check just ignores lock rows older than the newest reset. Every open session of that user stops counting as MFA-verified.
- Demo accounts (`create_demo_accounts`, `DEMO_MODE` only): the professor's and admin's authenticator secret and recovery codes are printed once in the terminal.

### Sessions and cookies
- Server-side Django sessions. `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE="Lax"`, `CSRF_COOKIE_SECURE`.
- Session key rotated on login (Django default) and on privilege change. Idle timeout 30 minutes (`SESSION_COOKIE_AGE` with `SESSION_SAVE_EVERY_REQUEST`), and sessions end when the browser closes.

### Authorization (RBAC + ownership)
- Three roles: student, professor, admin. One permission helper in `apps/core/permissions.py`; no role checks elsewhere.
- Deny by default. Every queryset scoped to the requester; objects fetched with `get_object_or_404` on the scoped queryset.
- Proven by the access-matrix test (every URL x six user types) and IDOR tests. CI fails if a URL has no matrix row.
- Policies: `@public_view`, `@login_required_view`, `@role_required(...)` / `RoleRequiredMixin`. Anonymous users are redirected to login (302); a signed-in user with the wrong role gets 403.
- `DenyByDefaultMiddleware` re-checks every view's policy before it runs, and returns 403 for any view without one, even for admins. So a class-based view whose mixin doesn't run (wrong base order, overridden `dispatch`) still can't be reached. `RoleRequiredMixin` also refuses, at import time, to be placed after `View`.
- There is no Django admin site and no `is_staff`/`is_superuser`: the `role` field is the only source of authority.

### Access matrix

Expected status of a GET for each user kind. Source of truth: `tests/security/test_access_matrix.py`; keep this table in step with it. 302 for anonymous users always means "redirect to login". Professors and admins are shown after their MFA code; before it, every row except health, login, logout, password reset and the two MFA steps is a 302 to MFA. "Other student" and "other professor" matter once objects have owners (M3 onwards).

| URL | Anonymous | Student | Other student | Professor | Other professor | Admin |
|---|---|---|---|---|---|---|
| `/health/` | 200 | 200 | 200 | 200 | 200 | 200 |
| `/` (to own dashboard) | 302 | 302 | 302 | 302 | 302 | 302 |
| `/student/` | 302 | 200 | 200 | 403 | 403 | 403 |
| `/professor/` | 302 | 403 | 403 | 200 | 200 | 403 |
| `/staff/` | 302 | 403 | 403 | 403 | 403 | 200 |
| `/today/` | 302 | 200 | 200 | 200 | 200 | 403 |
| `/timetable/` | 302 | 200 | 200 | 200 | 200 | 403 |
| `/campus/` | 302 | 200 | 200 | 200 | 200 | 200 |
| `/campus/buildings/<id>/floors/<n>/` | 302 | 200 | 200 | 200 | 200 | 200 |
| `/campus/rooms/<id>/` | 302 | 200 | 200 | 200 | 200 | 200 |
| `/courses/` | 302 | 200 | 200 | 200 | 200 | 403 |
| `/courses/<id>/` (the student is enrolled, the professor teaches it) | 302 | 200 | 404 | 200 | 404 | 403 |
| `/courses/materials/<id>/` (302 to a signed link) | 302 | 302 | 403 | 302 | 403 | 403 |
| `/courses/files/<token>/` (a link made for the student) | 302 | 200 | 403 | 403 | 403 | 403 |
| `/courses/<id>/materials/new/` | 302 | 403 | 403 | 200 | 404 | 403 |
| `/courses/materials/<id>/delete/` (POST only) | 302 | 403 | 403 | 405 | 405 | 403 |
| `/accounts/login/` | 200 | 302 | 302 | 302 | 302 | 302 |
| `/accounts/logout/` (POST only) | 405 | 405 | 405 | 405 | 405 | 405 |
| `/accounts/mfa/` | 302 | 200 | 200 | 200 | 200 | 200 |
| `/accounts/mfa/setup/` (302 once MFA is on) | 302 | 200 | 200 | 302 | 302 | 302 |
| `/accounts/mfa/verify/` (302 when already verified or no MFA) | 302 | 302 | 302 | 302 | 302 | 302 |
| `/accounts/mfa/recovery-codes/` (302 without MFA) | 302 | 302 | 302 | 200 | 200 | 200 |
| `/staff/users/mfa-reset/` | 302 | 403 | 403 | 403 | 403 | 200 |
| `/accounts/password-reset/` | 200 | 200 | 200 | 200 | 200 | 200 |
| `/accounts/password-reset/sent/` | 200 | 200 | 200 | 200 | 200 | 200 |
| `/accounts/password-reset/<uid>/<token>/` | 200 | 200 | 200 | 200 | 200 | 200 |
| `/accounts/password-reset/complete/` | 200 | 200 | 200 | 200 | 200 | 200 |

Timetable pages (M4): `TimetableSlot.objects.visible_to(user)` is the only way they read lessons (a student's enrolled courses, a professor's own courses, nothing for anyone else), so a student never gets another student's lessons even by changing query parameters (`tests/security/test_timetable_isolation.py`). The campus map and room pages are open to every signed-in user on purpose: rooms are campus information, and those pages show no lessons, courses or people.

Course pages and materials (M5): `Course.objects.visible_to(user)` and `Material.objects.visible_to(user)` are the only way they read courses and files (a student's enrolled courses, a professor's own, nothing for anyone else, admins included until M7). Another course's page is 404. Its material link is 403 whether or not the material exists, so ids reveal nothing. A file is served only from a signed link (`apps/courses/signing.py`): made for one user, valid 5 minutes (`MATERIAL_URL_MAX_AGE`), and checked against that user's access again when opened, so it stops working if the enrolment ends. Files go out as attachments with `nosniff` and `no-store`; `/media/` is not routed. A material row whose file is blank, missing on disk, or of a type outside the allow-list is a 404, never served. Tests: `tests/security/test_idor.py`, `tests/courses/test_signing.py`, `tests/courses/test_uploads.py`.

### Audit log
- Append-only `AuditLog`: actor, action, target, before, after, IP, time. Refused three ways: the model's `save`/`delete`, the queryset's `update`/`delete` (so `bulk_update` too), and a Postgres trigger that rejects `UPDATE`/`DELETE` even from raw SQL. There is no admin site. Users with audit entries can't be deleted (deactivate them instead).
- Implemented in M1: login, logout, failed login, lockout (once per lockout, not per refused attempt), password reset requested, password reset completed, demo account created/updated (`create_demo_accounts`). M2: MFA turned on, right code, wrong code (with the failure count), MFA lock (once per lock), recovery codes created, recovery code used, MFA reset (who, whom, web or terminal). M3: material stored by an import, grade created or changed (component, old and new score), written by `apps/grades/services.record_grade`, the only code path that changes grades; accounts created by `seed_demo`. Failed logins record the matching account (if any), never the typed text.
- Logged: login success/failure, lockouts, MFA enable/disable/reset, password reset, grade create/edit, role change, user create/deactivate, file upload/delete.
- Never logs passwords, TOTP codes, recovery codes or session ids.

### Uploads
- Allow-list: PDF, PPTX, DOCX, PNG, JPG. Max 20 MB. The extension and the file's content must both match (`apps/courses/uploads.py`): PDF `%PDF-`, PNG and JPG signatures, and DOCX/PPTX must be a zip holding `word/document.xml` / `ppt/presentation.xml` (only the zip index is read, nothing is unpacked). The same check runs on imports. A bad file is refused before anything is stored.
- Only the course's own professor can upload or delete a material (upload form and delete are POST-checked, scoped with `Course.objects.visible_to`); the uploader and course are set by the server, never the form. Upload and delete each write one audit row (delete keeps the title and course).
- Cap the request body at the proxy (for example Caddy `request_body { max_size 25MB }`): Django checks the 20 MB limit after the upload has been received.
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
| Software & Data Integrity Failures | Pinned deps (`uv.lock`), protected branches (PR + CI required, no force-push, no admin bypass), automated `/code-review` and `/security-review` before each merge | | | |
| Logging & Monitoring Failures | Audit log, login failure logging | `apps/core/audit.py` | audit tests | |
| SSRF / other | No server-side fetching of user-supplied URLs | | | |

## Known limitations

- The TOTP secret is stored readable in the database (django-otp's `TOTPDevice.key`), so anyone who can read the database could copy every user's authenticator. Encrypting it at rest is an M8 hardening item; database access is already limited to the app (see "Data").
- While a professor or admin hasn't set up MFA yet, their password alone is enough to set it up. A new account's first login should happen soon after it is created; admins can reset MFA if in doubt.
- Someone who has a professor's or admin's password can lock that user's MFA again and again (the locks grow longer, up to 24 hours), keeping them out. An admin reset lifts a lock early. Before the user has set up MFA, the same person can also keep restarting setup, which replaces the user's half-finished secret. The lock protects against guessing; the remedy is a password reset, which ends the attacker's access. Alerting the user when a lock happens is an M8 item.
- The admin MFA reset asks for no extra code beyond the admin's own MFA session, so someone at an unlocked admin browser can reset other users. It doesn't end the target's password sessions, so anyone holding one can set up the next authenticator. For a student with optional MFA the reset turns MFA off, so a session waiting at the code page gets straight in. Reset a password too if an account may be compromised. Review at M8.
- Opening the setup page (a GET) stores a not-yet-confirmed secret, at most one per user (each new setup replaces it).
- The QR code is an `<img>` with a `data:` URI. A Content-Security-Policy added later (M8) must allow `img-src 'self' data:`.
- A material download link carries its signed token in the URL path, so it can appear in access logs and browser history. It works only for the user it was made for, for 5 minutes, and only while that user still has access; it is not single-use, so the same user can open it more than once in that time.
- Free demo hosting is outside Albania and is used only with synthetic data.
- No penetration test by an independent party yet.
- Single-professor courses in v1; co-teaching permissions are not designed yet.
- Password-reset requests aren't throttled yet, and with a real SMTP server the response for a known email can be measurably slower (the email is sent during the request). Planned for M8: throttle reset requests per IP and email, and send mail outside the request.
- Failed logins write one audit row each, so a scripted attacker can grow the insert-only table. Planned for M8 with request throttling at the proxy.
- `DEMO_MODE` defaults to off in production settings, but local `docker compose` turns it on so the stack starts as a demo. A real install that uses compose must set `DEMO_MODE=False` (INSTALL.md at M9). While it is on, every page shows the DEMO badge and `check --deploy` warns (`core.W001`). The documented `create_demo_accounts` command line puts the demo password in shell history; acceptable for a demo-only password, revisit at M9.
- Code review is automated (`/code-review`, `/security-review`) because neither maintainer reads code. GitHub doesn't enforce it: with 0 required approvals, anyone with Write access can merge a PR once CI is green. The safeguard is the written process in CLAUDE.md plus the review-summary comment on every PR.
- The audit trigger can be dropped by the database role that owns the table. On-premises, run the app as a role that doesn't own the tables (documented at M9 in `deploy/INSTALL.md`). `TRUNCATE` isn't blocked, so test databases can be flushed.
