#!/bin/sh
# MFIS backend entrypoint: migrate + load reference data (idempotent), then run the command.
set -e

if [ "${MFIS_RUN_MIGRATIONS:-1}" = "1" ]; then
  python manage.py migrate --noinput
  python manage.py load_admin_units --if-empty
  python manage.py load_national_stats
  python manage.py load_pilot_aoi
  python manage.py load_layers
  python manage.py load_models
  python manage.py load_reference_sample --all
  python manage.py load_fires --if-empty
fi

exec "$@"
