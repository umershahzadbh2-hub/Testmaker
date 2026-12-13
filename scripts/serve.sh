#!/usr/bin/env bash
# Server, tunnel, worker chalao; girein to dobara. 5h10m par agla run; naya run aaye to jagah do.
start_web() { gunicorn gunicorn_app:application -b 127.0.0.1:8000 -k gthread -w 1 --threads 8 --timeout 120 >> server.log 2>&1 & WEB=$!; }
start_tunnel() { cloudflared tunnel --no-autoupdate --protocol http2 run --token "$TUNNEL_TOKEN" > tunnel.log 2>&1 & TUN=$!; }
start_worker() { [ "$USE_CELERY" = 1 ] || return 0; celery -A testmaker worker -l warning --concurrency 2 >> worker.log 2>&1 & WRK=$!; }
start_web; start_worker; start_tunnel
START=$(date +%s); ASKED=""; FAILS=0; N=0
while sleep 30; do
  N=$((N+1))
  if [ "$(curl -s -o /dev/null -m 10 -w '%{http_code}' http://127.0.0.1:8000/login/)" = 000 ]; then FAILS=$((FAILS+1)); else FAILS=0; fi
  if [ $FAILS -ge 3 ]; then kill -9 $WEB; sleep 2; start_web; FAILS=0; fi
  kill -0 $TUN 2>/dev/null || start_tunnel
  if [ "$USE_CELERY" = 1 ] && ! kill -0 $WRK 2>/dev/null; then start_worker; fi
  [ $((N % 40)) -eq 0 ] && bash scripts/snapshot.sh
  if [ -z "$ASKED" ] && [ $(( $(date +%s) - START )) -ge 18600 ]; then gh workflow run deploy.yml --ref "$GITHUB_REF_NAME" && ASKED=1; fi
  LATEST=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/deploy.yml/runs?per_page=1" -q '.workflow_runs[0].id' 2>/dev/null || echo 0)
  [ "$LATEST" -gt "$GITHUB_RUN_ID" ] && break
done
kill $TUN $WEB ${WRK:-} 2>/dev/null; sleep 5
