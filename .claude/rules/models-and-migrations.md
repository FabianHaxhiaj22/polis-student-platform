---
paths:
  - "apps/**/models.py"
  - "apps/**/models/**/*.py"
  - "apps/**/migrations/*.py"
  - "apps/**/management/commands/*.py"
---

# Models, migrations and seed data

- The data model is in `docs/PLAN.md` (12 tables). Don't add tables or fields outside it without proposing the change first.
- `Course`, `Material` and `Announcement` carry `source` (choices: `local`, `seed`, later `classroom`) and `external_id` (nullable), unique together, so future imports update instead of duplicating.
- All course data enters through the `CourseSource` interface in `apps/courses/sources/` (`list_courses()`, `list_materials(course)`, `list_announcements(course)`). `LocalSource` reads our tables; `SeedSource` makes demo data. Views never call a source directly.
- `AuditLog` is insert-only. No `save()` on existing rows, no `delete()`, no admin edit or delete permission. Its model overrides `save` and `delete` to refuse updates.
- Grades: `score` is a `DecimalField`, with validators for the allowed range. Keep `updated_at` and `entered_by`.
- Add database constraints (`UniqueConstraint`, `CheckConstraint`) for rules that must always hold, not only form validation.
- Add indexes for fields used in scoped queries (`enrolment__student`, `course__professor`, `TimetableSlot.weekday`).

## Migrations
- Generate with `makemigrations`; review the file before committing. Never edit a migration that is already on `dev`.
- Only one open PR may add migrations at a time; put `[migration]` in the PR title.
- Data migrations must be reversible or say clearly why not.

## seed_demo
- Synthetic only: names come from a small hand-made list of Albanian first and last names, combined randomly. Emails use the reserved `.example` top-level domain (RFC 2606), e.g. `ana.hoxha@polis-demo.example`, never a real domain.
- Idempotent: running it twice must not create duplicates (use `get_or_create` on natural keys or `source`+`external_id`).
- Size: 2 buildings, 15 rooms, 3 programmes, 12 courses, 6 professors, 40 students. Seeded people have unusable passwords; only the three demo accounts can log in.
- Demo passwords are read from an env var or a gitignored local file, never hard-coded or committed.
