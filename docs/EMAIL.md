# Email from your own server

The app sends sign-up confirmations, password resets, receipts, payment approvals and renewal reminders. With `COMPOSE_PROFILES=mail`, a small mail server runs next to the app and sends them itself. It's Postfix, with every message signed by OpenDKIM.

- **It only sends.** It never receives mail.
- **No port is opened to the internet.** Only the app's own containers can hand it mail, so it can't be abused as an open relay.
- **Messages come from `no-reply@prep.gyaanlytics.com`.** The subdomain keeps the app's email reputation separate from your staff mailboxes on gyaanlytics.com, and you don't have to touch that domain's existing email records.

## What your VPS must allow

| Requirement | Why | How to check |
|---|---|---|
| **Outgoing port 25** | Mail servers deliver to each other on port 25. Many cloud providers block it by default to stop spam | `deploy/mail-dns.sh` tests it. If it's blocked, open a support ticket asking to unblock outgoing SMTP for transactional email |
| **Reverse DNS (PTR)** set to `prep.gyaanlytics.com` | Gmail and Outlook reject or spam mail from an IP whose reverse DNS doesn't match the server's name | Set in your VPS provider's panel, often called rDNS. `mail-dns.sh` checks it |
| **A clean IP address** | An IP that a previous customer used for spam stays on blocklists | Look up your IP at mxtoolbox.com/blacklists.aspx. If it's listed, ask the provider for a new IP before going live |

If your provider won't open port 25, set `RELAY_HOST` in `.env` to an SMTP server you already have, such as your Zoho or Google Workspace mailbox, with `RELAY_USER` and `RELAY_PASSWORD`. Messages are still built and DKIM-signed on your server, then handed over encrypted. If you get port 25 later, remove those three lines.

## DNS records

On the server, run:

```
/opt/gyaanlytics/deploy/mail-dns.sh
```

It prints the five records with your real values, then checks which ones are live:

| Type | Name | Value |
|---|---|---|
| A | prep.gyaanlytics.com | your server IP (you already have this one) |
| TXT | prep.gyaanlytics.com | `v=spf1 ip4:SERVER_IP -all` |
| TXT | gyaan._domainkey.prep.gyaanlytics.com | the DKIM key the script prints |
| TXT | _dmarc.prep.gyaanlytics.com | `v=DMARC1; p=quarantine; adkim=s; aspf=s; rua=mailto:you@...` |
| PTR | your server IP | prep.gyaanlytics.com, set at the VPS provider |

The DKIM value is longer than 255 characters. Most DNS panels split it for you. If yours asks, split it into quoted chunks.

Run the script again until every line says OK.

## Before learners rely on it

1. **Send a test:** in Administration > Settings, click **Send a test email**. It should arrive in your inbox, not spam, within a minute.
2. **Score it:** mail-tester.com gives you a one-off address. Sign up on your site with that address, then check the score there. Aim for 9/10 or better. The page explains anything that loses points.
3. **Check Gmail's view:** open the message in Gmail, choose "Show original", and check that SPF, DKIM and DMARC all say **PASS**.
4. **Start slowly:** a new mail server has no reputation yet. Launch to your first batch of learners or a pilot college rather than thousands at once. Reputation builds over the first two to four weeks.
5. **Register with Google Postmaster Tools** (postmaster.google.com) for prep.gyaanlytics.com. It shows whether Gmail sees your mail as spam.

## Day to day

- **Logs:** `docker compose logs mail`. Each message shows `status=sent`, `deferred` (the receiver will retry) or `bounced` (the address doesn't exist).
- **Queue:** `docker compose exec mail mailq` lists anything waiting. Waiting mail is retried for two days.
- **The app retries too.** If the mail server is down, the app retries each email for about 9 hours.
- **The DKIM key is kept in a Docker volume,** so restarts and updates don't change it, and the DNS record stays valid. Don't delete the `gyaanlytics_dkim` volume.

## The trade-off

A provider such as ZeptoMail or Amazon SES does the reputation work for you, and switching is only a matter of changing `.env`. Self-hosting is cheaper and keeps everything on your server, but deliverability is your job: the steps above, plus keeping an eye on bounces and spam reports. If sign-up emails start landing in spam and the checks above don't fix it, setting `RELAY_HOST` to a provider is the quickest fix and doesn't need any code changes.
