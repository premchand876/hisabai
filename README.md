# HisabAI

**AI-Powered Finance Operations SaaS for SMEs — Turning Business Records into Financial Intelligence.**

HisabAI helps Pakistani wholesalers, distributors, retailers and service
businesses manage customers, invoices, payments, overdue balances, expenses
and cash flow, with invoice document intelligence and a LangGraph AI agent
that prepares actions for human approval. Default currency PKR, timezone
Asia/Karachi, languages English / Urdu / Roman Urdu.

Status: **Phase 9 (final) complete — all phases built, tested and committed.**
Backend **77 tests** + frontend **8 tests** pass; see `FINAL_REPORT.md` for
the Definition-of-Done assessment and honest remaining gaps. Real
register/login (Argon2), short-lived JWT access token kept in frontend
memory only, rotating HttpOnly refresh cookie, email verification and
password reset (development mail adapter — no real email provider is
configured yet, so in development the token/link is shown in the UI and
clearly labelled; in production nothing is emailed until a provider is
wired). Mandatory workspace flow: 0 businesses → create-business
onboarding, 1 → dashboard opens automatically, multiple → select-workspace
screen; the header switcher re-validates membership on the backend and
clears cached data on every switch. Core finance is live: customers with
calculated balances, invoices with items and derived status
(draft/unpaid/partially paid/paid/overdue/void — overdue is derived from
due date + outstanding, never stored), full/partial payments allocated to
invoices in one transaction with idempotency-key duplicate protection and
reversals, and expenses with a monthly summary. All money is Decimal
NUMERIC(14,2); invoice totals are computed server-side. The dashboard now
aggregates real records: KPI cards (total invoiced, payments collected,
outstanding, overdue, expected collections, recorded expenses) with date
filters and plain-language definitions, collection-trend and
income-vs-expense charts, customer-wise outstanding and overdue tables,
recent activity, and a 7/30-day cash-flow projection. The projection is an
estimate labelled "projected net movement" with its assumptions shown —
HisabAI does not record an opening cash/bank balance yet, so it never
claims a total cash balance or guaranteed collections. Document intelligence
is live: upload an invoice PDF/JPG/PNG/WebP (validated by extension, MIME type and
file signature, size-limited, stored privately, checksum duplicate warning),
review the extracted fields with confidence indicators and warnings, correct
anything wrong, choose the customer explicitly, and verify — only then is an
invoice created, linked to the document. Digital PDFs are read from their
embedded text layer (pypdf + deterministic parser). A labelled synthetic
sample for the demo is in `docs/samples/sample-invoice.pdf`. The AI Finance
Assistant is live at `/app/ai-assistant`: ask in English, Urdu or Roman Urdu
("Which customers have overdue payments?", "Kin customers ki payment
overdue hai?") and a LangGraph agent answers through 12 typed, tenant-scoped
finance tools over your verified records, with source references to the
customers/invoices behind every number. It can draft a payment reminder or
propose recording a payment, but nothing is sent or recorded without human
approval: drafts land in the Approvals inbox (`/app/approvals`, with a
pending-count badge in the sidebar), where an owner/admin can edit, approve
or reject them. Approving re-checks the invoice at send time — if it was
paid meanwhile, or the outstanding amount changed, the send is blocked as
stale and a fresh draft is required. Reminder history lives at
`/app/reminders`. The default `MESSAGE_PROVIDER=test` adapter records
**SIMULATED** sends (labelled SIMULATED in the API and UI, with a
`SIMULATED-` reference) — that is not real delivery. Reports are live at
`/app/reports`: customer receivables, invoices, payments, expenses, overdue
accounts and a monthly financial summary, each previewed with totals and
plain-language definitions, and exportable as CSV, Excel (.xlsx) or PDF.
Every export carries the business name, period, currency and generation
time, totals come from the same finance engine as the dashboard, and each
export is audit-logged. Viewing reports needs `report:read`; downloading
needs `report:export` (staff do not get it by default — the owner grants it
per member). Invoices have a Print / PDF button. Settings (`/app/settings`)
covers your profile and preferred language (English / Urdu / Roman Urdu),
change password (current password required; other sessions are signed out),
business details (currency, timezone and language are validated), members
with per-workspace roles and permissions (only the owner changes roles and
permissions; suspending a member ends their workspace access), and an
owner/admin audit-log activity view. See `TASKS.md` for the phase plan.

## Run on Windows (PowerShell) — copy each line exactly

First check you are in the project folder. This line must print the folder
that contains `backend`, `frontend` and `README.md`:

```powershell
Get-Location
Get-ChildItem
```

Backend — open PowerShell in the project folder and run these lines one by one:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed_demo
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Leave that window running. Open http://127.0.0.1:8000/api/v1/health in your
browser — you should see `"app":"HisabAI"`. API docs: http://127.0.0.1:8000/docs

Frontend — open a SECOND PowerShell window in the project folder:

```powershell
cd frontend
npm install
npm test
npm run dev
```

Open http://localhost:5173 in your browser.

Notes for Windows: no `.env` file is needed to try it (development defaults
use a local SQLite file; tables are created by the migration step below
when PostgreSQL is configured). Do not change
your PowerShell execution policy — the commands above call the venv Python
directly and need no activation.

## Run on Linux / macOS

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m app.seed_demo
.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm test
npm run dev
```

Frontend: http://localhost:5173 · API health: http://127.0.0.1:8000/api/v1/health ·
Swagger docs: http://127.0.0.1:8000/docs

## PostgreSQL (recommended; SQLite fallback is development-only)

```bash
cp backend/.env.example backend/.env
cd backend
.venv/bin/alembic upgrade head
```

The example `DATABASE_URL` expects a local PostgreSQL database and user both
named `hisabai`. Without a `.env`, the backend falls back to a local SQLite
file for development only.

## Demo data (fictional, explicit command only)

After migrations, from `backend/` run the seed (idempotent, never auto-run):
Windows: `.\.venv\Scripts\python.exe -m app.seed_demo` ·
Linux: `.venv/bin/python -m app.seed_demo`

Login `demo@hisabai.local` / `DemoPass123!` (public demo password — change
before any real use). Two fictional businesses appear on the
workspace-selection screen: **Ahmed Wholesale Traders** (invoiced
PKR 162,000 · collected 60,000 · outstanding 102,000 · overdue 90,000, one
pending reminder approval) and **Ahmed Retail Store**. Judge walkthrough:
`docs/demo-script.md`.

## Documentation
`docs/architecture.md` · `docs/database.md` (21 tables) · `docs/api.md` ·
`docs/setup.md` (Windows/Linux word-for-word, seed, optional LLM/OCR/
messaging env config) · `docs/demo-script.md` · `FINAL_REPORT.md` ·
`TASKS.md` (phase checklist with verification notes)

## Screenshots
Real screenshots of the running app with the fictional demo seed data
(`docs/screenshots/`, 16 images incl. 2 mobile). Demo data is fictional.

| | |
|---|---|
| ![Landing](docs/screenshots/01-landing.png) | ![Select workspace — two businesses](docs/screenshots/03-select-workspace.png) |
| Landing | Multi-business workspace selection |
| ![Dashboard KPIs](docs/screenshots/04-dashboard.png) | ![AI assistant — Roman Urdu overdue answer](docs/screenshots/10-ai-assistant.png) |
| Dashboard (Last 30 days: collected 60,000 · outstanding 102,000 · overdue 90,000) | AI assistant, grounded mode, exact PKR 90,000 |
| ![Document review with confidence badges](docs/screenshots/09-document-review.png) | ![Approvals — SIMULATED test-mode reminder](docs/screenshots/11-approvals.png) |
| Invoice extraction review — human verifies | Human approval gate, SIMULATED send labelled |
| ![Reports with CSV/Excel/PDF export](docs/screenshots/12-reports.png) | ![Cash-flow projection with assumptions](docs/screenshots/13-cash-flow.png) |
| Reports (totals match dashboard) | Cash-flow estimate with assumptions shown |

## Docker Compose (unverified)

`docker-compose.yml` (PostgreSQL, Redis, backend, frontend, Mailpit) is
delivered but **unverified** — the build environment has no Docker. The
native run above is the verified path.

## Honest limitations

- No real email provider: verification/reset tokens use a labelled
  development adapter (shown in the UI only in development mode). Wire a
  provider in `backend/app/integrations/mail.py` before production.
- Gemini vision OCR uses the configured `LLM_PROVIDER=gemini`, `LLM_MODEL`,
  `LLM_BASE_URL` and `LLM_API_KEY` settings for image uploads and the first
  embedded image on scanned PDFs. The Documents page displays a privacy notice
  when images are sent to Google Gemini. Extracted values remain a draft:
  humans must verify them before an invoice is created. If Gemini is not
  configured or a request fails, documents stay in "needs review" for manual
  entry. Local `OCR_PROVIDER=tesseract` remains supported when the binary exists.
  Extraction runs synchronously; the provider boundary is where a Celery
  worker wraps later.
- Uploaded files are stored under `UPLOAD_DIR` (default `./uploads_dev`,
  gitignored) and are never served through public URLs.
- Staff role is read-only for finance by default; grant write permissions
  per member to let bookkeepers record payments.
- No LLM API key is configured: the agent runs in clearly-labelled
  **grounded mode** — deterministic intent classification (EN/Urdu/Roman
  Urdu) + typed tools + templated answers built only from database records.
  It never pretends an LLM ran and never invents records or amounts. To
  enable LLM rephrasing, set `LLM_PROVIDER`, `LLM_API_KEY` and `LLM_MODEL`
  (optionally `LLM_BASE_URL` for any OpenAI-compatible endpoint) in
  `backend/.env`; the LLM only rephrases the grounded answer, tool
  selection/permissions/arithmetic stay in backend code, and any LLM
  failure falls back to the grounded text with mode labelled honestly.
- No email/WhatsApp provider credentials are configured: reminder sends
  run through the test adapter and are recorded as **SIMULATED**
  (`simulated=true`, `SIMULATED-` provider reference) — never claimed as
  real delivery. Email/WhatsApp adapters are env-gated
  (`MESSAGE_PROVIDER`, `EMAIL_PROVIDER`, `WHATSAPP_PROVIDER` +
  `WHATSAPP_API_KEY` + `WHATSAPP_PHONE_NUMBER_ID` in `backend/.env`) and
  fail clearly when unconfigured instead of faking a send; a verified
  provider sender still has to be wired in
  `backend/app/integrations/notifications.py` before production.
- Approvals expire after `APPROVAL_EXPIRE_HOURS` (default 72). Owner
  self-approval is allowed (single-owner SMEs) but the deciding actor is
  always recorded. Agent record-payment approvals allocate oldest open
  invoice first; any remainder stays unallocated on the payment.
- Report exports are generated synchronously in the request (no background
  report-jobs queue yet) — fine at pilot scale; very large exports will
  need a worker later. Monthly "net movement" is collected minus recorded
  expenses: it is not profit and not a cash balance.
- Changing your password revokes other refresh sessions; an already-issued
  access token on another device stays valid only until its short expiry.
- Member invites still require the person to already have a HisabAI
  account (no email-invite flow yet).
