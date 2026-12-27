#!/bin/sh
# Used by CI: holds outgoing mail, then shows whether the newest queued message carries a DKIM signature.
# Usage inside the container:  queue-check.sh hold   |   queue-check.sh signed
set -eu
case "${1:-}" in
  hold) postconf -e "defer_transports = smtp" && postfix reload >/dev/null ;;
  signed)
    id=$(mailq | awk 'NR > 1 && /^[0-9A-F]/ { gsub(/[*!]/, "", $1); print $1; exit }')
    [ -n "$id" ] || { echo "no queued message"; exit 1; }
    postcat -hq "$id" | grep -q '^DKIM-Signature:' && echo "signed" ;;
  *) echo "usage: $0 hold|signed"; exit 2 ;;
esac
