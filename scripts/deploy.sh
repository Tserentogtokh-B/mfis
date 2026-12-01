#!/usr/bin/env bash
# Deploy or redeploy MFIS on the server (docs/deploy.md). Run from the repository folder.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
export MFIS_GIT_COMMIT="$(git rev-parse --short HEAD)"
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --remove-orphans
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T backend python manage.py load_layers
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T backend python manage.py load_models
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T backend python manage.py load_reference_sample --all
docker image prune -f >/dev/null
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
