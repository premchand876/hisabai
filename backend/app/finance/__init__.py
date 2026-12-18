"""Deterministic Decimal finance engine. Pure functions — the LLM is never
the authority for arithmetic. Draft/void invoices are excluded from
receivables. Overdue: due_date < business-local today AND outstanding > 0
(due today is NOT overdue)."""
from collections.abc import Iterable
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def business_today(timezone_name: str = "Asia/Karachi") -> date:
    try:
        tz = ZoneInfo(timezone_name)
    except Exception:
        tz = ZoneInfo("Asia/Karachi")
    return datetime.now(tz).date()


def calculate_line_total(quantity, unit_price, discount_amount=ZERO, tax_amount=ZERO) -> Decimal:
    return money(Decimal(quantity) * Decimal(unit_price)
                 - Decimal(discount_amount) + Decimal(tax_amount))


def calculate_invoice_total(items, discount_total=ZERO, tax_total=ZERO) -> dict:
    subtotal = ZERO
    item_discount = ZERO
    item_tax = ZERO
    for it in items:
        if isinstance(it, dict):
            get = lambda k, d=ZERO: it.get(k, d)  # noqa: E731
        else:
            get = lambda k, d=ZERO: getattr(it, k, d)  # noqa: E731
        subtotal += money(Decimal(get("quantity")) * Decimal(get("unit_price")))
        item_discount += Decimal(get("discount_amount") or ZERO)
        item_tax += Decimal(get("tax_amount") or ZERO)
    discount = money(item_discount + Decimal(discount_total))
    tax = money(item_tax + Decimal(tax_total))
    return {"subtotal": money(subtotal), "discount_total": discount,
            "tax_total": tax, "total": money(subtotal - discount + tax)}


def allocated_amount(invoice) -> Decimal:
    """Sum of allocations from recorded (non-reversed) payments only."""
    total = ZERO
    for alloc in getattr(invoice, "allocations", []) or []:
        payment = getattr(alloc, "payment", None)
        if payment is not None and getattr(payment, "status", "recorded") != "recorded":
            continue
        total += Decimal(alloc.allocated_amount)
    return money(total)


def invoice_outstanding(invoice, allocated: Decimal | None = None) -> Decimal:
    if allocated is None:
        allocated = allocated_amount(invoice)
    return money(Decimal(invoice.total) - allocated)


def is_overdue(invoice, today: date, allocated: Decimal | None = None) -> bool:
    return (invoice.lifecycle == "issued" and invoice.due_date < today
            and invoice_outstanding(invoice, allocated) > 0)


def derive_invoice_status(invoice, today: date,
                          allocated: Decimal | None = None) -> dict:
    if allocated is None:
        allocated = allocated_amount(invoice)
    outstanding = invoice_outstanding(invoice, allocated)
    if invoice.lifecycle == "draft":
        return {"status": "draft", "payment_status": "unpaid", "is_overdue": False,
                "allocated_amount": money(allocated), "outstanding_amount": outstanding}
    if invoice.lifecycle == "void":
        return {"status": "void", "payment_status": "void", "is_overdue": False,
                "allocated_amount": money(allocated), "outstanding_amount": ZERO}
    if outstanding <= 0:
        payment_status = "paid"
    elif allocated > 0:
        payment_status = "partially_paid"
    else:
        payment_status = "unpaid"
    overdue = invoice.due_date < today and outstanding > 0
    return {"status": "overdue" if overdue else payment_status,
            "payment_status": payment_status, "is_overdue": overdue,
            "allocated_amount": money(allocated),
            "outstanding_amount": max(outstanding, ZERO)}


def get_customer_balance(invoices: Iterable, today: date) -> dict:
    """Only issued (active receivable) invoices count."""
    billed = collected = outstanding = overdue = ZERO
    for inv in invoices:
        if inv.lifecycle != "issued":
            continue
        alloc = allocated_amount(inv)
        out = max(invoice_outstanding(inv, alloc), ZERO)
        billed += Decimal(inv.total)
        collected += alloc
        outstanding += out
        if inv.due_date < today:
            overdue += out
    return {"total_billed": money(billed), "total_collected": money(collected),
            "outstanding_balance": money(outstanding), "overdue_amount": money(overdue)}


def get_overdue_invoices(invoices: Iterable, today: date) -> list:
    rows = []
    for inv in invoices:
        if is_overdue(inv, today):
            rows.append({"invoice": inv,
                         "outstanding_amount": invoice_outstanding(inv),
                         "days_overdue": (today - inv.due_date).days})
    return sorted(rows, key=lambda r: r["invoice"].due_date)


def monthly_collections(payments: Iterable, year: int, month: int) -> Decimal:
    return money(sum((Decimal(p.amount) for p in payments
                      if p.status == "recorded"
                      and p.payment_date.year == year
                      and p.payment_date.month == month), ZERO))


def monthly_expenses(expenses: Iterable, year: int, month: int) -> dict:
    rows = [e for e in expenses if e.status in ("recorded", "paid")
            and e.expense_date.year == year and e.expense_date.month == month]
    by_category: dict[str, Decimal] = {}
    for e in rows:
        by_category[e.category] = by_category.get(e.category, ZERO) + Decimal(e.amount)
    return {"total": money(sum(by_category.values(), ZERO)),
            "count": len(rows),
            "by_category": {k: money(v) for k, v in sorted(by_category.items())}}


# ---------------- Phase 4: dashboard / financial intelligence ----------------
# Definitions follow SRS §6.4 exactly. Period metrics use the requested
# period; outstanding/overdue are all-time active-receivable balances and are
# labelled as such by the API. Forecasts are estimates (§6.5): with no known
# opening balance the projection is projected NET MOVEMENT, never a claimed
# total cash balance.
from calendar import monthrange
from datetime import timedelta


def month_bounds(today: date) -> tuple[date, date]:
    return (date(today.year, today.month, 1),
            date(today.year, today.month, monthrange(today.year, today.month)[1]))


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, total % 12 + 1


def finance_summary(invoices, payments, expenses, today: date,
                    date_from: date, date_to: date) -> dict:
    invoices, payments, expenses = list(invoices), list(payments), list(expenses)
    total_invoiced = money(sum(
        (Decimal(i.total) for i in invoices
         if i.lifecycle == "issued" and date_from <= i.issue_date <= date_to), ZERO))
    payments_collected = money(sum(
        (Decimal(p.amount) for p in payments
         if p.status == "recorded" and date_from <= p.payment_date <= date_to), ZERO))
    outstanding = overdue = expected = ZERO
    for inv in invoices:
        if inv.lifecycle != "issued":
            continue
        out = max(invoice_outstanding(inv), ZERO)
        outstanding += out
        if inv.due_date < today:
            overdue += out
        elif today <= inv.due_date <= today + timedelta(days=30):
            expected += out
    recorded_expenses = money(sum(
        (Decimal(e.amount) for e in expenses
         if e.status in ("recorded", "paid")
         and date_from <= e.expense_date <= date_to), ZERO))
    return {
        "total_invoiced": total_invoiced,
        "payments_collected": payments_collected,
        "outstanding_receivables": money(outstanding),
        "overdue_amount": money(overdue),
        "expected_collections": money(expected),
        "recorded_expenses": recorded_expenses,
        "net_collected_minus_expenses": money(payments_collected - recorded_expenses),
    }


def collections_series(invoices, payments, expenses, today: date,
                       months: int = 6) -> list[dict]:
    """Monthly invoiced (issued, by issue_date) vs collected (recorded, by
    payment_date) vs recorded expenses, oldest month first, ending with the
    current month."""
    invoices, payments, expenses = list(invoices), list(payments), list(expenses)
    rows = []
    for delta in range(-(months - 1), 1):
        year, month = _add_months(today.year, today.month, delta)
        invoiced = money(sum(
            (Decimal(i.total) for i in invoices
             if i.lifecycle == "issued" and i.issue_date.year == year
             and i.issue_date.month == month), ZERO))
        collected = monthly_collections(payments, year, month)
        exp = monthly_expenses(expenses, year, month)["total"]
        rows.append({"month": f"{year:04d}-{month:02d}", "year": year,
                     "month_number": month, "invoiced": invoiced,
                     "collected": collected, "expenses": exp})
    return rows


def customer_outstanding(customers, invoices, today: date) -> list[dict]:
    by_customer: dict = {}
    for inv in invoices:
        by_customer.setdefault(inv.customer_id, []).append(inv)
    rows = []
    for cust in customers:
        bal = get_customer_balance(by_customer.get(cust.id, []), today)
        rows.append({"customer_id": cust.id, "customer_name": cust.name,
                     "is_active": cust.is_active, **bal})
    return sorted(rows, key=lambda r: (-r["outstanding_balance"],
                                       r["customer_name"].lower()))


def recent_activity(invoices, payments, expenses, today: date,
                    limit: int = 10) -> list[dict]:
    items = []
    for inv in invoices:
        derived = derive_invoice_status(inv, today)
        items.append({
            "type": "invoice", "id": inv.id, "date": inv.issue_date,
            "created_at": inv.created_at, "amount": money(inv.total),
            "status": derived["status"],
            "title": f"Invoice {inv.invoice_number}",
            "subtitle": inv.customer.name if getattr(inv, "customer", None) else "",
            "customer_id": inv.customer_id, "invoice_id": inv.id,
            "outstanding_amount": derived["outstanding_amount"]})
    for p in payments:
        items.append({
            "type": "payment", "id": p.id, "date": p.payment_date,
            "created_at": p.created_at, "amount": money(p.amount),
            "status": p.status, "title": "Payment received",
            "subtitle": p.customer.name if getattr(p, "customer", None) else "",
            "customer_id": p.customer_id, "invoice_id": None,
            "outstanding_amount": None})
    for e in expenses:
        items.append({
            "type": "expense", "id": e.id, "date": e.expense_date,
            "created_at": e.created_at, "amount": money(e.amount),
            "status": e.status, "title": f"Expense · {e.category}",
            "subtitle": e.vendor or e.description or "",
            "customer_id": None, "invoice_id": None,
            "outstanding_amount": None})
    items = [r for r in items if r["date"] <= today]  # future-dated = not recent
    items.sort(key=lambda r: (r["date"], r["created_at"], str(r["id"])),
               reverse=True)
    return items[:limit]


def cash_flow_projection(invoices, expenses, today: date, days: int) -> dict:
    """Deterministic estimate. Inflows: outstanding on issued invoices,
    assumed collected in full on the due date; already-overdue balances are
    assumed collectible in the first bucket. Outflows: scheduled expenses
    (past-due scheduled ones land in the first bucket) and recorded expenses
    dated in the future. No opening balance is known, so the result is
    projected net movement only (SRS §6.5)."""
    invoices, expenses = list(invoices), list(expenses)
    end = today + timedelta(days=days - 1)
    if days <= 7:
        spans = [(today + timedelta(days=i), today + timedelta(days=i))
                 for i in range(days)]
    else:
        spans, start = [], today
        while start <= end:
            spans.append((start, min(start + timedelta(days=6), end)))
            start += timedelta(days=7)

    def bucket_index(when: date) -> int | None:
        if when < today:
            return 0
        if when > end:
            return None
        for idx, (lo, hi) in enumerate(spans):
            if lo <= when <= hi:
                return idx
        return None

    buckets = [{"date_from": lo, "date_to": hi, "expected_inflows": ZERO,
                "expected_outflows": ZERO} for lo, hi in spans]
    inflow_rows, outflow_rows = [], []
    for inv in invoices:
        if inv.lifecycle != "issued":
            continue
        out = max(invoice_outstanding(inv), ZERO)
        if out <= 0:
            continue
        idx = bucket_index(inv.due_date)
        if idx is None:
            continue
        buckets[idx]["expected_inflows"] += out
        inflow_rows.append({
            "invoice_id": inv.id, "invoice_number": inv.invoice_number,
            "customer_id": inv.customer_id,
            "customer_name": inv.customer.name if getattr(inv, "customer", None) else "",
            "due_date": inv.due_date, "outstanding_amount": out,
            "is_overdue": inv.due_date < today,
            "bucket_date_from": spans[idx][0]})
    for e in expenses:
        if e.status == "scheduled":
            idx = bucket_index(e.expense_date)
        elif e.status == "recorded" and e.expense_date > today:
            idx = bucket_index(e.expense_date)
        else:
            continue
        if idx is None:
            continue
        buckets[idx]["expected_outflows"] += Decimal(e.amount)
        outflow_rows.append({
            "expense_id": e.id, "category": e.category, "vendor": e.vendor,
            "expense_date": e.expense_date, "amount": money(e.amount),
            "status": e.status, "bucket_date_from": spans[idx][0]})

    cumulative = ZERO
    for b in buckets:
        b["expected_inflows"] = money(b["expected_inflows"])
        b["expected_outflows"] = money(b["expected_outflows"])
        b["net_movement"] = money(b["expected_inflows"] - b["expected_outflows"])
        cumulative += b["net_movement"]
        b["cumulative_net_movement"] = money(cumulative)
    total_in = money(sum((b["expected_inflows"] for b in buckets), ZERO))
    total_out = money(sum((b["expected_outflows"] for b in buckets), ZERO))
    inflow_rows.sort(key=lambda r: (r["due_date"], r["invoice_number"]))
    outflow_rows.sort(key=lambda r: (r["expense_date"], r["category"]))
    return {
        "days": days, "date_from": today, "date_to": end,
        "is_estimate": True,
        "label": "Projected net movement (estimate)",
        "opening_balance_known": False, "opening_balance": None,
        "buckets": buckets,
        "expected_inflows_total": total_in,
        "expected_outflows_total": total_out,
        "projected_net_movement": money(total_in - total_out),
        "expected_inflows": inflow_rows,
        "expected_outflows": outflow_rows,
        "assumptions": [
            "Estimate only — collections are not guaranteed.",
            "Outstanding invoice balances are assumed collected in full on their due date.",
            "Already-overdue balances are assumed collectible in the first period.",
            "Outflows are scheduled expenses plus recorded expenses dated in the future.",
            "Opening cash/bank balance is not recorded in HisabAI yet, so this is "
            "projected net movement, not a total cash balance.",
            "Draft and void invoices and fully paid invoices are excluded.",
        ],
        "data_coverage": {
            "invoices_considered": len(inflow_rows),
            "expenses_considered": len(outflow_rows),
            "opening_balance_recorded": False,
        },
    }
