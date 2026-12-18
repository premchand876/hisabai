# HisabAI Architecture

Modular monolith (not microservices): React + TypeScript frontend, FastAPI
backend, PostgreSQL, LangGraph agent. Default currency PKR, business timezone
Asia/Karachi, languages English / Urdu / Roman Urdu.

## Request flow
Browser (access JWT in memory only, refresh token in HttpOnly cookie)
-> FastAPI routers (`backend/app/api/v1/endpoints/`, thin)
-> dependencies resolve current user + ACTIVE business membership from the
   database on every request (role/permissions never trusted from an old JWT;
   a browser-supplied business_id is only accepted after membership checks)
-> services (`app/services/`: approvals, reports, audit, reminder text)
-> deterministic finance engine (`app/finance/`: pure Decimal functions —
   the LLM never does arithmetic)
-> SQLAlchemy 2.x sync session-per-request -> PostgreSQL (SQLite dev fallback)

Cross-tenant records return 404 with no data leak. Money is Decimal
NUMERIC(14,2), never float. Invoice payment status
(unpaid/partially_paid/paid/overdue) is DERIVED from lifecycle + allocations +
due date, never stored. Forecasts are labelled estimates ("projected net
movement", assumptions disclosed, no opening-balance claim).

## Backend modules (`backend/app/`)
- `main.py` app factory, CORS, structured errors `{"error":{code,message,details}}`
- `core/` config (pydantic-settings; production refuses missing SECRET_KEY),
  security (Argon2 via pwdlib, PyJWT, token_type enforced), permissions
  (owner/admin/staff + 16 permission keys), logging, exceptions
- `db/` SQLAlchemy base + session; `models/` 21 tables (see database.md);
  `alembic/` migrations for every schema change
- `finance/` invoice totals, outstanding, overdue, customer balance, summary,
  collections, cash-flow projection — pure, unit-tested
- `document_processing/` pluggable extraction: pypdf text layer + deterministic
  parser, and Gemini vision for image uploads/scanned PDF page images when LLM
  settings are configured (optional local Tesseract fallback). OCR values are
  validated, uncertain/invalid fields remain missing, and extraction always
  requires human review; only verification creates an invoice.
- `ai/` LangGraph graph (context -> classify intent -> plan tools -> call
  tools -> compose grounded answer -> create proposal), 12 typed
  tenant-scoped tools, EN/Urdu/Roman Urdu deterministic classifier.
  No LLM key = labelled `grounded_fallback` mode answering only from tool
  results. With `LLM_PROVIDER/LLM_API_KEY/LLM_MODEL/LLM_BASE_URL` set, an
  OpenAI-compatible adapter only REPHRASES the grounded answer (temperature 0,
  numbers locked); failure falls back with honest labelling. Write tools are
  proposals only.
- `services/approvals.py` human approval gate: draft+approval created
  atomically, edit re-snapshots, approve revalidates at send time (paid or
  amount-changed invoice = stale-blocked, nothing sent), idempotent
  execution, expiry, audit on every step.
- `integrations/` mail (dev adapter labelled; no real provider wired),
  notifications (default test adapter = SIMULATED sends, labelled everywhere;
  email/WhatsApp env-gated stubs refuse when unconfigured — never fake sent)
- `seed_demo.py` explicit, idempotent fictional demo seed (never auto-run)

Background work (OCR, exports, sends) runs synchronously in-request at pilot
scale; provider/outbox boundaries are the seams where a Celery worker wraps
later. `docker-compose.yml` is delivered but UNVERIFIED (no Docker in the
build VM); the native run in setup.md is the verified path.

## Frontend (`frontend/src/`)
React 19 + TypeScript + Vite + Tailwind CSS v4, React Router, TanStack Query,
React Hook Form + Zod, Recharts, Lucide. Design tokens: primary `#153D35`,
secondary `#16856B`, accent `#8AE6BE`, highlight `#E9A84B`, background
`#F7F8F5`, card `#FFFFFF`, text `#17231F`, muted `#718078`; Manrope/Inter;
tabular numerals for money.
Mandatory workspace flow: 0 businesses -> `/onboarding/create-business`,
1 -> auto-select + `/app` dashboard, multiple -> `/select-workspace`;
header switcher calls the backend, clears the query cache, refetches — no
cross-business flash. Access token in memory only (never localStorage),
refresh-on-401 via HttpOnly cookie.
Routes: `/`, `/login`, `/register`, `/verify-email`, `/forgot-password`,
`/reset-password`, `/onboarding/create-business`, `/select-workspace`,
`/app` (dashboard), `/app/cash-flow`, `/app/customers[/:id]`,
`/app/invoices[/new|/:id]`, `/app/payments[/new]`, `/app/expenses`,
`/app/documents[/:id]`, `/app/ai-assistant`, `/app/approvals`,
`/app/reminders`, `/app/reports`, `/app/settings`.
Tests: Vitest + Testing Library (`npm test`) — login validation, workspace
routing, invoice totals, approval-card interaction.
