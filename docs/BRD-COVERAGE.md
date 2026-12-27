# BRD coverage

| Area | Status | Notes |
|---|---|---|
| FR-001 to 005 Accounts | Built | Two-step login added |
| FR-006 to 010 Assistants | Built | All eight, with versions, testing, publishing and rollback. Open chats keep their version |
| FR-011 to 017 Chat | Built | Streaming, stop, rewrite, search, feedback, reports, queue, summaries, backup model |
| FR-018 to 024 Documents | Built | Six formats. Scanned PDFs need OCR first |
| FR-025 to 029 Learning | Built | 8 subjects, 40 lessons. Each suggestion gives its reason |
| FR-030 Generated assessments | Partly | Checks draw five questions from a bank of 50 with fixed answers. Questions aren't written by a model yet |
| FR-031, 032 Question types and marking | Built | SQL is marked by running it. Short answers are matched to key ideas and labelled as an estimate. Coding questions ask for output; running learners' Python waits for Release 2, as the BRD plans |
| FR-033 Interviews | Built | Through the Interview Coach. Interviews aren't scored |
| FR-034 Reports | Built | Score, answers, explanations, gaps, history |
| FR-035 to 041 Billing | Built | Renewal is a reminder and a new payment, as decided. Reminders go out 7, 3 and 1 days before the end. Receipts show the GST included |
| FR-042 to 047 Workspaces | Built | Trainers see only their cohorts. Nobody can open learners' chats |
| FR-048 to 052 Administration | Built | Includes support requests (section 4.5), owner and support roles, and a page for each person |
| P2: white label, assistant builder, API access | Not started | Later releases in the BRD |

## Choices the BRD left open

| Question | What I chose | Where to change it |
|---|---|---|
| Free plan | 100 credits a month, two assistants. The KPI on free-to-paid conversion needs one | Administration, Plans |
| Pro plan limits | 5,000 credits a month, 50 documents, 500 MB. One credit is about 1,000 tokens read or 250 written | Plans and Models |
| Workspace credits | 2,000 for each seat, shared | Plans |
| Grace period | 3 days | Administration, Settings |
| Background jobs | A database queue instead of Celery or RQ. One less service to run | `backend/app/rag.py` |

## Decided after the BRD (20 December 2026)

| Decision | How it works |
|---|---|
| Individuals pay ₹499 a month | One Pro plan with all eight assistants, shown as ₹999 crossed out. It replaces Starter, Learner Pro, Career Pro and Annual Pro, which are off sale but kept |
| Colleges pay ₹199 a learner each month | ₹9,950, ₹19,900, ₹49,750 and ₹99,500 for 50, 100, 250 and 500 seats |
| Prices include GST | Starting rate 18%. Of ₹499, ₹76.12 is GST. Of ₹199, ₹30.36 is GST |
| Reminders instead of automatic debit | Days and wording are in Administration, Settings |
| Only administrators change these | Prices, original prices, GST, GSTIN, reminders, grace period, business details, refund policy, grievance officer and prompts |

## Added for production (26 December 2026)

| Feature | Where |
|---|---|
| Add, copy and archive assistants, with instructions in the same step | Administration > Assistants |
| Coupons: percentage or fixed, dates, use limits, first-time customers, chosen plans, shown on the pricing page | Administration > Offers |
| Payment setup without editing files, with a connection check | Administration > Payments |
| Payments recovered automatically if Razorpay's message is missed | Background worker |
| Numbered GST invoices with CGST, SGST or IGST, buyer GSTIN for colleges, and an export for the accountant | Plans > Receipt, Administration > Payments |
| Special cases: confirm email, lost phone, change email, free plans, credits, pause or end a plan, delete on request, staff notes | Administration > People |
| Owner and Support roles | Administration > People > a person |
| Help requests from learners, answered by staff | Help, Administration > Support |
| Announcement banner and maintenance pause | Administration > Settings |
| Emails retried if the mail server is down | Background worker |
| Ollama locked behind a token on the GPU server | `deploy/gpu` |
| Hosted models (DeepInfra, Together AI, OpenRouter or any OpenAI-style API) with tests, hand-over to a backup, spend estimate and document search on a provider | Administration > AI models |
| JD-to-resume builder: career profile, import from PDF or Word, tailored resume, match score, ATS checks, honesty checks, Word and PDF, interview practice for the job | Resume, and Administration > Assistants > Resume Builder |
| Payment links (UPI, payment pages, bank transfer) with staff approval, invoices and manual refunds | Administration > Payments |
| Finance staff role, permission table | Administration > People > a person; docs/ROLES.md |
| Give, extend, pause or end workspace plans and credits | Administration > Workspaces |
| Plan validity, days left and credit refill date for learners and seat holders, renewal banner in the last week | Sidebar, Plan and credits page |
| Error tracking and JSON logs | `SENTRY_DSN`, `LOG_FORMAT` in `.env` |

## Points still to settle

1. **Credit notes.** A refund ends the plan and marks the invoice refunded, but the app doesn't issue a GST credit note. Ask your accountant how to record refunds.
2. **The ₹999 original price.** Advertising rules expect a crossed-out price to be genuine. Check this with your lawyer.
3. **99.5% availability with one GPU server** means any GPU outage stops replies. The backup model helps only if it runs on another server.
4. **Lessons and check questions** are edited in `backend/app/content`, not in the admin screens.
