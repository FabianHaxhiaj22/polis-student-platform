# Polis Student Platform

A secure, self-hostable web platform for Polis University. Students see today's lessons, their timetable, where each room is on a campus map, course materials and their own grades. Professors post materials and announcements and enter grades. Admins manage users, rooms and timetables.

**Status:** M1 to M3: login with two-step verification, role-based access, an insert-only audit log, the data model and invented demo data. No feature pages yet. See [docs/PLAN.md](docs/PLAN.md) for the milestones.

Everything in this repository and in the demo is synthetic data. No real student data, ever.

## Stack

Python 3.12 (uv), Django 6.1, PostgreSQL 16, Django templates + HTMX + Tailwind CSS (all served from our own server, no CDNs), Gunicorn in Docker.

## Run the whole stack (as the university would)

Needs Docker with Compose v2. No other setup and no outside services:

```bash
docker compose up --build
```

Open <http://localhost:8000/health/>. Data lives in two Docker volumes: `pgdata` (database) and `media` (uploads). For a real install, copy `.env.example` to `.env` and set real values first. A full on-premises guide arrives at M9 in `deploy/INSTALL.md`.

## Develop locally

```bash
# install uv: https://docs.astral.sh/uv/getting-started/installation/
uv sync
cp .env.example .env            # then edit DJANGO_SECRET_KEY
uv run pre-commit install
docker compose up -d db         # Postgres only, on 127.0.0.1:5432
uv run python manage.py migrate
uv run python manage.py createsuperuser   # admin-role account, synthetic details only
DEMO_PASSWORD='<choose one>' uv run python manage.py create_demo_accounts   # 3 demo logins
uv run python manage.py seed_demo   # invented courses, timetable and grades
uv run python manage.py runserver
```

## Test and check

```bash
uv run ruff check . && uv run ruff format --check .
uv run pytest
uv run bandit -r apps config -c pyproject.toml
uv run pip-audit
```

CI runs the same checks plus `manage.py check --deploy`, a missing-migrations check and a gitleaks secret scan on every push and pull request.

## Frontend assets

HTMX is vendored in `static/vendor/`. Tailwind CSS is built with the standalone CLI (no Node), and the output `static/css/app.css` is committed:

```bash
scripts/tailwind.sh            # build once
scripts/tailwind.sh --watch    # rebuild while editing templates
```

## Security

See [docs/SECURITY.md](docs/SECURITY.md) for the threat model and controls. To report a vulnerability, open a private GitHub security advisory instead of a public issue.

## Team

- **Fabian Haxhiaj**: auth, MFA, security.
- **Erdiona Tola**: campus data, timetable, testing.

Licensed under the [MIT License](LICENSE).
