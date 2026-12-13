#!/usr/bin/env bash
# Server ke 5 ghante poore hone se pehle (4h50m par) agla run khud shuru karta hai.
# Agla run concurrency ki wajah se tab tak queue mein rehta hai jab tak yeh run khatam na ho
# (aakhri database backup ke baad), is liye do server ek saath nahi chalte aur database nahi bigarta.
# rounds = kitne run bache (is samet). 1 ho to koi agla run nahi.
set -u
ROUNDS="${ROUNDS:-1}"
case "$ROUNDS" in ''|*[!0-9]*) ROUNDS=1 ;; esac
HANDOFF_AFTER="${HANDOFF_AFTER:-4h50m}"
GRACE="${SERVER_GRACE:-15m}"
WORKFLOW_FILE="${WORKFLOW_FILE:-run_server.yml}"

TPID=$(cat tunnel.pid 2>/dev/null || echo "")
SPID=$(cat server.pid 2>/dev/null || echo "")
[ -n "$TPID" ] || { echo "tunnel.pid nahi mili"; exit 1; }

echo "tunnel pid=$TPID zinda: $(kill -0 "$TPID" 2>/dev/null && echo haan || echo NAHI); server pid=${SPID:-?} zinda: $(kill -0 "${SPID:-999999999}" 2>/dev/null && echo haan || echo NAHI)"
echo "--- cloudflared.log (shuru) ---"; tail -n 30 cloudflared.log 2>/dev/null || true
echo "--- server.log (shuru) ---"; tail -n 15 server.log 2>/dev/null || true

# tunnel zinda rehne tak har 20 second mein dekho (tail --pid se zyada bharosemand)
END=$(( $(date +%s) + $(printf '%s' "$HANDOFF_AFTER" | awk '/h/{split($0,a,"h"); h=a[1]; m=a[2]; sub("m","",m); print h*3600+m*60; next}{sub("m","");print $0*60}') ))
RC=124
while [ "$(date +%s)" -lt "$END" ]; do
  if ! kill -0 "$TPID" 2>/dev/null; then RC=1; break; fi
  sleep 20
done
if [ "$RC" -ne 124 ]; then
  echo "Tunnel waqt se pehle band ho gaya. Aakhri log:"
  tail -n 40 cloudflared.log 2>/dev/null || true
  tail -n 20 server.log 2>/dev/null || true
  exit 1
fi

if [ "$ROUNDS" -gt 1 ]; then
  NEXT=$((ROUNDS - 1))
  if gh workflow run "$WORKFLOW_FILE" --ref "${GITHUB_REF_NAME:-main}" -f rounds="$NEXT"; then
    echo "::notice title=Agla run queue mein::Server ka agla run (rounds bache: ${NEXT}) is run ke khatam hote hi shuru ho ga"
  else
    echo "::warning title=Agla run shuru nahi hua::Workflow permissions mein 'Read and write' chalu karein"
  fi
else
  echo "Aakhri round - agla run nahi chalaya"
fi

# agla run ke liye jagah banane ko, server ke apne waqt (5h) par band hone ka intezar
if [ -n "$SPID" ]; then
  timeout "$GRACE" tail --pid="$SPID" -f /dev/null
else
  timeout "$GRACE" tail --pid="$TPID" -f /dev/null
fi
exit 0
