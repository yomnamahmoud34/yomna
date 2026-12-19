#!/usr/bin/env bash
set -o errexit

: "${DATABASE_URL:?DATABASE_URL must be set to the Render PostgreSQL database}"
: "${DJANGO_SECRET_KEY:?DJANGO_SECRET_KEY must be configured in Render}"

python manage.py migrate --noinput
exec gunicorn parkingbreeze.wsgi:application \
  --bind "0.0.0.0:${PORT:-10000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --access-logfile - \
  --error-logfile -
