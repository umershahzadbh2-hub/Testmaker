#!/usr/bin/env bash
# DB + media ka encrypted backup -> GitHub Release "db-backup" (latest + har weekday ki copy)
set -euo pipefail
exec 9>/tmp/snapshot.lock; flock 9
W=$(mktemp -d)
MYSQL_PWD="$DB_PASSWORD" mysqldump -h 127.0.0.1 -u root --single-transaction --no-tablespaces testmaker > "$W/db.sql"
NEW=$(stat -c %s "$W/db.sql"); OLD=$(cat /tmp/restored_size 2>/dev/null || echo 0)
if [ $((NEW * 2)) -lt "$OLD" ]; then echo "::error::Naya DB dump aadhe se bhi chhota - backup upload NAHI kiya"; exit 1; fi
mkdir -p media
tar -czf "$W/s.tar.gz" -C "$W" db.sql -C "$PWD" media
openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_SECRET_KEY -in "$W/s.tar.gz" -out "$W/snapshot.enc"
cp "$W/snapshot.enc" "$W/day-$(date +%u).enc"
gh release view db-backup >/dev/null 2>&1 || gh release create db-backup --prerelease --title "DB backup" --notes "Encrypted backups"
gh release upload db-backup "$W/day-$(date +%u).enc" "$W/snapshot.enc" --clobber
rm -rf "$W"; echo "Backup ho gaya"
