"""12 typed agent tools. Trusted context (db, membership, user, business)
is injected by the backend — never taken from the LLM or the browser.
Every query is tenant-scoped to the active business; money is returned as
Decimal strings. Phase 7: write tools create persisted approval proposals;
nothing is recorded or sent until a human approves (send-time revalidation
in app.services.approvals)."""
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.permissions import Role, has_permission
from app.finance import (business_today, cash_flow_projection,
                         derive_invoice_status, finance_summary,
                         get_customer_balance as _balance,
                         get_overdue_invoices as _overdue, money,
                         monthly_expenses as _monthly_expenses, month_bounds)
from app.core.exceptions import AppError
from app.models import (Approval, Business, BusinessMembership, Customer,
                        Expense, Invoice, Payment, PaymentAllocation, Reminder, User)
from app.services import approvals as approval_svc
from app.services.reminder_text import REMINDER_TEMPLATES as _REMINDER_TEMPLATES
from app.services.reminder_text import fmt as _fmt
from app.services.reminder_text import render_reminder

MAX_TOOLS_PER_RUN = 3


@dataclass
class ToolContext:
    db: Session
    membership: BusinessMembership
    user: User
    business: Business

    @property
    def business_id(self):
        return self.membership.business_id

    @property
    def today(self) -> date:
        return business_today(self.business.timezone)

    @property
    def currency(self) -> str:
        return self.business.currency_code

    def can(self, permission: str) -> bool:
        return has_permission(Role(self.membership.role), permission,
                              list(self.membership.permissions or []))


def _s(v) -> str:
    return str(money(v))


def _blocked(tool: str, reason: str) -> dict:
    return {"tool": tool, "status": "blocked", "reason": reason,
            "sources": [], "proposed_actions": []}


def _invoices(ctx: ToolContext):
    return list(ctx.db.scalars(
        select(Invoice).where(Invoice.business_id == ctx.business_id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer))
        .order_by(Invoice.due_date)).all())


def _payments(ctx: ToolContext):
    return list(ctx.db.scalars(
        select(Payment).where(Payment.business_id == ctx.business_id)
        .options(selectinload(Payment.customer),
                 selectinload(Payment.allocations))
        .order_by(Payment.payment_date.desc())).all())


def _expenses(ctx: ToolContext):
    return list(ctx.db.scalars(
        select(Expense).where(Expense.business_id == ctx.business_id)
        .order_by(Expense.expense_date.desc())).all())


def _customer(ctx: ToolContext, customer_id) -> Customer | None:
    try:
        cid = uuid.UUID(str(customer_id))
    except (ValueError, TypeError):
        return None
    return ctx.db.scalar(select(Customer).where(
        Customer.id == cid, Customer.business_id == ctx.business_id))


def _invoice_row(ctx: ToolContext, inv: Invoice) -> dict:
    d = derive_invoice_status(inv, ctx.today)
    return {
        "invoice_id": str(inv.id), "invoice_number": inv.invoice_number,
        "customer_id": str(inv.customer_id),
        "customer_name": inv.customer.name if inv.customer else "",
        "issue_date": str(inv.issue_date), "due_date": str(inv.due_date),
        "total": _s(inv.total), "allocated_amount": _s(d["allocated_amount"]),
        "outstanding_amount": _s(d["outstanding_amount"]),
        "status": d["status"], "is_overdue": d["is_overdue"],
        "currency_code": inv.currency_code,
    }


def _sources_for_invoices(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        for src in ({"type": "customer", "id": r["customer_id"],
                     "name": r["customer_name"]},
                    {"type": "invoice", "id": r["invoice_id"],
                     "invoice_number": r["invoice_number"]}):
            key = (src["type"], src["id"])
            if key not in seen:
                seen.add(key)
                out.append(src)
    return out


# ---------------- read tools ----------------

def get_customer_invoices(ctx: ToolContext, customer_id=None, status=None) -> dict:
    cust = _customer(ctx, customer_id) if customer_id else None
    if customer_id and cust is None:
        return {"tool": "get_customer_invoices", "status": "not_found",
                "customer": None, "invoices": [], "sources": [],
                "proposed_actions": []}
    rows = [_invoice_row(ctx, i) for i in _invoices(ctx)
            if cust is None or i.customer_id == cust.id]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return {"tool": "get_customer_invoices", "status": "ok",
            "customer": ({"id": str(cust.id), "name": cust.name} if cust else None),
            "invoices": rows, "total": len(rows),
            "currency_code": ctx.currency,
            "sources": _sources_for_invoices(rows), "proposed_actions": []}


def get_customer_balance(ctx: ToolContext, customer_id=None) -> dict:
    cust = _customer(ctx, customer_id) if customer_id else None
    if cust is None:
        return {"tool": "get_customer_balance", "status": "not_found",
                "customer": None, "balance": None, "sources": [],
                "proposed_actions": []}
    invs = [i for i in _invoices(ctx) if i.customer_id == cust.id]
    bal = _balance(invs, ctx.today)
    return {"tool": "get_customer_balance", "status": "ok",
            "customer": {"id": str(cust.id), "name": cust.name},
            "balance": {k: _s(v) for k, v in bal.items()},
            "currency_code": ctx.currency,
            "sources": [{"type": "customer", "id": str(cust.id), "name": cust.name}],
            "proposed_actions": []}


def get_overdue_invoices(ctx: ToolContext) -> dict:
    rows = []
    for r in _overdue(_invoices(ctx), ctx.today):
        row = _invoice_row(ctx, r["invoice"])
        row["days_overdue"] = r["days_overdue"]
        rows.append(row)
    total = sum((Decimal(r["outstanding_amount"]) for r in rows), Decimal("0.00"))
    return {"tool": "get_overdue_invoices", "status": "ok", "invoices": rows,
            "total": len(rows), "total_outstanding": _s(total),
            "currency_code": ctx.currency, "as_of": str(ctx.today),
            "sources": _sources_for_invoices(rows), "proposed_actions": []}


def get_payment_history(ctx: ToolContext, customer_id=None, invoice_id=None) -> dict:
    cust = _customer(ctx, customer_id) if customer_id else None
    if customer_id and cust is None:
        return {"tool": "get_payment_history", "status": "not_found",
                "payments": [], "sources": [], "proposed_actions": []}
    rows = []
    for p in _payments(ctx):
        if cust is not None and p.customer_id != cust.id:
            continue
        allocs = [{"invoice_id": str(a.invoice_id),
                   "allocated_amount": _s(a.allocated_amount)}
                  for a in p.allocations]
        if invoice_id and str(invoice_id) not in {a["invoice_id"] for a in allocs}:
            continue
        rows.append({
            "payment_id": str(p.id), "customer_id": str(p.customer_id),
            "customer_name": p.customer.name if p.customer else "",
            "amount": _s(p.amount), "payment_date": str(p.payment_date),
            "method": p.method, "reference": p.reference, "status": p.status,
            "currency_code": p.currency_code, "allocations": allocs})
    sources = []
    seen = set()
    for r in rows:
        if r["customer_id"] not in seen:
            seen.add(r["customer_id"])
            sources.append({"type": "customer", "id": r["customer_id"],
                            "name": r["customer_name"]})
    return {"tool": "get_payment_history", "status": "ok", "payments": rows,
            "total": len(rows), "currency_code": ctx.currency,
            "sources": sources, "proposed_actions": []}


def calculate_monthly_revenue(ctx: ToolContext, year=None, month=None) -> dict:
    today = ctx.today
    year, month = int(year or today.year), int(month or today.month)
    invoiced = sum((Decimal(i.total) for i in _invoices(ctx)
                    if i.lifecycle == "issued" and i.issue_date.year == year
                    and i.issue_date.month == month), Decimal("0.00"))
    collected = sum((Decimal(p.amount) for p in _payments(ctx)
                     if p.status == "recorded" and p.payment_date.year == year
                     and p.payment_date.month == month), Decimal("0.00"))
    return {"tool": "calculate_monthly_revenue", "status": "ok",
            "year": year, "month": month,
            "invoiced_amount": _s(invoiced), "collected_amount": _s(collected),
            "currency_code": ctx.currency,
            "definitions": {
                "invoiced_amount": "Issued invoices in the month (not cash received)",
                "collected_amount": "Recorded payments received in the month (cash in)"},
            "sources": [], "proposed_actions": []}


def calculate_monthly_expenses(ctx: ToolContext, year=None, month=None) -> dict:
    today = ctx.today
    year, month = int(year or today.year), int(month or today.month)
    result = _monthly_expenses(_expenses(ctx), year, month)
    return {"tool": "calculate_monthly_expenses", "status": "ok",
            "year": year, "month": month, "total": _s(result["total"]),
            "count": result["count"],
            "by_category": {k: _s(v) for k, v in result["by_category"].items()},
            "currency_code": ctx.currency, "sources": [], "proposed_actions": []}


def analyze_cash_flow(ctx: ToolContext) -> dict:
    today = ctx.today
    start, end = month_bounds(today)
    summary = finance_summary(_invoices(ctx), _payments(ctx), _expenses(ctx),
                              today, start, end)
    return {"tool": "analyze_cash_flow", "status": "ok",
            "period": {"date_from": str(start), "date_to": str(end)},
            "summary": {k: _s(v) for k, v in summary.items()},
            "currency_code": ctx.currency,
            "definitions": {
                "payments_collected": "Cash actually received this month",
                "total_invoiced": "Invoiced this month — not cash received",
                "outstanding_receivables": "All active balances still owed",
                "expected_collections": "Expected within 30 days — not guaranteed"},
            "sources": [], "proposed_actions": []}


def forecast_cash_flow(ctx: ToolContext, days=30) -> dict:
    days = 7 if int(days or 30) <= 7 else 30
    proj = cash_flow_projection(_invoices(ctx), _expenses(ctx), ctx.today, days)
    return {"tool": "forecast_cash_flow", "status": "ok", "days": days,
            "is_estimate": True, "label": proj["label"],
            "expected_inflows_total": _s(proj["expected_inflows_total"]),
            "expected_outflows_total": _s(proj["expected_outflows_total"]),
            "projected_net_movement": _s(proj["projected_net_movement"]),
            "opening_balance_known": False, "opening_balance": None,
            "assumptions": proj["assumptions"],
            "currency_code": ctx.currency,
            "sources": _sources_for_invoices([
                {"customer_id": str(r["customer_id"]),
                 "customer_name": r["customer_name"],
                 "invoice_id": str(r["invoice_id"]),
                 "invoice_number": r["invoice_number"]}
                for r in proj["expected_inflows"]]),
            "proposed_actions": []}


# ---------------- proposal / write-gated tools ----------------

def generate_payment_reminder(ctx: ToolContext, invoice_id=None,
                              customer_id=None, language="en") -> dict:
    if not ctx.can("reminder:draft"):
        return _blocked("generate_payment_reminder",
                        "You do not have permission to draft reminders.")
    invs = _invoices(ctx)
    target = None
    if invoice_id:
        target = next((i for i in invs if str(i.id) == str(invoice_id)), None)
        if target is None:
            return {"tool": "generate_payment_reminder", "status": "not_found",
                    "sources": [], "proposed_actions": []}
    else:
        pool = [i for i in invs if i.lifecycle == "issued"
                and derive_invoice_status(i, ctx.today)["outstanding_amount"] > 0]
        if customer_id:
            pool = [i for i in pool if str(i.customer_id) == str(customer_id)]
        overdue = [i for i in pool if i.due_date < ctx.today]
        target = (overdue or pool or [None])[0]
    if target is None:
        return {"tool": "generate_payment_reminder", "status": "no_open_invoice",
                "sources": [], "proposed_actions": []}
    row = _invoice_row(ctx, target)
    lang = language if language in _REMINDER_TEMPLATES else "en"
    try:
        reminder, approval, _created = approval_svc.create_reminder_draft(
            ctx.db, ctx.membership, invoice_id=target.id, language=lang,
            channel="test", source="agent")
    except AppError as exc:
        return {"tool": "generate_payment_reminder", "status": "blocked",
                "reason": exc.message, "sources": [], "proposed_actions": []}
    text = reminder.message_text
    action = {
        "type": "send_payment_reminder", "status": "pending_approval",
        "requires_approval": True,
        "reminder_id": str(reminder.id), "approval_id": str(approval.id),
        "invoice_id": row["invoice_id"], "invoice_number": row["invoice_number"],
        "customer_id": row["customer_id"], "customer_name": row["customer_name"],
        "outstanding_amount": row["outstanding_amount"],
        "currency_code": row["currency_code"], "language": lang,
        "channel": reminder.channel, "recipient": reminder.recipient,
        "message_text": text, "simulated": True,
        "note": "Draft saved and pending approval — nothing has been sent. "
                "Approve it here or in Approvals; test-mode send is SIMULATED.",
    }
    return {"tool": "generate_payment_reminder", "status": "ok",
            "invoice": row, "draft_text": text, "language": lang,
            "reminder_id": str(reminder.id), "approval_id": str(approval.id),
            "sources": _sources_for_invoices([row]),
            "proposed_actions": [action]}


def record_payment(ctx: ToolContext, customer_id=None, amount=None,
                   confirmed=False) -> dict:
    """Creates a persisted record_payment approval (Phase 7). Nothing is
    recorded until a human approves it in Approvals."""
    if not ctx.can("payment:record"):
        return _blocked("record_payment",
                        "You do not have permission to record payments "
                        "(payment:record). Nothing was recorded.")
    cust = _customer(ctx, customer_id) if customer_id else None
    if cust is None:
        return {"tool": "record_payment", "status": "needs_customer",
                "sources": [], "proposed_actions": []}
    try:
        amt = money(Decimal(str(amount)))
    except (InvalidOperation, TypeError, ValueError):
        amt = Decimal("0.00")
    if amt <= 0:
        return {"tool": "record_payment", "status": "needs_amount",
                "customer": {"id": str(cust.id), "name": cust.name},
                "sources": [{"type": "customer", "id": str(cust.id),
                             "name": cust.name}], "proposed_actions": []}
    approval = approval_svc.create_record_payment_approval(
        ctx.db, ctx.membership, customer=cust, amount=amt,
        currency_code=ctx.currency, source="agent")
    action = {
        "type": "record_payment", "status": "pending_approval",
        "requires_approval": True, "approval_id": str(approval.id),
        "customer_id": str(cust.id), "customer_name": cust.name,
        "amount": _s(amt), "currency_code": ctx.currency,
        "note": "Proposal saved and pending approval — nothing was "
                "recorded yet. Approve it in Approvals to record it "
                "(allocated oldest open invoice first).",
    }
    return {"tool": "record_payment", "status": "proposed",
            "customer": {"id": str(cust.id), "name": cust.name},
            "amount": _s(amt), "currency_code": ctx.currency,
            "approval_id": str(approval.id),
            "sources": [{"type": "customer", "id": str(cust.id), "name": cust.name}],
            "proposed_actions": [action]}


def send_payment_reminder(ctx: ToolContext, invoice_id=None,
                          customer_id=None, approval_id=None,
                          reminder_id=None) -> dict:
    """Execute a send ONLY with a valid approved approval. Without one,
    blocked — the LLM/user saying "send" is never approval."""
    approval = None
    if approval_id:
        try:
            approval = ctx.db.scalar(select(Approval).where(
                Approval.id == uuid.UUID(str(approval_id)),
                Approval.business_id == ctx.business_id,
                Approval.action_type == "send_reminder"))
        except (ValueError, TypeError):
            approval = None
    elif reminder_id:
        try:
            r = ctx.db.scalar(select(Reminder).where(
                Reminder.id == uuid.UUID(str(reminder_id)),
                Reminder.business_id == ctx.business_id))
        except (ValueError, TypeError):
            r = None
        approval = approval_svc.approval_for_reminder(ctx.db, r) if r else None
    if approval is None:
        return _blocked(
            "send_payment_reminder",
            "Reminders cannot be sent without an approved approval record. "
            "Draft one first, then approve it in Approvals. "
            "Nothing was sent.")
    if approval.status == "executed":
        result = approval.execution_result or {}
        return {"tool": "send_payment_reminder", "status": "already_sent",
                "approval_id": str(approval.id),
                "reminder_id": str(approval.target_id),
                "simulated": bool(result.get("simulated")),
                "provider_message_id": result.get("provider_message_id"),
                "sources": [], "proposed_actions": []}
    if approval.status != "approved":
        return _blocked(
            "send_payment_reminder",
            f"Approval is '{approval.status}', not approved. "
            "Nothing was sent.")
    try:
        reminder = approval_svc.send_reminder(ctx.db, ctx.membership,
                                              approval.target_id)
    except AppError as exc:
        return _blocked("send_payment_reminder", exc.message)
    return {"tool": "send_payment_reminder", "status": "sent",
            "approval_id": str(approval.id),
            "reminder_id": str(reminder.id),
            "simulated": reminder.simulated,
            "provider": reminder.provider,
            "provider_message_id": reminder.provider_message_id,
            "sources": [], "proposed_actions": []}


def generate_financial_report(ctx: ToolContext) -> dict:
    today = ctx.today
    start, end = month_bounds(today)
    summary = finance_summary(_invoices(ctx), _payments(ctx), _expenses(ctx),
                              today, start, end)
    overdue = get_overdue_invoices(ctx)
    return {"tool": "generate_financial_report", "status": "ok",
            "report_type": "monthly_financial_summary",
            "period": {"date_from": str(start), "date_to": str(end)},
            "summary": {k: _s(v) for k, v in summary.items()},
            "overdue_count": overdue["total"],
            "overdue_total": overdue["total_outstanding"],
            "currency_code": ctx.currency,
            "note": "Report data summary from verified records. "
                    "PDF/Excel export arrives in Phase 8.",
            "sources": overdue["sources"], "proposed_actions": []}


TOOLS = {
    "get_customer_invoices": get_customer_invoices,
    "get_customer_balance": get_customer_balance,
    "get_overdue_invoices": get_overdue_invoices,
    "get_payment_history": get_payment_history,
    "calculate_monthly_revenue": calculate_monthly_revenue,
    "calculate_monthly_expenses": calculate_monthly_expenses,
    "analyze_cash_flow": analyze_cash_flow,
    "forecast_cash_flow": forecast_cash_flow,
    "generate_payment_reminder": generate_payment_reminder,
    "record_payment": record_payment,
    "send_payment_reminder": send_payment_reminder,
    "generate_financial_report": generate_financial_report,
}
