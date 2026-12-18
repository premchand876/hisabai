"""Explicit demo seed — NEVER auto-run. Fictional data only, labelled demo.

Usage (from backend/):  python -m app.seed_demo
Idempotent: re-running creates nothing new (natural keys + idempotency keys).
Dates are relative to today (Asia/Karachi) so overdue/dashboard always look
right. Demo login: demo@hisabai.local / DemoPass123! — CHANGE this password
before any real use; it is a public demo credential.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401  registers tables
from app.core.permissions import PERMISSIONS
from app.core.security import hash_password
from app.finance import business_today
from app.models import (Business, BusinessMembership, Customer, Expense, Invoice,
                        InvoiceItem, Payment, PaymentAllocation, User)
from app.models.base import utcnow
from app.services.approvals import create_reminder_draft

DEMO_EMAIL = "demo@hisabai.local"
DEMO_PASSWORD = "DemoPass123!"  # public demo credential — change before real use
D = Decimal


def _get_or_create(db, model, defaults=None, **keys):
    row = db.scalar(select(model).filter_by(**keys))
    if row is not None:
        return row, False
    row = model(**keys, **(defaults or {}))
    db.add(row)
    db.flush()
    return row, True


def _invoice(db, business, customer, user, today, *, number, issue_off, due_off,
             items, discount=D("0"), lifecycle="issued"):
    existing = db.scalar(select(Invoice).where(
        Invoice.business_id == business.id, Invoice.invoice_number == number))
    if existing is not None:
        return existing
    subtotal = sum((D(q) * D(p) for _, q, p in items), D("0"))
    inv = Invoice(
        business_id=business.id, customer_id=customer.id, invoice_number=number,
        issue_date=today + timedelta(days=issue_off),
        due_date=today + timedelta(days=due_off), currency_code="PKR",
        subtotal=subtotal, discount_total=discount, tax_total=D("0"),
        total=subtotal - discount, lifecycle=lifecycle,
        issued_at=utcnow() if lifecycle == "issued" else None,
        notes="Fictional demo data (seed).", created_by=user.id)
    db.add(inv)
    db.flush()
    for i, (desc, qty, price) in enumerate(items):
        db.add(InvoiceItem(invoice_id=inv.id, description=desc, quantity=D(qty),
                           unit_price=D(price), line_total=D(qty) * D(price),
                           sort_order=i))
    db.flush()
    return inv


def _payment(db, business, customer, user, today, *, key, amount, off, invoice):
    existing = db.scalar(select(Payment).where(
        Payment.business_id == business.id, Payment.idempotency_key == key))
    if existing is not None:
        return existing
    pay = Payment(business_id=business.id, customer_id=customer.id,
                  amount=D(amount), currency_code="PKR",
                  payment_date=today + timedelta(days=off),
                  method="bank_transfer", reference=f"DEMO-{key}",
                  status="recorded", idempotency_key=key, created_by=user.id)
    db.add(pay)
    db.flush()
    db.add(PaymentAllocation(business_id=business.id, payment_id=pay.id,
                             invoice_id=invoice.id, allocated_amount=D(amount),
                             created_by=user.id))
    db.flush()
    return pay


def _expense(db, business, user, today, *, marker, category, vendor, amount, off,
             status="recorded"):
    existing = db.scalar(select(Expense).where(
        Expense.business_id == business.id, Expense.description == marker))
    if existing is not None:
        return existing
    exp = Expense(business_id=business.id, category=category, vendor=vendor,
                  description=marker, amount=D(amount),
                  currency_code="PKR", expense_date=today + timedelta(days=off),
                  payment_method="bank_transfer", status=status,
                  created_by=user.id)
    db.add(exp)
    db.flush()
    return exp


def seed_demo(db: Session) -> dict:
    today = business_today("Asia/Karachi")
    user, _ = _get_or_create(
        db, User, email=DEMO_EMAIL,
        defaults={"password_hash": hash_password(DEMO_PASSWORD),
                  "full_name": "Demo Owner (fictional)",
                  "preferred_language": "ur-roman",
                  "email_verified_at": utcnow()})
    businesses = {}
    memberships = {}
    for name, btype in [("Ahmed Wholesale Traders", "wholesaler"),
                        ("Ahmed Retail Store", "retail")]:
        biz = db.scalar(select(Business).join(BusinessMembership).where(
            Business.name == name, BusinessMembership.user_id == user.id))
        if biz is None:
            biz = Business(name=name, business_type=btype, currency_code="PKR",
                           timezone="Asia/Karachi", preferred_language="ur-roman",
                           email=DEMO_EMAIL, phone="0300-0000000",
                           address="Fictional demo address, Karachi")
            db.add(biz)
            db.flush()
        membership, _ = _get_or_create(
            db, BusinessMembership, business_id=biz.id, user_id=user.id,
            defaults={"role": "owner", "permissions": list(PERMISSIONS), "status": "active"})
        if membership.role == "owner" and not membership.permissions:
            membership.permissions = list(PERMISSIONS)
        businesses[name] = biz
        memberships[name] = membership
    db.flush()

    wholesale = businesses["Ahmed Wholesale Traders"]
    customers = {}
    for name, phone in [("Bilal Stores", "0300-1111111"),
                        ("Chenab Mart", "0300-2222222"),
                        ("Madina Traders", "0300-3333333")]:
        cust, _ = _get_or_create(
            db, Customer, business_id=wholesale.id, name=name,
            defaults={"phone": phone, "notes": "Fictional demo customer.",
                      "created_by": user.id})
        customers[name] = cust

    inv1 = _invoice(db, wholesale, customers["Bilal Stores"], user, today,
                    number="DEMO-INV-001", issue_off=-40, due_off=-10,
                    items=[("Rice 25kg Bag", "10", "4500"),
                           ("Cooking Oil Carton", "5", "6000")], discount=D("5000"))
    inv2 = _invoice(db, wholesale, customers["Chenab Mart"], user, today,
                    number="DEMO-INV-002", issue_off=-25, due_off=-5,
                    items=[("Sugar 50kg Bag", "20", "2500")])
    inv3 = _invoice(db, wholesale, customers["Madina Traders"], user, today,
                    number="DEMO-INV-003", issue_off=-12, due_off=10,
                    items=[("Flour 20kg Bag", "15", "2000")])
    _invoice(db, wholesale, customers["Bilal Stores"], user, today,
             number="DEMO-INV-004", issue_off=-3, due_off=20,
             items=[("Tea Carton", "8", "1500")])
    _invoice(db, wholesale, customers["Chenab Mart"], user, today,
             number="DEMO-INV-005", issue_off=0, due_off=15,
             items=[("Soap Carton", "6", "1500")], lifecycle="draft")

    _payment(db, wholesale, customers["Bilal Stores"], user, today,
             key="demo-pay-1", amount="30000", off=-5, invoice=inv1)
    _payment(db, wholesale, customers["Madina Traders"], user, today,
             key="demo-pay-2", amount="30000", off=-2, invoice=inv3)

    _expense(db, wholesale, user, today, marker="demo-seed:rent", category="Rent",
             vendor="Demo Landlord", amount="25000", off=-8)
    _expense(db, wholesale, user, today, marker="demo-seed:fuel",
             category="Delivery & Fuel", vendor="Demo Fuel Station",
             amount="8000", off=-2)
    _expense(db, wholesale, user, today, marker="demo-seed:utilities",
             category="Utilities", vendor="Demo Utility", amount="6000", off=7,
             status="scheduled")
    db.commit()

    # One pending reminder approval so the Approvals inbox demos immediately.
    create_reminder_draft(
        db, memberships["Ahmed Wholesale Traders"], invoice_id=inv2.id,
        language="ur-roman", channel="test",
        idempotency_key="demo-pending-reminder-1", source="seed")

    retail = businesses["Ahmed Retail Store"]
    rcust, _ = _get_or_create(
        db, Customer, business_id=retail.id, name="City General Store",
        defaults={"phone": "0300-4444444", "notes": "Fictional demo customer.",
                  "created_by": user.id})
    _invoice(db, retail, rcust, user, today, number="DEMO-R-001",
             issue_off=-4, due_off=12, items=[("Mixed Grocery Carton", "12", "1500")])
    _expense(db, retail, user, today, marker="demo-seed:retail-rent",
             category="Rent", vendor="Demo Landlord", amount="4000", off=-3)
    db.commit()

    def count(model, biz):
        return len(db.scalars(select(model).where(model.business_id == biz.id)).all())

    summary = {
        "demo_email": DEMO_EMAIL,
        "businesses": [b.name for b in businesses.values()],
        "wholesale": {
            "customers": count(Customer, wholesale),
            "invoices": count(Invoice, wholesale),
            "payments": count(Payment, wholesale),
            "expenses": count(Expense, wholesale),
            # Hand-checked expected values (issued invoices only):
            "expected_total_invoiced": "162000.00",
            "expected_collected": "60000.00",
            "expected_outstanding": "102000.00",
            "expected_overdue": "90000.00",
        },
        "retail": {"customers": count(Customer, retail),
                   "invoices": count(Invoice, retail),
                   "expenses": count(Expense, retail)},
    }
    return summary


def main() -> None:
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        summary = seed_demo(db)
    finally:
        db.close()
    print("HisabAI demo seed complete (fictional data).")
    print(f"  Login:    {DEMO_EMAIL}")
    print(f"  Password: {DEMO_PASSWORD}  <-- public demo password, CHANGE before real use")
    print(f"  Businesses (workspace selection will show both): {summary['businesses']}")
    print(f"  Wholesale: {summary['wholesale']}")
    print(f"  Retail:    {summary['retail']}")


if __name__ == "__main__":
    main()
