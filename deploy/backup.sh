#!/usr/bin/env bash
# Nightly backup. Add to cron:  30 2 * * * /opt/gyaanlytics/deploy/backup.sh
# Copy the folder to another machine afterwards: a backup on the same disk isn't a backup.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${BACKUP_DIR:-/var/backups/gyaanlytics}"
stamp="$(date +%Y%m%d-%H%M)"
umask 077
mkdir -p "$out"
docker compose exec -T postgres pg_dump -U gyaan -Fc gyaan > "$out/db-$stamp.dump.part"
docker compose exec -T api tar -C /data -czf - files > "$out/files-$stamp.tgz.part"
for f in "db-$stamp.dump" "files-$stamp.tgz"; do test -s "$out/$f.part" && mv "$out/$f.part" "$out/$f"; done
# The privacy policy promises deleted data leaves backups within 14 days.
find "$out" -type f \( -name 'db-*' -o -name 'files-*' \) -mtime +13 -delete
# Off-site copy. Set up once with rclone (any S3, Backblaze B2, Google Drive...), then put the remote in .env, e.g. BACKUP_REMOTE=b2:gyaanlytics-backups
remote=$(grep '^BACKUP_REMOTE=' .env 2>/dev/null | cut -d= -f2- || true)
if [ -n "$remote" ] && command -v rclone >/dev/null; then
  rclone copy "$out" "$remote" --include "*-$stamp.*" && echo "Copied off-site to $remote"
fi
echo "Backup saved to $out ($stamp)"
