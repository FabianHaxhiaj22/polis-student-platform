---
paths:
  - "templates/**/*.html"
  - "static/**"
  - "tailwind.config.*"
  - "apps/**/templatetags/*.py"
---

# Templates and frontend

- Extend `templates/base.html`. HTMX fragments live in `templates/<app>/partials/` and are named after what they render.
- Autoescaping stays on. No `|safe`, `mark_safe` or `{% autoescape off %}` on anything a user typed.
- No inline `<script>` or `style=""` attributes, and no `on*=` handlers: the Content-Security-Policy blocks them. Put JS in `static/js/` and use HTMX attributes or `hx-on` only if the CSP allows it.
- HTMX is version 4. Attributes don't pass to child elements unless suffixed `:inherited` (for example `hx-headers:inherited`, `hx-target:inherited`). Don't copy htmx 1/2 examples without checking.
- No CDNs or external URLs: no Google Fonts, unpkg, jsDelivr, analytics or embeds. HTMX, fonts and map images are vendored under `static/`.
- Tailwind: use utility classes; extract a component partial when markup repeats three or more times. Rebuild CSS with the standalone CLI and commit the output.
- Mobile first. Every page must work at 360 px wide. Use semantic HTML (`<nav>`, `<main>`, `<table>` with `<th scope>`), labels on every input, visible focus states, and colour contrast of at least 4.5:1.
- Hiding a link or button in a template is UX, not security; the view must still check permission.
- All UI text uses `{% translate %}` / `{% blocktranslate %}` so Albanian can be added later.
- Demo pages show a visible "DEMO, synthetic data" badge in the header.
