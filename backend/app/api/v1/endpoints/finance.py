"""Phase 3 core finance API. Every query is scoped to the active business
from the verified membership; cross-tenant ids return 404 (no leak).
Invoice totals are computed server-side; client totals are never trusted."""
import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.v1.deps import DbSession, require_permission
from app.core.exceptions import AppError
from app.finance import (business_today, calculate_invoice_total,
                         calculate_line_total, derive_invoice_status,
                         get_customer_balance, money, monthly_expenses)
from app.models import (Business, BusinessMembership, Customer, Expense,
                        Invoice, InvoiceItem, Payment, PaymentAllocation)
from app.models.base import utcnow
from app.schemas.finance import (AllocationsCreate, BalanceOut, CustomerCreate,
                                 CustomerOut, CustomerUpdate, ExpenseCreate,
                                 ExpenseOut, ExpenseUpdate, InvoiceCreate,
                                 InvoiceOut, InvoiceUpdate, PaymentCreate,
                                 PaymentOut, ReasonIn)
from app.services.audit import audit

customers_router = APIRouter(prefix="/customers", tags=["customers"])
invoices_router = APIRouter(prefix="/invoices", tags=["invoices"])
payments_router = APIRouter(prefix="/payments", tags=["payments"])
expenses_router = APIRouter(prefix="/expenses", tags=["expenses"])

ZERO = Decimal("0.00")


def _not_found(what="Record"):
    return AppError("NOT_FOUND", f"{what} not found", 404)


def _business(db: Session, m: BusinessMembership) -> Business:
    return db.get(Business, m.business_id)


def _today(db, m):
    return business_today(_business(db, m).timezone)


def _page(items, total, limit, offset):
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _get_customer(db, m, cid) -> Customer:
    c = db.scalar(select(Customer).where(Customer.id == cid,
                                         Customer.business_id == m.business_id))
    if c is None:
        raise _not_found("Customer")
    return c


def _get_invoice(db, m, iid) -> Invoice:
    inv = db.scalar(select(Invoice).where(Invoice.id == iid,
                                          Invoice.business_id == m.business_id)
                    .options(selectinload(Invoice.items),
                             selectinload(Invoice.allocations)
                             .selectinload(PaymentAllocation.payment),
                             selectinload(Invoice.customer)))
    if inv is None:
        raise _not_found("Invoice")
    return inv


def _get_payment(db, m, pid) -> Payment:
    p = db.scalar(select(Payment).where(Payment.id == pid,
                                        Payment.business_id == m.business_id)
                  .options(selectinload(Payment.allocations)
                           .selectinload(PaymentAllocation.invoice),
                           selectinload(Payment.customer)))
    if p is None:
        raise _not_found("Payment")
    return p


def _balance(db, m, customer) -> BalanceOut:
    invoices = db.scalars(select(Invoice).where(
        Invoice.business_id == m.business_id, Invoice.customer_id == customer.id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment))).all()
    bal = get_customer_balance(invoices, _today(db, m))
    return BalanceOut(**bal, currency_code=_business(db, m).currency_code)


def _customer_out(db, m, c, with_balance=True) -> CustomerOut:
    out = CustomerOut.model_validate(c)
    if with_balance:
        out.balance = _balance(db, m, c)
    return out


def _invoice_out(db, m, inv) -> InvoiceOut:
    derived = derive_invoice_status(inv, _today(db, m))
    return InvoiceOut(
        id=inv.id, business_id=inv.business_id, customer_id=inv.customer_id,
        customer_name=inv.customer.name, document_id=inv.document_id,
        invoice_number=inv.invoice_number,
        issue_date=inv.issue_date, due_date=inv.due_date,
        currency_code=inv.currency_code, subtotal=inv.subtotal,
        discount_total=inv.discount_total, tax_total=inv.tax_total,
        total=inv.total, lifecycle=inv.lifecycle, notes=inv.notes,
        issued_at=inv.issued_at, voided_at=inv.voided_at,
        void_reason=inv.void_reason, items=inv.items,
        created_at=inv.created_at, updated_at=inv.updated_at, **derived)


def _payment_out(p: Payment) -> PaymentOut:
    allocated = money(sum((a.allocated_amount for a in p.allocations), ZERO)) \
        if p.status == "recorded" else ZERO
    return PaymentOut(
        id=p.id, business_id=p.business_id, customer_id=p.customer_id,
        customer_name=p.customer.name, amount=p.amount,
        currency_code=p.currency_code, payment_date=p.payment_date,
        method=p.method, reference=p.reference, notes=p.notes, status=p.status,
        allocated_amount=allocated,
        unallocated_amount=money(p.amount - allocated) if p.status == "recorded" else ZERO,
        allocations=[{"id": a.id, "invoice_id": a.invoice_id,
                      "invoice_number": a.invoice.invoice_number,
                      "allocated_amount": a.allocated_amount}
                     for a in p.allocations],
        reversed_at=p.reversed_at, reverse_reason=p.reverse_reason,
        created_at=p.created_at)


# ---------------- Customers ----------------
@customers_router.get("")
def list_customers(db: DbSession,
                   m=Depends(require_permission("customer:read")),
                   search: str | None = None, is_active: bool | None = None,
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    q = select(Customer).where(Customer.business_id == m.business_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Customer.name.ilike(like), Customer.phone.ilike(like),
                        Customer.email.ilike(like)))
    if is_active is not None:
        q = q.where(Customer.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Customer.name).limit(limit).offset(offset)).all()
    return _page([_customer_out(db, m, c) for c in rows], total, limit, offset)


@customers_router.post("", status_code=201)
def create_customer(body: CustomerCreate, db: DbSession,
                    m=Depends(require_permission("customer:write"))):
    c = Customer(business_id=m.business_id, created_by=m.user_id, **body.model_dump())
    db.add(c); db.flush()
    audit(db, action="customer.create", entity_type="customer", entity_id=c.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"name": c.name})
    db.commit(); db.refresh(c)
    return _customer_out(db, m, c)


@customers_router.get("/{customer_id}")
def get_customer(customer_id: uuid.UUID, db: DbSession,
                 m=Depends(require_permission("customer:read"))):
    return _customer_out(db, m, _get_customer(db, m, customer_id))


@customers_router.patch("/{customer_id}")
def update_customer(customer_id: uuid.UUID, body: CustomerUpdate, db: DbSession,
                    m=Depends(require_permission("customer:write"))):
    c = _get_customer(db, m, customer_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    audit(db, action="customer.update", entity_type="customer", entity_id=c.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit(); db.refresh(c)
    return _customer_out(db, m, c)


@customers_router.post("/{customer_id}/archive")
def archive_customer(customer_id: uuid.UUID, db: DbSession,
                     m=Depends(require_permission("customer:write"))):
    c = _get_customer(db, m, customer_id)
    c.is_active = False
    audit(db, action="customer.archive", entity_type="customer", entity_id=c.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit(); db.refresh(c)
    return _customer_out(db, m, c)


@customers_router.get("/{customer_id}/balance")
def customer_balance(customer_id: uuid.UUID, db: DbSession,
                     m=Depends(require_permission("customer:read"))):
    return _balance(db, m, _get_customer(db, m, customer_id))


@customers_router.get("/{customer_id}/invoices")
def customer_invoices(customer_id: uuid.UUID, db: DbSession,
                      m=Depends(require_permission("invoice:read")),
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    _get_customer(db, m, customer_id)
    q = select(Invoice).where(Invoice.business_id == m.business_id,
                              Invoice.customer_id == customer_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.options(selectinload(Invoice.items),
                                selectinload(Invoice.allocations)
                                .selectinload(PaymentAllocation.payment),
                                selectinload(Invoice.customer))
                      .order_by(Invoice.issue_date.desc()).limit(limit).offset(offset)).all()
    return _page([_invoice_out(db, m, i) for i in rows], total, limit, offset)


@customers_router.get("/{customer_id}/payments")
def customer_payments(customer_id: uuid.UUID, db: DbSession,
                      m=Depends(require_permission("payment:read")),
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    _get_customer(db, m, customer_id)
    q = select(Payment).where(Payment.business_id == m.business_id,
                              Payment.customer_id == customer_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.options(selectinload(Payment.allocations)
                                .selectinload(PaymentAllocation.invoice),
                                selectinload(Payment.customer))
                      .order_by(Payment.payment_date.desc()).limit(limit).offset(offset)).all()
    return _page([_payment_out(p) for p in rows], total, limit, offset)


# ---------------- Invoices ----------------
def _check_duplicate(db, m, customer_id, number, confirm, exclude_id=None):
    norm = number.strip().lower()
    rows = db.scalars(select(Invoice).where(
        Invoice.business_id == m.business_id,
        Invoice.customer_id == customer_id,
        func.lower(Invoice.invoice_number) == norm,
        Invoice.lifecycle != "void")).all()
    dup = next((r for r in rows if r.id != exclude_id), None)
    if dup is not None and not confirm:
        raise AppError("DUPLICATE_INVOICE",
                       f"Invoice {number} already exists for this customer. "
                       "Confirm to create another with the same number.", 409,
                       {"duplicate_invoice_id": str(dup.id),
                        "warning": "duplicate_invoice_number"})


def _apply_items(inv: Invoice, items, discount_total, tax_total):
    totals = calculate_invoice_total([i.model_dump() for i in items],
                                     discount_total, tax_total)
    if totals["total"] < 0:
        raise AppError("VALIDATION_ERROR", "Invoice total cannot be negative", 400)
    inv.subtotal = totals["subtotal"]
    inv.discount_total = totals["discount_total"]
    inv.tax_total = totals["tax_total"]
    inv.total = totals["total"]
    inv.items = [InvoiceItem(
        description=i.description, quantity=i.quantity, unit=i.unit,
        unit_price=i.unit_price, discount_amount=i.discount_amount,
        tax_amount=i.tax_amount, sort_order=n,
        line_total=calculate_line_total(i.quantity, i.unit_price,
                                        i.discount_amount, i.tax_amount))
        for n, i in enumerate(items)]


@invoices_router.get("")
def list_invoices(db: DbSession, m=Depends(require_permission("invoice:read")),
                  search: str | None = None, status: str | None = None,
                  customer_id: uuid.UUID | None = None,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    q = select(Invoice).where(Invoice.business_id == m.business_id)
    if customer_id:
        q = q.where(Invoice.customer_id == customer_id)
    if search:
        q = q.where(Invoice.invoice_number.ilike(f"%{search.strip()}%"))
    rows = db.scalars(q.options(selectinload(Invoice.items),
                                selectinload(Invoice.allocations)
                                .selectinload(PaymentAllocation.payment),
                                selectinload(Invoice.customer))
                      .order_by(Invoice.issue_date.desc(), Invoice.created_at.desc())).all()
    outs = [_invoice_out(db, m, i) for i in rows]
    if status:
        outs = [o for o in outs if o.status == status]
    return _page(outs[offset:offset + limit], len(outs), limit, offset)


@invoices_router.post("", status_code=201)
def create_invoice(body: InvoiceCreate, db: DbSession,
                   m=Depends(require_permission("invoice:write"))):
    customer = _get_customer(db, m, body.customer_id)
    if body.due_date < body.issue_date:
        raise AppError("VALIDATION_ERROR", "due_date cannot be before issue_date", 400)
    _check_duplicate(db, m, customer.id, body.invoice_number, body.confirm_duplicate)
    inv = Invoice(business_id=m.business_id, customer_id=customer.id,
                  invoice_number=body.invoice_number.strip(),
                  issue_date=body.issue_date, due_date=body.due_date,
                  currency_code=body.currency_code, notes=body.notes,
                  lifecycle=body.lifecycle, created_by=m.user_id,
                  subtotal=ZERO, total=ZERO,
                  issued_at=utcnow() if body.lifecycle == "issued" else None)
    _apply_items(inv, body.items, body.discount_total, body.tax_total)
    db.add(inv); db.flush()
    audit(db, action="invoice.create", entity_type="invoice", entity_id=inv.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"invoice_number": inv.invoice_number, "total": str(inv.total),
                   "lifecycle": inv.lifecycle})
    db.commit()
    return _invoice_out(db, m, _get_invoice(db, m, inv.id))


@invoices_router.get("/{invoice_id}")
def get_invoice(invoice_id: uuid.UUID, db: DbSession,
                m=Depends(require_permission("invoice:read"))):
    return _invoice_out(db, m, _get_invoice(db, m, invoice_id))


@invoices_router.patch("/{invoice_id}")
def update_invoice(invoice_id: uuid.UUID, body: InvoiceUpdate, db: DbSession,
                   m=Depends(require_permission("invoice:write"))):
    inv = _get_invoice(db, m, invoice_id)
    data = body.model_dump(exclude_unset=True)
    confirm = data.pop("confirm_duplicate", False)
    if inv.lifecycle == "void":
        raise AppError("CONFLICT", "Void invoices cannot be edited", 409)
    if inv.lifecycle == "issued":
        allowed = {"notes"}
        if set(data) - allowed:
            raise AppError("CONFLICT",
                           "Issued invoices can only have notes edited; "
                           "void and re-create to change amounts", 409)
    if "customer_id" in data and data["customer_id"]:
        _get_customer(db, m, data["customer_id"])
    new_number = data.get("invoice_number", inv.invoice_number)
    new_customer = data.get("customer_id") or inv.customer_id
    _check_duplicate(db, m, new_customer, new_number, confirm, exclude_id=inv.id)
    items = data.pop("items", None)
    discount = data.pop("discount_total", None)
    tax = data.pop("tax_total", None)
    for k, v in data.items():
        if v is not None:
            setattr(inv, k, v.strip() if k == "invoice_number" else v)
    if inv.due_date < inv.issue_date:
        db.rollback()
        raise AppError("VALIDATION_ERROR", "due_date cannot be before issue_date", 400)
    if items is not None or discount is not None or tax is not None:
        from app.schemas.finance import InvoiceItemIn
        item_objs = [InvoiceItemIn(**i) for i in items] if items is not None else [
            InvoiceItemIn(description=i.description, quantity=i.quantity,
                          unit=i.unit, unit_price=i.unit_price,
                          discount_amount=i.discount_amount,
                          tax_amount=i.tax_amount) for i in inv.items]
        # Existing discount/tax totals include item-level amounts; when only
        # items change, keep invoice-level part = stored - old item sums.
        old_item_discount = sum((i.discount_amount for i in inv.items), ZERO)
        old_item_tax = sum((i.tax_amount for i in inv.items), ZERO)
        _apply_items(inv, item_objs,
                     discount if discount is not None
                     else max(inv.discount_total - old_item_discount, ZERO),
                     tax if tax is not None
                     else max(inv.tax_total - old_item_tax, ZERO))
    audit(db, action="invoice.update", entity_type="invoice", entity_id=inv.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit()
    return _invoice_out(db, m, _get_invoice(db, m, inv.id))


@invoices_router.post("/{invoice_id}/issue")
def issue_invoice(invoice_id: uuid.UUID, db: DbSession,
                  m=Depends(require_permission("invoice:write"))):
    inv = _get_invoice(db, m, invoice_id)
    if inv.lifecycle != "draft":
        raise AppError("CONFLICT", f"Only draft invoices can be issued (now {inv.lifecycle})", 409)
    inv.lifecycle = "issued"
    inv.issued_at = utcnow()
    audit(db, action="invoice.issue", entity_type="invoice", entity_id=inv.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit()
    return _invoice_out(db, m, _get_invoice(db, m, inv.id))


@invoices_router.post("/{invoice_id}/void")
def void_invoice(invoice_id: uuid.UUID, body: ReasonIn, db: DbSession,
                 m=Depends(require_permission("invoice:write"))):
    inv = _get_invoice(db, m, invoice_id)
    if inv.lifecycle == "void":
        raise AppError("CONFLICT", "Invoice is already void", 409)
    inv.lifecycle = "void"
    inv.voided_at = utcnow()
    inv.void_reason = body.reason
    audit(db, action="invoice.void", entity_type="invoice", entity_id=inv.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"reason": body.reason})
    db.commit()
    return _invoice_out(db, m, _get_invoice(db, m, inv.id))


@invoices_router.get("/{invoice_id}/payments")
def invoice_payments(invoice_id: uuid.UUID, db: DbSession,
                     m=Depends(require_permission("payment:read"))):
    inv = _get_invoice(db, m, invoice_id)
    payment_ids = [a.payment_id for a in inv.allocations]
    if not payment_ids:
        return _page([], 0, 50, 0)
    rows = db.scalars(select(Payment).where(Payment.id.in_(payment_ids),
                                            Payment.business_id == m.business_id)
                      .options(selectinload(Payment.allocations)
                               .selectinload(PaymentAllocation.invoice),
                               selectinload(Payment.customer))
                      .order_by(Payment.payment_date.desc())).all()
    return _page([_payment_out(p) for p in rows], len(rows), 50, 0)


# ---------------- Payments ----------------
def _validate_allocations(db, m, customer, currency, allocations,
                          already_allocated=ZERO, payment_amount=None):
    total_new = money(sum((a.amount for a in allocations), ZERO))
    if payment_amount is not None and already_allocated + total_new > payment_amount:
        raise AppError("VALIDATION_ERROR",
                       "Allocations cannot exceed the payment amount", 400)
    seen: dict[uuid.UUID, Decimal] = {}
    invoices = {}
    for a in allocations:
        seen[a.invoice_id] = seen.get(a.invoice_id, ZERO) + a.amount
    for iid, amount in seen.items():
        inv = _get_invoice(db, m, iid)
        if inv.customer_id != customer.id:
            raise AppError("VALIDATION_ERROR",
                           "Allocation invoice belongs to a different customer", 400)
        if inv.currency_code != currency:
            raise AppError("VALIDATION_ERROR",
                           "Allocation invoice currency does not match payment", 400)
        if inv.lifecycle != "issued":
            raise AppError("VALIDATION_ERROR",
                           "Only issued invoices can receive payments", 400)
        outstanding = derive_invoice_status(inv, _today(db, m))["outstanding_amount"]
        if amount > outstanding:
            raise AppError("VALIDATION_ERROR",
                           f"Allocation exceeds outstanding balance of "
                           f"invoice {inv.invoice_number}", 400)
        invoices[iid] = inv
    return invoices


@payments_router.get("")
def list_payments(db: DbSession, m=Depends(require_permission("payment:read")),
                  customer_id: uuid.UUID | None = None, status: str | None = None,
                  method: str | None = None,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    q = select(Payment).where(Payment.business_id == m.business_id)
    if customer_id:
        q = q.where(Payment.customer_id == customer_id)
    if status:
        q = q.where(Payment.status == status)
    if method:
        q = q.where(Payment.method == method)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.options(selectinload(Payment.allocations)
                                .selectinload(PaymentAllocation.invoice),
                                selectinload(Payment.customer))
                      .order_by(Payment.payment_date.desc(), Payment.created_at.desc())
                      .limit(limit).offset(offset)).all()
    return _page([_payment_out(p) for p in rows], total, limit, offset)


@payments_router.post("", status_code=201)
def create_payment(body: PaymentCreate, db: DbSession, response: Response,
                   m=Depends(require_permission("payment:record")),
                   idempotency_key: str | None = Header(default=None,
                                                         alias="Idempotency-Key")):
    key = idempotency_key or body.idempotency_key
    if key:
        existing = db.scalar(select(Payment).where(
            Payment.business_id == m.business_id,
            Payment.idempotency_key == key)
            .options(selectinload(Payment.allocations)
                     .selectinload(PaymentAllocation.invoice),
                     selectinload(Payment.customer)))
        if existing is not None:
            response.status_code = 200  # retry: same payment, no duplicate
            return _payment_out(existing)
    customer = _get_customer(db, m, body.customer_id)
    _validate_allocations(db, m, customer, body.currency_code, body.allocations,
                          payment_amount=body.amount)
    payment = Payment(business_id=m.business_id, customer_id=customer.id,
                      amount=body.amount, currency_code=body.currency_code,
                      payment_date=body.payment_date, method=body.method,
                      reference=body.reference, notes=body.notes,
                      idempotency_key=key, created_by=m.user_id)
    payment.allocations = [PaymentAllocation(
        business_id=m.business_id, invoice_id=a.invoice_id,
        allocated_amount=a.amount, created_by=m.user_id)
        for a in body.allocations]
    db.add(payment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if key:
            existing = db.scalar(select(Payment).where(
                Payment.business_id == m.business_id,
                Payment.idempotency_key == key)
                .options(selectinload(Payment.allocations)
                         .selectinload(PaymentAllocation.invoice),
                         selectinload(Payment.customer)))
            if existing is not None:
                response.status_code = 200
                return _payment_out(existing)
        raise AppError("CONFLICT", "Payment could not be recorded", 409)
    audit(db, action="payment.create", entity_type="payment", entity_id=payment.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"amount": str(payment.amount),
                   "allocations": len(body.allocations)})
    db.commit()
    return _payment_out(_get_payment(db, m, payment.id))


@payments_router.get("/{payment_id}")
def get_payment(payment_id: uuid.UUID, db: DbSession,
                m=Depends(require_permission("payment:read"))):
    return _payment_out(_get_payment(db, m, payment_id))


@payments_router.post("/{payment_id}/allocations")
def add_allocations(payment_id: uuid.UUID, body: AllocationsCreate, db: DbSession,
                    m=Depends(require_permission("payment:record"))):
    payment = _get_payment(db, m, payment_id)
    if payment.status != "recorded":
        raise AppError("CONFLICT", "Reversed payments cannot be allocated", 409)
    customer = _get_customer(db, m, payment.customer_id)
    already = money(sum((a.allocated_amount for a in payment.allocations), ZERO))
    _validate_allocations(db, m, customer, payment.currency_code,
                          body.allocations, already_allocated=already,
                          payment_amount=payment.amount)
    for a in body.allocations:
        db.add(PaymentAllocation(business_id=m.business_id, payment_id=payment.id,
                                 invoice_id=a.invoice_id,
                                 allocated_amount=a.amount, created_by=m.user_id))
    audit(db, action="payment.allocate", entity_type="payment",
          entity_id=payment.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"allocations": len(body.allocations)})
    db.commit()
    return _payment_out(_get_payment(db, m, payment.id))


@payments_router.post("/{payment_id}/reverse")
def reverse_payment(payment_id: uuid.UUID, body: ReasonIn, db: DbSession,
                    m=Depends(require_permission("payment:record"))):
    payment = _get_payment(db, m, payment_id)
    if payment.status == "reversed":
        raise AppError("CONFLICT", "Payment is already reversed", 409)
    payment.status = "reversed"
    payment.reversed_at = utcnow()
    payment.reverse_reason = body.reason
    audit(db, action="payment.reverse", entity_type="payment",
          entity_id=payment.id, actor_user_id=m.user_id,
          business_id=m.business_id, summary={"reason": body.reason})
    db.commit()
    return _payment_out(_get_payment(db, m, payment.id))


# ---------------- Expenses ----------------
def _get_expense(db, m, eid) -> Expense:
    e = db.scalar(select(Expense).where(Expense.id == eid,
                                        Expense.business_id == m.business_id))
    if e is None:
        raise _not_found("Expense")
    return e


@expenses_router.get("")
def list_expenses(db: DbSession, m=Depends(require_permission("expense:read")),
                  search: str | None = None, category: str | None = None,
                  status: str | None = None,
                  date_from: date | None = None, date_to: date | None = None,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    q = select(Expense).where(Expense.business_id == m.business_id)
    if category:
        q = q.where(Expense.category == category)
    if status:
        q = q.where(Expense.status == status)
    if date_from:
        q = q.where(Expense.expense_date >= date_from)
    if date_to:
        q = q.where(Expense.expense_date <= date_to)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Expense.vendor.ilike(like), Expense.description.ilike(like),
                        Expense.category.ilike(like)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Expense.expense_date.desc())
                      .limit(limit).offset(offset)).all()
    return _page([ExpenseOut.model_validate(e) for e in rows], total, limit, offset)


@expenses_router.get("/summary/monthly")
def expense_monthly_summary(db: DbSession,
                            m=Depends(require_permission("expense:read")),
                            year: int | None = None, month: int | None = None):
    today = _today(db, m)
    year = year or today.year
    month = month or today.month
    if not 1 <= month <= 12:
        raise AppError("VALIDATION_ERROR", "month must be 1-12", 400)
    rows = db.scalars(select(Expense).where(
        Expense.business_id == m.business_id)).all()
    summary = monthly_expenses(rows, year, month)
    return {"year": year, "month": month,
            "currency_code": _business(db, m).currency_code, **summary}


@expenses_router.get("/categories")
def expense_categories(db: DbSession, m=Depends(require_permission("expense:read"))):
    rows = db.scalars(select(Expense.category).where(
        Expense.business_id == m.business_id).distinct()).all()
    defaults = ["Rent", "Utilities", "Transport", "Salaries", "Inventory",
                "Marketing", "Office", "Other"]
    return {"items": sorted(set(defaults) | set(rows))}


@expenses_router.post("", status_code=201)
def create_expense(body: ExpenseCreate, db: DbSession,
                   m=Depends(require_permission("expense:write"))):
    e = Expense(business_id=m.business_id, created_by=m.user_id, **body.model_dump())
    db.add(e); db.flush()
    audit(db, action="expense.create", entity_type="expense", entity_id=e.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"amount": str(e.amount), "category": e.category})
    db.commit(); db.refresh(e)
    return ExpenseOut.model_validate(e)


@expenses_router.get("/{expense_id}")
def get_expense(expense_id: uuid.UUID, db: DbSession,
                m=Depends(require_permission("expense:read"))):
    return ExpenseOut.model_validate(_get_expense(db, m, expense_id))


@expenses_router.patch("/{expense_id}")
def update_expense(expense_id: uuid.UUID, body: ExpenseUpdate, db: DbSession,
                   m=Depends(require_permission("expense:write"))):
    e = _get_expense(db, m, expense_id)
    if e.status == "void":
        raise AppError("CONFLICT", "Void expenses cannot be edited", 409)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(e, k, v)
    audit(db, action="expense.update", entity_type="expense", entity_id=e.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit(); db.refresh(e)
    return ExpenseOut.model_validate(e)


@expenses_router.post("/{expense_id}/void")
def void_expense(expense_id: uuid.UUID, body: ReasonIn, db: DbSession,
                 m=Depends(require_permission("expense:write"))):
    e = _get_expense(db, m, expense_id)
    if e.status == "void":
        raise AppError("CONFLICT", "Expense is already void", 409)
    e.status = "void"
    e.void_reason = body.reason
    audit(db, action="expense.void", entity_type="expense", entity_id=e.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"reason": body.reason})
    db.commit(); db.refresh(e)
    return ExpenseOut.model_validate(e)
