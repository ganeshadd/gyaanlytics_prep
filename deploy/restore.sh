#!/usr/bin/env bash
# Restores a backup:  deploy/restore.sh 20260120-0230
# This replaces the current database and files. Practise it on a spare machine every month.
set -euo pipefail
cd "$(dirname "$0")/.."
in="${BACKUP_DIR:-/var/backups/gyaanlytics}"
stamp="${1:?give the backup stamp, such as 20260120-0230}"
test -s "$in/db-$stamp.dump" && test -s "$in/files-$stamp.tgz"
read -r -p "Replace the live database and files with $stamp? Type yes: " answer
[ "$answer" = yes ] || exit 1
docker compose stop api worker web
docker compose exec -T postgres pg_restore -U gyaan -d gyaan --clean --if-exists --no-owner --single-transaction < "$in/db-$stamp.dump"
docker compose run --rm -T --no-deps api tar -C /data -xzf - < "$in/files-$stamp.tgz"
# The search index is rebuilt from the files, so it isn't backed up.
docker compose exec -T postgres psql -U gyaan -c "update documents set status = 'queued', attempts = 0 where status in ('ready', 'processing')"
docker compose up -d
echo "Restored. Documents are being indexed again in the background."
