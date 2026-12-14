#!/usr/bin/env bash
set -euo pipefail
export MYSQL_PWD="$DB_PASSWORD"
DB="mysql -h 127.0.0.1 -u root --default-character-set=utf8mb4 testmaker"
ASSETS=$(gh release view db-backup --json assets -q '.assets[].name' 2>/dev/null || true)
if grep -qx snapshot.enc <<<"$ASSETS"; then
  gh release download db-backup -p snapshot.enc -D /tmp/r --clobber
  openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_SECRET_KEY -in /tmp/r/snapshot.enc -out /tmp/r/s.tar.gz
  tar -xzf /tmp/r/s.tar.gz -C /tmp/r
  $DB < /tmp/r/db.sql
  mkdir -p media && cp -a /tmp/r/media/. media/
  echo "Restore: scan pages $(find media/book_pages -type f -name '*.webp' 2>/dev/null | wc -l)"
  stat -c %s /tmp/r/db.sql > /tmp/restored_size
elif grep -q '^day-' <<<"$ASSETS"; then
  echo "::error::snapshot.enc gum hai; Release se kisi day-N.enc ka naam snapshot.enc rakh kar upload karein"; exit 1
elif grep -qx db.sql.gz <<<"$ASSETS"; then
  echo "Purane Run Server wala backup mila"
  gh release download db-backup -p db.sql.gz -D /tmp/r --clobber
  gunzip -c /tmp/r/db.sql.gz | $DB
elif [ "${ALLOW_FRESH_DB:-}" = "true" ]; then
  echo "Naya khali database (ALLOW_FRESH_DB=true)"
else
  echo "::error::Koi backup nahi mila. Pehli dafa ho to Variable ALLOW_FRESH_DB=true lagayein."; exit 1
fi
rm -rf /tmp/r
