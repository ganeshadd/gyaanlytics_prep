# Security

## What protects what

| Risk | Protection | Tested |
|---|---|---|
| Stolen passwords | Argon2id hashing, common passwords refused, limits on guessing, optional two-step login (required for administrators in production) | Yes |
| Stolen sessions | Random tokens in HttpOnly, SameSite cookies, stored only as hashes. People can log out other devices. A password reset ends every session | Yes |
| Finding out who has an account | Registration and password reset answer the same way for every address | Registration |
| Requests forged by other sites | SameSite cookies, an origin check and a custom header | Yes |
| Script injection | A content security policy with a new nonce on each page, no raw HTML in replies, images in replies removed | Partly: policy active in browser runs |
| One tenant reading another's data | Every query is scoped to the owner. Documents are checked in the index filter and again in the database. Other people's records answer "not found" | Yes |
| A route added without protection | A test walks the whole API and fails if any private route answers without login, or any admin route answers a learner | Yes |
| Fake payments | Only a webhook with a valid signature activates a plan. Amount, currency and order must match. Replays do nothing. The browser never sends a price | Yes |
| Spending credits twice | Credits are reserved in one atomic database step, then the unused part is returned | Yes, with 12 at once |
| Prompt theft | Prompts never reach a learner-facing route. Replies are compared with the prompt as they stream and stopped on a nine-word match or a hidden marker. Opening a prompt is audited | Yes |
| Instructions hidden in documents | Passages are marked as reference material and can't close their own marker. Models have no tools, so there is nothing to misuse | Yes |
| Hostile files | Type checked from content, size and expansion limits, parsing in a separate process with memory and time limits | Yes |
| Hostile SQL in checks | Read-only, in-memory database with time and size limits | Yes |
| Staff seeing more than they need | Owner, Finance and Support roles from one permission table, checked on every request (docs/ROLES.md) | Yes |
| False payment claims through payment links | A link payment starts nothing until Finance or an owner approves it. References can't be reused, one claim waits at a time per account, and every approval and rejection is audited | Yes |
| A harmful payment link | Owners only; https or upi://pay links only, so no javascript: or plain-http links | Yes |
| Payment keys leaking | Stored encrypted with SECRET_KEY, never sent back to the browser, every change audited | Yes |
| Coupon guessing | Codes are checked on the server, with 30 tries an hour for each person | Yes |
| Provider keys leaking | Stored encrypted with SECRET_KEY, shown only as the last four characters, never written to the audit trail. Hosted providers must use https | Yes |
| A provider keeping learners' questions | The presets choose providers that don't store requests or train on them. The privacy page names each provider. Names, emails and payment details are never sent | Policy, not testable here |
| Learners' contact details reaching the AI provider | Name, email, phone, city, links and project links are removed before any resume text is sent, including uploaded resumes, which are stripped on this server first | Yes |
| The AI inventing skills or results on a resume | Titles, employers and dates always come from the profile. Skills are only reordered. Job-description keywords and figures the profile doesn't contain are flagged, and don't count towards the match score | Yes |
| Instructions hidden in a job description | Treated as data in a tagged block; output must be a JSON object in a fixed shape; it can't add jobs; the leak guard checks for the builder's instructions | Yes |
| The mail server being used to send spam | It publishes no port and accepts mail only from the app's private Docker networks. It never delivers locally, and every message is DKIM-signed | CI checks signing |
| Mail sent unencrypted across the internet | `SMTP_SECURITY=none` is refused unless the host is the built-in `mail` service. To other servers, mail is encrypted whenever the receiver supports it, and always encrypted through `RELAY_HOST` | Yes |
| Someone reaching the GPU server | Ollama sits behind a bearer token and a firewall that allows only the application server | Configuration supplied, not testable here |
| Development shortcuts left on | Production refuses to start | Yes |

## Known limits

- **Prompts can still be paraphrased or translated out.** No language model can prevent that. Keep secrets and key business logic out of prompts.
- **The audit trail** can't be changed in the app, but someone with database access could change it. Send logs to a separate system if you need proof against insiders.
- **Files aren't scanned for viruses.** They are never served back or executed. Add ClamAV if staff will open originals.
- **No independent penetration test has been done.** Arrange one before you take real payments.

## Before launch

1. Have a lawyer check the privacy policy and terms, including your duties under the Digital Personal Data Protection Act, and how you handle learners under 18.
2. Fill in the grievance officer and refund policy under Administration, Settings.
3. Allow only ports 80, 443 and your SSH port on the application server. Use SSH keys, not passwords.
4. Encrypt server disks and backups.
