# HisabAI — Build Tasks
Baseline: SRS v2 (17 Dec 2026) + Master Build Prompt (Parts A–R). Audit: ../project/PROJECT_AUDIT.md
Rule: a feature is complete only when implementation + relevant tests exist. No fake success
for missing LLM/OCR/messaging credentials — labelled test/simulated modes only.

- [x] Phase 0 — Audit SRS + master prompt + flowchart, reconcile conflicts, plan (2026-12-17)
- [x] Phase 1 — Foundation (done 2026-12-17, 14 backend tests pass, frontend build clean): FastAPI skeleton, SQLAlchemy/Alembic, React+TS+Vite+Tailwind
      design system, health check, .env.example, tests boot, README native run
- [x] Phase 2 — Auth + workspaces (done 2026-12-17, 21 backend tests pass, frontend
      build clean, migration applied to PostgreSQL): Argon2, JWT access in memory +
      HttpOnly refresh rotation/reuse-revocation, verify/reset (dev mail adapter,
      no real email provider), 0/1/multiple workspace flow, header switcher with
      cache clear, cross-tenant isolation tests
- [x] Phase 3 — Core finance (done 2026-12-17, 34 backend tests pass incl.
      13 new AT-06…AT-12/sample-table tests, migration 94752912fa8d applied to
      PostgreSQL, frontend build clean, live E2E partial-payment→overdue verified):
      customers, invoices/items (derived status, duplicate warning), payments/
      allocations (atomic, idempotent, reverse), expenses + monthly summary,
      deterministic Decimal finance engine
- [x] Phase 4 — Dashboard + financial intelligence (done 2026-12-17, 41 backend
      tests pass incl. 7 new dashboard tests with exact Decimal expectations,
      frontend build clean, live summary hand-checked): /finance/summary,
      overdue, collections, customer-outstanding, recent-activity, cash-flow
      7/30-day projected net movement (estimate, assumptions disclosed, no
      opening-balance claim), KPI cards + charts + tables in the UI
- [x] Phase 5 — Documents/OCR (done 2026-12-17, 50 backend tests pass incl.
      9 new document tests, migration 521bc640e923 applied to PostgreSQL,
      frontend build clean, live sample upload→verify→invoice verified):
      PDF/JPG/PNG upload validation (ext+MIME+signature, size, checksum
      duplicate warning), private storage, pluggable providers (pypdf text
      extraction + deterministic parser; images honestly needs_review with
      no invented fields — no Tesseract/OCR provider configured), confidence
      review + corrections, human verify → invoice (explicit customer choice,
      arithmetic checked), retry/reject, synthetic sample in docs/samples/
- [x] Phase 6 — Agentic AI (done 2026-12-17, 61 backend tests pass incl.
      11 new agent tests, migration eef35b8ad73c applied to PostgreSQL,
      frontend build clean, live overdue chat verified in EN + Roman Urdu):
      LangGraph graph (context→classify→plan→tools→compose→proposal),
      12 typed tenant-scoped tools, grounded deterministic fallback with
      labelled mode (no LLM key configured; OpenAI-compatible adapter
      rephrases only when LLM_PROVIDER/LLM_API_KEY/LLM_MODEL are set),
      EN/Urdu/Roman Urdu intents + follow-up context, conversations/runs
      persisted, reminder/payment proposals only — nothing sent/recorded
      without Phase 7 approvals
- [x] Phase 7 — Approvals + reminders (done 2026-12-17, 70 backend tests
      pass incl. 9 new approval tests, migration 6940221ff1a6 applied to
      PostgreSQL, frontend build clean, live agent draft→approve→SIMULATED
      sent + stale-block verified): reminder draft + pending approval created
      atomically (agent + API), edit-before-approve with re-snapshot,
      approve executes with send-time revalidation (paid-meanwhile and
      amount-changed sends blocked stale, nothing sent), double-approve/send
      idempotent (one outbox), test adapter SIMULATED labelled everywhere,
      email/WhatsApp env-gated stubs fail clearly unconfigured, retry with
      attempt cap, record-payment approval executes once (oldest-first
      allocation), expiry, staff cannot approve, cross-tenant 404,
      Approvals inbox + Reminders history UI, sidebar pending badge,
      agent action-card Approve/Reject wired
- [x] Phase 8 — Reports/exports + settings (done 2026-12-17, 75 backend tests
      pass incl. 5 new report/settings tests, migration 265c506a35dc applied
      to PostgreSQL, frontend build clean, live CSV/PDF export + invoice PDF
      verified): customer/invoice/payment/expense/overdue/monthly-summary
      reports with engine-exact totals and definitions, synchronous
      CSV/XLSX/PDF export (business/period/currency/generated header, page
      numbers, audit-logged, report:export gated), printable invoice PDF,
      profile + preferred language, change password (other sessions
      revoked), validated business settings, members/roles/permissions
      (owner-only permission edits, suspend ends access), owner/admin
      audit-log viewer, Reports + Settings UI (no "soon" nav items left)
- [x] Phase 9 — Final (done 2026-12-17, backend 77 tests + frontend 8 tests
      pass, build clean, seed verified twice on PostgreSQL + live numbers
      exact): E2E §35/SRS §15.4 journey test with exact Decimal assertions +
      second-business isolation, idempotent fictional demo seed
      (demo@hisabai.local, two businesses, Wholesale 162k/60k/102k/90k,
      one pending approval), Vitest frontend tests (login validation,
      workspace routing, invoice totals, approval card), docs
      (architecture/database/api/setup/demo-script), FINAL_REPORT.md with
      honest Definition-of-Done assessment
