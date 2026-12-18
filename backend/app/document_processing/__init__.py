"""Document intelligence (Phase 5).

Digital PDFs use local text extraction. Gemini vision reads image uploads and
embedded images from scanned PDFs when configured; local Tesseract remains an
optional fallback for image uploads. Extraction is always a draft and only
explicit human verification in the API layer can create an invoice.
"""
import base64
import io
import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.ai.llm import llm_configured
from app.core.config import settings

FIELDS = ("invoice_number", "customer_name", "issue_date", "due_date",
          "currency_code", "subtotal", "discount_total", "tax_total", "total")
VISION_FIELDS = (*FIELDS, "line_items")
LINE_ITEM_FIELDS = ("description", "quantity", "unit", "unit_price",
                    "discount_amount", "tax_amount", "line_total")
REQUIRED_FIELDS = ("invoice_number", "customer_name", "issue_date",
                   "currency_code", "total")
VISION_CONFIDENCE = 0.8


@dataclass
class ExtractionResult:
    provider: str
    raw_text: str = ""
    fields: dict = field(default_factory=dict)
    line_items: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    failure_reason: str | None = None

    @property
    def review_required(self) -> bool:
        return True

    def extracted_json(self) -> dict:
        out = dict(self.fields)
        out["line_items"] = self.line_items
        return out


class ProviderUnavailable(Exception):
    """Raised when no configured provider can process this file."""


class VisionOcrProvider:
    name = "gemini_vision"

    @staticmethod
    def available() -> bool:
        return (settings.llm_provider.strip().lower() == "gemini"
                and llm_configured())

    @staticmethod
    def unavailable_reason() -> str:
        if settings.llm_provider.strip().lower() != "gemini":
            return ("Gemini vision OCR is not configured (LLM_PROVIDER must be "
                    "gemini). Enter invoice details manually during review.")
        return ("Gemini vision OCR is not configured (LLM_MODEL and "
                "LLM_API_KEY are required). Enter invoice details manually "
                "during review.")

    def extract(self, data: bytes, mime_type: str) -> ExtractionResult:
        if not self.available():
            raise ProviderUnavailable(self.unavailable_reason())
        data_url = (f"data:{mime_type};base64,"
                    f"{base64.b64encode(data).decode('ascii')}")
        prompt = (
            "Read this invoice image. Return only a valid JSON object with "
            "exactly these top-level fields: invoice_number, customer_name, "
            "issue_date, due_date, currency_code, subtotal, discount_total, "
            "tax_total, total, line_items. Use strings for dates and text; "
            "amounts and quantities may be JSON numbers or strings. Use null "
            "for any value that is not clearly visible; never infer or invent "
            "values. "
            "line_items must be an array, or null if none are clearly visible. "
            "Each line item must have exactly these fields: description, "
            "quantity, unit, unit_price, discount_amount, tax_amount, "
            "line_total. Use null for unclear line-item values."
        )
        try:
            response = httpx.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json={
                    "model": settings.llm_model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url",
                             "image_url": {"url": data_url}},
                        ],
                    }],
                },
                timeout=60,
            )
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(
                "Gemini vision OCR timed out. Enter invoice details manually "
                "during review.") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailable(
                "Gemini vision OCR could not reach the provider. Enter invoice "
                "details manually during review.") from exc

        if response.status_code == 429:
            raise ProviderUnavailable(
                "Gemini vision OCR is rate limited (HTTP 429). Try again later "
                "or enter invoice details manually.")
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ProviderUnavailable(
                f"Gemini vision OCR provider returned HTTP "
                f"{exc.response.status_code}. Enter invoice details manually "
                "during review.") from exc

        try:
            content = response.json()["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("response content is not text")
            extracted = json.loads(content)
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderUnavailable(
                "Gemini vision OCR returned invalid JSON. Enter invoice "
                "details manually during review.") from None

        if not isinstance(extracted, dict) or set(extracted) != set(VISION_FIELDS):
            raise ProviderUnavailable(
                "Gemini vision OCR returned data outside the expected invoice "
                "schema. Enter invoice details manually during review.")
        return _parse_vision_result(extracted)


class PdfTextProvider:
    name = "pdf_text"

    def extract_text(self, data: bytes) -> str:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages).strip()


class ImageOcrProvider:
    """Only real when OCR_PROVIDER=tesseract AND binary exists; else unavailable."""
    name = "tesseract"

    def available(self) -> bool:
        return (settings.ocr_provider.strip().lower() == "tesseract"
                and shutil.which("tesseract") is not None)

    def extract_text(self, data: bytes) -> str:
        if not self.available():
            raise ProviderUnavailable(
                "No OCR provider is configured for image documents "
                "(OCR_PROVIDER is unset or the tesseract binary is missing). "
                "The document needs manual review/entry.")
        proc = subprocess.run(["tesseract", "stdin", "stdout"],
                              input=data, capture_output=True, timeout=60)
        if proc.returncode != 0:
            raise ProviderUnavailable(
                "Tesseract OCR failed: " + proc.stderr.decode(errors="ignore")[:200])
        return proc.stdout.decode(errors="ignore").strip()


def ocr_available() -> bool:
    return vision_ocr_available() or ImageOcrProvider().available()


def vision_ocr_available() -> bool:
    return VisionOcrProvider.available()


_AMOUNT = r"([\d][\d,]*(?:\.\d{1,2})?)"
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                 "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y",
                 "%d/%m/%y", "%Y/%m/%d")


def _amount(raw: str) -> str | None:
    try:
        return str(Decimal(raw.replace(",", "")).quantize(Decimal("0.01")))
    except (InvalidOperation, AttributeError):
        return None


def _parse_date(raw: str) -> str | None:
    raw = raw.strip().strip(",")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    m = re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|"
                  r"\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}", raw)
    if m and m.group(0) != raw:
        return _parse_date(m.group(0))
    return None


def _search(patterns, text, flags=re.IGNORECASE):
    for pat in patterns:
        m = re.search(pat, text, flags)
        if m:
            return m.group(1).strip()
    return None


def parse_invoice_text(text: str) -> ExtractionResult:
    """Parse invoice fields. Missing fields stay missing — never guessed."""
    result = ExtractionResult(provider="pdf_text", raw_text=text)
    f: dict = {}
    warnings: list[str] = []

    def put(name, value, confidence):
        if value is not None and value != "":
            f[name] = {"value": value, "confidence": confidence}

    put("invoice_number", _search([
        r"invoice\s*(?:number|no\.?|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-/]*)",
        r"\binv(?:oice)?\s*#\s*([A-Za-z0-9][A-Za-z0-9\-/]*)",
    ], text), 0.95)

    customer = _search([
        r"(?:bill(?:ed)?\s*to|customer(?:\s*name)?|client)\s*[:\-]\s*(.+)",
    ], text)
    if customer:
        customer = customer.split("\n")[0].strip().strip(",")
        customer = re.split(r"\s{2,}|\s+(?:invoice|date|due)\b", customer,
                            flags=re.IGNORECASE)[0].strip()
    put("customer_name", customer, 0.9)

    for name, labels in (("issue_date", r"(?:issue\s*date|invoice\s*date|date\s*issued)"),
                         ("due_date", r"(?:due\s*date|payment\s*due)")):
        raw = _search([labels + r"\s*[:\-]\s*([^\n]+)"], text)
        if raw is None and name == "issue_date":
            raw = _search([r"(?<!due )(?<!due)\bdate\s*[:\-]\s*([^\n]+)"], text)
        if raw:
            parsed = _parse_date(raw)
            if parsed:
                put(name, parsed, 0.95)
            else:
                warnings.append(f"Could not parse {name.replace('_', ' ')}: {raw!r}")

    currency = _search([r"currency\s*[:\-]\s*([A-Za-z]{3})",
                        r"\b(PKR|USD|EUR|GBP|AED|SAR)\b"], text)
    put("currency_code", currency.upper() if currency else None, 0.95)
    if "Rs" in text and "currency_code" not in f:
        put("currency_code", "PKR", 0.7)

    def money_field(name, patterns, confidence=0.95):
        raw = _search(patterns, text)
        if raw:
            val = _amount(raw)
            if val is not None:
                put(name, val, confidence)

    money_field("subtotal", [r"sub\s*-?\s*total\s*[:\-]?\s*(?:PKR|Rs\.?|USD)?\s*" + _AMOUNT])
    money_field("discount_total", [r"discount\s*[:\-]?\s*(?:PKR|Rs\.?|USD)?\s*" + _AMOUNT])
    money_field("tax_total", [r"(?:sales\s*tax|tax|gst|vat)\s*(?:\(\d+(?:\.\d+)?%\))?\s*[:\-]?\s*(?:PKR|Rs\.?|USD)?\s*" + _AMOUNT])
    money_field("total", [
        r"(?:grand\s*total|\btotal\s*(?:amount|due|payable)?|amount\s*due|balance\s*due)\s*[:\-]?\s*(?:PKR|Rs\.?|USD)?\s*" + _AMOUNT])

    items = []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(
            r"^(.+?)\s+(\d+(?:\.\d+)?)\s*(?:x|@)\s*([\d,]+(?:\.\d{1,2})?)"
            r"(?:\s*=\s*([\d,]+(?:\.\d{1,2})?))?$", line, re.IGNORECASE)
        if not m:
            continue
        desc = m.group(1).strip(" -•\t")
        if not desc or desc.lower() in ("total", "subtotal") or len(desc) < 2:
            continue
        qty = Decimal(m.group(2))
        unit_price = _amount(m.group(3))
        line_total = _amount(m.group(4)) if m.group(4) else None
        if unit_price is None:
            continue
        if line_total is None:
            line_total = str((qty * Decimal(unit_price)).quantize(Decimal("0.01")))
        items.append({
            "description": desc,
            "quantity": format(qty.normalize(), "f"),
            "unit": None,
            "unit_price": unit_price,
            "discount_amount": "0.00",
            "tax_amount": "0.00",
            "line_total": line_total,
            "confidence": 0.9,
        })
    result.line_items = items

    for name in REQUIRED_FIELDS:
        if name not in f:
            warnings.append(f"Missing required field: {name.replace('_', ' ')}")
    for name, entry in f.items():
        if entry["confidence"] < 0.8:
            warnings.append(f"Low confidence for {name.replace('_', ' ')} — verify it.")
    if not items:
        warnings.append("No line items could be parsed — add them during review.")
    if all(k in f for k in ("subtotal", "total")):
        sub = Decimal(f["subtotal"]["value"])
        disc = Decimal(f.get("discount_total", {}).get("value", "0"))
        tax = Decimal(f.get("tax_total", {}).get("value", "0"))
        total = Decimal(f["total"]["value"])
        if abs((sub - disc + tax) - total) > Decimal("1.00"):
            warnings.append(
                f"Arithmetic check: subtotal {sub} - discount {disc} + tax {tax} "
                f"!= total {total}. Correct the fields before verifying.")

    result.fields = f
    result.warnings = warnings
    return result


_VISION_AMOUNT = re.compile(
    r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?\Z")
_VISION_QUANTITY = re.compile(
    r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,3})?\Z")


def _vision_amount(value) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    raw = str(value).strip()
    if not _VISION_AMOUNT.fullmatch(raw):
        return None
    try:
        amount = Decimal(raw.replace(",", ""))
        if amount < 0 or amount.adjusted() > 11:
            return None
        return str(amount.quantize(Decimal("0.01")))
    except InvalidOperation:
        return None


def _vision_quantity(value) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    raw = str(value).strip()
    if not _VISION_QUANTITY.fullmatch(raw):
        return None
    try:
        quantity = Decimal(raw.replace(",", ""))
        if quantity <= 0 or quantity.adjusted() > 10:
            return None
        return format(quantity.normalize(), "f")
    except InvalidOperation:
        return None


def _vision_text(value, *, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if text and len(text) <= max_length else None


def _parse_vision_items(raw_items, warnings: list[str]) -> list[dict]:
    if raw_items is None:
        warnings.append("No line items were clearly visible — add them during review.")
        return []
    if not isinstance(raw_items, list):
        warnings.append("Line items were not a valid list and were omitted.")
        return []

    items = []
    for index, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict) or set(raw) != set(LINE_ITEM_FIELDS):
            warnings.append(f"Line item {index} did not match the expected schema and was omitted.")
            continue
        description = _vision_text(raw["description"], max_length=300)
        quantity = _vision_quantity(raw["quantity"])
        unit_price = _vision_amount(raw["unit_price"])
        if description is None or quantity is None or unit_price is None:
            warnings.append(
                f"Line item {index} is missing a valid description, quantity, "
                "or unit price and was omitted.")
            continue
        unit = raw["unit"]
        if unit is not None:
            unit = _vision_text(unit, max_length=32)
            if unit is None:
                warnings.append(f"Invalid unit in line item {index} was omitted.")
        item = {
            "description": description,
            "quantity": quantity,
            "unit": unit,
            "unit_price": unit_price,
            "confidence": VISION_CONFIDENCE,
        }
        for field_name in ("discount_amount", "tax_amount", "line_total"):
            field_value = raw[field_name]
            if field_value is None:
                item[field_name] = None
                continue
            amount = _vision_amount(field_value)
            if amount is None:
                warnings.append(
                    f"Invalid {field_name.replace('_', ' ')} in line item "
                    f"{index} was omitted.")
                item[field_name] = None
            else:
                item[field_name] = amount
        items.append(item)
    if not items:
        warnings.append("No line items could be extracted — add them during review.")
    return items


def _parse_vision_result(data: dict) -> ExtractionResult:
    fields = {}
    warnings = []
    amount_fields = {"subtotal", "discount_total", "tax_total", "total"}
    text_lengths = {"invoice_number": 64, "customer_name": 200}
    for name in FIELDS:
        value = data[name]
        if value is None:
            continue
        if name in amount_fields:
            normalized = _vision_amount(value)
        elif name in ("issue_date", "due_date"):
            normalized = _parse_date(value) if isinstance(value, str) else None
        elif name == "currency_code":
            normalized = (value.strip().upper()
                          if isinstance(value, str)
                          and re.fullmatch(r"[A-Za-z]{3}", value.strip())
                          else None)
        else:
            normalized = _vision_text(value, max_length=text_lengths[name])
        if normalized is None:
            warnings.append(
                f"Invalid {name.replace('_', ' ')} was omitted; verify it manually.")
            continue
        fields[name] = {"value": normalized, "confidence": VISION_CONFIDENCE}

    for name in REQUIRED_FIELDS:
        if name not in fields:
            warnings.append(f"Missing required field: {name.replace('_', ' ')}")
    line_items = _parse_vision_items(data["line_items"], warnings)
    return ExtractionResult(
        provider=VisionOcrProvider.name,
        fields=fields,
        line_items=line_items,
        warnings=warnings,
    )


def _first_pdf_image(data: bytes) -> tuple[bytes | None, str | None]:
    """Return the first image embedded on the first PDF page as PNG bytes."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if not reader.pages:
            return None, "The scanned PDF has no pages to read."
        images = reader.pages[0].images
        if not images:
            return None, (
                "This PDF has no embedded image on its first page. Enter invoice "
                "details manually during review.")
        image = images[0].image
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue(), None
    except Exception as exc:
        return None, (
            "Could not extract an image from the first PDF page "
            f"({type(exc).__name__}). Enter invoice details manually during review.")


def _vision_failure(exc: ProviderUnavailable) -> ExtractionResult:
    return ExtractionResult(
        provider=VisionOcrProvider.name,
        warnings=[str(exc)],
        failure_reason=str(exc),
    )


def extract_document(data: bytes, mime_type: str) -> ExtractionResult:
    """Run the right provider. Never invents values."""
    if mime_type == "application/pdf":
        try:
            text = PdfTextProvider().extract_text(data)
        except Exception as exc:
            return ExtractionResult(
                provider="pdf_text",
                warnings=[f"PDF text extraction failed: {exc}"],
                failure_reason=f"Could not read PDF text: {exc}")
        if text:
            return parse_invoice_text(text)
        image_data, image_error = _first_pdf_image(data)
        if image_data is None:
            message = image_error or (
                "This PDF has no embedded text or readable first-page image. "
                "Enter invoice details manually during review.")
            return ExtractionResult(
                provider="unavailable", warnings=[message],
                failure_reason=message)
        if not VisionOcrProvider.available():
            return _vision_failure(
                ProviderUnavailable(VisionOcrProvider.unavailable_reason()))
        try:
            return VisionOcrProvider().extract(image_data, "image/png")
        except ProviderUnavailable as exc:
            return _vision_failure(exc)

    vision = VisionOcrProvider()
    if vision.available():
        try:
            return vision.extract(data, mime_type)
        except ProviderUnavailable as exc:
            return _vision_failure(exc)
    provider = ImageOcrProvider()
    try:
        text = provider.extract_text(data)
    except ProviderUnavailable as exc:
        if not provider.available():
            reason = vision.unavailable_reason()
            return ExtractionResult(provider="unavailable", warnings=[reason],
                                    failure_reason=reason)
        return ExtractionResult(provider="unavailable", warnings=[str(exc)],
                                failure_reason=str(exc))
    result = parse_invoice_text(text)
    result.provider = provider.name
    return result


def field_values(extracted_json: dict) -> dict:
    out = {}
    for name in FIELDS:
        entry = (extracted_json or {}).get(name)
        if isinstance(entry, dict) and entry.get("value") not in (None, ""):
            out[name] = entry["value"]
    return out
