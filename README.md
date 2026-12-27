# Gyaanlytics AI

A multi-tenant AI learning platform: eight protected assistants, document Q&A with sources, lessons, checks, subscriptions, college workspaces and an admin console.

## Try it on your computer

You need Docker Desktop.

```bash
docker compose -f compose.demo.yaml up --build
```

| Open | What it is |
|---|---|
| http://localhost:3100 | The app |
| http://localhost:3100/dev-mail | Emails the app would have sent, such as confirmation links |

Log in as the administrator with `admin@gyaan.test` and `marigold kettle river`, or register as a learner. Replies are scripted samples and payments are simulated.

**Use a real model on Windows.** With Ollama and Docker Desktop running, open PowerShell in this folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-with-ollama.ps1
```

It uses port 3100. Add `-Port 3200` to the command to use another. It downloads `qwen3.5:9b`, `qwen3.5:4b` and `nomic-embed-text` if you don't have them, checks the speed, and starts the app with real answers.

**On a Mac or Linux:** pull the same three models, then run `INFERENCE_ENGINE=ollama docker compose -f compose.demo.yaml up --build`. On Linux, Ollama must also listen outside localhost: set `OLLAMA_HOST=0.0.0.0` and keep port 11434 behind your firewall.

Upload documents again after switching from demo replies, because the demo search index isn't used by the real model.

## Run it without Docker

You need Python 3.13, Node 22, PostgreSQL and Redis.

```bash
cd backend
pip install -r requirements-dev.txt
createdb gyaan                       # and set DATABASE_URL if yours differs from app/config.py
export QDRANT_URL=:memory: INLINE_WORKER=true
alembic upgrade head
ADMIN_EMAIL=admin@gyaan.test ADMIN_PASSWORD='marigold kettle river' python -m app.seed
uvicorn app.main:app --port 8000

cd ../frontend                       # in a second terminal
npm ci && npm run build && DEV_MAILBOX=1 npm start
```

With `QDRANT_URL=:memory:` the search index is lost on restart. Tests: `createdb gyaan_test && pytest` in `backend`.

## Put it into production

**To deploy, follow `docs/DEPLOY.md`.** It uses `deploy/setup-server.sh` once and `deploy/update.sh` for every update.

`docs/PRODUCTION.md` covers the model choice, server sizes and costs, and a launch checklist. In short:

**1. Models.** No GPU is needed. After step 4, open Administration > AI models and connect DeepInfra (main) and Together AI (backup). The page walks you through it and tests each one. To run your own GPU instead, see `deploy/gpu` and set `INFERENCE_ENGINE=ollama`.

**2. Application server.** In your DNS for gyaanlytics.com, add an A record named `prep` pointing at the server, copy `.env.example` to `.env`, fill it in, then run `docker compose up -d --build`. Caddy gets the HTTPS certificate. The API refuses to start if a setting is unsafe, and says which one.

**3. Razorpay.** Log in as the owner and open Administration > Payments. It shows each step, the webhook address to copy, and a button to check the keys.

**4. Administrator.** Log in, turn on two-step login in Settings, and log in again. Administration stays closed until you do. Then open Settings for GST, invoices, reminders and business details, and Assistants to replace the starting prompts with your own.

**5. Backups.** Schedule `deploy/backup.sh` nightly, copy the results to another machine, and practise `deploy/restore.sh`. Point an uptime monitor at `https://prep.gyaanlytics.com/api/health`.

Before launch, pin the image versions in `compose.yaml` to the exact ones you tested.

## Update an earlier copy

Unzip over the old folder, keep your `.env`, and start it again. The database updates itself: the old plans go off sale, and college prices change unless you had edited them.

## Where things are

| Path | What it holds |
|---|---|
| `backend/app/routers` | The API, one file for each area |
| `backend/app/access.py` | Who may use what, and which credits pay |
| `backend/app/billing.py` | Prices, upgrades, grace period, refunds |
| `backend/app/inference.py` | The adapter to change when you move to vLLM |
| `backend/app/guard.py` | Stops replies that copy a master prompt |
| `backend/app/content` | Lessons, questions and starting prompts |
| `frontend/src/app` | One folder for each screen |
| `docs/SECURITY.md` | Protections, limits and what to do before launch |
| `docs/BRD-COVERAGE.md` | Each requirement and its status |
