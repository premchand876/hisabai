"""Phase 9 E2E: master prompt §35 + SRS §15.4, end to end via the API.

register -> business -> login -> select workspace -> customer -> upload
sample invoice PDF -> extraction -> verify -> invoice -> partial payment ->
outstanding recalculated -> overdue identified -> agent (EN + Roman Urdu)
tool-grounded exact answer -> reminder draft -> edit + approve -> SIMULATED
send recorded -> audit + reminder history -> dashboard correct values.
Plus: a second business/user cannot retrieve any of the first business's data.
All money assertions exact Decimal strings.
"""
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import settings
from app.finance import business_today

PW = "StrongPass123"
TODAY = business_today("Asia/Karachi")
SAMPLE = Path(__file__).resolve().parents[2] / "docs" / "samples" / "sample-invoice.pdf"


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "ocr_provider", "")
    monkeypatch.setattr(settings, "llm_api_key", "")


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def test_full_owner_journey(client):
    # 1-2. Register owner, create business.
    r = client.post("/api/v1/auth/register", json={
        "full_name": "E2E Owner", "email": "e2e@example.pk", "password": PW})
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    assert client.get("/api/v1/businesses", headers=auth(token)).json() == []
    biz = client.post("/api/v1/businesses", headers=auth(token), json={
        "name": "E2E Wholesale Traders", "business_type": "wholesaler"})
    assert biz.status_code == 201, biz.text
    biz_id = biz.json()["business"]["id"]
    assert biz.json()["role"] == "owner"
    assert biz.json()["business"]["currency_code"] == "PKR"

    # 3-4. Login fresh, select the authorized workspace.
    login = client.post("/api/v1/auth/login",
                        json={"email": "e2e@example.pk", "password": PW})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": biz_id})
    assert sel.status_code == 200 and sel.json()["active_business_id"] == biz_id
    token = sel.json()["access_token"]

    # 5. Add a customer (the sample invoice's customer).
    cust = client.post("/api/v1/customers", headers=auth(token), json={
        "name": "Bilal Stores", "phone": "0300-1111111",
        "email": "bilal@example.pk"})
    assert cust.status_code == 201, cust.text
    cust = cust.json()

    # 6-7. Upload the sample invoice PDF; extraction is a draft only.
    up = client.post("/api/v1/documents/upload", headers=auth(token), files={
        "file": ("sample-invoice.pdf", SAMPLE.read_bytes(), "application/pdf")})
    assert up.status_code == 201, up.text
    doc = up.json()
    assert doc["status"] == "needs_review"
    fields = doc["extraction"]["fields"]
    assert fields["invoice_number"]["value"] == "SAMPLE-INV-001"
    assert fields["customer_name"]["value"] == "Bilal Stores"
    assert fields["total"]["value"] == "70000.00"
    assert client.get("/api/v1/invoices", headers=auth(token)).json()["total"] == 0

    # 8-9. Human review/verify -> invoice saved, linked to the document.
    ver = client.post(f"/api/v1/documents/{doc['id']}/verify",
                      headers=auth(token), json={"customer_id": cust["id"]})
    assert ver.status_code == 201, ver.text
    inv = ver.json()["invoice"]
    assert inv["total"] == "70000.00" and inv["outstanding_amount"] == "70000.00"
    assert inv["document_id"] == doc["id"] and inv["lifecycle"] == "issued"

    # An older overdue invoice for the same customer (due 10 days ago).
    old = client.post("/api/v1/invoices", headers=auth(token), json={
        "customer_id": cust["id"], "invoice_number": "INV-E2E-OLD",
        "issue_date": str(TODAY - timedelta(days=40)),
        "due_date": str(TODAY - timedelta(days=10)), "lifecycle": "issued",
        "items": [{"description": "Sugar 50kg Bag", "quantity": "20",
                   "unit_price": "2500"}]})
    assert old.status_code == 201, old.text
    old = old.json()
    assert old["total"] == "50000.00" and old["status"] == "overdue"

    # 10-11. Partial payment on the verified invoice; outstanding recalculated.
    pay = client.post("/api/v1/payments", headers=auth(token), json={
        "customer_id": cust["id"], "amount": "30000",
        "payment_date": str(TODAY), "method": "bank_transfer",
        "reference": "E2E-PAY-1", "idempotency_key": "e2e-pay-1",
        "allocations": [{"invoice_id": inv["id"], "amount": "30000"}]})
    assert pay.status_code == 201, pay.text
    got = client.get(f"/api/v1/invoices/{inv['id']}", headers=auth(token)).json()
    assert got["allocated_amount"] == "30000.00"
    assert got["outstanding_amount"] == "40000.00"
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert bal["total_billed"] == "120000.00"      # 70,000 + 50,000
    assert bal["total_collected"] == "30000.00"
    assert bal["outstanding_balance"] == "90000.00"  # 40,000 + 50,000
    assert bal["overdue_amount"] == "50000.00"

    # 12. Overdue identified by the finance endpoint, exact.
    od = client.get("/api/v1/finance/overdue", headers=auth(token)).json()
    assert od["total_outstanding"] == "50000.00"
    assert [row["invoice_number"] for row in od["items"]] == ["INV-E2E-OLD"]
    assert od["items"][0]["days_overdue"] == 10
    assert od["items"][0]["outstanding_amount"] == "50000.00"

    # 13-14. Agent asked in EN + Roman Urdu; tool-grounded exact answers.
    for message, lang in [("Which customers have overdue payments?", "en"),
                          ("Kin customers ki payment overdue hai?", "ur-roman")]:
        chat = client.post("/api/v1/agent/chat", headers=auth(token),
                           json={"message": message})
        assert chat.status_code == 200, chat.text
        body = chat.json()
        assert body["language"] == lang
        assert body["mode"] == "grounded_fallback"  # no LLM key: labelled
        assert "get_overdue_invoices" in body["tools_called"]
        assert "50,000.00" in body["answer"]
        assert "Bilal Stores" in body["answer"]
        assert "INV-E2E-OLD" in body["answer"]
        assert "90,000" not in body["answer"]  # outstanding != overdue
    conv_id = body["conversation_id"]

    # 15. Agent drafts a reminder; nothing is sent.
    chat = client.post("/api/v1/agent/chat", headers=auth(token), json={
        "message": "Bilal Stores ke liye reminder draft banao",
        "conversation_id": conv_id})
    assert chat.status_code == 200, chat.text
    actions = chat.json()["proposed_actions"]
    assert len(actions) == 1
    reminder_id, approval_id = actions[0]["reminder_id"], actions[0]["approval_id"]
    rem = client.get(f"/api/v1/reminders/{reminder_id}", headers=auth(token)).json()
    assert rem["status"] == "pending_approval"
    assert "50,000.00" in rem["message_text"]
    assert rem["sent_at"] is None

    # 16. Owner edits, then approves -> SIMULATED send recorded exactly once.
    edited = client.patch(f"/api/v1/reminders/{reminder_id}", headers=auth(token),
                          json={"message_text":
                                "Assalam-o-Alaikum Bilal Stores, invoice "
                                "INV-E2E-OLD ki baqi raqam PKR 50,000.00 hai. "
                                "Barah-e-karam adaigi kar dein. Shukriya."})
    assert edited.status_code == 200, edited.text
    ok = client.post(f"/api/v1/approvals/{approval_id}/approve",
                     headers=auth(token), json={})
    assert ok.status_code == 200, ok.text
    done = ok.json()
    assert done["status"] == "executed"
    assert done["execution_result"]["simulated"] is True
    assert done["execution_result"]["label"] == "SIMULATED"
    assert done["reminder"]["status"] == "sent"
    assert done["reminder"]["simulated"] is True
    assert done["reminder"]["provider_message_id"].startswith("SIMULATED-")
    assert "50,000.00" in done["reminder"]["message_text"]

    # 17. Audit + reminder history updated.
    history = client.get("/api/v1/reminders", headers=auth(token)).json()
    sent = [r for r in history["items"] if r["id"] == reminder_id]
    assert sent and sent[0]["status"] == "sent" and sent[0]["simulated"] is True
    audit = client.get("/api/v1/audit-logs", headers=auth(token)).json()
    actions_seen = {row["action"] for row in audit["items"]}
    assert {"reminder.draft", "approval.create", "approval.approve",
            "reminder.sent", "approval.executed"} <= actions_seen

    # 18. Dashboard reflects the correct financial values.
    summary = client.get(
        "/api/v1/finance/summary?date_from=2026-01-01"
        f"&date_to={TODAY + timedelta(days=1)}", headers=auth(token)).json()
    assert summary["total_invoiced"] == "120000.00"
    assert summary["payments_collected"] == "30000.00"
    assert summary["outstanding_receivables"] == "90000.00"
    assert summary["overdue_amount"] == "50000.00"

    # Second business/user cannot retrieve any of the first business's data.
    r2 = client.post("/api/v1/auth/register", json={
        "full_name": "Other Owner", "email": "other@example.pk", "password": PW})
    t2 = r2.json()["access_token"]
    biz2 = client.post("/api/v1/businesses", headers=auth(t2),
                       json={"name": "Other Traders", "business_type": "retail"})
    sel2 = client.post("/api/v1/auth/select-business", headers=auth(t2),
                       json={"business_id": biz2.json()["business"]["id"]})
    t2 = sel2.json()["access_token"]
    for path in [f"/api/v1/customers/{cust['id']}",
                 f"/api/v1/invoices/{inv['id']}",
                 f"/api/v1/documents/{doc['id']}",
                 f"/api/v1/reminders/{reminder_id}",
                 f"/api/v1/approvals/{approval_id}",
                 f"/api/v1/agent/conversations/{conv_id}"]:
        resp = client.get(path, headers=auth(t2))
        assert resp.status_code == 404, (path, resp.text)
        assert "Bilal" not in resp.text and "SAMPLE-INV" not in resp.text
    assert client.get("/api/v1/customers", headers=auth(t2)).json()["total"] == 0
    assert client.get("/api/v1/finance/overdue",
                      headers=auth(t2)).json()["total_outstanding"] == "0.00"
    report = client.get("/api/v1/reports/customers", headers=auth(t2)).json()
    assert report["rows"] == [] or "Bilal" not in str(report)
    chat2 = client.post("/api/v1/agent/chat", headers=auth(t2),
                        json={"message": "Which customers have overdue payments?"})
    assert "Bilal" not in chat2.json()["answer"]
    assert "50,000" not in chat2.json()["answer"]


def test_demo_seed_idempotent_and_exact(client, db_session):
    from app.seed_demo import DEMO_EMAIL, DEMO_PASSWORD, seed_demo
    first = seed_demo(db_session)
    second = seed_demo(db_session)
    assert first == second  # counts stable, nothing duplicated
    assert first["wholesale"]["customers"] == 3
    assert first["wholesale"]["invoices"] == 5
    assert first["wholesale"]["payments"] == 2
    assert first["wholesale"]["expenses"] == 3
    assert len(first["businesses"]) == 2

    # Demo login works and workspace selection sees BOTH businesses.
    login = client.post("/api/v1/auth/login",
                        json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    memberships = client.get("/api/v1/businesses", headers=auth(token)).json()
    assert {m["business"]["name"] for m in memberships} == {
        "Ahmed Wholesale Traders", "Ahmed Retail Store"}
    wholesale_id = next(m["business"]["id"] for m in memberships
                        if m["business"]["name"] == "Ahmed Wholesale Traders")
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": wholesale_id})
    token = sel.json()["access_token"]
    summary = client.get(
        "/api/v1/finance/summary?date_from=2020-01-01"
        f"&date_to={TODAY + timedelta(days=1)}", headers=auth(token)).json()
    assert summary["total_invoiced"] == "162000.00"
    assert summary["payments_collected"] == "60000.00"
    assert summary["outstanding_receivables"] == "102000.00"
    assert summary["overdue_amount"] == "90000.00"
    # One pending reminder approval is waiting in the inbox.
    approvals = client.get("/api/v1/approvals?status=pending",
                           headers=auth(token)).json()
    pending = approvals["items"] if isinstance(approvals, dict) else approvals
    assert len(pending) == 1
    assert pending[0]["proposed_payload"]["outstanding_amount"] == "50000.00"
