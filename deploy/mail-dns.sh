#!/usr/bin/env bash
# Shows the DNS records the built-in mail server needs, and checks which are in place.
# Run on the server:  /opt/gyaanlytics/deploy/mail-dns.sh
set -uo pipefail
cd "$(dirname "$0")/.."
get() { grep "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2-; }
DOMAIN=$(get DOMAIN)
MAIL_DOMAIN=$(get MAIL_DOMAIN); MAIL_DOMAIN=${MAIL_DOMAIN:-$DOMAIN}
MAIL_HOSTNAME=$(get MAIL_HOSTNAME); MAIL_HOSTNAME=${MAIL_HOSTNAME:-$DOMAIN}
SEL=$(get DKIM_SELECTOR); SEL=${SEL:-gyaan}
IP=$(curl -fsS4 https://api.ipify.org)
REPORTS=$(get ADMIN_EMAIL); REPORTS=${REPORTS:-postmaster@$MAIL_DOMAIN}

DKIM=$(docker compose exec -T mail cat "/etc/opendkim/keys/$MAIL_DOMAIN/$SEL.txt" 2>/dev/null | tr -d '\n\t' | sed -e 's/.*( *//' -e 's/ *).*//' -e 's/" *"//g' -e 's/"//g')
[ -n "$DKIM" ] || { echo "The mail service isn't running. Start it: docker compose up -d mail"; exit 1; }

ok() { printf '  \033[32mOK\033[0m    %s\n' "$1"; }
no() { printf '  \033[31mTODO\033[0m  %s\n' "$1"; }
have_txt() { dig +short TXT "$1" | tr -d '"' | tr -d '\n' | grep -qF -- "$2"; }

echo
echo "Add these at your DNS host for gyaanlytics.com (and the PTR at your VPS provider):"
echo
printf '%-6s %-34s %s\n' "Type" "Name" "Value"
printf '%-6s %-34s %s\n' "A" "$MAIL_HOSTNAME" "$IP"
printf '%-6s %-34s %s\n' "TXT" "$MAIL_DOMAIN" "v=spf1 ip4:$IP -all"
printf '%-6s %-34s %s\n' "TXT" "$SEL._domainkey.$MAIL_DOMAIN" "$DKIM"
printf '%-6s %-34s %s\n' "TXT" "_dmarc.$MAIL_DOMAIN" "v=DMARC1; p=quarantine; adkim=s; aspf=s; rua=mailto:$REPORTS"
printf '%-6s %-34s %s\n' "PTR" "$IP" "$MAIL_HOSTNAME   (set in your VPS provider's panel, called reverse DNS or rDNS)"
echo
echo "Checking what's live now:"
[ "$(dig +short A "$MAIL_HOSTNAME" | tail -1)" = "$IP" ] && ok "A record for $MAIL_HOSTNAME" || no "A record: $MAIL_HOSTNAME should point to $IP"
have_txt "$MAIL_DOMAIN" "ip4:$IP" && ok "SPF allows this server" || no "SPF: add the TXT record on $MAIL_DOMAIN"
have_txt "$SEL._domainkey.$MAIL_DOMAIN" "$(echo "$DKIM" | sed 's/.*p=//' | cut -c1-40)" && ok "DKIM key published" || no "DKIM: add the TXT record on $SEL._domainkey.$MAIL_DOMAIN"
have_txt "_dmarc.$MAIL_DOMAIN" "v=DMARC1" && ok "DMARC policy" || no "DMARC: add the TXT record on _dmarc.$MAIL_DOMAIN"
[ "$(dig +short -x "$IP" | sed 's/\.$//')" = "$MAIL_HOSTNAME" ] && ok "Reverse DNS (PTR) matches" || no "PTR: ask your VPS provider to set reverse DNS for $IP to $MAIL_HOSTNAME"
if timeout 6 bash -c "</dev/tcp/gmail-smtp-in.l.google.com/25" 2>/dev/null; then ok "Outgoing port 25 is open"
elif [ -n "$(get RELAY_HOST)" ]; then ok "Port 25 is blocked, but mail goes through RELAY_HOST $(get RELAY_HOST)"
else no "Outgoing port 25 is blocked. Ask your provider to unblock it, or set RELAY_HOST in .env"
fi
echo
echo "Then send a test from Administration > Settings > Send a test email, and score it at mail-tester.com."
