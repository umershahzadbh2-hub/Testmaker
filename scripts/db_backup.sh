#!/usr/bin/env bash
# MySQL database ka backup GitHub Release "db-backup" mein rakhta hai (sirf PRIVATE repo mein).
# Workflow mein GH_TOKEN, GH_REPO aur DB_* set hote hain.
# Agar DB_HOST bahar ka (external) MySQL server hai to backup nahi leta: wahan data pehle se mehfooz rehta hai.
set -u -o pipefail

DB_HOST="${DB_HOST:-127.0.0.1}"
case "$DB_HOST" in
  127.0.0.1|localhost) ;;
  *) echo "Database bahar ke MySQL par hai ($DB_HOST) - backup ki zaroorat nahi"; exit 0 ;;
esac

command -v mysqldump >/dev/null || { echo "mysqldump nahi mila, backup chhora"; exit 0; }

PRIVATE=$(gh repo view "$GH_REPO" --json isPrivate -q .isPrivate 2>/dev/null || echo "unknown")
if [ "$PRIVATE" != "true" ]; then
  echo "Repo private nahi hai ($PRIVATE) - users ka data public na ho, is liye backup nahi liya"
  exit 0
fi

mkdir -p /tmp/bk && rm -f /tmp/bk/db.sql.gz
# --single-transaction: chalte server ke dauran bhi mehfooz copy
if ! MYSQL_PWD="${DB_PASSWORD:-}" mysqldump -h "$DB_HOST" -P "${DB_PORT:-3306}" -u "${DB_USER:-root}" \
      --single-transaction --no-tablespaces --default-character-set=utf8mb4 "${DB_NAME:-testmaker}" \
      | gzip > /tmp/bk/db.sql.gz; then
  echo "mysqldump nakam raha, backup chhora"; exit 0
fi

gh release view db-backup >/dev/null 2>&1 || \
  gh release create db-backup --title "DB backup" --notes "Auto backup - mat hatayen" --prerelease
gh release upload db-backup /tmp/bk/db.sql.gz --clobber && echo "Backup ho gaya: $(date -u +%H:%M) UTC"
