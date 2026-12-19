#!/usr/bin/env bash
set -o errexit

python -m pip install -r requirements.txt
DJANGO_DEBUG=True DJANGO_USE_MANIFEST_STATICFILES=True \
  python manage.py collectstatic --no-input
