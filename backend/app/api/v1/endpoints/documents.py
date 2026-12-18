"""Phase 5 documents API: upload -> extraction draft -> human verify.

Extraction NEVER creates an invoice. Only POST /{id}/verify, with an
explicit customer choice and arithmetic validation, creates one —
transactionally, linked via invoices.document_id.
Cross-tenant ids return 404 (no leak). storage_key is never exposed.
Processing is synchronous for the hackathon (status transitions recorded);
the provider boundary in app.document_processing is where Celery wraps later.
"""
import hashlib
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.v1.deps import DbSession, require_permission
from app.core.config import settings
from app.core.exceptions import AppError
from app.document_processing import (FIELDS, extract_document, field_values,
                                     ocr_available, vision_ocr_available)
from app.finance import calculate_invoice_total, calculate_line_total, money
from app.models import (Customer, Document, DocumentExtraction, Invoice,
                        InvoiceItem)
from app.models.base import utcnow
from app.schemas.documents import (DocumentOut, ExtractionOut, ExtractionPatch,
                                   VerifyIn, VerifyOut)
from app.schemas.finance import InvoiceItemIn
from app.services.audit import audit

router = APIRouter(prefix="/documents", tags=["documents"])

ZERO = Decimal("0.00")
TOLERANCE = Decimal("1.00")

# ext -> (mime, magic signatures)
_ALLOWED = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".webp": ("image/webp", (b"RIFF",)),
}
_ALLOWED_MIMES = {v[0] for v in _ALLOWED.values()}


def _signature_matches(data: bytes, extension: str, signatures: tuple[bytes, ...]) -> bool:
    if extension == ".webp":
        return data.startswith(b"RIFF") and data[8:12] == b"WEBP"
    return any(data.startswith(signature) for signature in signatures)


def _not_found():
    return AppError("NOT_FOUND", "Document not found", 404)


def _get_document(db, m, document_id) -> Document:
    doc = db.scalar(select(Document).where(
        Document.id == document_id, Document.business_id == m.business_id))
    if doc is None:
        raise _not_found()
    return doc


def _latest_extraction(db, doc) -> DocumentExtraction | None:
    return db.scalar(select(DocumentExtraction).where(
        DocumentExtraction.document_id == doc.id,
        DocumentExtraction.business_id == doc.business_id)
        .order_by(DocumentExtraction.attempt_number.desc()))


def _invoice_id_for(db, doc):
    return db.scalar(select(Invoice.id).where(
        Invoice.document_id == doc.id, Invoice.business_id == doc.business_id))


def _doc_out(db, doc, duplicate=None) -> DocumentOut:
    return DocumentOut(
        id=doc.id, business_id=doc.business_id, original_name=doc.original_name,
        mime_type=doc.mime_type, size_bytes=doc.size_bytes,
        document_type=doc.document_type, status=doc.status,
        failure_reason=doc.failure_reason,
        invoice_id=_invoice_id_for(db, doc),
        duplicate_warning=duplicate is not None,
        duplicate_document_id=duplicate.id if duplicate else None,
        ocr_available=ocr_available(),
        vision_ocr_available=vision_ocr_available(),
        created_at=doc.created_at, processed_at=doc.processed_at)


def _extraction_out(ext: DocumentExtraction) -> ExtractionOut:
    data = ext.extracted_json or {}
    return ExtractionOut(
        id=ext.id, document_id=ext.document_id,
        attempt_number=ext.attempt_number, provider=ext.provider,
        fields={k: v for k, v in data.items() if k != "line_items"},
        line_items=data.get("line_items", []),
        warnings=ext.warnings or [], review_required=ext.review_required,
        created_at=ext.created_at)


def _storage_path(doc: Document) -> Path:
    return Path(settings.upload_dir) / doc.storage_key


def _run_extraction(db, m, doc: Document, data: bytes) -> DocumentExtraction:
    """Synchronous pipeline with recorded status transitions."""
    doc.status = "processing"
    db.flush()
    result = extract_document(data, doc.mime_type)
    attempt = (db.scalar(select(func.max(DocumentExtraction.attempt_number))
                         .where(DocumentExtraction.document_id == doc.id)) or 0) + 1
    ext = DocumentExtraction(
        document_id=doc.id, business_id=doc.business_id, attempt_number=attempt,
        provider=result.provider, raw_text=result.raw_text,
        extracted_json=result.extracted_json(), warnings=result.warnings,
        review_required=True)
    db.add(ext)
    doc.processed_at = utcnow()
    if result.failure_reason:
        # No provider / unreadable: needs manual review, values NOT invented.
        doc.status = "needs_review"
        doc.failure_reason = result.failure_reason
    else:
        doc.status = "needs_review"
        doc.failure_reason = None
    db.flush()
    return ext


@router.post("/upload", status_code=201)
async def upload_document(db: DbSession, file: UploadFile = File(...),
                          m=Depends(require_permission("document:upload"))):
    name = file.filename or "upload"
    ext = Path(name).suffix.lower()
    if ext not in _ALLOWED:
        raise AppError("UNSUPPORTED_MEDIA_TYPE",
                       "Only PDF, JPG, PNG and WebP files are supported", 415)
    mime, signatures = _ALLOWED[ext]
    if file.content_type and file.content_type not in _ALLOWED_MIMES:
        raise AppError("UNSUPPORTED_MEDIA_TYPE",
                       f"Unsupported content type: {file.content_type}", 415)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError("FILE_TOO_LARGE",
                       f"File exceeds the {settings.max_upload_mb} MB limit", 413)
    if not data:
        raise AppError("VALIDATION_ERROR", "Uploaded file is empty", 400)
    if not _signature_matches(data, ext, signatures):
        raise AppError("UNSUPPORTED_MEDIA_TYPE",
                       "File content does not match its extension "
                       "(signature check failed)", 415)
    checksum = hashlib.sha256(data).hexdigest()
    duplicate = db.scalar(select(Document).where(
        Document.business_id == m.business_id, Document.checksum == checksum)
        .order_by(Document.created_at))
    doc = Document(business_id=m.business_id, uploaded_by=m.user_id,
                   original_name=name, storage_key="", mime_type=mime,
                   size_bytes=len(data), checksum=checksum,
                   document_type="invoice", status="uploaded")
    db.add(doc); db.flush()
    doc.storage_key = f"{m.business_id}/{doc.id}{ext}"
    path = _storage_path(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    audit(db, action="document.upload", entity_type="document", entity_id=doc.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"original_name": name, "size_bytes": len(data),
                   "duplicate_warning": duplicate is not None})
    extraction = _run_extraction(db, m, doc, data)
    audit(db, action="document.extraction", entity_type="document",
          entity_id=doc.id, actor_user_id=m.user_id, business_id=m.business_id,
          summary={"provider": extraction.provider,
                   "attempt": extraction.attempt_number, "status": doc.status})
    db.commit(); db.refresh(doc)
    out = _doc_out(db, doc, duplicate=duplicate)
    return {**out.model_dump(mode="json"),
            "extraction": _extraction_out(extraction).model_dump(mode="json")}


@router.get("")
def list_documents(db: DbSession, m=Depends(require_permission("document:read")),
                   status: str | None = None,
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    q = select(Document).where(Document.business_id == m.business_id)
    if status:
        q = q.where(Document.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Document.created_at.desc())
                      .limit(limit).offset(offset)).all()
    return {"items": [_doc_out(db, d) for d in rows], "total": total,
            "limit": limit, "offset": offset,
            "ocr_available": ocr_available(),
            "vision_ocr_available": vision_ocr_available()}


@router.get("/{document_id}")
def get_document(document_id: uuid.UUID, db: DbSession,
                 m=Depends(require_permission("document:read"))):
    return _doc_out(db, _get_document(db, m, document_id))


@router.get("/{document_id}/extraction")
def get_extraction(document_id: uuid.UUID, db: DbSession,
                   m=Depends(require_permission("document:read"))):
    doc = _get_document(db, m, document_id)
    ext = _latest_extraction(db, doc)
    if ext is None:
        raise AppError("NOT_FOUND", "No extraction for this document yet", 404)
    return _extraction_out(ext)


@router.patch("/{document_id}/extraction")
def patch_extraction(document_id: uuid.UUID, body: ExtractionPatch, db: DbSession,
                     m=Depends(require_permission("document:upload"))):
    doc = _get_document(db, m, document_id)
    if doc.status in ("verified", "rejected"):
        raise AppError("CONFLICT", f"Document is {doc.status} and cannot be edited", 409)
    ext = _latest_extraction(db, doc)
    if ext is None:
        ext = DocumentExtraction(document_id=doc.id, business_id=doc.business_id,
                                 attempt_number=1, provider="manual",
                                 extracted_json={"line_items": []}, warnings=[])
        db.add(ext); db.flush()
    data = dict(ext.extracted_json or {})
    for key, value in body.fields.items():
        if key not in FIELDS:
            raise AppError("VALIDATION_ERROR", f"Unknown field: {key}", 400)
        if value in (None, ""):
            data.pop(key, None)
        else:
            data[key] = {"value": str(value), "confidence": 1.0, "corrected": True}
    if body.line_items is not None:
        data["line_items"] = [
            {**i.model_dump(mode="json"),
             "line_total": str(calculate_line_total(
                 i.quantity, i.unit_price, i.discount_amount, i.tax_amount)),
             "confidence": 1.0} for i in body.line_items]
    ext.extracted_json = data
    values = field_values(data)
    ext.warnings = [f"Missing required field: {n.replace('_', ' ')}"
                    for n in ("invoice_number", "customer_name", "issue_date",
                              "currency_code", "total") if n not in values]
    if doc.status in ("uploaded", "failed"):
        doc.status = "needs_review"
    audit(db, action="document.extraction_correct", entity_type="document",
          entity_id=doc.id, actor_user_id=m.user_id, business_id=m.business_id,
          summary={"fields": sorted(body.fields)})
    db.commit(); db.refresh(ext)
    return _extraction_out(ext)


@router.post("/{document_id}/retry")
def retry_document(document_id: uuid.UUID, db: DbSession,
                   m=Depends(require_permission("document:upload"))):
    doc = _get_document(db, m, document_id)
    if doc.status in ("verified", "rejected"):
        raise AppError("CONFLICT", f"Document is {doc.status}; retry is not allowed", 409)
    path = _storage_path(doc)
    if not path.exists():
        doc.status = "failed"
        doc.failure_reason = "Stored file is missing; please upload again."
        db.commit()
        raise AppError("CONFLICT", doc.failure_reason, 409)
    extraction = _run_extraction(db, m, doc, path.read_bytes())
    audit(db, action="document.retry", entity_type="document", entity_id=doc.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"attempt": extraction.attempt_number})
    db.commit(); db.refresh(doc)
    return {**_doc_out(db, doc).model_dump(mode="json"),
            "extraction": _extraction_out(extraction).model_dump(mode="json")}


@router.post("/{document_id}/reject")
def reject_document(document_id: uuid.UUID, db: DbSession,
                    m=Depends(require_permission("document:upload"))):
    doc = _get_document(db, m, document_id)
    if doc.status == "verified":
        raise AppError("CONFLICT", "Verified documents cannot be rejected", 409)
    doc.status = "rejected"
    audit(db, action="document.reject", entity_type="document", entity_id=doc.id,
          actor_user_id=m.user_id, business_id=m.business_id)
    db.commit(); db.refresh(doc)
    return _doc_out(db, doc)


def _dec(value, default=None):
    if value in (None, ""):
        return default
    try:
        return money(Decimal(str(value)))
    except InvalidOperation:
        return default


def _parse_iso_date(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None


@router.post("/{document_id}/verify", status_code=201)
def verify_document(document_id: uuid.UUID, body: VerifyIn, db: DbSession,
                    m=Depends(require_permission("invoice:write"))):
    """Human verification: the ONLY path from extraction to invoice."""
    from app.api.v1.endpoints.finance import _check_duplicate, _invoice_out

    doc = _get_document(db, m, document_id)
    if doc.status == "verified":
        raise AppError("CONFLICT", "Document already verified into an invoice", 409)
    if doc.status == "rejected":
        raise AppError("CONFLICT", "Rejected documents cannot be verified", 409)
    ext = _latest_extraction(db, doc)
    values = field_values(ext.extracted_json if ext else {})

    invoice_number = (body.invoice_number or values.get("invoice_number") or "").strip()
    issue_date = body.issue_date or _parse_iso_date(values.get("issue_date"))
    due_date = body.due_date or _parse_iso_date(values.get("due_date")) or issue_date
    currency = (body.currency_code or values.get("currency_code") or "").strip().upper()
    total = body.total if body.total is not None else _dec(values.get("total"))
    subtotal = body.subtotal if body.subtotal is not None else _dec(values.get("subtotal"))
    discount = body.discount_total if body.discount_total is not None \
        else (_dec(values.get("discount_total")) or ZERO)
    tax = body.tax_total if body.tax_total is not None \
        else (_dec(values.get("tax_total")) or ZERO)
    customer_name = (body.customer_name or values.get("customer_name") or "").strip()

    missing = []
    if not invoice_number:
        missing.append("invoice_number")
    if issue_date is None:
        missing.append("issue_date")
    if len(currency) != 3:
        missing.append("currency_code")
    if total is None:
        missing.append("total")
    if body.customer_id is None and not body.create_customer:
        missing.append("customer (choose an existing customer or create_customer=true)")
    if body.create_customer and body.customer_id is None and not customer_name:
        missing.append("customer_name")
    if missing:
        raise AppError("EXTRACTION_REVIEW_REQUIRED",
                       "Review required — missing: " + ", ".join(missing), 422,
                       {"missing_fields": missing})
    if total <= 0:
        raise AppError("EXTRACTION_REVIEW_REQUIRED",
                       "Invoice total must be positive", 422)
    if due_date < issue_date:
        raise AppError("EXTRACTION_REVIEW_REQUIRED",
                       "due_date cannot be before issue_date", 422)
    if subtotal is not None and abs((subtotal - discount + tax) - total) > TOLERANCE:
        raise AppError(
            "EXTRACTION_REVIEW_REQUIRED",
            f"Arithmetic mismatch: subtotal {subtotal} - discount {discount} "
            f"+ tax {tax} != total {total}. Correct the fields first.", 422)

    # Items: explicit payload > extraction items > one synthesized line.
    raw_items = body.items
    if raw_items is None and ext:
        extracted_items = (ext.extracted_json or {}).get("line_items") or []
        raw_items = []
        for it in extracted_items:
            try:
                raw_items.append(InvoiceItemIn(
                    description=str(it.get("description") or "Item"),
                    quantity=Decimal(str(it.get("quantity") or "1")),
                    unit=it.get("unit"),
                    unit_price=Decimal(str(it.get("unit_price") or "0")),
                    discount_amount=Decimal(str(it.get("discount_amount") or "0")),
                    tax_amount=Decimal(str(it.get("tax_amount") or "0"))))
            except Exception:
                raw_items = []
                break
    if not raw_items:
        base = subtotal if subtotal is not None else total + discount - tax
        raw_items = [InvoiceItemIn(
            description=f"Invoice {invoice_number} (from document)",
            quantity=Decimal("1"), unit_price=base)]
    totals = calculate_invoice_total([i.model_dump() for i in raw_items],
                                     discount, tax)
    if abs(totals["total"] - total) > TOLERANCE:
        raise AppError(
            "EXTRACTION_REVIEW_REQUIRED",
            f"Line items total {totals['total']} does not match invoice "
            f"total {total}. Correct the items or amounts first.", 422)
    if subtotal is not None and abs(totals["subtotal"] - subtotal) > TOLERANCE:
        raise AppError(
            "EXTRACTION_REVIEW_REQUIRED",
            f"Line items subtotal {totals['subtotal']} does not match "
            f"declared subtotal {subtotal}.", 422)

    # Customer: explicit choice only — never auto-created from OCR text.
    if body.customer_id is not None:
        customer = db.scalar(select(Customer).where(
            Customer.id == body.customer_id,
            Customer.business_id == m.business_id))
        if customer is None:
            raise AppError("NOT_FOUND", "Customer not found", 404)
    else:
        customer = Customer(business_id=m.business_id, name=customer_name,
                            phone=body.customer_phone, email=body.customer_email,
                            created_by=m.user_id)
        db.add(customer); db.flush()
        audit(db, action="customer.create", entity_type="customer",
              entity_id=customer.id, actor_user_id=m.user_id,
              business_id=m.business_id,
              summary={"name": customer.name, "via": "document_verify"})

    _check_duplicate(db, m, customer.id, invoice_number, body.confirm_duplicate)
    inv = Invoice(business_id=m.business_id, customer_id=customer.id,
                  document_id=doc.id, invoice_number=invoice_number,
                  issue_date=issue_date, due_date=due_date,
                  currency_code=currency, subtotal=totals["subtotal"],
                  discount_total=totals["discount_total"],
                  tax_total=totals["tax_total"], total=totals["total"],
                  lifecycle=body.lifecycle, notes=body.notes,
                  created_by=m.user_id,
                  issued_at=utcnow() if body.lifecycle == "issued" else None)
    inv.items = [InvoiceItem(
        description=i.description, quantity=i.quantity, unit=i.unit,
        unit_price=i.unit_price, discount_amount=i.discount_amount,
        tax_amount=i.tax_amount, sort_order=n,
        line_total=calculate_line_total(i.quantity, i.unit_price,
                                        i.discount_amount, i.tax_amount))
        for n, i in enumerate(raw_items)]
    db.add(inv); db.flush()
    doc.status = "verified"
    doc.failure_reason = None
    audit(db, action="document.verify", entity_type="document", entity_id=doc.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"invoice_id": str(inv.id), "invoice_number": invoice_number,
                   "total": str(inv.total)})
    audit(db, action="invoice.create", entity_type="invoice", entity_id=inv.id,
          actor_user_id=m.user_id, business_id=m.business_id,
          summary={"invoice_number": invoice_number, "total": str(inv.total),
                   "via": "document_verify", "document_id": str(doc.id)})
    db.commit(); db.refresh(doc)
    inv = db.scalar(select(Invoice).where(Invoice.id == inv.id).options(
        selectinload(Invoice.items),
        selectinload(Invoice.allocations), selectinload(Invoice.customer)))
    return VerifyOut(document=_doc_out(db, doc), invoice=_invoice_out(db, m, inv))
