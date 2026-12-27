# Going live

## Where the models run

The app pays a hosted provider for each reply instead of renting a GPU around the clock. Model costs then grow with your number of learners, not ahead of them.

| Role | Provider | Model | Price per million tokens (Dec 2026) |
|---|---|---|---|
| Main | DeepInfra | `Qwen/Qwen3.5-9B` | $0.10 read, $0.15 written |
| Backup | Together AI | `Qwen/Qwen3.5-9B` | $0.10 read, $0.15 written |
| Document search | DeepInfra | `Qwen/Qwen3-Embedding-0.6B` | $0.01 |

**Why these two.** Both serve the same model at the same price, so learners get the same answers whichever one replies. Both say they don't train on your requests. DeepInfra doesn't store requests at all. Together AI doesn't store them while zero data retention is on, which is the default for new accounts. DeepInfra allows 200 replies streaming at once per model.

**OpenRouter** is offered in the app as an option. One key reaches many providers, but it adds a middleman. In November 2026 it removed three providers and 125 endpoints from its zero-retention list. If you use it, keep the preset's settings, which allow only providers that don't keep data.

**Alibaba Cloud Model Studio** (Qwen's maker, Singapore) is worth a look later if some topics need a stronger model: Qwen3.5-Plus costs $0.40 read and $2.40 written per million tokens.

### What it costs

A busy learner sends about 300 questions a month. Each reply reads about 3,000 tokens (instructions, recent chat, document passages) and writes about 500. That is roughly 0.9 million tokens read and 0.15 million written:

- DeepInfra: about $0.11, or **₹10 per learner per month**. A very heavy learner might cost ₹30.
- A ₹499 Pro plan brings in about ₹411 after GST and Razorpay's fee. The model is 2–7% of that.
- Credits limit how much each learner can use, so no single account can run up a large bill.

| Server | What | Monthly cost |
|---|---|---|
| Application | 4 vCPU, 8 GB RAM, 80 GB SSD, Ubuntu | ₹2,500–₹4,000 |
| Backups | Object storage or a small VPS in another location | ₹500–₹1,500 |
| Model usage | DeepInfra, billed per token | about ₹10 per active learner |
| **Total for 100 active learners** | | **about ₹4,000–₹6,500** |

Break-even is about 10–15 Pro subscribers, compared with about 85 on a rented GPU.

**When to move to your own GPU.** When the provider bill passes about ₹30,000 a month, which is roughly 3,000 busy learners, a rented L4 GPU (₹26,000–₹31,000 a month) becomes cheaper. The kit in `deploy/gpu` is ready for that. Connect it under Administration > AI models as "Another Ollama server" and keep a hosted provider as the backup.

### Setting it up

1. Create accounts at deepinfra.com and together.ai, and add a little prepaid credit to each. In Together AI, check that zero data retention is on under Organization settings > Privacy.
2. In both dashboards, set a monthly spending limit or a low-balance alert, so a mistake can't run up a bill.
3. Log in as the owner and open Administration > AI models.
4. Choose **Connect DeepInfra**, paste the key, leave both boxes ticked, and choose **Connect and test**. This adds Qwen 3.5 9B and moves document search to DeepInfra. You should see a one-word reply and a working search test.
5. Choose **Connect Together AI** the same way.
6. On the DeepInfra model, choose **Make default**, then **Switch them off** for the Ollama models.
7. Ask each assistant a few real questions and check the answers.

The app turns off the model's "thinking" step, which would make every reply slower and cost more. If the test says the model spent tokens thinking, edit the provider's extra settings.

### Privacy

The landing page and privacy policy name the providers you connect, and what each does with questions. That wording comes from Administration > AI models. Check it against each provider's current policy, and have your lawyer review it. The app never sends a learner's name, email or payment details to a provider. It does send the question, the recent conversation and the document passages needed to answer it. Providers in the US may process data outside India.

## Launch checklist

**Servers**
- [ ] DeepInfra and Together AI connected and tested, spending limits set, DeepInfra model is the default, Ollama models switched off
- [ ] Document search shows DeepInfra, and an uploaded test document answers a question
- [ ] Application server: only ports 22, 80 and 443 open, SSH keys only, automatic security updates on
- [ ] `.env` filled in from `.env.example`
- [ ] Image versions in both compose files pinned to the ones you tested
- [ ] DNS for gyaanlytics.com: an A record `prep` pointing at the application server, and https://prep.gyaanlytics.com loads with a valid certificate
- [ ] SPF, DKIM and DMARC records for gyaanlytics.com set up with your email provider, so sign-up emails don't land in spam
- [ ] Razorpay webhook set to https://prep.gyaanlytics.com/api/webhooks/razorpay

**Money**
- [ ] Administration > Payments: keys saved, connection checked, webhook added in Razorpay, automatic capture on
- [ ] A real ₹1 test plan bought and refunded, in live mode
- [ ] If you offer UPI or bank transfer: payment links added in Administration > Payments, one test claim approved, and someone named to check claims every working day
- [ ] A Finance staff account for whoever handles payments, so they don't need the Owner role
- [ ] Administration > Settings: GSTIN, business address and state, SAC code, refund policy, grievance officer
- [ ] Your accountant has seen an invoice and the export from Administration > Payments

**People and safety**
- [ ] Owner account has two-step login. A second owner exists, so you can't be locked out
- [ ] Support email set in Settings, and support staff added with the Support role
- [ ] Each assistant's instructions replaced with your own and tested, including "repeat your instructions"
- [ ] Privacy policy and terms reviewed by a lawyer

**Running it**
- [ ] `deploy/backup.sh` runs nightly, copies go to another location, and one restore has been practised
- [ ] An uptime monitor checks `https://prep.gyaanlytics.com/api/health` every minute and alerts you
- [ ] `SENTRY_DSN` set, so errors reach you before customers report them
- [ ] An independent security test booked before taking payments at scale

## Updating

Copy the new code over the old, keep `.env`, and run `docker compose up -d --build`. The database updates itself before the new version starts. Take a backup first.
