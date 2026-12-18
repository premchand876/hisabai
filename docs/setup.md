# HisabAI Setup

Copy each command exactly as written. First check you are in the project
folder (the folder containing `backend`, `frontend`, `README.md`).

## Windows (PowerShell)
```powershell
Get-Location
Get-ChildItem
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed_demo
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
Leave that window running. Open http://127.0.0.1:8000/api/v1/health — you
should see `"app":"HisabAI"`. API docs: http://127.0.0.1:8000/docs

Second PowerShell window, in the project folder:
```powershell
cd frontend
npm install
npm test
npm run dev
```
Open http://localhost:5173 and log in with the demo account below.
Do not change your PowerShell execution policy — commands call the venv
Python directly and need no activation.

## Linux / macOS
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
Second terminal:
```bash
cd frontend
npm install
npm test
npm run dev
```

## Demo login (fictional seed data, explicit command only)
The seed never runs automatically. After `python -m app.seed_demo`:
- Email: `demo@hisabai.local`
- Password: `DemoPass123!` — a public demo password; CHANGE it before any
  real use (Settings -> Change password).
- Two businesses appear on the workspace-selection screen:
  **Ahmed Wholesale Traders** and **Ahmed Retail Store** (all fictional).
- Wholesale expected values: invoiced PKR 162,000 · collected 60,000 ·
  outstanding 102,000 · overdue 90,000 · one pending reminder approval.
Re-running the seed creates nothing new (idempotent).

## Database
No `.env` is needed to try it: development defaults use a local SQLite file.
For PostgreSQL (recommended), copy the example and edit `DATABASE_URL`:
```bash
cp backend/.env.example backend/.env
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed_demo
```
The example expects a local PostgreSQL database and user both named
`hisabai`. Production refuses to start without a real `SECRET_KEY`.

## Optional integrations (all off by default, honestly labelled)
Set these in `backend/.env` only — never commit `.env`, never paste keys in
chat or GitHub. The app works fully without them.
- LLM rephrasing: `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, optional
  `LLM_BASE_URL` (any OpenAI-compatible endpoint, e.g. a free Gemini key from
  Google AI Studio or a Groq key). Without a key the agent runs in labelled
  grounded mode from database records only. Keys can be added any time after
  the project is built — restart the backend, no code change.
- Image OCR: with `LLM_PROVIDER=gemini`, `LLM_MODEL`, `LLM_BASE_URL`, and
  `LLM_API_KEY` configured, JPG/PNG/WebP invoices and the first embedded image
  from scanned PDFs are sent to Gemini vision. The Documents page shows this
  privacy notice when enabled. Extracted values always require human review;
  no invoice is created before verification. If Gemini is unavailable, image
  uploads remain in needs-review for manual entry. Local OCR is also supported
  with `OCR_PROVIDER=tesseract` and the Tesseract binary installed.
- Messaging: `MESSAGE_PROVIDER=test` (default) records SIMULATED sends.
  Email/WhatsApp need provider credentials (`EMAIL_PROVIDER`,
  `WHATSAPP_PROVIDER`, `WHATSAPP_API_KEY`, `WHATSAPP_PHONE_NUMBER_ID`) AND a
  verified sender wired in `backend/app/integrations/notifications.py`;
  until then adapters refuse rather than claim delivery.

## Docker Compose (unverified)
`docker-compose.yml` (PostgreSQL, Redis, backend, frontend, Mailpit) is
delivered but unverified — the build environment had no Docker. The native
run above is the verified path.
