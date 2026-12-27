#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 22.04/24.04 or Debian 12 server for Gyaanlytics.
# Run as root:   sudo bash setup-server.sh ganeshadd/gyaanlytics_prep
# It asks before anything that could lock you out, and it can be run again safely.
set -euo pipefail

REPO="${1:-}"
APP_DIR=/opt/gyaanlytics
APP_USER=gyaan
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ask() { local p="$1" d="${2:-}" v; read -r -p "$p${d:+ [$d]}: " v; echo "${v:-$d}"; }

[ "$(id -u)" = 0 ] || { echo "Run this as root: sudo bash $0 owner/repo"; exit 1; }
[ -n "$REPO" ] || { echo "Usage: sudo bash $0 github-owner/repo-name"; exit 1; }
. /etc/os-release
case "$ID" in ubuntu|debian) ;; *) echo "This script supports Ubuntu and Debian. Found: $PRETTY_NAME"; exit 1;; esac

say "1/8  System updates and basic tools"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl git ufw fail2ban unattended-upgrades openssl dnsutils
dpkg-reconfigure -fnoninteractive unattended-upgrades  # security updates install themselves

say "2/8  Docker"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$ID $VERSION_CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

say "3/8  Memory safety net"
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo "Added 2 GB of swap, so a busy moment can't crash the server."
fi

say "4/8  Firewall: only SSH, HTTP and HTTPS"
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw allow 443/udp >/dev/null  # HTTP/3
ufw --force enable >/dev/null
systemctl enable --now fail2ban  # blocks addresses that keep guessing SSH passwords
ufw status | sed -n '1,12p'

if [ -s /root/.ssh/authorized_keys ] || ls /home/*/.ssh/authorized_keys >/dev/null 2>&1; then
  if [ ! -f /etc/ssh/sshd_config.d/10-gyaanlytics.conf ] && [ "$(ask 'An SSH key is set up. Turn off password logins for SSH? Test a key login in a new window before closing this one (y/n)' n)" = y ]; then
    printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\n' > /etc/ssh/sshd_config.d/10-gyaanlytics.conf
    systemctl reload ssh 2>/dev/null || systemctl reload sshd
    echo "Password logins are off. Open a NEW terminal and check you can still log in with your key."
  fi
fi

say "5/8  App user and GitHub access"
id "$APP_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$APP_USER"
usermod -aG docker "$APP_USER"
KEY=/home/$APP_USER/.ssh/gyaanlytics_deploy
if [ ! -f "$KEY" ]; then
  sudo -u "$APP_USER" mkdir -p -m 700 "/home/$APP_USER/.ssh"
  sudo -u "$APP_USER" ssh-keygen -q -t ed25519 -N "" -C "gyaanlytics-server" -f "$KEY"
  sudo -u "$APP_USER" bash -c "printf 'Host github.com\n  IdentityFile %s\n  IdentitiesOnly yes\n' '$KEY' > ~/.ssh/config && chmod 600 ~/.ssh/config"
fi
sudo -u "$APP_USER" bash -c 'ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null; sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts'
if ! sudo -u "$APP_USER" git ls-remote "git@github.com:$REPO.git" >/dev/null 2>&1; then
  echo
  echo "Add this key to GitHub so the server can read the code (read only):"
  echo "  github.com/$REPO > Settings > Deploy keys > Add deploy key. Leave 'Allow write access' unticked."
  echo
  cat "$KEY.pub"
  echo
  read -r -p "Press Enter once the key is added... "
  sudo -u "$APP_USER" git ls-remote "git@github.com:$REPO.git" >/dev/null || { echo "GitHub still refuses the key. Check the repo name and the deploy key, then run this again."; exit 1; }
fi
install -d -o "$APP_USER" -g "$APP_USER" "$APP_DIR"
if [ ! -d "$APP_DIR/.git" ]; then
  sudo -u "$APP_USER" git clone -q "git@github.com:$REPO.git" "$APP_DIR"
else
  sudo -u "$APP_USER" git -C "$APP_DIR" pull -q --ff-only
fi

say "6/8  Settings (.env)"
ENV="$APP_DIR/.env"
if [ ! -f "$ENV" ]; then
  DOMAIN=$(ask "Address of the site" "prep.gyaanlytics.com")
  ADMIN_EMAIL=$(ask "Your email, for the first owner account")
  read -r -s -p "Password for that account (12+ characters, or three or more words): " ADMIN_PASSWORD; echo
  echo
  echo "Email: 1) a mailbox such as prep@gyaanlytics.com (recommended)   2) this server sends it (self-hosted)   3) another SMTP service"
  echo "  You can change this later in Administration > Settings > Email sender."
  MAILMODE=$(ask "Choose 1, 2 or 3" "1")
  RELAY=""; RELAY_USER=""; RELAY_PASSWORD=""
  if [ "$MAILMODE" = 1 ]; then
    MAILBOX=$(ask "  Mailbox address" "prep@gyaanlytics.com")
    echo "  Provider: z) Zoho India  Z) Zoho elsewhere  g) Google Workspace  m) Microsoft 365"
    case "$(ask '  Choose' z)" in
      Z) SMTP_HOST=smtp.zoho.com; SMTP_PORT=465; SMTP_SECURITY=ssl ;;
      g) SMTP_HOST=smtp.gmail.com; SMTP_PORT=587; SMTP_SECURITY=starttls ;;
      m) SMTP_HOST=smtp.office365.com; SMTP_PORT=587; SMTP_SECURITY=starttls ;;
      *) SMTP_HOST=smtp.zoho.in; SMTP_PORT=465; SMTP_SECURITY=ssl ;;
    esac
    SMTP_USER=$MAILBOX
    read -r -s -p "  App password for $MAILBOX (not the normal password): " SMTP_PASSWORD; echo
    MAIL_FROM="$(ask '  Sender name' 'Gyaanlytics Prep') <$MAILBOX>"
  elif [ "$MAILMODE" = 2 ]; then
    SMTP_HOST=mail; SMTP_PORT=25; SMTP_SECURITY=none; SMTP_USER=""; SMTP_PASSWORD=""
    MAIL_FROM=$(ask "  Send emails from" "Gyaanlytics <no-reply@$DOMAIN>")
    if timeout 6 bash -c "</dev/tcp/gmail-smtp-in.l.google.com/25" 2>/dev/null; then
      echo "  Outgoing port 25 is open, so this server can deliver mail directly."
    else
      echo "  Outgoing port 25 is BLOCKED here, so mail can't be delivered directly."
      echo "  Ask your VPS provider to unblock it (then run this again), or relay through a mailbox you already have."
      if [ "$(ask '  Relay through another SMTP server for now? (y/n)' y)" = y ]; then
        RELAY=$(ask "  Relay host and port, in brackets" "[smtp.zoho.in]:587")
        RELAY_USER=$(ask "  Relay username")
        read -r -s -p "  Relay password: " RELAY_PASSWORD; echo
      fi
    fi
  else
    SMTP_HOST=$(ask "  SMTP host" "smtp.zeptomail.in")
    SMTP_PORT=$(ask "  SMTP port" "587")
    SMTP_SECURITY=$(ask "  Security: starttls (port 587) or ssl (port 465)" "starttls")
    SMTP_USER=$(ask "  SMTP username")
    read -r -s -p "  SMTP password: " SMTP_PASSWORD; echo
    MAIL_FROM=$(ask "  Send emails from" "Gyaanlytics <no-reply@gyaanlytics.com>")
  fi
  sed -e "s|^DOMAIN=.*|DOMAIN=$DOMAIN|" \
      -e "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|" \
      -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
      -e "s|^QDRANT_API_KEY=.*|QDRANT_API_KEY=$(openssl rand -hex 24)|" \
      -e "s|^SMTP_HOST=.*|SMTP_HOST=$SMTP_HOST|" -e "s|^SMTP_PORT=.*|SMTP_PORT=$SMTP_PORT|" \
      -e "s|^SMTP_USER=.*|SMTP_USER=$SMTP_USER|" -e "s|^SMTP_SECURITY=.*|SMTP_SECURITY=$SMTP_SECURITY|" \
      -e "s|^MAIL_FROM=.*|MAIL_FROM=$MAIL_FROM|" -e "s|^ADMIN_EMAIL=.*|ADMIN_EMAIL=$ADMIN_EMAIL|" \
      "$APP_DIR/.env.example" > "$ENV"
  # Values that may contain | or & are written separately, so sed can't mangle them.
  python3 - "$ENV" "$SMTP_PASSWORD" "$ADMIN_PASSWORD" <<'PY'
import sys
path, smtp, admin = sys.argv[1:]
lines = open(path).read().splitlines()
out = [f"SMTP_PASSWORD={smtp}" if l.startswith("SMTP_PASSWORD=") else f"ADMIN_PASSWORD={admin}" if l.startswith("ADMIN_PASSWORD=") else l for l in lines]
open(path, "w").write("\n".join(out) + "\n")
PY
  if [ "$MAILMODE" = 2 ]; then
    { echo; echo "# Built-in mail server"; echo "COMPOSE_PROFILES=mail"; echo "MAIL_DOMAIN=$DOMAIN"; echo "MAIL_HOSTNAME=$DOMAIN"
      [ -n "$RELAY" ] && { echo "RELAY_HOST=$RELAY"; echo "RELAY_USER=$RELAY_USER"; }; } >> "$ENV"
    [ -n "$RELAY" ] && python3 -c "import sys; open(sys.argv[1],'a').write('RELAY_PASSWORD='+sys.argv[2]+'\n')" "$ENV" "$RELAY_PASSWORD"
  fi
  chown "$APP_USER:$APP_USER" "$ENV"
  chmod 600 "$ENV"
  echo "Saved $ENV (readable only by $APP_USER). Keep a copy of SECRET_KEY somewhere safe: without it, saved API keys can't be read."
else
  echo "$ENV already exists, so it was left as it is."
fi
DOMAIN=$(grep '^DOMAIN=' "$ENV" | cut -d= -f2)

say "7/8  DNS check"
SERVER_IP=$(curl -fsS4 https://api.ipify.org || true)
DNS_IP=$(dig +short A "$DOMAIN" | tail -1)
if [ -n "$SERVER_IP" ] && [ "$SERVER_IP" != "$DNS_IP" ]; then
  echo "$DOMAIN points to '${DNS_IP:-nothing}', but this server is $SERVER_IP."
  echo "Add an A record: name 'prep' (or your subdomain), value $SERVER_IP. HTTPS can't be set up until it points here."
  read -r -p "Press Enter when the record is in place (it can take a few minutes)... "
fi

say "8/8  Start the app"
cd "$APP_DIR"
sudo -u "$APP_USER" docker compose up -d --build
echo "Waiting for https://$DOMAIN to answer (the first certificate can take a minute)..."
for i in $(seq 1 60); do
  if curl -fsS "https://$DOMAIN/api/health" >/dev/null 2>&1; then OK=1; break; fi
  sleep 5
done
if [ "${OK:-}" != 1 ]; then
  echo "The site didn't answer yet. Check:  cd $APP_DIR && docker compose ps && docker compose logs --tail 60 api caddy"
  exit 1
fi
# The first owner exists now, so the password needn't sit in a file.
sed -i 's|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=|' "$ENV"

install -d -m 700 -o "$APP_USER" -g "$APP_USER" /var/backups/gyaanlytics
touch /var/log/gyaanlytics-backup.log && chown "$APP_USER" /var/log/gyaanlytics-backup.log
cat > /etc/cron.d/gyaanlytics <<CRON
# Nightly backup at 02:30 server time. Copy /var/backups/gyaanlytics off this server too (BACKUP_REMOTE in .env).
30 2 * * * $APP_USER $APP_DIR/deploy/backup.sh >> /var/log/gyaanlytics-backup.log 2>&1
CRON
chmod +x "$APP_DIR"/deploy/*.sh

if grep -q '^COMPOSE_PROFILES=.*mail' "$ENV"; then
  say "Email DNS records"
  sudo -u "$APP_USER" "$APP_DIR/deploy/mail-dns.sh" || true
  echo "Add the TODO records, then run $APP_DIR/deploy/mail-dns.sh again until everything says OK."
fi

say "Done. https://$DOMAIN is live."
cat <<NEXT
Next, in this order (docs/DEPLOY.md has the details):
  1. Log in as $ADMIN_EMAIL, turn on two-step login in Settings, then log in again.
     Learners' sign-up and password emails need the email DNS records above to be in place.
  2. Administration > Settings: business name, address, GSTIN, support email.
  3. Administration > AI models: connect DeepInfra and Together AI, make DeepInfra the default.
  4. Administration > Payments: Razorpay live keys and webhook, then a real Rs 1 test.
  5. Point an uptime monitor at https://$DOMAIN/api/health.
To update later:  sudo -u $APP_USER $APP_DIR/deploy/update.sh
NEXT
