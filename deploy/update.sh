#!/usr/bin/env bash
# Deploys the latest code from GitHub, after a backup. Run on the server as the app user:
#   sudo -u gyaan /opt/gyaanlytics/deploy/update.sh             update to the latest main
#   sudo -u gyaan /opt/gyaanlytics/deploy/update.sh --rollback  go back to the version before the last update
# Database changes only ever add things, so going back one version keeps working with the newer database.
set -euo pipefail
cd "$(dirname "$0")/.."
DOMAIN=$(grep '^DOMAIN=' .env | cut -d= -f2)
LAST=.last-deployed

healthy() {
  for i in $(seq 1 40); do
    curl -fsS "https://$DOMAIN/api/health" >/dev/null 2>&1 && return 0
    sleep 3
  done
  return 1
}

if [ "${1:-}" = "--rollback" ]; then
  [ -s "$LAST" ] || { echo "No earlier version recorded."; exit 1; }
  prev=$(cat "$LAST")
  echo "Going back to $prev"
  git checkout -q "$prev"
  docker compose up -d --build
  healthy && echo "Back on $prev and healthy. Fix the problem on GitHub, then run update.sh again (it returns to main)." || { echo "Still not healthy: docker compose logs --tail 80 api"; exit 1; }
  exit 0
fi

git fetch -q origin main
current=$(git rev-parse HEAD)
target=$(git rev-parse origin/main)
if [ "$current" = "$target" ]; then echo "Already up to date ($current)."; exit 0; fi

echo "Changes since the running version:"
git log --oneline "$current..$target" | head -20

echo "Backing up first..."
"$(dirname "$0")/backup.sh"

echo "$current" > "$LAST"
git checkout -q main
git merge -q --ff-only origin/main
docker compose build
docker compose up -d   # the migrate step runs first, and the API starts only if it succeeds

if healthy; then
  docker image prune -f --filter label=com.docker.compose.project=gyaanlytics >/dev/null
  echo "Updated to $(git rev-parse --short HEAD) and healthy."
else
  echo "The new version isn't healthy. Roll back with:  $0 --rollback"
  docker compose logs --tail 60 migrate api
  exit 1
fi
