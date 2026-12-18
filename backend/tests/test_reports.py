"""Phase 8: reports/exports + settings/members/roles, exact Decimal checks.

Seed (relative to business-local today):
  INV-OLDER Chenab 50,000 issue-50 due-20 unpaid        -> overdue 50k
  INV-OLD   Bilal 100,000 issue-40 due-10, paid 40k     -> overdue 60k
  INV-DUE5  Bilal  30,000 issue today due+5             -> outstanding 30k
  draft 9,999 + void 8,888 (excluded from totals)
  payments: 40k allocated + 5k unallocated cash         -> collected 45k
  expenses: rent 12k recorded + utilities 8k paid + scheduled 5k (excluded)
Totals: billed/invoiced 180k, collected 45k, outstanding 140k, overdue 110k,
expenses 20k, monthly net movement 25k.
"""
import csv
import io
from datetime import timedelta
from decimal import Decimal

from app.finance import business_today

PW = "StrongPass123"
TODAY = business_today("Asia/Karachi")


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def register(client, email, name="Owner"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": name, "email": email, "password": PW})
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def setup_owner(client, email="owner@example.pk", biz="Ali Traders"):
    token = register(client, email)
    bizr = client.post("/api/v1/businesses", headers=auth(token),
                       json={"name": biz, "business_type": "wholesaler"}).json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": bizr["business"]["id"]}).json()
    return sel["access_token"], bizr["business"]["id"]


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


def seed(client, token):
    c1 = customer(client, token, "Bilal Stores")
    c2 = customer(client, token, "Chenab Mart")
    invoice(client, token, c2, "INV-OLDER", "50000",
            TODAY - timedelta(days=50), TODAY - timedelta(days=20))
    old = invoice(client, token, c1, "INV-OLD", "100000",
                  TODAY - timedelta(days=40), TODAY - timedelta(days=10))
    r = client.post("/api/v1/payments", headers=auth(token), json={
        "customer_id": c1, "amount": "40000",
        "payment_date": str(TODAY - timedelta(days=5)),
        "method": "bank_transfer", "reference": "BANK-1",
        "allocations": [{"invoice_id": old["id"], "amount": "40000"}]})
    assert r.status_code == 201, r.text
    invoice(client, token, c1, "INV-DUE5", "30000", TODAY, TODAY + timedelta(days=5))
    invoice(client, token, c1, "INV-DRAFT", "9999", TODAY,
            TODAY + timedelta(days=9), lifecycle="draft")
    void = invoice(client, token, c2, "INV-VOID", "8888", TODAY,
                   TODAY + timedelta(days=9))
    r = client.post(f"/api/v1/invoices/{void['id']}/void", headers=auth(token),
                    json={"reason": "entered twice"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/payments", headers=auth(token), json={
        "customer_id": c2, "amount": "5000", "payment_date": str(TODAY),
        "method": "cash", "allocations": []})
    assert r.status_code == 201, r.text
    for category, amount, status in [("Rent", "12000", "recorded"),
                                     ("Utilities", "8000", "paid"),
                                     ("Rent", "5000", "scheduled")]:
        r = client.post("/api/v1/expenses", headers=auth(token), json={
            "category": category, "amount": amount,
            "expense_date": str(TODAY), "status": status})
        assert r.status_code == 201, r.text
    return {"c1": c1, "c2": c2, "old": old}


def test_report_totals_exact_and_match_finance_summary(client):
    token, _ = setup_owner(client)
    seed(client, token)
    wide = {"date_from": str(TODAY - timedelta(days=60)), "date_to": str(TODAY)}
    summary = client.get("/api/v1/finance/summary", headers=auth(token),
                         params=wide).json()
    assert summary["total_invoiced"] == "180000.00"
    assert summary["payments_collected"] == "45000.00"
    assert summary["outstanding_receivables"] == "140000.00"
    assert summary["overdue_amount"] == "110000.00"
    assert summary["recorded_expenses"] == "20000.00"

    cust = client.get("/api/v1/reports/customers", headers=auth(token)).json()
    assert cust["business_name"] == "Ali Traders"
    assert cust["currency_code"] == "PKR" and cust["generated_at"]
    assert cust["totals"] == {
        "Total billed": "180000.00", "Total collected": "40000.00",
        "Total outstanding": "140000.00", "Total overdue": "110000.00"}
    bilal = next(r for r in cust["rows"] if r["customer_name"] == "Bilal Stores")
    assert bilal["outstanding_balance"] == "90000.00"

    inv = client.get("/api/v1/reports/invoices", headers=auth(token),
                     params=wide).json()
    assert inv["totals"]["Total invoiced (issued)"] == summary["total_invoiced"]
    assert inv["totals"]["Outstanding (issued)"] == \
        summary["outstanding_receivables"]
    overdue_only = client.get("/api/v1/reports/invoices", headers=auth(token),
                              params={"status": "overdue"}).json()
    assert {r["invoice_number"] for r in overdue_only["rows"]} == \
        {"INV-OLD", "INV-OLDER"}

    pay = client.get("/api/v1/reports/payments", headers=auth(token),
                     params=wide).json()
    assert pay["totals"] == {
        "Payments collected (recorded)": "45000.00",
        "Allocated": "40000.00", "Unallocated": "5000.00"}
    cash = client.get("/api/v1/reports/payments", headers=auth(token),
                      params={"method": "cash"}).json()
    assert cash["total"] == 1 and cash["rows"][0]["unallocated_amount"] == "5000.00"

    exp = client.get("/api/v1/reports/expenses", headers=auth(token),
                     params=wide).json()
    assert exp["totals"]["Recorded expenses"] == "20000.00"
    assert exp["extra"]["by_category"] == {"Rent": "12000.00",
                                           "Utilities": "8000.00"}

    od = client.get("/api/v1/reports/overdue", headers=auth(token)).json()
    assert od["totals"]["Total overdue"] == summary["overdue_amount"]
    assert [r["invoice_number"] for r in od["rows"]] == ["INV-OLDER", "INV-OLD"]

    monthly = client.get("/api/v1/reports/monthly-summary",
                         headers=auth(token), params={"months": 3}).json()
    assert monthly["totals"]["Total invoiced (issued)"] == "180000.00"
    assert monthly["totals"]["Total collected (recorded)"] == "45000.00"
    assert monthly["totals"]["Total recorded expenses"] == "20000.00"
    assert monthly["totals"]["Net movement (collected − expenses)"] == "25000.00"
    assert any("not profit" in d for d in monthly["definitions"])


def test_exports_csv_xlsx_pdf_exact(client):
    token, _ = setup_owner(client)
    seed(client, token)

    r = client.post("/api/v1/reports/export", headers=auth(token), json={
        "report_type": "customers", "format": "csv"})
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    flat = [c for row in rows for c in row]
    assert "Ali Traders" in flat and "PKR" in flat
    assert "180000.00" in flat and "140000.00" in flat
    total_row = next(row for row in rows if row and row[0] == "TOTAL")
    assert Decimal(total_row[4]) == Decimal("140000.00")  # outstanding column

    r = client.post("/api/v1/reports/export", headers=auth(token), json={
        "report_type": "invoices", "format": "xlsx"})
    assert r.status_code == 200, r.text
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    values = [c.value for row in wb.active.iter_rows() for c in row]
    assert "Ali Traders" in values
    assert 180000.0 in values and 140000.0 in values

    r = client.post("/api/v1/reports/export", headers=auth(token), json={
        "report_type": "overdue", "format": "pdf"})
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    from pypdf import PdfReader
    text = "\n".join(p.extract_text() or ""
                     for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Ali Traders" in text and "Overdue Accounts Report" in text
    assert "110,000.00" in text and "Page 1" in text

    # export was audit-logged
    logs = client.get("/api/v1/audit-logs", headers=auth(token),
                      params={"action": "report.export"}).json()
    assert logs["total"] == 3
    assert logs["items"][0]["summary"]["format"] in ("csv", "xlsx", "pdf")


def test_invoice_pdf_and_cross_tenant_isolation(client):
    token, _ = setup_owner(client)
    ids = seed(client, token)
    r = client.get(f"/api/v1/invoices/{ids['old']['id']}/pdf",
                   headers=auth(token))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    from pypdf import PdfReader
    text = "\n".join(p.extract_text() or ""
                     for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "INV-OLD" in text and "Bilal Stores" in text
    assert "Ali Traders" in text and "60,000.00" in text

    other, _ = setup_owner(client, "other@example.pk", "Other Biz")
    r = client.get(f"/api/v1/invoices/{ids['old']['id']}/pdf",
                   headers=auth(other))
    assert r.status_code == 404 and "Bilal" not in r.text
    cust = client.get("/api/v1/reports/customers", headers=auth(other)).json()
    assert cust["rows"] == [] and cust["totals"]["Total outstanding"] == "0.00"
    r = client.post("/api/v1/reports/export", headers=auth(other), json={
        "report_type": "customers", "format": "csv"})
    assert "Bilal" not in r.text and "Other Biz" in r.text
    logs = client.get("/api/v1/audit-logs", headers=auth(other)).json()
    assert all("Ali Traders" not in str(i["summary"]) for i in logs["items"])


def _add_staff(client, owner_token, biz_id, email="staff@example.pk"):
    staff_token = register(client, email, "Staff Member")
    r = client.post(f"/api/v1/businesses/{biz_id}/members",
                    headers=auth(owner_token),
                    json={"email": email, "role": "staff"})
    assert r.status_code == 201, r.text
    member = r.json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(staff_token),
                      json={"business_id": biz_id}).json()
    return sel["access_token"], member


def test_staff_permissions_and_grant_enables_action(client):
    token, biz_id = setup_owner(client)
    seed(client, token)
    staff, member = _add_staff(client, token, biz_id)
    # staff default: report:read yes, report:export no, customer:write no
    assert client.get("/api/v1/reports/customers",
                      headers=auth(staff)).status_code == 200
    r = client.post("/api/v1/reports/export", headers=auth(staff), json={
        "report_type": "customers", "format": "csv"})
    assert r.status_code == 403
    r = client.post("/api/v1/customers", headers=auth(staff),
                    json={"name": "New Customer"})
    assert r.status_code == 403
    assert client.get("/api/v1/audit-logs",
                      headers=auth(staff)).status_code == 403
    # owner grants export + customer write
    perms = member["permissions"] + ["report:export", "customer:write"]
    r = client.patch(f"/api/v1/businesses/{biz_id}/members/"
                     f"{member['membership_id']}", headers=auth(token),
                     json={"permissions": perms})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/reports/export", headers=auth(staff), json={
        "report_type": "customers", "format": "csv"}).status_code == 200
    assert client.post("/api/v1/customers", headers=auth(staff),
                       json={"name": "New Customer"}).status_code == 201
    # removing report:read blocks report reads
    r = client.patch(f"/api/v1/businesses/{biz_id}/members/"
                     f"{member['membership_id']}", headers=auth(token),
                     json={"permissions": [p for p in perms
                                           if p != "report:read"]})
    assert r.status_code == 200
    assert client.get("/api/v1/reports/customers",
                      headers=auth(staff)).status_code == 403
    # unknown permission rejected; staff cannot edit own permissions
    r = client.patch(f"/api/v1/businesses/{biz_id}/members/"
                     f"{member['membership_id']}", headers=auth(token),
                     json={"permissions": ["bogus:perm"]})
    assert r.status_code == 400
    r = client.patch(f"/api/v1/businesses/{biz_id}/members/"
                     f"{member['membership_id']}", headers=auth(staff),
                     json={"permissions": perms})
    assert r.status_code == 403
    # suspend (deactivate) member: workspace access ends
    r = client.patch(f"/api/v1/businesses/{biz_id}/members/"
                     f"{member['membership_id']}", headers=auth(token),
                     json={"status": "suspended"})
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert client.get("/api/v1/reports/customers",
                      headers=auth(staff)).status_code == 403


def test_profile_business_settings_and_change_password(client):
    token, biz_id = setup_owner(client)
    r = client.patch("/api/v1/auth/me", headers=auth(token), json={
        "full_name": "Prem Chand", "preferred_language": "ur-roman"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["full_name"] == "Prem Chand"
    assert r.json()["user"]["preferred_language"] == "ur-roman"
    assert client.patch("/api/v1/auth/me", headers=auth(token),
                        json={"preferred_language": "xx"}).status_code == 422

    r = client.patch(f"/api/v1/businesses/{biz_id}", headers=auth(token),
                     json={"timezone": "Not/AZone"})
    assert r.status_code == 422
    r = client.patch(f"/api/v1/businesses/{biz_id}", headers=auth(token),
                     json={"preferred_language": "xx"})
    assert r.status_code == 422
    r = client.patch(f"/api/v1/businesses/{biz_id}", headers=auth(token),
                     json={"currency_code": "pkr", "timezone": "Asia/Karachi",
                           "preferred_language": "ur"})
    assert r.status_code == 200 and r.json()["currency_code"] == "PKR"

    # second session (other device), then change password from current one
    login = client.post("/api/v1/auth/login", json={
        "email": "owner@example.pk", "password": PW})
    other_cookie = login.cookies.get("hisabai_refresh")
    assert other_cookie
    # log back in to restore a current session cookie in the jar
    client.post("/api/v1/auth/login", json={
        "email": "owner@example.pk", "password": PW})
    r = client.post("/api/v1/auth/change-password", headers=auth(token), json={
        "current_password": "WrongPass123", "new_password": "NewStrong123"})
    assert r.status_code == 401
    r = client.post("/api/v1/auth/change-password", headers=auth(token), json={
        "current_password": PW, "new_password": "NewStrong123"})
    assert r.status_code == 200, r.text
    # current session still refreshes; other session was revoked
    # (checked second: presenting a revoked token triggers reuse detection)
    assert client.post("/api/v1/auth/refresh").status_code == 200
    r = client.post("/api/v1/auth/refresh",
                    cookies={"hisabai_refresh": other_cookie})
    assert r.status_code == 401
    # old password no longer logs in, new one does
    assert client.post("/api/v1/auth/login", json={
        "email": "owner@example.pk", "password": PW}).status_code == 401
    assert client.post("/api/v1/auth/login", json={
        "email": "owner@example.pk",
        "password": "NewStrong123"}).status_code == 200
