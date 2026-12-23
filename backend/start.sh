#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

python manage.py migrate --noinput
python manage.py seed_demo
python manage.py ensure_admin
python manage.py seed_role_users

exec gunicorn weartrack.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers 2 \
  --timeout 60 \
  --access-logfile -
