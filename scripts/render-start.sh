#!/bin/sh
# Container start for hosted deployments (Render): apply migrations, optionally create the first admin, then serve.
set -e
cd /app/backend
PYTHONPATH=.pylibs python -m alembic upgrade head
if [ -n "$FLOWFORGE_ADMIN_EMAIL" ] && [ -n "$FLOWFORGE_ADMIN_PASSWORD" ]; then
  # Safe to repeat: an existing administrator is left alone and exits 0. Any other failure (bad email or password,
  # unreachable database) stops the deploy here so it is noticed instead of starting with no way to sign in.
  PYTHONPATH=.pylibs python create_admin.py
fi
cd /app
exec npm run start
