"""Phase 4: dashboard/financial intelligence, exact Decimal expectations.

Seeded scenario (relative to business-local today):
  INV-OLDER cust2  50,000 issue-50 due-20, unpaid          -> overdue 50k
  INV-OLD   cust1 100,000 issue-40 due-10, paid 40k (-5)   -> overdue 60k
  INV-DUE5  cust1  30,000 issue today due+5, 10k paid then REVERSED
  INV-DUE40 cust2  20,000 issue today due+40
  INV-DRAFT 99,999 draft, INV-VOID 88,888 void  (both excluded everywhere)
  Expenses: rent 12k recorded today, utilities 8k paid today,
            scheduled 5k at +3, recorded 7k at +2 (future)
"""
from datetime import timedelta
from decimal import Decimal

from app.finance import business_today

PW = "StrongPass123"
TODAY = business_today("Asia/Karachi")


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def setup_owner(client, email="owner@example.pk", biz="Ali Traders"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": "Owner", "email": email, "password": PW})
    assert r.status_code in (200, 201), r.text
    token = r.json()["access_token"]
    bizr = client.post("/api/v1/businesses", headers=auth(token),
                       json={"name": biz, "business_type": "wholesaler"}).json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": bizr["business"]["id"]}).json()
    return sel["access_token"]


def customer(client, token, name):
    r = client.post("/api/v1/customers", headers=auth(token), json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def invoice(client, token, cid, number, total, issue, due, lifecycle="issued"):
    r = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": cid, "invoice_number": number,
        "issue_date": str(issue), "due_date": str(due), "lifecycle": lifecycle,
        "items": [{"description": "Goods", "quantity": "1", "unit_price": total}]})
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, token, cid, amount, when, allocations):
    r = client.post("/api/v1/payments", headers=auth(token), json={
        "customer_id": cid, "amount": amount, "payment_date": str(when),
        "method": "bank_transfer", "allocations": allocations})
    assert r.status_code == 201, r.text
    return r.json()


def expense(client, token, category, amount, when, status="recorded"):
    r = client.post("/api/v1/expenses", headers=auth(token), json={
        "category": category, "amount": amount, "expense_date": str(when),
        "status": status})
    assert r.status_code == 201, r.text
    return r.json()


def seed(client, token):
    c1 = customer(client, token, "Bilal Stores")
    c2 = customer(client, token, "Chenab Mart")
    older = invoice(client, token, c2, "INV-OLDER", "50000",
                    TODAY - timedelta(days=50), TODAY - timedelta(days=20))
    old = invoice(client, token, c1, "INV-OLD", "100000",
                  TODAY - timedelta(days=40), TODAY - timedelta(days=10))
    pay(client, token, c1, "40000", TODAY - timedelta(days=5),
        [{"invoice_id": old["id"], "amount": "40000"}])
    due5 = invoice(client, token, c1, "INV-DUE5", "30000",
                   TODAY, TODAY + timedelta(days=5))
    reversed_pay = pay(client, token, c1, "10000", TODAY,
                       [{"invoice_id": due5["id"], "amount": "10000"}])
    r = client.post(f"/api/v1/payments/{reversed_pay['id']}/reverse",
                    headers=auth(token), json={"reason": "Wrong account"})
    assert r.status_code == 200, r.text
    invoice(client, token, c2, "INV-DUE40", "20000",
            TODAY, TODAY + timedelta(days=40))
    invoice(client, token, c1, "INV-DRAFT", "99999",
            TODAY - timedelta(days=5), TODAY - timedelta(days=1), lifecycle="draft")
    void = invoice(client, token, c1, "INV-VOID", "88888",
                   TODAY, TODAY + timedelta(days=5))
    r = client.post(f"/api/v1/invoices/{void['id']}/void",
                    headers=auth(token), json={"reason": "Issued in error"})
    assert r.status_code == 200, r.text
    expense(client, token, "Rent", "12000", TODAY)
    expense(client, token, "Utilities", "8000", TODAY, status="paid")
    expense(client, token, "Delivery", "5000", TODAY + timedelta(days=3),
            status="scheduled")
    expense(client, token, "Packaging", "7000", TODAY + timedelta(days=2))
    return c1, c2, older, old


def get(client, token, path):
    r = client.get(path, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def test_summary_exact_and_period_filtering(client):
    token = setup_owner(client)
    seed(client, token)
    start, end = TODAY - timedelta(days=60), TODAY
    s = get(client, token, f"/api/v1/finance/summary?date_from={start}&date_to={end}")
    assert s["total_invoiced"] == "200000.00"        # draft/void excluded
    assert s["payments_collected"] == "40000.00"     # reversed excluded
    assert s["outstanding_receivables"] == "160000.00"
    assert s["overdue_amount"] == "110000.00"
    assert s["expected_collections"] == "30000.00"   # due in 5d; due40/overdue out
    assert s["recorded_expenses"] == "20000.00"      # 12k+8k; scheduled/future out
    assert s["currency_code"] == "PKR"
    assert s["period"] == {"date_from": str(start), "date_to": str(end)}
    assert "not period-limited" in s["definitions"]["outstanding_receivables"]

    today_only = get(client, token,
                     f"/api/v1/finance/summary?date_from={TODAY}&date_to={TODAY}")
    assert today_only["total_invoiced"] == "50000.00"   # DUE5 + DUE40
    assert today_only["payments_collected"] == "0.00"   # 40k was 5 days ago
    assert today_only["recorded_expenses"] == "20000.00"
    assert today_only["outstanding_receivables"] == "160000.00"  # all-time

    default = get(client, token, "/api/v1/finance/summary")
    assert default["period"]["date_from"] == str(TODAY.replace(day=1))
    bad = client.get(f"/api/v1/finance/summary?date_from={TODAY}&date_to={start}",
                     headers=auth(token))
    assert bad.status_code == 400


def test_overdue_ordering_and_totals(client):
    token = setup_owner(client)
    seed(client, token)
    body = get(client, token, "/api/v1/finance/overdue")
    assert [i["invoice_number"] for i in body["items"]] == ["INV-OLDER", "INV-OLD"]
    assert [i["days_overdue"] for i in body["items"]] == [20, 10]
    assert body["items"][0]["customer_name"] == "Chenab Mart"
    assert body["items"][1]["outstanding_amount"] == "60000.00"
    assert body["total_outstanding"] == "110000.00" and body["total"] == 2


def test_collections_series(client):
    token = setup_owner(client)
    seed(client, token)
    body = get(client, token, "/api/v1/finance/collections?months=6")
    assert len(body["items"]) == 6
    assert body["items"][-1]["month"] == f"{TODAY.year:04d}-{TODAY.month:02d}"
    assert sum(Decimal(i["invoiced"]) for i in body["items"]) == Decimal("200000.00")
    assert sum(Decimal(i["collected"]) for i in body["items"]) == Decimal("40000.00")
    # recorded/paid expenses in window incl. future-dated recorded 7k; scheduled out
    assert sum(Decimal(i["expenses"]) for i in body["items"]) == Decimal("27000.00")


def test_customer_outstanding_matches_balances(client):
    token = setup_owner(client)
    c1, c2, _, _ = seed(client, token)
    body = get(client, token, "/api/v1/finance/customer-outstanding")
    assert [i["customer_name"] for i in body["items"]] == ["Bilal Stores", "Chenab Mart"]
    first = body["items"][0]
    assert (first["total_billed"], first["total_collected"],
            first["outstanding_balance"], first["overdue_amount"]) == \
        ("130000.00", "40000.00", "90000.00", "60000.00")
    assert body["totals"] == {"total_billed": "200000.00",
                              "total_collected": "40000.00",
                              "outstanding_balance": "160000.00",
                              "overdue_amount": "110000.00"}
    bal = get(client, token, f"/api/v1/customers/{c1}/balance")
    assert bal["outstanding_balance"] in ("90000.00", 90000.0, "90000")
    assert Decimal(str(bal["total_billed"])) == Decimal("130000.00")


def test_cash_flow_7_and_30(client):
    token = setup_owner(client)
    seed(client, token)
    for days, n_buckets in ((7, 7), (30, 5)):
        body = get(client, token, f"/api/v1/finance/cash-flow?days={days}")
        assert body["is_estimate"] is True
        assert body["opening_balance_known"] is False
        assert body["opening_balance"] is None
        assert "net movement" in body["label"].lower()
        assert len(body["buckets"]) == n_buckets
        # overdue 110k first bucket + due5 30k; due40 excluded in both windows
        assert body["expected_inflows_total"] == "140000.00"
        # 7d: daily buckets, overdue alone in bucket 0; 30d: weekly, due5 joins it
        assert body["buckets"][0]["expected_inflows"] == ("110000.00" if days == 7 else "140000.00")
        # scheduled 5k (+3) + recorded future 7k (+2)
        assert body["expected_outflows_total"] == "12000.00"
        assert body["projected_net_movement"] == "128000.00"
        assert sum(Decimal(b["net_movement"]) for b in body["buckets"]) == \
            Decimal("128000.00")
        assert body["buckets"][-1]["cumulative_net_movement"] == "128000.00"
        assert any("not guaranteed" in a for a in body["assumptions"])
        assert any("net movement" in a for a in body["assumptions"])
        assert body["data_coverage"]["invoices_considered"] == 3
        assert body["data_coverage"]["expenses_considered"] == 2
        inflow_numbers = [i["invoice_number"] for i in body["expected_inflows"]]
        assert inflow_numbers == ["INV-OLDER", "INV-OLD", "INV-DUE5"]
    bad = client.get("/api/v1/finance/cash-flow?days=14", headers=auth(token))
    assert bad.status_code == 400


def test_recent_activity(client):
    token = setup_owner(client)
    seed(client, token)
    body = get(client, token, "/api/v1/finance/recent-activity?limit=5")
    assert len(body["items"]) == 5
    dates = [i["date"] for i in body["items"]]
    assert dates == sorted(dates, reverse=True)
    assert dates[0] == str(TODAY)  # future-dated expenses are not "recent"
    assert {i["type"] for i in body["items"]} <= {"invoice", "payment", "expense"}


def test_empty_business_and_cross_tenant(client):
    token_a = setup_owner(client, "a@example.pk", "A Traders")
    seed(client, token_a)
    token_b = setup_owner(client, "b@example.pk", "B Traders")
    s = get(client, token_b, "/api/v1/finance/summary")
    for key in ("total_invoiced", "payments_collected", "outstanding_receivables",
                "overdue_amount", "expected_collections", "recorded_expenses"):
        assert s[key] == "0.00", key
    assert get(client, token_b, "/api/v1/finance/overdue")["items"] == []
    assert get(client, token_b, "/api/v1/finance/customer-outstanding")["items"] == []
    assert get(client, token_b, "/api/v1/finance/recent-activity")["items"] == []
    cf = get(client, token_b, "/api/v1/finance/cash-flow?days=7")
    assert cf["projected_net_movement"] == "0.00" and cf["assumptions"]
    series = get(client, token_b, "/api/v1/finance/collections")
    assert all(i["invoiced"] == "0.00" for i in series["items"])
    # unauthenticated is rejected
    assert client.get("/api/v1/finance/summary").status_code == 401
