# HisabAI Database

PostgreSQL (SQLite is a development-only fallback). SQLAlchemy 2.x typed
models in `backend/app/models/`, Alembic migrations in `backend/alembic/`.
21 tables. UUID primary keys, UTC `created_at`/`updated_at`, money
`NUMERIC(14,2)` Decimal — never float. Every tenant-owned row carries
`business_id` and every query is membership-scoped; cross-tenant access
returns 404.

## Identity & workspaces
| Table | Purpose / key fields |
|---|---|
| `users` | email (unique), Argon2 `password_hash`, full_name, preferred_language, email_verified_at, last_login_at |
| `businesses` | name, business_type, email/phone/address, currency_code (default PKR), timezone (default Asia/Karachi), preferred_language |
| `business_memberships` | business_id + user_id UNIQUE, role owner/admin/staff, permissions JSON, status active/invited/suspended. One user, many businesses, different role in each. |
| `refresh_sessions` | hashed refresh tokens only, expiry, revoked_at, replaced_by (rotation), active_business_id |
| `email_verification_tokens` / `password_reset_tokens` | hashed one-time tokens, expiry, used_at |
| `audit_logs` | business_id, actor_user_id, action, entity_type/id, summary JSON, created_at |

## Finance
| Table | Purpose / key fields |
|---|---|
| `customers` | business_id, name, phone, email, address, is_active, created_by. Balances are calculated, never stored editable. |
| `invoices` | business_id, customer_id, document_id (nullable FK), invoice_number, issue/due dates, currency, subtotal/discount/tax/total, lifecycle draft/issued/void + issued_at/voided_at/void_reason. Payment status derived. |
| `invoice_items` | invoice_id, description, quantity, unit, unit_price, discount/tax amounts, line_total, sort_order |
| `payments` | business_id, customer_id, amount, date, method, reference, status recorded/reversed, idempotency_key UNIQUE per business |
| `payment_allocations` | business_id, payment_id, invoice_id, allocated_amount — one payment many invoices, one invoice many payments; sums validated transactionally |
| `expenses` | business_id, category, vendor, amount, date, payment_method, status recorded/scheduled/paid/void |

## Documents, agent, approvals
| Table | Purpose / key fields |
|---|---|
| `documents` | business_id, uploaded_by, original_name, private storage_key (never exposed), mime, size, sha256 checksum, status uploaded/queued/processing/needs_review/verified/rejected/failed |
| `document_extractions` | document_id, attempt_number, provider, raw_text, extracted_json per-field {value, confidence}, warnings, review_required |
| `agent_conversations` / `agent_messages` / `agent_runs` | business+user scoped chat, sources/tools metadata, intent, mode (grounded_fallback/llm), duration, error |
| `reminders` | customer/invoice, language en/ur/ur-roman, channel test/email/whatsapp, recipient, message, status draft/pending_approval/approved/rejected/sending/sent/failed, simulated flag, provider ref, idempotency_key |
| `approvals` | action_type send_reminder/record_payment, target, proposed_payload snapshot, status pending/approved/rejected/cancelled/executed/failed, requested/decided_by, expiry, execution_result, idempotency_key |
| `notification_outbox` | reminder_id, channel, recipient, payload, status queued/sent/failed, provider_ref, simulated, attempts, last_error |

## Rules enforced in code + tests
Allocations never exceed payment amount or invoice outstanding; payment +
allocations save atomically; idempotency keys stop retry duplicates; issued
invoices are never hard-deleted (controlled void/reverse retains history);
draft/void excluded from receivables; overdue = due_date before
business-local today AND outstanding > 0 (due today is not overdue).
