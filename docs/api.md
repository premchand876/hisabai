# HisabAI API

Base: `/api/v1` · Swagger UI at `/docs` · Health: `GET /health`, `GET /api/v1/health`
Auth: `Authorization: Bearer <access JWT>` (short-lived, frontend memory only);
refresh token only in an HttpOnly cookie. Every protected endpoint checks the
authenticated user AND active business membership in the database.
Money is returned as Decimal strings (e.g. `"60000.00"`), never floats.
Errors are structured: `{"error": {"code": "...", "message": "...", "details": {}}}`.
Cross-tenant records return 404 with no data leak.

## Auth & workspaces
- `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` · `POST /auth/logout`
- `GET|PATCH /auth/me` · `POST /auth/change-password`
- `POST /auth/verify-email` · `POST /auth/forgot-password` · `POST /auth/reset-password`
  (development mail adapter: token shown in UI only in development mode, labelled;
  no real email provider is wired yet)
- `POST /auth/select-business` — backend verifies active membership, returns a
  token carrying `active_business_id`
- `GET|POST /businesses` · `GET|PATCH /businesses/{business_id}`
- `GET|POST /businesses/{business_id}/members` ·
  `PATCH /businesses/{business_id}/members/{member_id}` (role/permission edits
  owner-only; last owner cannot be demoted/suspended)

## Finance
- `GET|POST /customers` · `GET|PATCH /customers/{id}` ·
  `POST /customers/{id}/archive` · `GET /customers/{id}/balance|invoices|payments`
- `GET|POST /invoices` · `GET|PATCH /invoices/{id}` (issued = notes only) ·
  `POST /invoices/{id}/issue|void` · `GET /invoices/{id}/payments` ·
  `GET /invoices/{id}/pdf` (totals computed server-side; duplicate warning 409)
- `GET|POST /payments` (allocations in one transaction, idempotency key) ·
  `GET /payments/{id}` · `POST /payments/{id}/allocations|reverse`
- `GET|POST /expenses` · `GET|PATCH /expenses/{id}` · `POST /expenses/{id}/void` ·
  `GET /expenses/categories` · `GET /expenses/summary/monthly`
- `GET /finance/summary|overdue|collections|customer-outstanding|recent-activity`
- `GET /finance/cash-flow?days=7|30` — estimate, labelled projected net
  movement with assumptions; never a guaranteed cash balance

## Documents
- `POST /documents/upload` (PDF/JPG/PNG/WebP, extension+MIME+signature, size limit,
  private storage, checksum duplicate warning)
- `GET /documents` · `GET /documents/{id}` ·
  `GET|PATCH /documents/{id}/extraction` (confidence + warnings; corrections)
- `POST /documents/{id}/verify` (human verification creates the invoice;
  explicit customer choice required) · `POST /documents/{id}/retry|reject`
- With Gemini configured, image uploads and the first embedded image on scanned
  PDFs are sent to Gemini vision. Without a configured provider or when
  extraction fails, documents remain in `needs_review` for manual entry.
  Extraction never creates an invoice; explicit human verification is required.

## AI agent, approvals, reminders
- `POST /agent/chat` -> `{answer, language, mode, sources, tools_called,
  proposed_actions, conversation_id, run_id}`; mode is `grounded_fallback`
  when no LLM key is configured (labelled, answers only from DB tools)
- `GET /agent/conversations` · `GET /agent/conversations/{id}` ·
  `GET /agent/runs/{id}`
- `POST /reminders/draft` · `GET /reminders` · `GET|PATCH /reminders/{id}` ·
  `POST /reminders/{id}/send|retry` (send only when approved, else 409)
- `GET /approvals` · `GET /approvals/{id}` ·
  `POST /approvals/{id}/approve|reject` — approve revalidates at send time
  (paid/amount-changed invoice = stale-blocked, nothing sent), executes
  idempotently; default test adapter records **SIMULATED** sends, labelled
  in `delivery_label` — not real delivery
- `GET /audit-logs` (owner/admin, business-scoped)

## Reports
- `GET /reports/customers|invoices|payments|expenses|overdue|monthly-summary`
  (`report:read`; totals from the same finance engine as the dashboard)
- `POST /reports/export` `{report_type, format: csv|xlsx|pdf, date_from,
  date_to}` (`report:export`, audit-logged, synchronous download)
