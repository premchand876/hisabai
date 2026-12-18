"""Phase 7 approvals + reminders API. Tenant-scoped; cross-tenant 404.
Pending/rejected reminders cannot be sent (409). Test-mode sends are
labelled SIMULATED in every response."""
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.deps import DbSession, require_permission
from app.core.exceptions import AppError
from app.finance import business_today, derive_invoice_status
from app.models import Approval, Business, Invoice, PaymentAllocation, Reminder
from app.schemas.approvals import (ApprovalDecisionIn, ApprovalOut,
                                   ReminderDraftIn, ReminderOut,
                                   ReminderUpdateIn)
from app.services import approvals as svc

reminders_router = APIRouter(prefix="/reminders", tags=["reminders"])
approvals_router = APIRouter(prefix="/approvals", tags=["approvals"])


def _page(items, total, limit, offset):
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _reminder_out(db: Session, m, r: Reminder) -> ReminderOut:
    inv = db.scalar(select(Invoice).where(
        Invoice.id == r.invoice_id, Invoice.business_id == m.business_id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer)))
    approval = svc.approval_for_reminder(db, r)
    biz = db.get(Business, m.business_id)
    outstanding = None
    if inv is not None:
        outstanding = derive_invoice_status(
            inv, business_today(biz.timezone))["outstanding_amount"]
    label = ""
    if r.status == "sent":
        label = "SIMULATED" if r.simulated else "SENT"
    elif (approval is not None and approval.proposed_payload.get("simulated")):
        label = "SIMULATED (test mode)"
    return ReminderOut(
        id=r.id, business_id=r.business_id, customer_id=r.customer_id,
        invoice_id=r.invoice_id,
        customer_name=inv.customer.name if inv and inv.customer else "",
        invoice_number=inv.invoice_number if inv else "",
        outstanding_amount=outstanding,
        currency_code=inv.currency_code if inv else biz.currency_code,
        language=r.language, channel=r.channel, recipient=r.recipient,
        message_text=r.message_text, status=r.status, provider=r.provider,
        provider_message_id=r.provider_message_id, simulated=r.simulated,
        delivery_label=label, failure_reason=r.failure_reason,
        approval_id=approval.id if approval else None,
        approval_status=approval.status if approval else None,
        created_by=r.created_by, approved_by=r.approved_by,
        sent_at=r.sent_at, created_at=r.created_at, updated_at=r.updated_at)


def _approval_out(db: Session, m, a: Approval) -> ApprovalOut:
    reminder = None
    if a.action_type == "send_reminder" and a.target_id:
        r = db.scalar(select(Reminder).where(
            Reminder.id == a.target_id, Reminder.business_id == m.business_id))
        if r is not None:
            reminder = _reminder_out(db, m, r)
    return ApprovalOut(
        id=a.id, business_id=a.business_id, action_type=a.action_type,
        target_type=a.target_type, target_id=a.target_id,
        proposed_payload=a.proposed_payload or {}, status=a.status,
        requested_by=a.requested_by, decided_by=a.decided_by,
        decision_note=a.decision_note, expires_at=a.expires_at,
        decided_at=a.decided_at, executed_at=a.executed_at,
        execution_result=a.execution_result or {}, reminder=reminder,
        created_at=a.created_at, updated_at=a.updated_at)


# ---------------- reminders ----------------

@reminders_router.get("")
def list_reminders(db: DbSession,
                   m=Depends(require_permission("reminder:draft")),
                   status: str | None = None,
                   limit: int = Query(50, ge=1, le=200),
                   offset: int = Query(0, ge=0)):
    q = select(Reminder).where(Reminder.business_id == m.business_id)
    if status:
        q = q.where(Reminder.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Reminder.created_at.desc())
                      .limit(limit).offset(offset)).all()
    return _page([_reminder_out(db, m, r) for r in rows], total, limit, offset)


@reminders_router.post("/draft", status_code=201)
def draft_reminder(body: ReminderDraftIn, db: DbSession, response: Response,
                   m=Depends(require_permission("reminder:draft"))):
    reminder, approval, created = svc.create_reminder_draft(
        db, m, invoice_id=body.invoice_id, language=body.language,
        channel=body.channel, recipient=body.recipient,
        message_text=body.message_text,
        idempotency_key=body.idempotency_key, source="api")
    if not created:
        response.status_code = 200
    return {"reminder": _reminder_out(db, m, reminder),
            "approval": _approval_out(db, m, approval) if approval else None}


@reminders_router.get("/{reminder_id}")
def get_reminder(reminder_id: uuid.UUID, db: DbSession,
                 m=Depends(require_permission("reminder:draft"))):
    return _reminder_out(db, m, svc.get_reminder(db, m.business_id, reminder_id))


@reminders_router.patch("/{reminder_id}")
def edit_reminder(reminder_id: uuid.UUID, body: ReminderUpdateIn, db: DbSession,
                  m=Depends(require_permission("reminder:draft"))):
    reminder, _ = svc.edit_reminder(
        db, m, reminder_id, message_text=body.message_text,
        recipient=body.recipient, language=body.language, channel=body.channel)
    return _reminder_out(db, m, reminder)


@reminders_router.post("/{reminder_id}/send")
def send_reminder(reminder_id: uuid.UUID, db: DbSession,
                  m=Depends(require_permission("reminder:draft"))):
    return _reminder_out(db, m, svc.send_reminder(db, m, reminder_id))


@reminders_router.post("/{reminder_id}/retry")
def retry_reminder(reminder_id: uuid.UUID, db: DbSession,
                   m=Depends(require_permission("reminder:draft"))):
    return _reminder_out(db, m, svc.retry_reminder(db, m, reminder_id))


# ---------------- approvals ----------------

@approvals_router.get("")
def list_approvals(db: DbSession,
                   m=Depends(require_permission("reminder:draft")),
                   status: str | None = None,
                   limit: int = Query(50, ge=1, le=200),
                   offset: int = Query(0, ge=0)):
    q = select(Approval).where(Approval.business_id == m.business_id)
    if status:
        q = q.where(Approval.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Approval.created_at.desc())
                      .limit(limit).offset(offset)).all()
    return _page([_approval_out(db, m, a) for a in rows], total, limit, offset)


@approvals_router.get("/{approval_id}")
def get_approval(approval_id: uuid.UUID, db: DbSession,
                 m=Depends(require_permission("reminder:draft"))):
    return _approval_out(db, m, svc.get_approval(db, m.business_id, approval_id))


@approvals_router.post("/{approval_id}/approve")
def approve(approval_id: uuid.UUID, body: ApprovalDecisionIn, db: DbSession,
            m=Depends(require_permission("reminder:draft"))):
    # Fine-grained permission (reminder:approve / payment:record) is
    # enforced inside the service per action type.
    return _approval_out(db, m, svc.approve(db, m, approval_id, note=body.note))


@approvals_router.post("/{approval_id}/reject")
def reject(approval_id: uuid.UUID, body: ApprovalDecisionIn, db: DbSession,
           m=Depends(require_permission("reminder:draft"))):
    return _approval_out(db, m, svc.reject(db, m, approval_id, note=body.note))
