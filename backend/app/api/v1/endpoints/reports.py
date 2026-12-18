"""Phase 8 reports/exports, invoice PDF, and audit-log viewer.

Report reads need report:read; file exports need report:export (staff do not
get it by default). Exports are generated synchronously and audit-logged.
All queries are scoped to the active business; cross-tenant ids 404.
"""
import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.v1.deps import DbSession, require_permission
from app.core.exceptions import AppError
from app.models import AuditLog, Invoice, PaymentAllocation, User
from app.services.audit import audit
from app.services.reports import (REPORT_TYPES, build_report, render_csv,
                                  render_invoice_pdf, render_pdf, render_xlsx)

router = APIRouter(prefix="/reports", tags=["reports"])
invoice_pdf_router = APIRouter(prefix="/invoices", tags=["invoices"])
audit_router = APIRouter(prefix="/audit-logs", tags=["audit"])

MEDIA = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
RENDERERS = {"csv": render_csv, "xlsx": render_xlsx, "pdf": render_pdf}


class ExportRequest(BaseModel):
    report_type: Literal["customers", "invoices", "payments", "expenses",
                         "overdue", "monthly-summary"]
    format: Literal["csv", "xlsx", "pdf"]
    date_from: date | None = None
    date_to: date | None = None
    filters: dict = {}


def _check_range(date_from, date_to):
    if date_from and date_to and date_from > date_to:
        raise AppError("VALIDATION_ERROR",
                       "date_from must be on or before date_to", 400)


def _filters(status=None, customer_id=None, method=None, category=None,
             months=None):
    return {k: v for k, v in {
        "status": status, "customer_id": customer_id, "method": method,
        "category": category, "months": months}.items() if v is not None}


def _report(db, m, report_type, date_from=None, date_to=None, filters=None):
    _check_range(date_from, date_to)
    return build_report(db, m, report_type, date_from, date_to, filters)


@router.get("/customers")
def customers_report(db: DbSession, m=Depends(require_permission("report:read"))):
    return _report(db, m, "customers").as_dict()


@router.get("/invoices")
def invoices_report(db: DbSession, m=Depends(require_permission("report:read")),
                    date_from: date | None = None, date_to: date | None = None,
                    status: str | None = None,
                    customer_id: uuid.UUID | None = None):
    return _report(db, m, "invoices", date_from, date_to,
                   _filters(status=status, customer_id=customer_id)).as_dict()


@router.get("/payments")
def payments_report(db: DbSession, m=Depends(require_permission("report:read")),
                    date_from: date | None = None, date_to: date | None = None,
                    method: str | None = None,
                    customer_id: uuid.UUID | None = None):
    return _report(db, m, "payments", date_from, date_to,
                   _filters(method=method, customer_id=customer_id)).as_dict()


@router.get("/expenses")
def expenses_report(db: DbSession, m=Depends(require_permission("report:read")),
                    date_from: date | None = None, date_to: date | None = None,
                    category: str | None = None, status: str | None = None):
    return _report(db, m, "expenses", date_from, date_to,
                   _filters(category=category, status=status)).as_dict()


@router.get("/overdue")
def overdue_report(db: DbSession, m=Depends(require_permission("report:read"))):
    return _report(db, m, "overdue").as_dict()


@router.get("/monthly-summary")
def monthly_summary(db: DbSession, m=Depends(require_permission("report:read")),
                    date_from: date | None = None, date_to: date | None = None,
                    months: int = Query(6, ge=1, le=36)):
    return _report(db, m, "monthly-summary", date_from, date_to,
                   _filters(months=months)).as_dict()


@router.post("/export")
def export_report(body: ExportRequest, db: DbSession,
                  m=Depends(require_permission("report:export"))):
    if body.report_type not in REPORT_TYPES:  # Literal already guards this
        raise AppError("VALIDATION_ERROR", "Unknown report type", 400)
    report = _report(db, m, body.report_type, body.date_from, body.date_to,
                     body.filters or {})
    content = RENDERERS[body.format](report)
    audit(db, action="report.export", entity_type="report",
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"report_type": body.report_type, "format": body.format,
                   "period": report.period_label, "rows": len(report.rows),
                   "totals": {k: str(v) for k, v in report.totals.items()}})
    db.commit()
    slug = re.sub(r"[^a-z0-9]+", "-", report.business_name.lower()).strip("-")
    filename = f"hisabai-{body.report_type}-{slug or 'business'}.{body.format}"
    return Response(content=content, media_type=MEDIA[body.format], headers={
        "Content-Disposition": f'attachment; filename="{filename}"'})


@invoice_pdf_router.get("/{invoice_id}/pdf")
def invoice_pdf(invoice_id: uuid.UUID, db: DbSession,
                m=Depends(require_permission("invoice:read"))):
    invoice = db.scalar(
        select(Invoice).where(Invoice.id == invoice_id,
                              Invoice.business_id == m.business_id)
        .options(selectinload(Invoice.items),
                 selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer)))
    if invoice is None:
        raise AppError("NOT_FOUND", "Invoice not found", 404)
    content = render_invoice_pdf(db, m, invoice)
    audit(db, action="invoice.pdf", entity_type="invoice",
          entity_id=invoice.id, actor_user_id=m.user_id,
          business_id=m.business_id,
          summary={"invoice_number": invoice.invoice_number})
    db.commit()
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", invoice.invoice_number)
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="invoice-{safe}.pdf"'})


@audit_router.get("")
def list_audit_logs(db: DbSession, m=Depends(require_permission("report:read")),
                    action: str | None = None, entity_type: str | None = None,
                    limit: int = Query(50, ge=1, le=200),
                    offset: int = Query(0, ge=0)):
    """Owner/admin only, scoped to the active business."""
    if m.role not in ("owner", "admin"):
        raise AppError("FORBIDDEN",
                       "Only owner or admin can view the audit log", 403)
    q = select(AuditLog).where(AuditLog.business_id == m.business_id)
    if action:
        q = q.where(AuditLog.action == action)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    rows = db.scalars(q.order_by(AuditLog.created_at.desc())
                      .limit(limit).offset(offset)).all()
    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id}
    actors = {u.id: u for u in db.scalars(
        select(User).where(User.id.in_(actor_ids))).all()} if actor_ids else {}
    items = [{
        "id": str(r.id), "action": r.action, "entity_type": r.entity_type,
        "entity_id": r.entity_id,
        "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
        "actor_name": actors[r.actor_user_id].full_name
        if r.actor_user_id in actors else None,
        "actor_email": actors[r.actor_user_id].email
        if r.actor_user_id in actors else None,
        "summary": r.summary or {},
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]
    return {"items": items, "total": len(items), "limit": limit,
            "offset": offset}
