#!/bin/sh
# Settings (from compose):
#   MAIL_DOMAIN     the domain in the From address, e.g. prep.gyaanlytics.com
#   MAIL_HOSTNAME   the name this server announces; must match the server IP's reverse DNS (PTR)
#   DKIM_SELECTOR   default "gyaan"; the DKIM record goes at <selector>._domainkey.<MAIL_DOMAIN>
#   RELAY_HOST      optional, e.g. [smtp.zoho.in]:587, if the provider blocks outgoing port 25
#   RELAY_USER, RELAY_PASSWORD  for RELAY_HOST
set -eu
: "${MAIL_DOMAIN:?set MAIL_DOMAIN}"
MAIL_HOSTNAME="${MAIL_HOSTNAME:-$MAIL_DOMAIN}"
SEL="${DKIM_SELECTOR:-gyaan}"
KEYDIR="/etc/opendkim/keys/$MAIL_DOMAIN"

# DKIM key: made once and kept in the volume, so the DNS record never has to change.
mkdir -p "$KEYDIR"
if [ ! -f "$KEYDIR/$SEL.private" ]; then
  opendkim-genkey -b 2048 -h rsa-sha256 -r -s "$SEL" -d "$MAIL_DOMAIN" -D "$KEYDIR"
  echo "Made a new DKIM key. Run deploy/mail-dns.sh to see the DNS records to add."
fi
chown -R opendkim:opendkim /etc/opendkim/keys
chmod 700 "$KEYDIR" && chmod 600 "$KEYDIR/$SEL.private"

# InternalHosts: who gets signed. The app is in another container, so the default (this one only) would leave its mail unsigned.
cat > /etc/opendkim.conf <<CONF
Syslog                  no
UMask                   007
Mode                    s
Domain                  $MAIL_DOMAIN
Selector                $SEL
KeyFile                 $KEYDIR/$SEL.private
Canonicalization        relaxed/simple
OversignHeaders         From
InternalHosts           127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16
SignatureAlgorithm      rsa-sha256
Socket                  inet:8891@127.0.0.1
UserID                  opendkim
PidFile                 /run/opendkim/opendkim.pid
CONF
mkdir -p /run/opendkim && chown opendkim:opendkim /run/opendkim

# Postfix: send only. Nothing is delivered locally, and only the private networks may hand over mail.
postconf -e \
  "myhostname = $MAIL_HOSTNAME" \
  "mydomain = $MAIL_DOMAIN" \
  "myorigin = \$mydomain" \
  "mydestination =" \
  "local_transport = error:this server only sends mail" \
  "alias_maps =" \
  "alias_database =" \
  "inet_interfaces = all" \
  "inet_protocols = ipv4" \
  "mynetworks = 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16" \
  "smtpd_relay_restrictions = permit_mynetworks, reject" \
  "smtpd_recipient_restrictions = permit_mynetworks, reject" \
  "local_header_rewrite_clients = permit_mynetworks" \
  "disable_vrfy_command = yes" \
  "smtpd_banner = \$myhostname ESMTP" \
  "message_size_limit = 10485760" \
  "smtp_tls_security_level = may" \
  "smtp_tls_CAfile = /etc/ssl/certs/ca-certificates.crt" \
  "smtp_tls_loglevel = 1" \
  "smtpd_milters = inet:127.0.0.1:8891" \
  "non_smtpd_milters = inet:127.0.0.1:8891" \
  "milter_default_action = tempfail" \
  "maximal_queue_lifetime = 2d" \
  "bounce_queue_lifetime = 2d" \
  "maillog_file = /dev/stdout"

if [ -n "${RELAY_HOST:-}" ]; then
  # Through a provider's SMTP, encrypted and logged in. DKIM signing still happens here.
  postconf -e "relayhost = $RELAY_HOST" "smtp_sasl_auth_enable = yes" "smtp_sasl_security_options = noanonymous" \
              "smtp_sasl_password_maps = static:${RELAY_USER:-}:${RELAY_PASSWORD:-}" "smtp_tls_security_level = encrypt"
else
  postconf -e "relayhost ="
fi

# Postfix needs a few system files inside its chroot to look up mail servers.
for f in /etc/resolv.conf /etc/hosts /etc/services; do
  mkdir -p "/var/spool/postfix$(dirname "$f")" && cp -f "$f" "/var/spool/postfix$f"
done

opendkim -x /etc/opendkim.conf
echo "Mail service ready: sending as $MAIL_DOMAIN from $MAIL_HOSTNAME${RELAY_HOST:+ through $RELAY_HOST}."
exec postfix start-fg
