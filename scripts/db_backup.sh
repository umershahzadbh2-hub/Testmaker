#!/usr/bin/env bash
# Database ka backup GitHub Release "db-backup" mein rakhta hai (sirf PRIVATE repo mein).
# Workflow mein GH_TOKEN aur GH_REPO set hote hain.
set -u
[ -f db.sqlite3 ] || { echo "db.sqlite3 nahi mili, backup chhora"; exit 0; }

PRIVATE=$(gh repo view "$GH_REPO" --json isPrivate -q .isPrivate 2>/dev/null || echo "unknown")
if [ "$PRIVATE" != "true" ]; then
  echo "Repo private nahi hai ($PRIVATE) - users ka data public na ho, is liye backup nahi liya"
  exit 0
fi

mkdir -p /tmp/bk && rm -f /tmp/bk/db.sqlite3
python - <<'PY'
import sqlite3
src = sqlite3.connect("db.sqlite3")
dst = sqlite3.connect("/tmp/bk/db.sqlite3")
src.backup(dst)      # chalte server ke dauran bhi mehfooz copy
dst.close(); src.close()
PY

gh release view db-backup >/dev/null 2>&1 || \
  gh release create db-backup --title "DB backup" --notes "Auto backup - mat hatayen" --prerelease
gh release upload db-backup /tmp/bk/db.sqlite3 --clobber && echo "Backup ho gaya: $(date -u +%H:%M) UTC"
