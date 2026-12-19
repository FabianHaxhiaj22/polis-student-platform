# Polis Student Platform

A secure web platform for Polis University. Students see today's lessons, their timetable, where each room is on a campus map, course materials and their own grades. Professors post materials and announcements and enter grades. Admins manage users, rooms and timetables. Built by Fabian and Erdiona as a portfolio project and a pitch to the university.

Two facts shape every decision:
1. **Security is the product.** The pitch claims that no user can see data they shouldn't. Every change must keep that claim true and provable by tests.
2. **It must be self-hostable.** The university must be able to run it on its own Linux servers with no outside services. The free cloud hosting is a demo with fake data only.

Longer docs (read them when the task touches their area):
- `docs/PLAN.md`: scope, data model, milestones M0 to M10, who owns what.
- `docs/SECURITY.md`: threat model, every security control, OWASP Top 10 mapping.
- `deploy/INSTALL.md`: on-premises install guide for university IT (written at M9).
- `.claude/rules/`: detailed rules that load only when you edit matching files (views, models, templates, tests).

## Stack

- Python 3.12, managed with **uv**. Django 6.1. PostgreSQL 16+ (SQLite is allowed only for quick local experiments, never in CI).
- Frontend: Django templates + **HTMX** + **Tailwind CSS**. No React, no SPA, no JWTs in the browser.
- Auth: Django sessions, `argon2-cffi` (Argon2id), `django-otp` (TOTP MFA), `django-axes` (lockout).
- Files: `django-storages`. Demo uses Cloudflare R2; on-premises uses local disk or MinIO. Same code, different env vars.
- Serving: Gunicorn in Docker; Caddy (or Nginx) in front for HTTPS on-premises.
- Quality: Ruff (lint + format), pytest + pytest-django, coverage, Bandit, pip-audit, gitleaks, GitHub Actions.

Do not add a dependency without saying why in the PR description. Prefer what Django already ships.

## Commands

Run everything through uv. If a Windows machine blocks `.exe` launchers, prefix with `python -m` (for example `python -m uv run pytest`).

```bash
uv sync                                         # install dependencies
cp .env.example .env                            # first time only, then edit values
uv run pre-commit install                       # first time only: ruff + gitleaks on commit
docker compose up -d db                         # local Postgres only (127.0.0.1:5432)
uv run python manage.py migrate
uv run python manage.py createsuperuser         # an admin-role account (email + name)
DEMO_PASSWORD='<choose one>' uv run python manage.py create_demo_accounts  # student@, professor@, admin@polis-demo.example (DEMO_MODE only)
uv run python manage.py create_demo_accounts --reset-mfa  # same env; new authenticators (printed once) for professor and admin
uv run python manage.py reset_mfa <email>       # lost phone or locked out: reset two-step login, lift locks
uv run python manage.py seed_demo               # synthetic demo data (DEMO_MODE only; run create_demo_accounts first; safe to re-run)
uv run python manage.py runserver

uv run ruff check . && uv run ruff format --check .
uv run pytest                                   # full suite
uv run pytest tests/security -x                 # access matrix + IDOR tests only
uv run pytest -k "<name>"                       # one test while fixing it
uv run python manage.py makemigrations --check --dry-run
DJANGO_ALLOWED_HOSTS=polis-demo.example uv run python manage.py check --deploy --fail-level WARNING --settings=config.settings.production
uv run bandit -r apps config -c pyproject.toml
uv run pip-audit

docker compose up --build                       # whole stack, as the university would run it
scripts/tailwind.sh                             # rebuild static/css/app.css (--watch while editing)
```

Run compose from the repo root: the root `compose.yaml` includes `deploy/compose.yaml` and reads the root `.env` for its variables. `docker compose -f deploy/compose.yaml ...` would skip the root `.env`, so don't use it. Compose works with no `.env` at all, using local-only defaults.

Tailwind is built with its standalone CLI (no Node at runtime; `scripts/tailwind.sh` downloads a pinned, checksum-verified binary into the gitignored `.bin/`); the built CSS is committed under `static/`. If a command here is wrong or missing, fix this file in the same PR.

Version notes (check these before copying older examples from the web):
- **Django 6.1** configures email with `MAILERS = {"default": {"BACKEND": ..., "OPTIONS": {...}}}`; `EMAIL_BACKEND` and friends are deprecated. Send mail through `django.core.mail` with the default mailer.
- **htmx 4** (vendored in `static/vendor/htmx.min.js`): attributes are no longer inherited by child elements unless written with `:inherited` (for example `hx-headers:inherited` on `<body>`). Check the htmx 4 docs, not htmx 1/2 examples.
- **Gunicorn 27** starts a control socket by default; the entrypoint passes `--no-control-socket`.

## Layout

```
config/settings/     base.py, dev.py, test.py, production.py (production reads everything from env vars)
apps/accounts/       custom User (role field), login, logout, password reset, MFA setup, recovery codes
apps/core/           permissions.py (the ONE role/permission helper), audit.py (log_event), middleware, base views
apps/campus/         Building, Room, floor-plan map with x/y pins
apps/courses/        Programme, Course, Enrolment, Material, Announcement; sources/ (CourseSource adapter)
apps/timetable/      TimetableSlot, today view, weekly view
apps/grades/         Grade entry (professor) and grade view (student)
apps/staff/          admin pages: users, rooms, timetable, read-only audit log
templates/           base.html + one folder per app; partials/ for HTMX fragments
static/              vendored htmx.min.js (static/vendor/), built Tailwind CSS (static/css/), fonts, map images (no CDNs)
assets/css/          Tailwind input.css (source for static/css/app.css)
scripts/             developer scripts (tailwind.sh)
tests/               mirrors apps/; tests/security/ holds the access matrix and IDOR tests
deploy/              compose.yaml, Dockerfile, entrypoint.sh, Caddyfile.example, INSTALL.md, backup script
compose.yaml         root include of deploy/compose.yaml, so `docker compose up` works from the root
docs/                PLAN.md, SECURITY.md, decisions/ (short ADRs)
```

Keep business logic in `services.py` or model methods, not in views or templates. Views stay thin: check permission, call a service, render.

## Coding conventions

- Ruff decides formatting. Line length 100. Type hints on all new functions; no `Any` without a comment.
- Class-based views are fine, but every view, CBV or function, must use the permission helper from `apps/core/permissions.py`. Never write ad hoc `if user.role == ...` checks in views.
- Every queryset that returns user data must be scoped to the requesting user (see `.claude/rules/views-and-permissions.md`). Use `get_object_or_404` on a scoped queryset, never `Model.objects.get(pk=...)` on an unscoped one.
- Use the ORM. Raw SQL needs a comment explaining why and parameters, never string formatting.
- Names: English in code. UI text goes through Django i18n (`{% translate %}`, `gettext`) so an Albanian translation can be added; don't hard-code UI strings in Python.
- Dates and times: store UTC, display in `Europe/Tirane`. Use `django.utils.timezone`, never naive datetimes.
- Errors: don't catch broad exceptions to hide them. Log with the `logging` module; never log passwords, TOTP codes, session ids or full grade records.
- Small, focused changes. Don't refactor unrelated code in a feature PR.
- When unsure how a library behaves in the version we use, check its current docs instead of guessing. Never invent an API.

## Security rules (non-negotiable)

Full detail in `docs/SECURITY.md`. The short version:

- **Authorization is server-side, always.** Hiding a button is not access control. Every view checks role and ownership on the server.
- **Deny by default.** A new URL is forbidden to everyone until the access matrix test gives it a row.
- **Audit sensitive actions** with `apps.core.audit.log_event`: logins, failed logins, MFA changes, grade create/edit (old and new value), role changes, file uploads, account locks. The AuditLog is insert-only; never write code that updates or deletes it.
- **No real data, ever.** Only synthetic users from `seed_demo`. No real student names, emails, grades or photos, not even in tests or screenshots. Demo accounts are labelled DEMO.
- **Secrets live in `.env`** (gitignored) or the host's secret store. Never commit them, print them, put them in fixtures, or paste them into a PR. `.env.example` holds names and dummy values only. Do not read `.env`; ask instead.
- **No outside calls at runtime.** No CDNs, Google Fonts, analytics, trackers or third-party login. Everything the browser loads comes from our own server. MFA is TOTP, never SMS.
- **Uploads:** only PDF, PPTX, DOCX, PNG, JPG; max 20 MB; check content type and extension; store under random names; serve only to enrolled users via short-lived signed URLs.
- Keep CSRF on. Don't use `@csrf_exempt`, `mark_safe` or `|safe` on user content, or `DEBUG=True` outside dev.
- If a task seems to need weakening any of these, stop and ask instead of doing it.

## Testing

- Every PR adds or updates tests. A bug fix starts with a test that fails.
- **Access matrix** (`tests/security/test_access_matrix.py`): every URL is hit as anonymous, student, other student, professor, other professor and admin, with the expected status (200/302/403/404). A URL with no matrix row fails CI. When you add a URL, add its row in the same PR.
- **IDOR tests**: for grades, materials, enrolments and announcements, swap ids between users and expect 403 or 404.
- Auth tests cover lockout after 5 failures, MFA enforced for professors and admins, session rotation on login.
- Every grade change writes exactly one AuditLog row with before and after values.
- Use factories (`factory_boy`) for test data, not the demo seed.
- Run only the failing tests while fixing; run the full suite before pushing.
- Coverage target: 90%+ for `apps/core`, `apps/accounts`, `apps/grades`; don't chase 100% elsewhere.

## CI (GitHub Actions, every PR)

Ruff, `manage.py check --deploy`, `makemigrations --check`, pytest on a Postgres service container with coverage, Bandit, pip-audit, gitleaks. All must be green before merge. Never skip, disable or mark a test as expected-fail to get green; fix the cause or ask. After pushing, use the `ci-watcher` subagent if it is installed.

## Git workflow (two people)

- `main` = what the university sees, deployed. `dev` = integration. Both protected: no direct pushes, PR required, all 4 CI checks green and up to date, no force-push, no deletion, no admin bypass. No human approval is required (see "Review and merge").
- One branch per task off `dev`: `feat/m4-timetable`, `fix/login-lockout`, `docs/install-guide`, `chore/deps`.
- Conventional commit messages: `feat(grades): add professor grade entry`. Imperative, under 72 characters for the subject.
- Keep PRs small (about 400 changed lines or less). The PR description says what changed, why, how it was tested, and the access-matrix rows added.
- **Migrations:** only one open PR may add migrations at a time. Put `[migration]` in its title. Rebase on `dev` and regenerate if someone else's migration merged first; never edit a merged migration.
- Merge `dev` into `main` with a merge commit at the end of each milestone. Don't squash `dev` into `main`.
- Never force-push a shared branch. Never rewrite history on `dev` or `main`.
- **No AI attribution anywhere**: no `Co-Authored-By` trailers, no "Generated with" lines, no "made with AI" in commits, PRs, code comments or docs. (`.claude/settings.json` turns off Claude Code's default attribution.)

Owners: Fabian owns auth, MFA, RBAC, audit log and hardening. Erdiona owns timetable, rooms and map, and the staff pages. Courses, materials and grades are split per feature. See `docs/PLAN.md`.

## Review and merge (automated review, no human code review)

Neither Fabian nor Erdiona reads code, so automated review replaces human approval. Before merging **any** PR:

1. CI is green on the PR's latest commit.
2. Run `/code-review <PR number>` and `/security-review` **once per PR** (with the PR branch checked out). Both must cover **the PR's own diff against its base** (`git diff origin/dev...HEAD` for PRs to `dev`). `/security-review` diffs against `main` by default, which drags in everything already on `dev`, so tell its review sub-task to use that range.
3. Post one PR comment summarising both reviews: each finding, its severity, and the outcome (fixed in which commit, deferred to which milestone and why, or not a problem and why).
4. Fix every high-severity finding (`/code-review` "important" or security-relevant, `/security-review` HIGH) with a regression test, push, and wait for CI to be green again. Lower-severity findings are fixed or recorded with a reason (SECURITY.md "Known limitations" for security ones).
5. Re-review only if step 4 fixed a high-severity finding: run both reviews once more on the fix commits only (`git diff <reviewed sha>..HEAD`) and add the result to the PR. **At most one re-review round.** Lower-severity findings from the re-review are listed as nits for later, not fixed in another round. If a high-severity finding is still open after the re-review, stop and ask Fabian; don't start a third round.
6. Merge with a merge commit (`gh pr merge <n> --merge`), never squash or rebase. Keep `dev`; delete only the feature branch if asked.

Never merge with a high-severity finding open, a red or pending check, or an unposted review summary. If a fix would weaken a security rule or a security test, stop and ask Fabian.

This review is a written rule, not something GitHub enforces: branch protection only sees CI, so anyone with Write access could merge a green PR without it (recorded in SECURITY.md).

Erdiona's role is **manual user testing in the browser**: when a milestone's PRs are on `dev`, she tests the milestone with the demo accounts against its "done when" line, locally (`docker compose up --build`, then `docker compose exec -e DEMO_PASSWORD='<choose one>' app python manage.py create_demo_accounts`) and later on the demo site. Problems become GitHub issues. `dev` is merged into `main` only after her test passes.

## Definition of done

A task is done only when all of these are true:
- [ ] The milestone's "done when" line in `docs/PLAN.md` is met.
- [ ] Lint, format, migrations check and the full test suite pass locally.
- [ ] New URLs have access-matrix rows; new user-data queries have IDOR tests.
- [ ] Sensitive actions write audit entries, with tests.
- [ ] No secrets, real data or outside runtime calls were added (gitleaks clean).
- [ ] `docker compose up` still starts the whole stack.
- [ ] Docs updated if behaviour, commands or setup changed (this file, `docs/`, `.env.example`).
- [ ] PR opened to `dev`, CI green, description complete.
- [ ] `/code-review` and `/security-review` run, summary posted as a PR comment, high-severity findings fixed, then merged with a merge commit.
- [ ] Vault note updated if Fabian asked ("update my vault note").

## How to work in this repo

- For anything bigger than a small fix, propose a short plan first and wait for a go-ahead.
- Ask when a requirement is unclear instead of guessing; say what you assumed if you had to.
- Report honestly: if tests fail or a step was skipped, say so with the output.
- Subagents (reviews, ci-watcher, research) run on Sonnet (`model: "sonnet"`) unless Fabian asks for another model.
- Keep command output short: pipe long output through `tail`, `head` or `grep` (for example `pytest -q 2>&1 | tail -3`). Show full output only when diagnosing a failure.
- Commit normally so the pre-commit hooks run. Never use `--no-verify`.
- Don't touch files outside the task. Don't run destructive commands (dropping databases, deleting branches, `rm -rf`) without asking.
- Start each milestone with `/milestone M<n>` (`.claude/skills/milestone/SKILL.md`). A PostToolUse hook (`.claude/hooks/ruff_after_edit.py`) runs ruff format and ruff check --fix on each edited `.py` file; it never blocks, it only reports what ruff couldn't fix.
