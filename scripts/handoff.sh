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
[ -n "$TPID" ] || { echo "tunnel.pid nahi mili"; exit 0; }

timeout "$HANDOFF_AFTER" tail --pid="$TPID" -f /dev/null
RC=$?
if [ "$RC" -ne 124 ]; then
  echo "Tunnel waqt se pehle band ho gaya - agla run nahi chalaya (bar bar crash se bachne ke liye)"
  exit 0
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
