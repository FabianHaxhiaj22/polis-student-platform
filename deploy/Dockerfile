# syntax=docker/dockerfile:1
# Production image: Django + Gunicorn. Used by deploy/compose.yaml, Render and on-premises.

FROM python:3.15-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY . /app

# collectstatic only imports settings; these throwaway values never reach the final image.
RUN DJANGO_SECRET_KEY=collectstatic-build-step-only \
    DATABASE_URL=sqlite:////tmp/unused.db \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    /app/.venv/bin/python manage.py collectstatic --noinput


FROM python:3.15-slim
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder --chown=app:app /app /app
RUN mkdir -p /app/media && chown app:app /app/media

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_MEDIA_ROOT=/app/media

USER app
EXPOSE 8000
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
