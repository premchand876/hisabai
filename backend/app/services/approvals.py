"""Phase 7 approval/reminder service — the human-in-the-loop gate.

Rules (documented, tested):
- A reminder draft and its pending approval are created atomically; nothing
  is sent while pending or rejected.
- Approving EXECUTES the action after send-time revalidation: membership
  permission, invoice still issued with outstanding > 0, recipient present
  (email/WhatsApp channels), and the outstanding amount still equals the
  approved snapshot. If the invoice was paid meanwhile, or the amount
  changed (partial payment), the send is BLOCKED as stale — a fresh draft
  and re-approval are required. Nothing is sent in either case.
- Double approve / double send is idempotent: one outbox row, one send.
- Self-approval by the owner is allowed (single-owner SMEs) but the actor
  is always recorded in decided_by + audit log.
- Default MESSAGE_PROVIDER=test sends are SIMULATED (simulated=true,
  SIMULATED- reference) and labelled as such everywhere.
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.exceptions import AppError
from app.core.permissions import Role, has_permission
from app.finance import business_today, derive_invoice_status, money
from app.integrations.notifications import get_adapter
from app.models import (Approval, Business, BusinessMembership, Customer,
                        Invoice, NotificationOutbox, Payment,
                        PaymentAllocation, Reminder)
from app.models.base import utcnow
from app.services.audit import audit
from app.services.reminder_text import LANGUAGES, render_reminder

CHANNELS = ("test", "email", "whatsapp")
ZERO = Decimal("0.00")


def _not_found(what="Record"):
    return AppError("NOT_FOUND", f"{what} not found", 404)


def can(membership: BusinessMembership, permission: str) -> bool:
    return has_permission(Role(membership.role), permission,
                          list(membership.permissions or []))


def _business(db: Session, m: BusinessMembership) -> Business:
    return db.get(Business, m.business_id)


def _today(db, m):
    return business_today(_business(db, m).timezone)


def get_invoice(db, business_id, invoice_id) -> Invoice:
    inv = db.scalar(select(Invoice).where(
        Invoice.id == invoice_id, Invoice.business_id == business_id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer)))
    if inv is None:
        raise _not_found("Invoice")
    return inv


def get_reminder(db, business_id, reminder_id) -> Reminder:
    r = db.scalar(select(Reminder).where(
        Reminder.id == reminder_id, Reminder.business_id == business_id))
    if r is None:
        raise _not_found("Reminder")
    return r


def get_approval(db, business_id, approval_id) -> Approval:
    a = db.scalar(select(Approval).where(
        Approval.id == approval_id, Approval.business_id == business_id))
    if a is None:
        raise _not_found("Approval")
    return a


def approval_for_reminder(db, reminder: Reminder) -> Approval | None:
    return db.scalar(select(Approval).where(
        Approval.business_id == reminder.business_id,
        Approval.action_type == "send_reminder",
        Approval.target_type == "reminder",
        Approval.target_id == reminder.id)
        .order_by(Approval.created_at.desc()))


def _snapshot(db, m, reminder: Reminder, inv: Invoice, outstanding) -> dict:
    return {
        "reminder_id": str(reminder.id),
        "customer_id": str(reminder.customer_id),
        "customer_name": inv.customer.name if inv.customer else "",
        "invoice_id": str(inv.id), "invoice_number": inv.invoice_number,
        "outstanding_amount": str(money(outstanding)),
        "invoice_total": str(money(inv.total)),
        "currency_code": inv.currency_code, "due_date": str(inv.due_date),
        "language": reminder.language, "channel": reminder.channel,
        "recipient": reminder.recipient,
        "message_text": reminder.message_text,
        "simulated": (settings.message_provider or "test").lower() == "test",
    }


def _expiry():
    return utcnow() + timedelta(hours=settings.approval_expire_hours)


def create_reminder_draft(db: Session, m: BusinessMembership, *,
                          invoice_id, language="en", channel="test",
                          recipient=None, message_text=None,
                          idempotency_key=None, source="api"):
    """Create reminder(pending_approval) + approval(pending) atomically."""
    if language not in LANGUAGES:
        raise AppError("VALIDATION_ERROR", f"language must be one of {LANGUAGES}", 400)
    if channel not in CHANNELS:
        raise AppError("VALIDATION_ERROR", f"channel must be one of {CHANNELS}", 400)
    if idempotency_key:
        existing = db.scalar(select(Reminder).where(
            Reminder.business_id == m.business_id,
            Reminder.idempotency_key == idempotency_key))
        if existing is not None:
            return existing, approval_for_reminder(db, existing), False
    inv = get_invoice(db, m.business_id, invoice_id)
    derived = derive_invoice_status(inv, _today(db, m))
    outstanding = derived["outstanding_amount"]
    if inv.lifecycle != "issued":
        raise AppError("CONFLICT", "Reminders can only be drafted for issued invoices", 409)
    if outstanding <= 0:
        raise AppError("CONFLICT", "Invoice has no outstanding balance to remind about", 409)
    customer = inv.customer
    if recipient is None:
        recipient = (customer.email if channel == "email"
                     else customer.phone or customer.email)
    text = message_text or render_reminder(
        language, customer=customer.name, business=_business(db, m).name,
        invoice_number=inv.invoice_number, currency=inv.currency_code,
        total=inv.total, due_date=inv.due_date, outstanding=outstanding)
    reminder = Reminder(
        business_id=m.business_id, customer_id=inv.customer_id,
        invoice_id=inv.id, language=language, channel=channel,
        recipient=recipient, message_text=text, status="pending_approval",
        idempotency_key=idempotency_key, created_by=m.user_id)
    db.add(reminder)
    db.flush()
    approval = Approval(
        business_id=m.business_id, action_type="send_reminder",
        target_type="reminder", target_id=reminder.id,
        proposed_payload=_snapshot(db, m, reminder, inv, outstanding),
        status="pending", requested_by=m.user_id, expires_at=_expiry(),
        idempotency_key=(f"reminder:{idempotency_key}" if idempotency_key else None))
    db.add(approval)
    db.flush()
    audit(db, action="reminder.draft", entity_type="reminder",
          entity_id=reminder.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"invoice_number": inv.invoice_number,
                   "outstanding_amount": str(money(outstanding)),
                   "language": language, "channel": channel, "source": source})
    audit(db, action="approval.create", entity_type="approval",
          entity_id=approval.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"action_type": "send_reminder",
                   "reminder_id": str(reminder.id)})
    db.commit()
    db.refresh(reminder); db.refresh(approval)
    return reminder, approval, True


def edit_reminder(db: Session, m: BusinessMembership, reminder_id, *,
                  message_text=None, recipient=None, language=None,
                  channel=None):
    reminder = get_reminder(db, m.business_id, reminder_id)
    if reminder.status not in ("draft", "pending_approval"):
        raise AppError("CONFLICT",
                       f"Reminder in status '{reminder.status}' cannot be edited", 409)
    inv = get_invoice(db, m.business_id, reminder.invoice_id)
    outstanding = derive_invoice_status(inv, _today(db, m))["outstanding_amount"]
    if language is not None:
        if language not in LANGUAGES:
            raise AppError("VALIDATION_ERROR", f"language must be one of {LANGUAGES}", 400)
        reminder.language = language
        if message_text is None:  # regenerate in the new language
            reminder.message_text = render_reminder(
                language, customer=inv.customer.name,
                business=_business(db, m).name,
                invoice_number=inv.invoice_number, currency=inv.currency_code,
                total=inv.total, due_date=inv.due_date, outstanding=outstanding)
    if channel is not None:
        if channel not in CHANNELS:
            raise AppError("VALIDATION_ERROR", f"channel must be one of {CHANNELS}", 400)
        reminder.channel = channel
    if message_text is not None:
        if not message_text.strip():
            raise AppError("VALIDATION_ERROR", "message_text cannot be empty", 400)
        reminder.message_text = message_text
    if recipient is not None:
        reminder.recipient = recipient or None
    approval = approval_for_reminder(db, reminder)
    if approval is not None and approval.status == "pending":
        approval.proposed_payload = _snapshot(db, m, reminder, inv, outstanding)
    audit(db, action="reminder.edit", entity_type="reminder",
          entity_id=reminder.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"language": reminder.language, "channel": reminder.channel})
    db.commit(); db.refresh(reminder)
    return reminder, approval


def create_record_payment_approval(db: Session, m: BusinessMembership, *,
                                   customer: Customer, amount: Decimal,
                                   currency_code: str, payment_date=None,
                                   method="cash", source="agent"):
    approval = Approval(
        business_id=m.business_id, action_type="record_payment",
        target_type="customer", target_id=customer.id,
        proposed_payload={
            "customer_id": str(customer.id), "customer_name": customer.name,
            "amount": str(money(amount)), "currency_code": currency_code,
            "payment_date": str(payment_date or _today(db, m)),
            "method": method,
            "allocation_strategy": "oldest_open_invoice_first",
            "source": source},
        status="pending", requested_by=m.user_id, expires_at=_expiry())
    db.add(approval); db.flush()
    audit(db, action="approval.create", entity_type="approval",
          entity_id=approval.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"action_type": "record_payment",
                   "customer_name": customer.name,
                   "amount": str(money(amount)), "source": source})
    db.commit(); db.refresh(approval)
    return approval


# ---------------- execution ----------------

def _block_stale(db, m, approval, reminder, reason):
    reminder.status = "failed"
    reminder.failure_reason = reason
    approval.status = "failed"
    approval.execution_result = {"blocked": True, "stale": True, "reason": reason,
                                 "simulated": False, "sent": False}
    audit(db, action="reminder.send_blocked", entity_type="reminder",
          entity_id=reminder.id, actor_user_id=m.user_id,
          business_id=m.business_id, summary={"reason": reason})
    audit(db, action="approval.failed", entity_type="approval",
          entity_id=approval.id, actor_user_id=m.user_id,
          business_id=m.business_id, summary={"reason": reason})
    db.commit()
    raise AppError("STALE_REMINDER", reason, 409)


def _execute_send(db, m, approval: Approval, reminder: Reminder):
    """Send-time revalidation + adapter send. Caller has marked approval
    approved. Raises AppError(409) when stale-blocked."""
    if reminder.status == "sent":
        return reminder  # idempotent: already sent once
    inv = get_invoice(db, m.business_id, reminder.invoice_id)
    derived = derive_invoice_status(inv, _today(db, m))
    outstanding = derived["outstanding_amount"]
    snapshot_amount = Decimal(
        str(approval.proposed_payload.get("outstanding_amount", "0")))
    if inv.lifecycle != "issued" or outstanding <= 0:
        _block_stale(db, m, approval, reminder,
                     f"Invoice {inv.invoice_number} no longer has an "
                     "outstanding balance (paid or void). Reminder was "
                     "NOT sent.")
    if money(outstanding) != money(snapshot_amount):
        _block_stale(db, m, approval, reminder,
                     f"Outstanding amount changed from "
                     f"{money(snapshot_amount)} to {money(outstanding)} "
                     f"for invoice {inv.invoice_number} since the draft "
                     "was approved. Reminder was NOT sent — create a "
                     "fresh draft for re-approval.")
    if reminder.channel in ("email", "whatsapp") and not reminder.recipient:
        _block_stale(db, m, approval, reminder,
                     f"No recipient for {reminder.channel} channel. "
                     "Reminder was NOT sent.")
    outbox = db.scalar(select(NotificationOutbox).where(
        NotificationOutbox.reminder_id == reminder.id,
        NotificationOutbox.business_id == m.business_id)
        .order_by(NotificationOutbox.created_at.desc()))
    if outbox is not None and outbox.status == "sent":
        return reminder
    if outbox is None:
        outbox = NotificationOutbox(
            business_id=m.business_id, reminder_id=reminder.id,
            channel=reminder.channel, recipient=reminder.recipient,
            payload=dict(approval.proposed_payload), status="queued")
        db.add(outbox); db.flush()
    if outbox.attempts >= settings.notification_max_attempts:
        raise AppError("CONFLICT",
                       "Maximum send attempts reached for this reminder", 409)
    reminder.status = "sending"
    outbox.attempts += 1
    outbox.channel = reminder.channel
    outbox.recipient = reminder.recipient
    outbox.payload = dict(approval.proposed_payload)
    result = get_adapter(reminder.channel).send(
        channel=reminder.channel, recipient=reminder.recipient,
        message_text=reminder.message_text,
        payload=dict(approval.proposed_payload))
    if result.ok:
        outbox.status = "sent"; outbox.provider_ref = result.provider_message_id
        outbox.simulated = result.simulated; outbox.sent_at = utcnow()
        outbox.last_error = None
        reminder.status = "sent"; reminder.provider = result.provider
        reminder.provider_message_id = result.provider_message_id
        reminder.simulated = result.simulated; reminder.sent_at = utcnow()
        reminder.failure_reason = None
        approval.status = "executed"; approval.executed_at = utcnow()
        approval.execution_result = {
            "sent": True, "simulated": result.simulated,
            "provider": result.provider,
            "provider_message_id": result.provider_message_id,
            "label": "SIMULATED" if result.simulated else "SENT",
            "outbox_id": str(outbox.id), "attempts": outbox.attempts}
        audit(db, action="reminder.sent", entity_type="reminder",
              entity_id=reminder.id, actor_user_id=m.user_id,
              business_id=m.business_id,
              summary={"simulated": result.simulated,
                       "provider": result.provider,
                       "provider_message_id": result.provider_message_id})
        audit(db, action="approval.executed", entity_type="approval",
              entity_id=approval.id, actor_user_id=m.user_id,
              business_id=m.business_id,
              summary={"action_type": "send_reminder",
                       "simulated": result.simulated})
        db.commit(); db.refresh(reminder); db.refresh(approval)
        return reminder
    # Adapter failure: reminder failed, approval stays approved for retry.
    outbox.status = "failed"; outbox.last_error = result.error
    reminder.status = "failed"; reminder.failure_reason = result.error
    reminder.provider = result.provider; reminder.simulated = False
    approval.execution_result = {"sent": False, "simulated": False,
                                 "error": result.error,
                                 "attempts": outbox.attempts}
    audit(db, action="reminder.send_failed", entity_type="reminder",
          entity_id=reminder.id, actor_user_id=m.user_id,
          business_id=m.business_id, summary={"error": result.error})
    db.commit(); db.refresh(reminder); db.refresh(approval)
    raise AppError("SEND_FAILED", result.error or "Send failed", 502)


def _execute_record_payment(db, m, approval: Approval):
    payload = approval.proposed_payload or {}
    key = f"approval-{approval.id}"
    existing = db.scalar(select(Payment).where(
        Payment.business_id == m.business_id,
        Payment.idempotency_key == key)
        .options(selectinload(Payment.allocations)))
    if existing is not None:
        approval.status = "executed"
        approval.executed_at = approval.executed_at or utcnow()
        approval.execution_result = {"payment_id": str(existing.id),
                                     "amount": str(money(existing.amount)),
                                     "idempotent_replay": True}
        db.commit(); db.refresh(approval)
        return approval
    customer = db.scalar(select(Customer).where(
        Customer.id == uuid.UUID(str(payload["customer_id"])),
        Customer.business_id == m.business_id))
    if customer is None:
        approval.status = "failed"
        approval.execution_result = {"blocked": True,
                                     "reason": "Customer no longer exists"}
        db.commit()
        raise AppError("NOT_FOUND", "Customer not found", 404)
    amount = money(Decimal(str(payload["amount"])))
    currency = payload.get("currency_code") or _business(db, m).currency_code
    try:
        pay_date = date.fromisoformat(str(payload.get("payment_date")))
    except (ValueError, TypeError):
        pay_date = _today(db, m)
    invoices = db.scalars(select(Invoice).where(
        Invoice.business_id == m.business_id,
        Invoice.customer_id == customer.id,
        Invoice.lifecycle == "issued",
        Invoice.currency_code == currency)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment))
        .order_by(Invoice.due_date, Invoice.issue_date)).all()
    remaining = amount
    allocations = []
    for inv in invoices:  # oldest open invoice first
        if remaining <= 0:
            break
        outstanding = derive_invoice_status(inv, _today(db, m))["outstanding_amount"]
        if outstanding <= 0:
            continue
        take = min(remaining, outstanding)
        allocations.append((inv, money(take)))
        remaining = money(remaining - take)
    payment = Payment(
        business_id=m.business_id, customer_id=customer.id, amount=amount,
        currency_code=currency, payment_date=pay_date,
        method=payload.get("method") or "cash",
        notes="Recorded via approved agent proposal",
        idempotency_key=key, created_by=m.user_id)
    payment.allocations = [PaymentAllocation(
        business_id=m.business_id, invoice_id=inv.id,
        allocated_amount=take, created_by=m.user_id)
        for inv, take in allocations]
    db.add(payment); db.flush()
    allocated_total = money(amount - remaining)
    approval.status = "executed"; approval.executed_at = utcnow()
    approval.execution_result = {
        "payment_id": str(payment.id), "amount": str(amount),
        "allocated_amount": str(allocated_total),
        "unallocated_amount": str(remaining),
        "allocations": [{"invoice_id": str(inv.id),
                         "invoice_number": inv.invoice_number,
                         "allocated_amount": str(take)}
                        for inv, take in allocations]}
    audit(db, action="payment.create", entity_type="payment",
          entity_id=payment.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"amount": str(amount), "via_approval": str(approval.id),
                   "allocations": len(allocations)})
    audit(db, action="approval.executed", entity_type="approval",
          entity_id=approval.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"action_type": "record_payment",
                   "payment_id": str(payment.id)})
    db.commit(); db.refresh(approval)
    return approval


def approve(db: Session, m: BusinessMembership, approval_id, note=None):
    approval = get_approval(db, m.business_id, approval_id)
    needed = ("reminder:approve" if approval.action_type == "send_reminder"
              else "payment:record")
    if not can(m, needed):
        raise AppError("FORBIDDEN", f"Missing permission: {needed}", 403)
    if approval.status == "executed":
        return approval  # idempotent double-approve
    if approval.status in ("rejected", "cancelled", "failed"):
        raise AppError("CONFLICT",
                       f"Approval is {approval.status} and cannot be approved", 409)
    if approval.status == "pending":
        if approval.expires_at is not None:
            expires = approval.expires_at
            if expires.tzinfo is None:
                from datetime import timezone
                expires = expires.replace(tzinfo=timezone.utc)
            if expires < utcnow():
                approval.status = "cancelled"
                approval.decided_by = m.user_id
                approval.decided_at = utcnow()
                approval.decision_note = note
                approval.execution_result = {"blocked": True, "expired": True,
                                             "sent": False}
                if approval.action_type == "send_reminder" and approval.target_id:
                    r = db.get(Reminder, approval.target_id)
                    if r is not None and r.status == "pending_approval":
                        r.status = "failed"
                        r.failure_reason = "Approval expired before decision"
                audit(db, action="approval.expired", entity_type="approval",
                      entity_id=approval.id, actor_user_id=m.user_id,
                      business_id=m.business_id)
                db.commit()
                raise AppError("APPROVAL_EXPIRED",
                               "This approval has expired and cannot execute", 409)
        approval.status = "approved"
        approval.decided_by = m.user_id
        approval.decided_at = utcnow()
        approval.decision_note = note
        audit(db, action="approval.approve", entity_type="approval",
              entity_id=approval.id, actor_user_id=m.user_id,
              business_id=m.business_id,
              summary={"action_type": approval.action_type,
                       "self_approved": approval.requested_by == m.user_id})
        db.flush()
    # status == approved: execute (also resumes after adapter failure)
    if approval.action_type == "send_reminder":
        reminder = get_reminder(db, m.business_id, approval.target_id)
        reminder.approved_by = m.user_id
        if reminder.status == "pending_approval":
            reminder.status = "approved"
        db.flush()
        _execute_send(db, m, approval, reminder)
        db.refresh(approval)
        return approval
    if approval.action_type == "record_payment":
        return _execute_record_payment(db, m, approval)
    raise AppError("VALIDATION_ERROR",
                   f"Unknown action_type {approval.action_type}", 400)


def reject(db: Session, m: BusinessMembership, approval_id, note=None):
    approval = get_approval(db, m.business_id, approval_id)
    needed = ("reminder:approve" if approval.action_type == "send_reminder"
              else "payment:record")
    if not can(m, needed):
        raise AppError("FORBIDDEN", f"Missing permission: {needed}", 403)
    if approval.status == "rejected":
        return approval
    if approval.status != "pending":
        raise AppError("CONFLICT",
                       f"Approval is {approval.status} and cannot be rejected", 409)
    approval.status = "rejected"
    approval.decided_by = m.user_id
    approval.decided_at = utcnow()
    approval.decision_note = note
    if approval.action_type == "send_reminder" and approval.target_id:
        r = db.get(Reminder, approval.target_id)
        if r is not None and r.status in ("draft", "pending_approval"):
            r.status = "rejected"
    audit(db, action="approval.reject", entity_type="approval",
          entity_id=approval.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"action_type": approval.action_type})
    db.commit(); db.refresh(approval)
    return approval


def send_reminder(db: Session, m: BusinessMembership, reminder_id):
    reminder = get_reminder(db, m.business_id, reminder_id)
    if reminder.status == "sent":
        return reminder  # idempotent
    approval = approval_for_reminder(db, reminder)
    if approval is None or approval.status not in ("approved", "executed"):
        raise AppError(
            "CONFLICT",
            "Reminder cannot be sent without an approved approval "
            f"(reminder status: {reminder.status}). Nothing was sent.", 409)
    if not can(m, "reminder:approve"):
        raise AppError("FORBIDDEN", "Missing permission: reminder:approve", 403)
    return _execute_send(db, m, approval, reminder)


def retry_reminder(db: Session, m: BusinessMembership, reminder_id):
    reminder = get_reminder(db, m.business_id, reminder_id)
    if reminder.status == "sent":
        return reminder
    if reminder.status != "failed":
        raise AppError("CONFLICT",
                       f"Only failed reminders can be retried "
                       f"(status: {reminder.status})", 409)
    approval = approval_for_reminder(db, reminder)
    if approval is None or approval.status != "approved":
        raise AppError(
            "CONFLICT",
            "This reminder cannot be retried — its approval is not in an "
            "approved state (stale/expired/rejected). Create a fresh draft.", 409)
    if not can(m, "reminder:approve"):
        raise AppError("FORBIDDEN", "Missing permission: reminder:approve", 403)
    return _execute_send(db, m, approval, reminder)
