"""Phase 7: approvals + reminders + SIMULATED notifications.

Gate rules under test: pending/rejected cannot send; approve executes once
(double-approve idempotent, one outbox); stale (paid meanwhile) and
amount-changed sends are blocked with nothing sent; staff cannot approve;
cross-tenant 404; record-payment approval executes once; expired approval
cannot execute; EN/Urdu/Roman Urdu drafts carry exact amounts.
"""
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.finance import business_today
from app.models import AuditLog, NotificationOutbox
from app.models.base import utcnow

PW = "StrongPass123"
TODAY = business_today("Asia/Karachi")


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def setup_owner(client, email="owner@example.pk", biz="Ali Traders"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": "Owner", "email": email, "password": PW})
    token = r.json()["access_token"]
    bizr = client.post("/api/v1/businesses", headers=auth(token),
                       json={"name": biz, "business_type": "wholesaler"}).json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": bizr["business"]["id"]}).json()
    return sel["access_token"], bizr["business"]["id"]


def seed(client, token, phone="03001234567"):
    def post(path, payload):
        r = client.post(path, headers=auth(token), json=payload)
        assert r.status_code == 201, r.text
        return r.json()
    cust = post("/api/v1/customers",
                {"name": "Bilal Stores", "phone": phone,
                 "email": "bilal@example.pk"})
    inv = post("/api/v1/invoices", {
        "customer_id": cust["id"], "invoice_number": "INV-OLD",
        "issue_date": str(TODAY - timedelta(days=40)),
        "due_date": str(TODAY - timedelta(days=10)), "lifecycle": "issued",
        "items": [{"description": "Goods", "quantity": "1",
                   "unit_price": "100000"}]})
    post("/api/v1/payments", {
        "customer_id": cust["id"], "amount": "40000",
        "payment_date": str(TODAY - timedelta(days=5)),
        "method": "bank_transfer",
        "allocations": [{"invoice_id": inv["id"], "amount": "40000"}]})
    return cust, inv  # outstanding 60,000 overdue


def draft(client, token, inv, **kw):
    r = client.post("/api/v1/reminders/draft", headers=auth(token),
                    json={"invoice_id": inv["id"], **kw})
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, token, cust, inv, amount):
    r = client.post("/api/v1/payments", headers=auth(token), json={
        "customer_id": cust["id"], "amount": str(amount),
        "payment_date": str(TODAY), "method": "cash",
        "allocations": [{"invoice_id": inv["id"], "amount": str(amount)}]})
    assert r.status_code == 201, r.text
    return r.json()


def test_draft_pending_cannot_send_then_approve_simulated_once(client, db_session):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv, language="ur-roman")
    rem, appr = body["reminder"], body["approval"]
    assert rem["status"] == "pending_approval"
    assert appr["status"] == "pending"
    assert appr["proposed_payload"]["outstanding_amount"] == "60000.00"
    assert "60,000.00" in rem["message_text"]
    assert "SIMULATED" in rem["delivery_label"]

    send = client.post(f"/api/v1/reminders/{rem['id']}/send", headers=auth(token))
    assert send.status_code == 409 and "Nothing was sent" in send.text

    ok = client.post(f"/api/v1/approvals/{appr['id']}/approve",
                     headers=auth(token), json={})
    assert ok.status_code == 200, ok.text
    done = ok.json()
    assert done["status"] == "executed"
    assert done["execution_result"]["simulated"] is True
    assert done["execution_result"]["label"] == "SIMULATED"
    assert done["reminder"]["status"] == "sent"
    assert done["reminder"]["simulated"] is True
    assert done["reminder"]["provider"] == "test"
    assert done["reminder"]["provider_message_id"].startswith("SIMULATED-")
    assert done["reminder"]["delivery_label"] == "SIMULATED"

    # double approve + double send: idempotent, still exactly one outbox
    again = client.post(f"/api/v1/approvals/{appr['id']}/approve",
                        headers=auth(token), json={})
    assert again.status_code == 200 and again.json()["status"] == "executed"
    resend = client.post(f"/api/v1/reminders/{rem['id']}/send", headers=auth(token))
    assert resend.status_code == 200 and resend.json()["status"] == "sent"
    outbox = db_session.scalars(select(NotificationOutbox)).all()
    assert len(outbox) == 1 and outbox[0].status == "sent"
    assert outbox[0].attempts == 1 and outbox[0].simulated is True

    actions = {a.action for a in db_session.scalars(select(AuditLog)).all()}
    assert {"reminder.draft", "approval.create", "approval.approve",
            "reminder.sent", "approval.executed"} <= actions


def test_rejected_cannot_send_and_edit_reflected(client):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv)
    rem, appr = body["reminder"], body["approval"]
    edited = client.patch(f"/api/v1/reminders/{rem['id']}", headers=auth(token),
                          json={"message_text": "Custom reminder: PKR 60,000 due.",
                                "recipient": "03219998877"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["message_text"].startswith("Custom reminder")
    got = client.get(f"/api/v1/approvals/{appr['id']}", headers=auth(token)).json()
    assert got["proposed_payload"]["message_text"].startswith("Custom reminder")
    assert got["proposed_payload"]["recipient"] == "03219998877"

    rej = client.post(f"/api/v1/approvals/{appr['id']}/reject",
                      headers=auth(token), json={"note": "Not now"})
    assert rej.status_code == 200 and rej.json()["status"] == "rejected"
    assert rej.json()["reminder"]["status"] == "rejected"
    send = client.post(f"/api/v1/reminders/{rem['id']}/send", headers=auth(token))
    assert send.status_code == 409
    approve = client.post(f"/api/v1/approvals/{appr['id']}/approve",
                          headers=auth(token), json={})
    assert approve.status_code == 409


def test_stale_paid_meanwhile_blocked_nothing_sent(client, db_session):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv)
    pay(client, token, cust, inv, 60000)  # fully paid after draft
    r = client.post(f"/api/v1/approvals/{body['approval']['id']}/approve",
                    headers=auth(token), json={})
    assert r.status_code == 409, r.text
    assert "NOT sent" in r.text
    rem = client.get(f"/api/v1/reminders/{body['reminder']['id']}",
                     headers=auth(token)).json()
    assert rem["status"] == "failed" and rem["sent_at"] is None
    appr = client.get(f"/api/v1/approvals/{body['approval']['id']}",
                      headers=auth(token)).json()
    assert appr["status"] == "failed"
    assert appr["execution_result"]["stale"] is True
    assert db_session.scalars(select(NotificationOutbox)).all() == []


def test_amount_changed_blocked_requires_fresh_draft(client, db_session):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv)
    pay(client, token, cust, inv, 10000)  # outstanding 60k -> 50k
    r = client.post(f"/api/v1/approvals/{body['approval']['id']}/approve",
                    headers=auth(token), json={})
    assert r.status_code == 409 and "fresh draft" in r.text
    assert db_session.scalars(select(NotificationOutbox)).all() == []
    # fresh draft snapshots the new amount and approves cleanly
    body2 = draft(client, token, inv)
    assert body2["approval"]["proposed_payload"]["outstanding_amount"] == "50000.00"
    ok = client.post(f"/api/v1/approvals/{body2['approval']['id']}/approve",
                     headers=auth(token), json={})
    assert ok.status_code == 200 and ok.json()["status"] == "executed"


def test_staff_cannot_approve_and_cross_tenant_404(client):
    token, biz_id = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv)
    rem_id, appr_id = body["reminder"]["id"], body["approval"]["id"]

    client.post("/api/v1/auth/register", json={
        "full_name": "Staff", "email": "staff@example.pk", "password": PW})
    added = client.post(f"/api/v1/businesses/{biz_id}/members",
                        headers=auth(token),
                        json={"email": "staff@example.pk", "role": "staff"})
    assert added.status_code == 201, added.text
    staff = client.post("/api/v1/auth/login", json={
        "email": "staff@example.pk", "password": PW}).json()
    sel = client.post("/api/v1/auth/select-business",
                      headers=auth(staff["access_token"]),
                      json={"business_id": biz_id}).json()
    st = sel["access_token"]
    assert client.post(f"/api/v1/approvals/{appr_id}/approve",
                       headers=auth(st), json={}).status_code == 403
    assert client.post(f"/api/v1/approvals/{appr_id}/reject",
                       headers=auth(st), json={}).status_code == 403
    assert client.post(f"/api/v1/reminders/{rem_id}/send",
                       headers=auth(st)).status_code == 409

    token_b, _ = setup_owner(client, email="b@example.pk", biz="B Traders")
    for method, path in [("GET", f"/api/v1/reminders/{rem_id}"),
                         ("GET", f"/api/v1/approvals/{appr_id}"),
                         ("POST", f"/api/v1/approvals/{appr_id}/approve"),
                         ("POST", f"/api/v1/reminders/{rem_id}/send")]:
        r = client.request(method, path, headers=auth(token_b),
                           json={} if method == "POST" else None)
        assert r.status_code == 404, (path, r.text)
        assert "Bilal" not in r.text and "INV-OLD" not in r.text
    listed = client.get("/api/v1/approvals", headers=auth(token_b)).json()
    assert listed["total"] == 0


def test_agent_draft_then_approve_and_record_payment_approval(client):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)

    def chat(msg):
        r = client.post("/api/v1/agent/chat", headers=auth(token),
                        json={"message": msg})
        assert r.status_code == 200, r.text
        return r.json()

    r = chat("Bilal Stores ke liye reminder draft banao")
    action = r["proposed_actions"][0]
    assert action["reminder_id"] and action["approval_id"]
    assert action["status"] == "pending_approval"
    ok = client.post(f"/api/v1/approvals/{action['approval_id']}/approve",
                     headers=auth(token), json={})
    assert ok.status_code == 200 and ok.json()["status"] == "executed"
    assert ok.json()["reminder"]["simulated"] is True

    # send via chat without approval is still blocked
    blocked = chat("Send the payment reminder for invoice INV-OLD")
    assert "cannot be sent without an approved" in blocked["answer"]

    # record-payment proposal executes only on approval, exactly once
    prop = chat("Record payment of 20000 from Bilal Stores")
    paction = prop["proposed_actions"][0]
    assert paction["approval_id"]
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert bal["outstanding_balance"] == "60000.00"  # not yet recorded
    done = client.post(f"/api/v1/approvals/{paction['approval_id']}/approve",
                       headers=auth(token), json={})
    assert done.status_code == 200, done.text
    result = done.json()["execution_result"]
    assert result["amount"] == "20000.00"
    assert result["allocated_amount"] == "20000.00"
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert bal["outstanding_balance"] == "40000.00"
    again = client.post(f"/api/v1/approvals/{paction['approval_id']}/approve",
                        headers=auth(token), json={})
    assert again.status_code == 200
    bal = client.get(f"/api/v1/customers/{cust['id']}/balance",
                     headers=auth(token)).json()
    assert bal["outstanding_balance"] == "40000.00"  # no duplicate payment


def test_expired_approval_cannot_execute(client, db_session):
    from app.models import Approval
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv)
    appr = db_session.get(Approval, uuid.UUID(body["approval"]["id"]))
    appr.expires_at = utcnow() - timedelta(hours=1)
    db_session.commit()
    r = client.post(f"/api/v1/approvals/{body['approval']['id']}/approve",
                    headers=auth(token), json={})
    assert r.status_code == 409 and "expired" in r.text.lower()
    rem = client.get(f"/api/v1/reminders/{body['reminder']['id']}",
                     headers=auth(token)).json()
    assert rem["status"] == "failed" and rem["sent_at"] is None
    assert db_session.scalars(select(NotificationOutbox)).all() == []


def test_draft_languages_exact_amounts_and_idempotent_draft(client):
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    for lang, marker in [("en", "outstanding balance is PKR 60,000.00"),
                         ("ur-roman", "Baqi raqam PKR 60,000.00"),
                         ("ur", "بقایا رقم PKR 60,000.00")]:
        body = draft(client, token, inv, language=lang)
        assert marker in body["reminder"]["message_text"], lang
        assert "Bilal Stores" in body["reminder"]["message_text"]
        assert "INV-OLD" in body["reminder"]["message_text"]
    first = draft(client, token, inv, idempotency_key="draft-1")
    r = client.post("/api/v1/reminders/draft", headers=auth(token), json={
        "invoice_id": inv["id"], "idempotency_key": "draft-1"})
    assert r.status_code == 200
    assert r.json()["reminder"]["id"] == first["reminder"]["id"]
    listed = client.get("/api/v1/reminders?status=pending_approval",
                        headers=auth(token)).json()
    assert listed["total"] == 4  # 3 languages + 1 idempotent


def test_email_channel_unconfigured_fails_clearly_then_retry(client, monkeypatch):
    from app.core.config import settings
    token, _ = setup_owner(client)
    cust, inv = seed(client, token)
    body = draft(client, token, inv, channel="email")
    assert body["reminder"]["recipient"] == "bilal@example.pk"
    monkeypatch.setattr(settings, "message_provider", "email")
    r = client.post(f"/api/v1/approvals/{body['approval']['id']}/approve",
                    headers=auth(token), json={})
    assert r.status_code == 502, r.text
    assert "not configured" in r.text and "Nothing was sent" in r.text
    rem = client.get(f"/api/v1/reminders/{body['reminder']['id']}",
                     headers=auth(token)).json()
    assert rem["status"] == "failed" and rem["simulated"] is False
    # back to test mode: retry succeeds as SIMULATED
    monkeypatch.setattr(settings, "message_provider", "test")
    retry = client.post(f"/api/v1/reminders/{body['reminder']['id']}/retry",
                        headers=auth(token))
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "sent"
    assert retry.json()["simulated"] is True
    assert retry.json()["delivery_label"] == "SIMULATED"
