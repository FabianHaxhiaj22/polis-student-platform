#!/bin/sh
# Apply migrations, then serve with Gunicorn. PORT is set by Render; 8000 elsewhere.
set -eu

python manage.py migrate --noinput

exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${GUNICORN_WORKERS:-3}" \
  --access-logfile - \
  --no-control-socket
