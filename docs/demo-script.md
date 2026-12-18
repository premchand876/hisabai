# HisabAI Judge Demo Script (12 steps)

Prep (once): backend + frontend running (docs/setup.md), then
`python -m app.seed_demo` from `backend/`. All demo data is fictional.
Login: `demo@hisabai.local` / `DemoPass123!` (public demo password).
Expected Wholesale values: invoiced 162,000 · collected 60,000 ·
outstanding 102,000 · overdue 90,000 (Bilal Stores 40,000 + Chenab Mart
50,000) · expected collections 12,000 · one pending reminder approval.

1. **Login + workspace selection.** Log in. Two businesses appear —
   *Ahmed Wholesale Traders* and *Ahmed Retail Store*. Say: "One user can
   own or work in multiple businesses; the backend verifies membership on
   every switch." Click **Ahmed Wholesale Traders**.
2. **Dashboard.** Set the date filter to **Last 30 days**. Point at KPI
   cards: collected PKR 60,000, outstanding PKR 102,000, overdue
   PKR 90,000 (red), expected collections PKR 12,000.
   (Total Invoiced shows PKR 92,000 for this 30-day period; all-time billed
   is 162,000 — see Reports.) Say: "Every number comes from database records,
   Decimal arithmetic — nothing is invented or hard-coded."
3. **Overdue table.** Scroll to overdue invoices: DEMO-INV-001 Bilal Stores
   PKR 40,000 outstanding (10 days overdue), DEMO-INV-002 Chenab Mart
   PKR 50,000 (5 days overdue). Click Bilal Stores to show the customer
   ledger: billed 82,000, collected 30,000, outstanding 52,000.
4. **AI Assistant (English).** Sidebar -> AI Assistant. Ask:
   `Which customers have overdue payments?`
   Expected: 2 overdue invoices, total PKR 90,000.00, Bilal 40,000 +
   Chenab 50,000, with source chips and tool name `get_overdue_invoices`.
   Point at the mode badge: "Grounded mode — answers from your records."
5. **AI Assistant (Roman Urdu).** Ask:
   `Kin customers ki payment overdue hai?`
   Expected: same exact PKR 90,000.00 answer in Roman Urdu. Say: "English,
   Urdu and Roman Urdu — the agent calls typed Python tools; it never does
   the maths itself and never invents a record."
6. **Approvals (human-in-the-loop).** Sidebar -> Approvals (badge: 1).
   Open the pending Chenab Mart reminder (PKR 50,000). Edit one line if you
   like, then **Approve & send**. Expected: "Approved and SIMULATED send
   recorded." Say the honesty line: **"This is test mode — the send is
   SIMULATED and labelled; no real WhatsApp/email message was delivered.
   With provider credentials the same approval gate sends for real. If the
   invoice had been paid meanwhile, the system would block the send as
   stale."**
7. **Documents / OCR.** Sidebar -> Documents. Upload
   `docs/samples/sample-invoice.pdf` (labelled fictional sample). Expected
   extraction: SAMPLE-INV-001, Bilal Stores, subtotal 75,000, discount
   5,000, total PKR 70,000, two line items, confidence badges. Say:
   "Extraction alone creates nothing — a human verifies first."
8. **Verify.** Choose the existing **Bilal Stores** customer, click
   **Verify & create invoice**. Expected: invoice SAMPLE-INV-001,
   PKR 70,000, unpaid, linked to the document.
9. **Partial payment.** Invoices -> SAMPLE-INV-001 -> Record payment
   PKR 30,000 allocated to it. Expected: outstanding PKR 40,000,
   status Partially Paid. (Dashboard outstanding is now 142,000 = 102,000 + 70,000 − 30,000.)
10. **Cash flow.** Sidebar -> Cash Flow, toggle 7/30 days. Point at
    "Projected net movement (estimate)" + visible assumptions. Say:
    "A forecast is an estimate with assumptions shown — never guaranteed
    money, and we never claim a cash balance we do not record."
11. **Reports.** Sidebar -> Reports -> Overdue -> Export PDF (and/or CSV).
    Open the file: business name, period, currency, totals, page numbers.
    Say: "Report totals come from the same finance engine as the dashboard."
12. **Settings + close.** Sidebar -> Settings: members/roles/permissions,
    audit activity (reminder draft/approve/send are all logged). Close:
    "HisabAI turns scattered invoices and payment records into verified
    balances, overdue visibility and owner-approved actions — AI proposes,
    the human approves, the backend verifies."

## If asked
- "Is the AI real?" — LangGraph agent + 12 typed tools over live records;
  no LLM key is configured in this demo, so it runs in labelled grounded
  mode. Adding an LLM key (`.env` only) enables rephrasing; numbers stay
  locked to tool results.
- "Does it send WhatsApp?" — Not in this demo: SIMULATED test adapter,
  labelled everywhere. The approval gate + outbox are built; a verified
  provider sender is the remaining integration.
- "Image invoices?" — Digital PDFs extract today. Photos/scans need an OCR
  provider (Tesseract interface built); until then they land in
  needs-review for manual entry — the system invents nothing.

## Screenshots (captured 2026-12-17)
16 real screenshots in `docs/screenshots/` (landing, login, select-workspace,
dashboard, customers, invoices, invoice detail, documents, document review,
AI assistant Roman Urdu answer, approvals SIMULATED card, reports, cash-flow,
settings, mobile dashboard, mobile AI). Fictional demo data.

## Rehearsal log (2026-12-17, automated UI run, real stack)
All 12 steps passed end-to-end in ~19s of automated interaction
(1 login/workspace 2.3s · 2 dashboard KPIs 0.2s · 3 Bilal ledger 0.4s ·
4 AI English 0.5s · 5 AI Roman Urdu 0.1s · 6 approve→SIMULATED 1.8s ·
7 upload/extraction 0.4s · 8 verify 2.1s · 9 partial payment 4.5s ·
10 cash-flow toggle 3.4s · 11 overdue PDF export 2.4s · 12 settings/audit
1.2s). Every expected number matched. Fixes from rehearsal: dashboard
outstanding after step 9 corrected to 142,000; stale "(Phase 8)" sidebar
footer and "View app shell" landing label replaced. Demo DB was restored
to pristine seed state afterwards (pending approval back, no SAMPLE invoice).
