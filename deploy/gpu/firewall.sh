#!/usr/bin/env bash
# Allows SSH from anywhere and the model ports only from the application server. Run once as root.
set -euo pipefail
APP_SERVER_IP="${1:?give the application server's IP address}"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow from "$APP_SERVER_IP" to any port 11434 proto tcp
ufw allow from "$APP_SERVER_IP" to any port 11500 proto tcp
ufw --force enable
ufw status verbose
