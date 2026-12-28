# Send-only mail server: Postfix with DKIM signing (OpenDKIM). It accepts mail only from the app's
# private Docker network and never receives mail from the internet, so it can't be used as an open relay.
FROM debian:bookworm-slim
RUN echo "postfix postfix/main_mailer_type select No configuration" | debconf-set-selections \
 && apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends postfix opendkim opendkim-tools libsasl2-modules ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && echo "compatibility_level = 3.6" > /etc/postfix/main.cf
# "No configuration" installs no main.cf, and postconf can't create one: entrypoint.sh fills it in.
COPY entrypoint.sh /entrypoint.sh
COPY queue-check.sh /usr/local/bin/queue-check.sh
RUN chmod 755 /entrypoint.sh /usr/local/bin/queue-check.sh
EXPOSE 25
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD postfix status >/dev/null 2>&1 || exit 1
ENTRYPOINT ["/entrypoint.sh"]
