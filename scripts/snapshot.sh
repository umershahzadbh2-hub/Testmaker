#!/usr/bin/env bash
# DB + media ka encrypted backup -> GitHub Release "db-backup" (latest + har weekday ki copy)
set -euo pipefail
exec 9>/tmp/snapshot.lock; flock 9
W=$(mktemp -d)
MYSQL_PWD="$DB_PASSWORD" mysqldump -h 127.0.0.1 -u root --single-transaction --no-tablespaces testmaker > "$W/db.sql"
NEW=$(stat -c %s "$W/db.sql"); OLD=$(cat /tmp/restored_size 2>/dev/null || echo 0)
if [ $((NEW * 2)) -lt "$OLD" ]; then echo "::error::Naya DB dump aadhe se bhi chhota - backup upload NAHI kiya"; exit 1; fi
mkdir -p media
# Scan pages (media/book_pages) bhi isi backup mein jati hain: ginti aur size dikhao, aur tar mein gum hone par ruk jao
PAGES=$(find media/book_pages -type f -name '*.webp' 2>/dev/null | wc -l)
MB=$(du -sm media 2>/dev/null | cut -f1)
echo "Media: ${MB:-0} MB, scan pages: $PAGES"
[ "${MB:-0}" -gt 1500 ] && echo "::warning::Media ${MB} MB hai; GitHub Release file ki had 2 GB hai. Purane/ghair zaroori scan books hata dein."
tar -czf "$W/s.tar.gz" -C "$W" db.sql -C "$PWD" media
INTAR=$({ tar -tzf "$W/s.tar.gz" | grep -c '^media/book_pages/.*\.webp$'; } || true)
if [ "$PAGES" -ne "${INTAR:-0}" ]; then echo "::error::Scan pages backup mein poori nahi ($INTAR/$PAGES) - upload NAHI kiya"; exit 1; fi
openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_SECRET_KEY -in "$W/s.tar.gz" -out "$W/snapshot.enc"
cp "$W/snapshot.enc" "$W/day-$(date +%u).enc"
gh release view db-backup >/dev/null 2>&1 || gh release create db-backup --prerelease --title "DB backup" --notes "Encrypted backups"
gh release upload db-backup "$W/day-$(date +%u).enc" "$W/snapshot.enc" --clobber
rm -rf "$W"; echo "Backup ho gaya"
