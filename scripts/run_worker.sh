#!/usr/bin/env bash
# Background worker: AI sawal banane ki jobs yahan chalti hain (USE_CELERY=1 ke saath).
# Pehle Redis chalna chahiye:  redis-server   (ya)   sudo systemctl start redis
set -euo pipefail
cd "$(dirname "$0")/.."
exec celery -A testmaker worker -l "${CELERY_LOGLEVEL:-info}" --concurrency "${CELERY_CONCURRENCY:-2}"
