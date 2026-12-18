"""Phase 4 dashboard / financial-intelligence API.

Every query is scoped to the active business from the verified membership.
All arithmetic lives in app.finance (Decimal, SRS §6.4 definitions); routers
only load tenant-scoped records and serialize. Money is returned as strings
so Decimal precision survives JSON exactly.
"""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.v1.deps import DbSession, require_permission
from app.core.exceptions import AppError
from app.finance import (business_today, cash_flow_projection,
                         collections_series, customer_outstanding,
                         finance_summary, get_overdue_invoices, money,
                         month_bounds, recent_activity)
from app.models import (Business, Customer, Expense, Invoice, Payment,
                        PaymentAllocation)

router = APIRouter(prefix="/finance", tags=["finance"])


def _s(value) -> str:
    return str(money(value))


def _load(db, m):
    business = db.get(Business, m.business_id)
    today = business_today(business.timezone)
    invoices = db.scalars(
        select(Invoice).where(Invoice.business_id == m.business_id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer))).all()
    payments = db.scalars(
        select(Payment).where(Payment.business_id == m.business_id)
        .options(selectinload(Payment.customer))).all()
    expenses = db.scalars(
        select(Expense).where(Expense.business_id == m.business_id)).all()
    customers = db.scalars(
        select(Customer).where(Customer.business_id == m.business_id)).all()
    return business, today, invoices, payments, expenses, customers


@router.get("/summary")
def summary(db: DbSession, m=Depends(require_permission("report:read")),
            date_from: date | None = None, date_to: date | None = None):
    business, today, invoices, payments, expenses, _ = _load(db, m)
    default_from, default_to = month_bounds(today)
    date_from = date_from or default_from
    date_to = date_to or default_to
    if date_from > date_to:
        raise AppError("VALIDATION_ERROR", "date_from must be on or before date_to", 400)
    result = finance_summary(invoices, payments, expenses, today, date_from, date_to)
    return {
        **{k: _s(v) for k, v in result.items()},
        "currency_code": business.currency_code,
        "timezone": business.timezone,
        "period": {"date_from": str(date_from), "date_to": str(date_to)},
        "as_of": str(today),
        "definitions": {
            "total_invoiced": "Issued invoices in the period (draft/void excluded)",
            "payments_collected": "Recorded payments received in the period",
            "outstanding_receivables": "All active issued balances (not period-limited)",
            "overdue_amount": "Outstanding on invoices past due date",
            "expected_collections": "Outstanding due within the next 30 days — expected, not cash received",
            "recorded_expenses": "Recorded/paid expenses in the period",
        },
    }


@router.get("/overdue")
def overdue(db: DbSession, m=Depends(require_permission("report:read"))):
    business, today, invoices, _, _, _ = _load(db, m)
    rows = get_overdue_invoices(invoices, today)
    items = [{
        "invoice_id": str(r["invoice"].id),
        "invoice_number": r["invoice"].invoice_number,
        "customer_id": str(r["invoice"].customer_id),
        "customer_name": r["invoice"].customer.name,
        "issue_date": str(r["invoice"].issue_date),
        "due_date": str(r["invoice"].due_date),
        "days_overdue": r["days_overdue"],
        "total": _s(r["invoice"].total),
        "outstanding_amount": _s(r["outstanding_amount"]),
        "currency_code": r["invoice"].currency_code,
    } for r in rows]
    return {
        "items": items, "total": len(items),
        "total_outstanding": _s(sum((Decimal(i["outstanding_amount"]) for i in items),
                                     Decimal("0.00"))),
        "currency_code": business.currency_code, "as_of": str(today),
    }


@router.get("/collections")
def collections(db: DbSession, m=Depends(require_permission("report:read")),
                months: int = Query(6, ge=1, le=24)):
    business, today, invoices, payments, expenses, _ = _load(db, m)
    series = collections_series(invoices, payments, expenses, today, months)
    return {
        "items": [{**{k: (_s(v) if isinstance(v, Decimal) else v)
                      for k, v in row.items()}} for row in series],
        "months": months, "currency_code": business.currency_code,
        "as_of": str(today),
    }


@router.get("/customer-outstanding")
def customer_outstanding_endpoint(db: DbSession,
                                  m=Depends(require_permission("report:read"))):
    business, today, invoices, _, _, customers = _load(db, m)
    rows = customer_outstanding(customers, invoices, today)
    items = [{
        "customer_id": str(r["customer_id"]),
        "customer_name": r["customer_name"], "is_active": r["is_active"],
        "total_billed": _s(r["total_billed"]),
        "total_collected": _s(r["total_collected"]),
        "outstanding_balance": _s(r["outstanding_balance"]),
        "overdue_amount": _s(r["overdue_amount"]),
    } for r in rows]
    return {
        "items": items, "total": len(items),
        "totals": {
            "total_billed": _s(sum((Decimal(i["total_billed"]) for i in items), Decimal("0.00"))),
            "total_collected": _s(sum((Decimal(i["total_collected"]) for i in items), Decimal("0.00"))),
            "outstanding_balance": _s(sum((Decimal(i["outstanding_balance"]) for i in items), Decimal("0.00"))),
            "overdue_amount": _s(sum((Decimal(i["overdue_amount"]) for i in items), Decimal("0.00"))),
        },
        "currency_code": business.currency_code, "as_of": str(today),
    }


@router.get("/recent-activity")
def recent(db: DbSession, m=Depends(require_permission("report:read")),
           limit: int = Query(10, ge=1, le=50)):
    business, today, invoices, payments, expenses, _ = _load(db, m)
    rows = recent_activity(invoices, payments, expenses, today, limit)
    return {
        "items": [{
            "type": r["type"], "id": str(r["id"]), "date": str(r["date"]),
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "amount": _s(r["amount"]), "status": r["status"],
            "title": r["title"], "subtitle": r["subtitle"],
            "customer_id": str(r["customer_id"]) if r["customer_id"] else None,
            "invoice_id": str(r["invoice_id"]) if r["invoice_id"] else None,
            "outstanding_amount": (_s(r["outstanding_amount"])
                                   if r["outstanding_amount"] is not None else None),
        } for r in rows],
        "currency_code": business.currency_code, "as_of": str(today),
    }


@router.get("/cash-flow")
def cash_flow(db: DbSession, m=Depends(require_permission("report:read")),
              days: int = Query(30)):
    if days not in (7, 30):
        raise AppError("VALIDATION_ERROR", "days must be 7 or 30", 400)
    business, today, invoices, _, expenses, _ = _load(db, m)
    proj = cash_flow_projection(invoices, expenses, today, days)
    return {
        "days": proj["days"], "date_from": str(proj["date_from"]),
        "date_to": str(proj["date_to"]), "is_estimate": True,
        "label": proj["label"],
        "opening_balance_known": False, "opening_balance": None,
        "currency_code": business.currency_code, "as_of": str(today),
        "buckets": [{
            "date_from": str(b["date_from"]), "date_to": str(b["date_to"]),
            "expected_inflows": _s(b["expected_inflows"]),
            "expected_outflows": _s(b["expected_outflows"]),
            "net_movement": _s(b["net_movement"]),
            "cumulative_net_movement": _s(b["cumulative_net_movement"]),
        } for b in proj["buckets"]],
        "expected_inflows_total": _s(proj["expected_inflows_total"]),
        "expected_outflows_total": _s(proj["expected_outflows_total"]),
        "projected_net_movement": _s(proj["projected_net_movement"]),
        "expected_inflows": [{
            "invoice_id": str(r["invoice_id"]),
            "invoice_number": r["invoice_number"],
            "customer_id": str(r["customer_id"]),
            "customer_name": r["customer_name"],
            "due_date": str(r["due_date"]),
            "outstanding_amount": _s(r["outstanding_amount"]),
            "is_overdue": r["is_overdue"],
            "bucket_date_from": str(r["bucket_date_from"]),
        } for r in proj["expected_inflows"]],
        "expected_outflows": [{
            "expense_id": str(r["expense_id"]), "category": r["category"],
            "vendor": r["vendor"], "expense_date": str(r["expense_date"]),
            "amount": _s(r["amount"]), "status": r["status"],
            "bucket_date_from": str(r["bucket_date_from"]),
        } for r in proj["expected_outflows"]],
        "assumptions": proj["assumptions"],
        "data_coverage": proj["data_coverage"],
    }
