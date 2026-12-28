# Deploying to prep.gyaanlytics.com

About two hours the first time, most of it waiting for DNS and email verification. Do the steps in order.

## Before you start: accounts and keys

| What | Where | You'll need |
|---|---|---|
| Server | Your VPS: Ubuntu 22.04/24.04 or Debian 12, 4 vCPU, 8 GB RAM, 80 GB SSD | Its IP address and root SSH access |
| DNS | Wherever gyaanlytics.com is managed | Permission to add records |
| Email | The prep@gyaanlytics.com mailbox (recommended), or the built-in mail server (docs/EMAIL.md) | Mailbox: an app password from Zoho, Google or Microsoft. Built-in: outgoing port 25 open and reverse DNS (PTR) for your IP |
| AI | deepinfra.com and together.ai, with a little prepaid credit in each | One API key each |
| Payments | dashboard.razorpay.com, live mode, KYC done | Key ID, Key Secret, and a webhook secret you choose |
| Code | A private GitHub repo with the code in it | Its name, such as ganeshadd/gyaanlytics_prep |

## 1. DNS

1. In the DNS for gyaanlytics.com, add an **A record**: name `prep`, value your server's IP, TTL 300.
2. Only if you use the built-in mail server: ask your VPS provider to set **reverse DNS (PTR)** for the server IP to `prep.gyaanlytics.com`, and to unblock **outgoing port 25** if it's blocked.
3. With the mailbox, your provider's SPF and DKIM records for gyaanlytics.com cover it; add DMARC if missing. With the built-in server, its records come after setup, because the DKIM key is created there; the setup script prints them.

## 2. Server

From your computer (PowerShell on Windows works too), copy the setup script to the server and run it:

```
scp deploy/setup-server.sh root@SERVER_IP:/root/
ssh root@SERVER_IP
sudo bash /root/setup-server.sh ganeshadd/gyaanlytics_prep
```

The script does the following:
1. Updates the system and turns on automatic security updates.
2. Installs Docker.
3. Adds swap.
4. Opens only ports 22, 80 and 443, and turns on fail2ban.
5. Offers to turn off SSH password logins. Say yes only once you log in with an SSH key.
6. Creates a `gyaan` user and gives you a **deploy key** to add in GitHub (Settings > Deploy keys, read only).
7. Asks for the site address and your owner email and password, sets up email (the mailbox and its app password, or the built-in server, testing port 25), and generates every other secret.
8. Checks DNS, starts the app, waits for HTTPS, schedules nightly backups, and prints the email DNS records to add.

Keep a copy of `SECRET_KEY` from `/opt/gyaanlytics/.env` in your password manager. Without it, the encrypted API keys saved in the app can't be read.

If you chose the built-in server, add the email records it prints, then run `/opt/gyaanlytics/deploy/mail-dns.sh` until every line says OK. docs/EMAIL.md explains each record.

### If the server already runs other sites

`setup-server.sh` is for an empty server: it takes ports 80 and 443 and sets up the firewall. On a server whose own nginx already serves other sites (Docker, Certbot and its nginx plugin installed), use this instead, as root:

```
git clone git@github.com:ganeshadd/gyaanlytics_prep.git /opt/gyaanlytics   # with a read-only deploy key
cd /opt/gyaanlytics && bash deploy/shared/setup.sh
```

It asks for the mailbox password and your owner email and password, then starts the app on two local ports (3100 for the site, 8100 for the API), adds one nginx site, schedules backups and gets the HTTPS certificate. It installs nothing, doesn't touch the firewall or your other sites, and can be run again if it stops part-way. It tells you when to change DNS.

On such a server, run `deploy/update.sh` and `deploy/restore.sh` as root rather than with `sudo -u gyaan`. For "site doesn't load", look at nginx instead of Caddy: `nginx -t` and `/var/log/nginx/error.log`.

## 3. First login and settings

1. Open https://prep.gyaanlytics.com and log in with the owner email.
2. In **Settings**, turn on two-step login, then log out and in again. Administration needs it.
3. **Administration > Settings:** business name, address, state, GSTIN, support email, refund policy, grievance officer, reminder days.
4. **Administration > AI models:**
   - Connect DeepInfra and Together AI.
   - Make the DeepInfra model the default, and switch off the Ollama models.
   - Check document search shows DeepInfra.
5. **Administration > Payments:**
   - Paste the live Razorpay Key ID and Key Secret, then click "Check the connection".
   - In Razorpay, add the webhook address shown on that page, tick the three events, and use the same secret.
   - Turn on automatic capture in Razorpay.
6. **Administration > Plans:** check the prices.
7. **Administration > People:** add a second owner, so you can't be locked out. Add a Finance staff account for whoever handles payments.

## 4. Check it works

Use a normal email address, not the owner's:

- [ ] Administration > Settings > Email sender > Send a test email arrives in the inbox, and Gmail's "Show original" says SPF, DKIM and DMARC **PASS**. mail-tester.com scores 9/10 or better.
- [ ] Sign up, and the verification email arrives within a minute and isn't in spam.
- [ ] Chat with an assistant and get a real answer, not demo text.
- [ ] Upload a PDF and ask about it, and the answer cites it.
- [ ] Make a resume from a job description, and download Word and PDF.
- [ ] **Real money test:** in Plans, add a hidden ₹1 plan, buy it with UPI, and check the plan starts and the invoice is right. Refund it from Payments, check the refund arrives, then switch the plan off.
- [ ] Forgot password works.
- [ ] On a phone, sign-up, chat and the plans page all work.

## 5. Keep it healthy

- **Uptime:** add https://prep.gyaanlytics.com/api/health to a monitor such as UptimeRobot or Better Stack, with alerts by email or SMS.
- **Errors:** create a free Sentry project, put `SENTRY_DSN=` in `/opt/gyaanlytics/.env`, and run `sudo -u gyaan docker compose up -d` in `/opt/gyaanlytics`.
- **Off-site backups:**
  1. Install rclone (`apt install rclone`) and run `sudo -u gyaan rclone config` to add your storage.
  2. Put `BACKUP_REMOTE=yourremote:bucket` in `.env`.
  3. Practise one restore with `deploy/restore.sh` before you need it.
- **Spending:** set monthly limits or low-balance alerts in DeepInfra and Together AI.

## Updating

1. Push to `main` on GitHub. The **CI** check tests the code, builds the production images and starts the whole stack. Wait for it to pass.
2. On the server: `sudo -u gyaan /opt/gyaanlytics/deploy/update.sh`. It backs up, updates, migrates the database and checks health.
3. If anything is wrong: `sudo -u gyaan /opt/gyaanlytics/deploy/update.sh --rollback`.

## When something breaks

| Symptom | Look at |
|---|---|
| Site doesn't load | `cd /opt/gyaanlytics && docker compose ps`, then `docker compose logs --tail 80 caddy api` |
| "Unsafe production configuration" in the logs | The message names the missing setting in `.env` |
| No HTTPS certificate | The DNS A record must point at this server, and ports 80 and 443 must be open |
| Emails not arriving | Mailbox: the test button shows the provider's reason (usually needs an app password). Built-in: `docker compose logs mail` (look for `status=`), `docker compose exec mail mailq`, and `deploy/mail-dns.sh`. See docs/EMAIL.md |
| Payments not activating | Administration > Payments shows when Razorpay last sent a message. Missed ones are picked up within a few minutes |
| AI not answering | Administration > AI models shows the reason next to each model |
