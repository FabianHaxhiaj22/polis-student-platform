---
paths:
  - "tests/**/*.py"
  - "conftest.py"
  - "pytest.ini"
  - "pyproject.toml"
---

# Tests

- pytest + pytest-django + factory_boy. Shared fixtures in `tests/conftest.py`: `student`, `other_student`, `professor`, `other_professor`, `admin_user`, each with an enrolment or course so ownership can be tested.
- Professor and admin fixtures must be logged in with MFA verified (use the helper in `tests/helpers.py`), or every request will redirect to MFA.
- Test the forbidden case, not just the happy path. For each view: anonymous, wrong role, right role but wrong owner, right owner.

## Access matrix (`tests/security/test_access_matrix.py`)
- One parametrised test over `(url_name, kwargs, user_fixture, expected_status)`.
- A meta-test walks the URL resolver and fails if any URL pattern has no row. Do not add URLs to an ignore list without asking; only Django's own static/media and health check may be exempt.

## IDOR (`tests/security/test_idor.py`)
- For grades, materials, enrolments and announcements: request object A's id while logged in as the owner of B. Expect 403 or 404, and assert the response body contains none of A's data.
- Cover GET and POST (editing someone else's grade must fail and must not write an AuditLog row).

## Rules
- Never weaken, skip, `xfail` or delete a security test to get CI green. If a test really is wrong: explain why in the PR, have `/security-review` judge the test change itself, record the reasoning in the PR's review-summary comment and in `docs/SECURITY.md` "Known limitations", and only then ask Fabian for an explicit OK. Fabian doesn't read code, so the written reasoning is the safeguard.
- Tests use factories, not `seed_demo`, and never real-looking personal data.
- Keep tests fast: no network, no sleeping. Freeze time with `time_machine` or `freezegun` for "today" logic.
