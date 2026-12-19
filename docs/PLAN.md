# Project plan

Source of truth for scope, data model, milestones and ownership. The full write-up with reasons and sources is the plan doc of 2026-12-19; this file is the working copy in the repo. Change it by PR when a decision changes, and add a short note under "Decision log".

There is no deadline. Milestones are an order of work, not a schedule.

## Goal

A secure, self-hostable web platform for Polis University, filled with synthetic data, pitched to the university as a supervised pilot (timetable and rooms first, grades only after a data-protection review).

## v1 scope

Five features behind one login, each checked server-side by role.

| Feature | Student | Professor | Admin |
|---|---|---|---|
| Accounts and login (password, MFA) | Own account | Own account | Creates users, resets MFA, locks accounts |
| Today and timetable | Today's lessons, weekly view | Own teaching schedule | Edits timetable and rooms |
| Rooms and campus map | Find a room, see it on the map | Same | Edits rooms, buildings, map pins |
| Courses, materials, announcements | Read for enrolled courses | Post and edit for own courses | Assigns professors and enrolments |
| Grades | Own grades only | Enters grades for own courses | Views all; every change audit logged |
| Audit log | None | None | Read-only view |

**Out of v1:** Google Classroom import, chat, attendance, native mobile app (the site is responsive), real university data, email beyond password reset.

**Decision:** v1 has its own courses, materials and announcements and does not call the Google Classroom API. A demo with fake users can't use Classroom, Classroom doesn't cover timetables, rooms or admin, and owning the data model lets us show the security story end to end. The `CourseSource` adapter keeps a later Classroom import possible once the university's Google admin approves it.

The campus map is a static floor-plan image per building or floor with clickable room pins stored as x/y coordinates. No mapping API.

## Two deployment modes (same code, chosen by env vars)

| Piece | Demo (free, fake data only) | On-premises (university servers) |
|---|---|---|
| App | Render free web service | Docker container (Django + Gunicorn) |
| Database | Neon free Postgres | Postgres container or the university's Postgres |
| Files | Cloudflare R2 | Local disk volume or MinIO |
| HTTPS | Render's certificate | Caddy or Nginx with the university's certificate |
| Email | Console or a free SMTP account | University SMTP server |
| Backups | None (fake data) | Nightly `pg_dump` + file volume to a university backup server |

Self-hosting rules: one `docker compose up` starts everything; no CDNs or outside calls at runtime; no analytics or third-party login; runs on a plain Linux server (test on Fedora and an Ubuntu LTS VM). Free-tier limits change often: recheck Render, Neon and R2 at M8, when the demo is first deployed.

## Data model (12 tables)

| Table | Key fields | Notes |
|---|---|---|
| User | email, name, role (student/professor/admin), is_active, mfa_enabled, date_joined | Custom user model, created at M1 before the first migration |
| RecoveryCode | user, code_hash, used_at | One-time MFA codes, stored hashed |
| Building | name, map_image | One floor plan per building or floor |
| Room | building, code (e.g. C1), floor, capacity, map_x, map_y | Pin position on the map |
| Programme | name, faculty, year | E.g. Computer Science, year 2 |
| Course | code, title, programme, semester, professor, source, external_id | One professor in v1 |
| Enrolment | student, course | Drives what a student may see |
| TimetableSlot | course, room, weekday, start, end, valid_from, valid_to | "Today" = my enrolments' slots on today's weekday |
| Material | course, title, file, uploaded_by, created_at, source, external_id | File in storage backend |
| Announcement | course, author, title, body, created_at, source, external_id | |
| Grade | enrolment, component (midterm/final/project), score, entered_by, updated_at | Student sees own enrolments only |
| AuditLog | actor, action, target_type, target_id, before, after, ip, created_at | Insert only |

## Milestones

Each ends in merged PRs to `dev` with tests, green CI and an automated review (`/code-review` + `/security-review`, summary posted on the PR, high-severity findings fixed). Erdiona then tests the milestone in the browser, and after that `dev` is merged into `main` with a merge commit.

| # | Milestone | Done when |
|---|---|---|
| M0 | **Done 2026-12-19.** Kickoff: `/project-kickoff` (Django, public, MIT), Erdiona as collaborator, `main` + `dev` protected, CI skeleton, this file, `.env.example`, compose file | Empty app starts with `docker compose up`, CI green |
| M1 | **Done 2026-12-19** (PR #2). Auth and roles: custom User, Argon2id, login/logout, password reset (console email), axes lockout, permission helper, AuditLog | Tests prove each role is blocked from the others' pages |
| M2 | **Done 2026-12-19** (PR #5 and the recovery-codes PR). MFA: TOTP setup with QR, hashed recovery codes, required for professors and admins | A professor can't reach any page without MFA |
| M3 | **Done 2026-12-19.** Data model and seed: all tables, `CourseSource` adapter, `seed_demo` | `seed_demo` runs twice without duplicates |
| M4 | **Done 2026-12-20** (PR #10, released to `main` in PR #13). Today, timetable, map | A seeded student sees only their own lessons |
| M5 | Courses, materials, announcements, storage with signed URLs | A non-enrolled student gets 403 on a material link |
| M6 | Grades: entry, view, audit with old/new value | All IDOR tests fail safely |
| M7 | Staff pages: users, rooms, timetable, audit log viewer with filters | Every staff page is in the access matrix and admin-only |
| M8 | Demo deploy and security hardening: deploy the demo to Render (Neon Postgres, R2 files; recheck the free tiers first, they change often), CSP and headers, OWASP checklist, scans in CI, ZAP baseline on the live demo | The demo runs on Render with synthetic data, and `docs/SECURITY.md` lists every check and its result |
| M9 | Polish: friendly, styled 403/404/500 pages, responsive pass, optional Albanian/English toggle, README with screenshots and demo video, demo accounts page, `deploy/INSTALL.md`, 3D campus view (Three.js, served from our own server: floors built from the floor plans, camera fly-to and highlighted room; 360 photos of rooms; optional photogrammetry scan of corridors; photos of empty rooms only, with permission; real photos and scans are never committed to the repo or put on the demo, which uses placeholders) | INSTALL.md tested from scratch on a clean Linux machine with no internet after images are pulled |
| M10 | Pitch: slides, 5-minute live demo script, rehearsal, meeting | Pitch delivered |

## Ownership

Split by feature, not layer, so each person owns whole pages from database to template.

| Area | Owner |
|---|---|
| Auth, MFA, RBAC, audit log, hardening (M1, M2, M8) | Fabian |
| Timetable, rooms and map, staff pages (M4, M7) | Erdiona |
| Courses, materials, grades (M5, M6) | Split per feature |
| Data model and seed (M3) | Together, one session |

Code review is automated (see CLAUDE.md, "Review and merge"): `/code-review` and `/security-review` on every PR, a summary comment, high-severity fixes, then a merge commit. Erdiona does manual user testing of every milestone in the browser before `dev` goes to `main`.

Work is tracked in GitHub Issues with one GitHub milestone per M-step; each issue has a "done when" line.

## Pitch outline (about 10 minutes)

1. Problem, backed by quotes from 5 to 10 classmates.
2. Live demo: student logs in with MFA, sees today, finds the room, opens a material, sees own grades. Professor enters a grade. Admin sees that change in the audit log.
3. Security proof: edit the URL to another student's grade, get 403, show the audit entry; show the OWASP checklist, CI scans, and the one-command on-premises install.
4. Everything in the demo is synthetic.
5. Ask: a supervised pilot with one programme's timetable and rooms; grades only after a data-protection review.

## Legal notes (not legal advice; the university's legal contact or DPO must confirm)

- Albania's Law no. 124/2024 on personal data protection has applied since 31 January 2025 and is described as GDPR-aligned. The regulator is the Commissioner for the Right to Information and Personal Data Protection.
- The university is the data controller; whoever operates the platform is a processor and needs a written processing agreement.
- Breaches must be reported to the Commissioner within 72 hours; high-risk processing needs a DPIA.
- Self-hosting keeps real data on university servers in Albania. Demo hosting abroad only ever holds fake data.

## Decision log

- 2026-12-19: Django + HTMX + Tailwind + Postgres chosen over Next.js (built-in auth, CSRF, admin, ORM; Python familiarity). Final confirmation at M0; don't switch later.
- 2026-12-19: No Google Classroom API in v1 (see above).
- 2026-12-19: Must be fully self-hostable; free hosting is demo-only.
- 2026-12-19 (M0): Stack confirmed and scaffolded: Python 3.12 with uv, Django 6.1, Postgres 16, htmx 4 (vendored), Tailwind 4 standalone CLI. Compose lives in `deploy/compose.yaml`; a root `compose.yaml` includes it so `docker compose up` works from the root.
- 2026-12-19 (M0): Settings split into base/dev/test/production; everything environment-specific comes from env vars via django-environ (it parses the `DATABASE_URL` that Render, Neon and our compose file provide).
- 2026-12-19 (M0): The first commit went straight to `main` (then `dev` was branched from it) before branch protection was switched on, because no second reviewer existed yet. Every later change goes through a PR.
- 2026-12-19 (M0): Admin bypass of branch protection stays on until Erdiona is a collaborator; then it is switched off ("enforce admins").
- 2026-12-19 (M0): Render deploy moved from M0 to M8, the first milestone that needs a live demo (the ZAP baseline runs against it). The free tiers of Render, Neon and R2 are rechecked then. M0 is done without it.
- 2026-12-19 (M1): The User model has no `is_staff`/`is_superuser` (no `PermissionsMixin`) and there is no Django admin site: `role` is the only source of authority, so there is one thing to check and test. `createsuperuser` makes an admin-role account. It also has `date_joined`, which the table above didn't list.
- 2026-12-19 (M1): AuditLog's `actor` uses `PROTECT`: users are deactivated, never deleted, because `SET_NULL` would rewrite audit rows.
- 2026-12-19 (M1): Human code review replaced by automated review, because neither of us reads code. Branch protection now requires 0 approvals but still a PR, all CI checks, no force-push, no deletion and no admin bypass. Before each merge: `/code-review`, `/security-review`, a summary PR comment, high-severity fixes. Erdiona tests each milestone in the browser.
- 2026-12-19 (M1): Client IPs come from our own resolver (N-th `X-Forwarded-For` entry from the right for N proxies) instead of django-ipware, whose strict mode returned no IP behind a single proxy (found by the automated review of PR #2).
- 2026-12-19 (M0): HSTS starts at 1 hour (raise after HTTPS is confirmed on the real host). HSTS preload stays off and its check (security.W021) is silenced: preloading commits the whole domain, so it is the university's call.
- 2026-12-19 (M3): No Django admin for the new tables either. It would need `is_staff` on the user model, would bypass the permission helper, and an admin edit of a grade would skip its audit row. Admins edit data on the M7 staff pages.
- 2026-12-19 (M3): Grades are created and changed only through `apps/grades/services.record_grade`, which writes the audit row.
- 2026-12-19 (M3): The demo seed uses placeholder building, room and programme names (`apps/courses/sources/seed.py`) until Erdiona's real ones arrive. Rows are matched by name, so renaming them needs an empty demo database (`docker compose down -v`), not just a re-run.
- 2026-12-19 (M3): Demo seed size: 2 buildings, 15 rooms, 3 programmes, 12 courses, 6 professors, 40 students. Only the three demo accounts can log in.
- 2026-12-20 (M9): 3D campus view added to M9. Photos and scans show empty spaces only, are taken with permission, and Three.js is vendored like htmx (no CDN).
- 2026-12-19 (M4): Today and weekly timetable are for students and professors only; admins get 403 (their timetable tools are M7). The campus map and room pages are open to every signed-in user and show no lessons or people. Floor plans are drawn as inline SVG from the room pins (no image files, no map service). `time-machine` added as a dev dependency to freeze "today" in tests (named in `.claude/rules/tests.md`). Real Polis building, room and programme names are still placeholders in `apps/courses/sources/seed.py`; to be swapped in when supplied.
- 2026-12-20 (M4): Done and released. Real Polis building, room and programme names are still pending; follow-up issue #12 (seed pin layout and timetable nits) stays open and is fixed together with the PR that adds those names.
- 2026-12-20 (M5): Erdiona does all of M5 (courses, materials, announcements); M6 (grades) is Fabian's.
- 2026-12-20 (M5): Course pages and materials are for enrolled students and the course's own professor; admins get 403 until M7. Download links are signed by Django itself (5 minutes, per user) and work the same on local disk and MinIO; storage-side presigned URLs for R2 come with `django-storages` in M8. Material upload and delete (with content checks) follow in a second PR.
- 2026-12-20 (M5): Professors can upload and delete materials on their own courses. File content is checked by our own code (signatures, and zip contents for DOCX/PPTX), with no extra dependency (no `python-magic`). The same check runs on imports. Announcements are still to do (Erdiona).
