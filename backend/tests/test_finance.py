"""Phase 3: SRS AT-06..AT-12 + sample finance table, exact amounts."""
from datetime import date, timedelta
from decimal import Decimal

from app.finance import (business_today, calculate_invoice_total,
                         calculate_line_total,
                         derive_invoice_status, get_customer_balance,
                         get_overdue_invoices, monthly_collections,
                         monthly_expenses)

PW = "StrongPass123"
TODAY = business_today("Asia/Karachi")  # app derives overdue in business tz


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def setup_owner(client, email="owner@example.pk"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": "Owner", "email": email, "password": PW})
    token = r.json()["access_token"]
    biz = client.post("/api/v1/businesses", headers=auth(token),
                      json={"name": "Ali Traders", "business_type": "wholesaler"}).json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": biz["business"]["id"]}).json()
    return sel["access_token"], biz["business"]["id"]


def make_customer(client, token, name="Bilal Stores"):
    r = client.post("/api/v1/customers", headers=auth(token),
                    json={"name": name, "phone": "0300-1234567"})
    assert r.status_code == 201, r.text
    return r.json()


def make_invoice(client, token, customer_id, number="INV-101", total="100000",
                 due=None, lifecycle="issued", issue=None):
    due = due or (TODAY + timedelta(days=10))
    issue = issue or (due - timedelta(days=10))
    r = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": customer_id, "invoice_number": number,
        "issue_date": str(issue), "due_date": str(due), "lifecycle": lifecycle,
        "items": [{"description": "Goods", "quantity": "1", "unit_price": total}]})
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, token, customer_id, amount, allocations, key=None):
    body = {"customer_id": customer_id, "amount": amount,
            "payment_date": str(TODAY), "method": "bank_transfer",
            "allocations": allocations}
    if key:
        body["idempotency_key"] = key
    return client.post("/api/v1/payments", headers=auth(token), json=body)


def get_invoice(client, token, iid):
    r = client.get(f"/api/v1/invoices/{iid}", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# ---- pure engine ----
class FakeAlloc:
    def __init__(self, amount, status="recorded"):
        self.allocated_amount = Decimal(amount)
        self.payment = type("P", (), {"status": status})()


class FakeInvoice:
    def __init__(self, total, due, lifecycle="issued", allocs=()):
        self.total = Decimal(total); self.due_date = due
        self.lifecycle = lifecycle; self.allocations = list(allocs)


def test_engine_line_and_invoice_totals():
    assert calculate_line_total(Decimal("3"), Decimal("1000"),
                                Decimal("500"), Decimal("200")) == Decimal("2700.00")
    totals = calculate_invoice_total(
        [{"quantity": "2", "unit_price": "50000"}],
        Decimal("5000"), Decimal("1000"))
    assert totals == {"subtotal": Decimal("100000.00"),
                      "discount_total": Decimal("5000.00"),
                      "tax_total": Decimal("1000.00"),
                      "total": Decimal("96000.00")}


def test_engine_sample_table():
    future, yesterday = TODAY + timedelta(days=5), TODAY - timedelta(days=1)
    s = derive_invoice_status(FakeInvoice("100000", future), TODAY)
    assert (s["status"], s["outstanding_amount"]) == ("unpaid", Decimal("100000.00"))
    s = derive_invoice_status(FakeInvoice("100000", future, allocs=[FakeAlloc("40000")]), TODAY)
    assert (s["status"], s["outstanding_amount"]) == ("partially_paid", Decimal("60000.00"))
    s = derive_invoice_status(FakeInvoice("100000", future, allocs=[FakeAlloc("100000")]), TODAY)
    assert (s["status"], s["outstanding_amount"]) == ("paid", Decimal("0.00"))
    s = derive_invoice_status(FakeInvoice("100000", yesterday, allocs=[FakeAlloc("40000")]), TODAY)
    assert (s["status"], s["outstanding_amount"], s["is_overdue"]) == \
        ("overdue", Decimal("60000.00"), True)
    s = derive_invoice_status(FakeInvoice("100000", TODAY), TODAY)  # due today
    assert s["status"] == "unpaid" and s["is_overdue"] is False
    # draft/void excluded from receivables
    bal = get_customer_balance(
        [FakeInvoice("50000", future, allocs=[FakeAlloc("50000")]),
         FakeInvoice("30000", future, allocs=[FakeAlloc("10000")]),
         FakeInvoice("99999", yesterday, lifecycle="draft"),
         FakeInvoice("88888", yesterday, lifecycle="void")], TODAY)
    assert bal["outstanding_balance"] == Decimal("20000.00")
    assert bal["total_billed"] == Decimal("80000.00")
    overdue = get_overdue_invoices(
        [FakeInvoice("100000", yesterday, allocs=[FakeAlloc("40000")]),
         FakeInvoice("5000", future)], TODAY)
    assert len(overdue) == 1 and overdue[0]["outstanding_amount"] == Decimal("60000.00")
    # reversed payment allocations do not count
    s = derive_invoice_status(
        FakeInvoice("100000", future, allocs=[FakeAlloc("40000", "reversed")]), TODAY)
    assert s["status"] == "unpaid"


def test_engine_monthly_helpers():
    class E:
        def __init__(s, cat, amt, status="recorded"):
            s.category, s.amount, s.status = cat, Decimal(amt), status
            s.expense_date = date(2026, 12, 5)
    summary = monthly_expenses([E("Rent", "12000"), E("Transport", "8000"),
                                E("Rent", "999", "void")], 2026, 12)
    assert summary["total"] == Decimal("20000.00")
    assert summary["by_category"]["Rent"] == Decimal("12000.00")

    class P:
        def __init__(s, amt, status="recorded"):
            s.amount, s.status = Decimal(amt), status
            s.payment_date = date(2026, 12, 5)
    assert monthly_collections([P("5000"), P("7000", "reversed")], 2026, 12) \
        == Decimal("5000.00")


# ---- API: AT-06..AT-12 ----
def test_invoice_total_computed_server_side_and_duplicate_warning(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    r = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": cust["id"], "invoice_number": "INV-1",
        "issue_date": str(TODAY), "due_date": str(TODAY + timedelta(days=7)),
        "lifecycle": "issued", "discount_total": "5000", "tax_total": "1000",
        "items": [{"description": "Rice bags", "quantity": "2",
                   "unit": "bag", "unit_price": "50000"}]})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert Decimal(inv["subtotal"]) == Decimal("100000.00")
    assert Decimal(inv["total"]) == Decimal("96000.00")
    assert Decimal(inv["items"][0]["line_total"]) == Decimal("100000.00")
    dup = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": cust["id"], "invoice_number": "inv-1",
        "issue_date": str(TODAY), "due_date": str(TODAY + timedelta(days=7)),
        "items": [{"description": "x", "quantity": "1", "unit_price": "10"}]})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_INVOICE"
    ok = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": cust["id"], "invoice_number": "INV-1",
        "issue_date": str(TODAY), "due_date": str(TODAY + timedelta(days=7)),
        "confirm_duplicate": True,
        "items": [{"description": "x", "quantity": "1", "unit_price": "10"}]})
    assert ok.status_code == 201


def test_partial_then_full_payment_at07_at08(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    inv = make_invoice(client, token, cust["id"], total="50000")
    r = pay(client, token, cust["id"], "20000",
            [{"invoice_id": inv["id"], "amount": "20000"}])
    assert r.status_code == 201, r.text
    got = get_invoice(client, token, inv["id"])
    assert got["status"] == "partially_paid"
    assert Decimal(got["outstanding_amount"]) == Decimal("30000.00")
    r = pay(client, token, cust["id"], "30000",
            [{"invoice_id": inv["id"], "amount": "30000"}])
    assert r.status_code == 201
    got = get_invoice(client, token, inv["id"])
    assert got["status"] == "paid"
    assert Decimal(got["outstanding_amount"]) == Decimal("0.00")
    pays = client.get(f"/api/v1/invoices/{inv['id']}/payments",
                      headers=auth(token)).json()
    assert pays["total"] == 2


def test_allocation_across_invoices_and_overallocation_at09_at10(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    a = make_invoice(client, token, cust["id"], "INV-A", "50000")
    b = make_invoice(client, token, cust["id"], "INV-B", "30000")
    r = pay(client, token, cust["id"], "60000",
            [{"invoice_id": a["id"], "amount": "50000"},
             {"invoice_id": b["id"], "amount": "10000"}])
    assert r.status_code == 201, r.text
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert Decimal(bal["outstanding_balance"]) == Decimal("20000.00")
    assert Decimal(bal["total_billed"]) == Decimal("80000.00")
    assert Decimal(bal["total_collected"]) == Decimal("60000.00")
    # over payment amount
    r = pay(client, token, cust["id"], "5000",
            [{"invoice_id": b["id"], "amount": "6000"}])
    assert r.status_code == 400
    # over invoice outstanding (b owes 20000)
    r = pay(client, token, cust["id"], "25000",
            [{"invoice_id": b["id"], "amount": "25000"}])
    assert r.status_code == 400
    # nothing was recorded by the failed attempts
    assert client.get("/api/v1/payments", headers=auth(token)).json()["total"] == 1


def test_overdue_rules_at11(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    overdue = make_invoice(client, token, cust["id"], "INV-OD", "100000",
                           due=TODAY - timedelta(days=1))
    pay(client, token, cust["id"], "40000",
        [{"invoice_id": overdue["id"], "amount": "40000"}])
    got = get_invoice(client, token, overdue["id"])
    assert got["status"] == "overdue" and got["is_overdue"] is True
    assert Decimal(got["outstanding_amount"]) == Decimal("60000.00")
    due_today = make_invoice(client, token, cust["id"], "INV-TODAY", "1000",
                             due=TODAY, issue=TODAY - timedelta(days=5))
    assert get_invoice(client, token, due_today["id"])["status"] == "unpaid"
    paid_late = make_invoice(client, token, cust["id"], "INV-PAID", "1000",
                             due=TODAY - timedelta(days=3))
    pay(client, token, cust["id"], "1000",
        [{"invoice_id": paid_late["id"], "amount": "1000"}])
    assert get_invoice(client, token, paid_late["id"])["status"] == "paid"
    listed = client.get("/api/v1/invoices?status=overdue",
                        headers=auth(token)).json()
    assert listed["total"] == 1
    assert listed["items"][0]["invoice_number"] == "INV-OD"


def test_customer_ledger_at12_and_archive(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    inv = make_invoice(client, token, cust["id"], total="50000")
    pay(client, token, cust["id"], "20000",
        [{"invoice_id": inv["id"], "amount": "20000"}])
    detail = client.get(f"/api/v1/customers/{cust['id']}",
                        headers=auth(token)).json()
    assert Decimal(detail["balance"]["total_billed"]) == Decimal("50000.00")
    assert Decimal(detail["balance"]["outstanding_balance"]) == Decimal("30000.00")
    assert client.get(f"/api/v1/customers/{cust['id']}/invoices",
                      headers=auth(token)).json()["total"] == 1
    assert client.get(f"/api/v1/customers/{cust['id']}/payments",
                      headers=auth(token)).json()["total"] == 1
    archived = client.post(f"/api/v1/customers/{cust['id']}/archive",
                           headers=auth(token)).json()
    assert archived["is_active"] is False


def test_idempotent_payment_retry(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    inv = make_invoice(client, token, cust["id"], total="50000")
    first = pay(client, token, cust["id"], "20000",
                [{"invoice_id": inv["id"], "amount": "20000"}], key="retry-1")
    second = pay(client, token, cust["id"], "20000",
                 [{"invoice_id": inv["id"], "amount": "20000"}], key="retry-1")
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert client.get("/api/v1/payments", headers=auth(token)).json()["total"] == 1
    assert Decimal(get_invoice(client, token, inv["id"])["outstanding_amount"]) \
        == Decimal("30000.00")


def test_draft_issue_void_and_reverse(client):
    token, _ = setup_owner(client)
    cust = make_customer(client, token)
    draft = make_invoice(client, token, cust["id"], "INV-D", "10000",
                         lifecycle="draft")
    assert draft["status"] == "draft"
    # draft not in receivables, cannot receive payment
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert Decimal(bal["outstanding_balance"]) == Decimal("0.00")
    assert pay(client, token, cust["id"], "1000",
               [{"invoice_id": draft["id"], "amount": "1000"}]).status_code == 400
    # edit draft amounts
    edited = client.patch(f"/api/v1/invoices/{draft['id']}", headers=auth(token),
                          json={"items": [{"description": "Goods",
                                            "quantity": "2",
                                            "unit_price": "10000"}]})
    assert Decimal(edited.json()["total"]) == Decimal("20000.00")
    issued = client.post(f"/api/v1/invoices/{draft['id']}/issue",
                         headers=auth(token)).json()
    assert issued["status"] == "unpaid"
    # issued amounts locked
    assert client.patch(f"/api/v1/invoices/{draft['id']}", headers=auth(token),
                        json={"due_date": str(TODAY + timedelta(days=30))}
                        ).status_code == 409
    payment = pay(client, token, cust["id"], "5000",
                  [{"invoice_id": draft["id"], "amount": "5000"}]).json()
    assert Decimal(get_invoice(client, token, draft["id"])["outstanding_amount"]) \
        == Decimal("15000.00")
    # reverse restores balance, history retained
    reversed_p = client.post(f"/api/v1/payments/{payment['id']}/reverse",
                             headers=auth(token),
                             json={"reason": "Wrong account"}).json()
    assert reversed_p["status"] == "reversed"
    assert Decimal(get_invoice(client, token, draft["id"])["outstanding_amount"]) \
        == Decimal("20000.00")
    # void with history: exits receivables, record retained
    pay(client, token, cust["id"], "5000",
        [{"invoice_id": draft["id"], "amount": "5000"}])
    voided = client.post(f"/api/v1/invoices/{draft['id']}/void",
                         headers=auth(token),
                         json={"reason": "Duplicate entry"}).json()
    assert voided["status"] == "void" and voided["void_reason"] == "Duplicate entry"
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert Decimal(bal["outstanding_balance"]) == Decimal("0.00")
    assert client.get(f"/api/v1/invoices/{draft['id']}",
                      headers=auth(token)).status_code == 200


def test_expenses_monthly_summary(client):
    token, _ = setup_owner(client)
    for cat, amt in [("Rent", "12000"), ("Transport", "8000")]:
        r = client.post("/api/v1/expenses", headers=auth(token), json={
            "category": cat, "amount": amt, "expense_date": str(TODAY),
            "payment_method": "cash"})
        assert r.status_code == 201, r.text
    summary = client.get(
        f"/api/v1/expenses/summary/monthly?year={TODAY.year}&month={TODAY.month}",
        headers=auth(token)).json()
    assert Decimal(summary["total"]) == Decimal("20000.00")
    assert summary["count"] == 2
    assert Decimal(summary["by_category"]["Rent"]) == Decimal("12000.00")
    listed = client.get("/api/v1/expenses?category=Rent", headers=auth(token)).json()
    assert listed["total"] == 1
    exp_id = listed["items"][0]["id"]
    voided = client.post(f"/api/v1/expenses/{exp_id}/void", headers=auth(token),
                         json={"reason": "Entered twice"}).json()
    assert voided["status"] == "void"
    summary = client.get(
        f"/api/v1/expenses/summary/monthly?year={TODAY.year}&month={TODAY.month}",
        headers=auth(token)).json()
    assert Decimal(summary["total"]) == Decimal("8000.00")


def test_cross_tenant_finance_404(client):
    token_a, _ = setup_owner(client, "a@example.pk")
    cust = make_customer(client, token_a)
    inv = make_invoice(client, token_a, cust["id"])
    payment = pay(client, token_a, cust["id"], "1000",
                  [{"invoice_id": inv["id"], "amount": "1000"}]).json()
    expense = client.post("/api/v1/expenses", headers=auth(token_a), json={
        "category": "Rent", "amount": "100", "expense_date": str(TODAY)}).json()
    client.cookies.clear()
    token_b, _ = setup_owner(client, "b@example.pk")
    for path in [f"/api/v1/customers/{cust['id']}",
                 f"/api/v1/customers/{cust['id']}/balance",
                 f"/api/v1/invoices/{inv['id']}",
                 f"/api/v1/payments/{payment['id']}",
                 f"/api/v1/expenses/{expense['id']}"]:
        r = client.get(path, headers=auth(token_b))
        assert r.status_code == 404, (path, r.text)
        assert "Bilal" not in r.text and "INV-101" not in r.text
    assert client.get("/api/v1/customers", headers=auth(token_b)).json()["total"] == 0
    assert client.get("/api/v1/invoices", headers=auth(token_b)).json()["total"] == 0
    # B cannot allocate a payment to A's invoice either
    cust_b = make_customer(client, token_b, "B Customer")
    r = pay(client, token_b, cust_b["id"], "1000",
            [{"invoice_id": inv["id"], "amount": "1000"}])
    assert r.status_code == 404


def test_staff_read_only_permissions(client):
    token, biz_id = setup_owner(client)
    cust = make_customer(client, token)
    inv = make_invoice(client, token, cust["id"])
    # staff user joins
    client.cookies.clear()
    staff = client.post("/api/v1/auth/register", json={
        "full_name": "Staff", "email": "staff@example.pk", "password": PW}).json()
    client.cookies.clear()
    owner = client.post("/api/v1/auth/login", json={
        "email": "owner@example.pk", "password": PW}).json()
    sel = client.post("/api/v1/auth/select-business",
                      headers=auth(owner["access_token"]),
                      json={"business_id": biz_id}).json()
    added = client.post(f"/api/v1/businesses/{biz_id}/members",
                        headers=auth(sel["access_token"]),
                        json={"email": "staff@example.pk", "role": "staff"})
    assert added.status_code in (200, 201), added.text
    client.cookies.clear()
    staff_login = client.post("/api/v1/auth/login", json={
        "email": "staff@example.pk", "password": PW}).json()
    staff_sel = client.post("/api/v1/auth/select-business",
                            headers=auth(staff_login["access_token"]),
                            json={"business_id": biz_id}).json()
    st = staff_sel["access_token"]
    assert client.get("/api/v1/customers", headers=auth(st)).status_code == 200
    assert client.get(f"/api/v1/invoices/{inv['id']}",
                      headers=auth(st)).status_code == 200
    assert client.post("/api/v1/customers", headers=auth(st),
                       json={"name": "Nope"}).status_code == 403
    assert pay(client, st, cust["id"], "100",
               [{"invoice_id": inv["id"], "amount": "100"}]).status_code == 403
    assert client.post(f"/api/v1/invoices/{inv['id']}/void", headers=auth(st),
                       json={"reason": "x"}).status_code == 403
    assert client.post("/api/v1/expenses", headers=auth(st), json={
        "category": "Rent", "amount": "1",
        "expense_date": str(TODAY)}).status_code == 403
