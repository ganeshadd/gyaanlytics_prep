#!/usr/bin/env bash
# Sets up Gyaanlytics on a server that already runs other sites behind its own nginx.
#   cd /opt/gyaanlytics && bash deploy/shared/setup.sh
# It installs no packages, leaves the firewall alone, never restarts Docker, and only adds its own nginx site.
# It can be run again safely: it carries on from wherever it stopped.
# For an empty server, use deploy/setup-server.sh instead.
set -euo pipefail
cd "$(dirname "$0")/../.."
APP_DIR=$PWD
say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
stop() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

# .env helpers. Passwords are stored in single quotes, so $ and # in them are taken literally.
get() { sed -n "s/^$1=//p" .env | tail -1 | sed "s/^'\(.*\)'\$/\1/"; }
put() {
  K="$1" V="$2" python3 - <<'PY'
import os
k, v = os.environ["K"], os.environ["V"]
if k.endswith("PASSWORD") and v: v = f"'{v}'"
lines = [l for l in open(".env").read().splitlines() if not l.startswith(k + "=")]
open(".env", "w").write("\n".join(lines + [f"{k}={v}"]) + "\n")
PY
}
ask() {  # ask KEY "question" ["default"]: only when .env has no value yet
  local v=""
  [ -z "$(get "$1")" ] || return 0
  while [ -z "$v" ]; do read -r -p "$2${3:+ [$3]}: " v || stop "No answer given."; v=${v:-${3:-}}; done
  put "$1" "$v"
}
ask_secret() {
  local v=""
  [ -z "$(get "$1")" ] || return 0
  while :; do
    read -r -s -p "$2 (nothing shows as you type): " v || stop "No answer given."; echo
    case "$v" in "") echo "It can't be empty.";; *\'*) echo "Please use one without a single quote (').";; *) break;; esac
  done
  put "$1" "$v"
}

say "1/6  Checking the server"
[ "$(id -u)" = 0 ] || stop "Run this as root."
for c in docker nginx certbot git curl openssl python3 ss; do command -v "$c" >/dev/null || stop "$c isn't installed."; done
[[ "$(certbot plugins 2>/dev/null)" == *"* nginx"* ]] || stop "Certbot's nginx plugin is missing. Install it with: apt install python3-certbot-nginx"
docker compose version >/dev/null 2>&1 || stop "The Docker Compose plugin isn't installed."
[ -d /etc/nginx/sites-available ] && [ -d /etc/nginx/sites-enabled ] || stop "nginx here doesn't use sites-available and sites-enabled."
nginx -t 2>/dev/null || stop "nginx already has a configuration error. Run 'nginx -t' and fix that first."
running=$(docker compose ls -a --filter name='^gyaanlytics$' 2>/dev/null | awk '$1=="gyaanlytics"{print $NF}')
case "$running" in ""|"$APP_DIR"/*) ;; *) stop "Another app is already called gyaanlytics: $running";; esac
for p in 3100 8100; do
  ours=$(docker ps --filter label=com.docker.compose.project=gyaanlytics --format '{{.Ports}}')
  if [ -n "$(ss -Hltn "sport = :$p")" ] && [[ "$ours" != *":$p->"* ]]; then
    stop "Port $p is used by something else. Nothing was changed."
  fi
done
echo "Fine: nothing here clashes with your other sites."

say "2/6  Settings (.env)"
if [ ! -f .env ]; then (umask 077; cp .env.example .env); fi
chmod 600 .env
if [ -z "$(get POSTGRES_PASSWORD)" ] && docker volume inspect gyaanlytics_db >/dev/null 2>&1; then
  stop "There is already a database (volume gyaanlytics_db), but .env has no POSTGRES_PASSWORD. Put the original one back."
fi
for k in SECRET_KEY POSTGRES_PASSWORD QDRANT_API_KEY; do [ -n "$(get $k)" ] || put $k "$(openssl rand -hex 32)"; done
ask DOMAIN "Address of the site" "prep.gyaanlytics.com"
if [ -z "$(get SMTP_HOST)" ]; then put SMTP_HOST smtp.hostinger.com; put SMTP_PORT 465; put SMTP_SECURITY ssl; fi
if [ -z "$(get SMTP_USER)" ]; then
  ask SMTP_USER "Mailbox that sends the app's emails (it must exist already)" "prep@gyaanlytics.com"
  put MAIL_FROM "Gyaanlytics Prep <$(get SMTP_USER)>"
fi
ask_secret SMTP_PASSWORD "Password of $(get SMTP_USER)"
if [ ! -f .owner-created ]; then
  ask ADMIN_EMAIL "Your email, for the admin login"
  ask_secret ADMIN_PASSWORD "Choose the admin password, 12+ characters"
fi
DOMAIN=$(get DOMAIN)
[[ "$DOMAIN" =~ ^[a-z0-9.-]+$ ]] || stop "DOMAIN in .env should look like prep.gyaanlytics.com"
echo "Saved in $APP_DIR/.env. Checking the mailbox..."
H=$(get SMTP_HOST) P=$(get SMTP_PORT) S=$(get SMTP_SECURITY) U=$(get SMTP_USER) W=$(get SMTP_PASSWORD) python3 - <<'PY' || true
import os, smtplib
e = os.environ
try:
    c = (smtplib.SMTP_SSL if e["S"] == "ssl" else smtplib.SMTP)(e["H"], int(e["P"]), timeout=15)
    if e["S"] == "starttls": c.starttls()
    c.login(e["U"], e["W"]); c.quit()
    print("The mailbox login works.")
except Exception as x:
    print(f"WARNING: the mailbox login failed ({type(x).__name__}: {x}).")
    print("Setup carries on, but sign-up emails won't send until SMTP_USER and SMTP_PASSWORD in .env are right.")
PY

say "3/6  Building and starting the app (several minutes the first time)"
cp deploy/shared/compose.override.yaml compose.override.yaml
grep -qx compose.override.yaml .git/info/exclude 2>/dev/null || printf 'compose.override.yaml\n.owner-created\n' >> .git/info/exclude
docker compose config --format json | python3 -c '
import json, sys
p = [x for s in json.load(sys.stdin)["services"].values() for x in s.get("ports", [])]
sys.exit(sorted((x.get("host_ip"), str(x["published"])) for x in p) != [("127.0.0.1", "3100"), ("127.0.0.1", "8100")])' \
  || stop "The app would open unexpected ports, so it wasn't started."
if ! docker compose up -d --build; then
  docker compose logs --no-log-prefix --tail 30 migrate || true
  if [[ "$(docker compose logs --no-log-prefix --tail 5 migrate 2>/dev/null)" == *"ADMIN_PASSWORD: "* ]]; then
    put ADMIN_PASSWORD ""
    stop "The admin password wasn't accepted (reason above). Run this again and choose another."
  fi
  stop "The app didn't start. The reason should be above. Your other sites aren't affected."
fi
ok=""
for _ in $(seq 1 40); do
  if curl -fsS -m 5 http://127.0.0.1:8100/health >/dev/null 2>&1 && curl -fsS -m 5 http://127.0.0.1:3100/login >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
[ -n "$ok" ] || { docker compose ps -a; docker compose logs --tail 40 api web; stop "The app started but doesn't answer."; }
# The owner account exists now, so its password needn't stay in a file.
if [ ! -f .owner-created ]; then put ADMIN_PASSWORD ""; touch .owner-created; fi
echo "The app is running and healthy on this server."

say "4/6  Nightly backup"
install -d -m 700 /var/backups/gyaanlytics
cat > /etc/cron.d/gyaanlytics <<CRON
30 2 * * * root bash $APP_DIR/deploy/backup.sh >> /var/log/gyaanlytics-backup.log 2>&1
CRON
echo "Every night at 02:30, into /var/backups/gyaanlytics."

say "5/6  nginx"
SITE=/etc/nginx/sites-available/$DOMAIN
LINK=/etc/nginx/sites-enabled/$DOMAIN
if [ -e "$SITE" ] || [ -L "$LINK" ]; then
  grep -q '127.0.0.1:3100' "$SITE" 2>/dev/null || stop "nginx already has a different site for $DOMAIN. It was left alone: $SITE"
else
  sed "s/@DOMAIN@/$DOMAIN/" deploy/shared/nginx.conf > "$SITE"
fi
ln -sfn "$SITE" "$LINK"
if ! nginx -t; then
  rm -f "$LINK"
  stop "nginx didn't accept the new site, so it was switched off again. Your other sites aren't affected."
fi
nginx -s reload
echo "Added $DOMAIN."

say "6/6  Domain and HTTPS"
IP=$(curl -fsS4 -m 10 https://api.ipify.org || true)
[ -n "$IP" ] || stop "Couldn't find this server's public address. Run this again in a minute."
resolve() {  # asks Google's DNS over HTTPS, so an old answer cached on this server doesn't mislead
  curl -fsS -m 10 "https://dns.google/resolve?name=$DOMAIN&type=$1" | T="$2" python3 -c '
import json, os, sys
print(" ".join(sorted(a["data"] for a in json.load(sys.stdin).get("Answer", []) if a["type"] == int(os.environ["T"]))))'
}
A=$(resolve A 1); AAAA=$(resolve AAAA 28)
if [ "$A" != "$IP" ] || [ -n "$AAAA" ]; then
  cat <<MSG

The app is ready. One thing is left: point $DOMAIN at this server.
  A records now:    ${A:-none}   (should be only $IP)
  AAAA records now: ${AAAA:-none}   (should be none)

In the DNS settings of the domain, delete every A, AAAA, CNAME and ALIAS record for this name,
then add one A record with the value $IP. Leave all other records alone.
Wait a few minutes, then run this again:  bash $APP_DIR/deploy/shared/setup.sh
MSG
  exit 0
fi
grep -q ssl_certificate "$SITE" || certbot --nginx --redirect -d "$DOMAIN" || stop "Certbot couldn't get the certificate (reason above). Run this again once that's fixed."
curl -fsS -m 20 "https://$DOMAIN/api/health" >/dev/null || stop "https://$DOMAIN/api/health doesn't answer yet. Try again in a minute."

say "Done. https://$DOMAIN is live."
cat <<NEXT
Next:
  1. Log in as $(get ADMIN_EMAIL), turn on two-step login in Settings, then log in again.
  2. Save a copy of SECRET_KEY from $APP_DIR/.env in your password manager.
  3. Follow docs/DEPLOY.md from "3. First login and settings".
To update later:  bash $APP_DIR/deploy/update.sh
NEXT
