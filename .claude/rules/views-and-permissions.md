---
paths:
  - "apps/**/views.py"
  - "apps/**/views/**/*.py"
  - "apps/**/urls.py"
  - "apps/**/forms.py"
  - "apps/**/services.py"
  - "apps/core/permissions.py"
---

# Views, URLs and permissions

These rules exist because broken access control is the #1 risk in the OWASP Top 10 and the main claim of our pitch.

## Every view
- Starts with a permission check from `apps/core/permissions.py` (decorator for function views, mixin for class-based views). No view is reachable without one, including HTMX partial views.
- Anonymous users are redirected to login (302). Logged-in users without permission get 403. An object the user may not know exists returns 404 (for example another student's grade).
- Professors and admins must have passed MFA in this session. The MFA middleware enforces this; never add a view to its allow-list without asking.

## Every query
- Scope to the requester before fetching by id:
  - Student: `Grade.objects.filter(enrolment__student=request.user)`
  - Professor: `Course.objects.filter(professor=request.user)`
  - Admin: unscoped, but writes are audit logged.
- Then `get_object_or_404(scoped_qs, pk=pk)`. Never `Model.objects.get(pk=pk)` followed by a permission check; that order leaks existence and is easy to forget.
- Put scoping helpers in the model manager or `services.py` (for example `Material.objects.visible_to(user)`) so views can't forget them.

## Writes
- Use Django forms or ModelForms for all input; never read `request.POST` fields directly into a model.
- Don't let the client choose ownership fields (`student`, `professor`, `entered_by`, `uploaded_by`): set them from `request.user` on the server.
- Mutating views accept POST only (`@require_POST` or `http_method_names`). GET never changes state.
- Grade create/edit, role change, MFA reset, account lock and file upload call `log_event(...)` inside the same transaction as the change.

## HTMX
- HTMX requests go through the same permission checks as full-page requests. Check `request.htmx` only to choose a template, never to skip a check.
- CSRF token is sent via the `hx-headers` set on `<body>` in `base.html`; don't disable CSRF for HTMX endpoints.

## URLs
- Ids in URLs are not secrets. Scoped queries protect data, not hard-to-guess ids; UUIDs are fine but never a replacement for a check.
- Every new URL gets a row in `tests/security/test_access_matrix.py` in the same PR.
