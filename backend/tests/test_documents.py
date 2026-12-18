"""Phase 5: documents/OCR — upload validation, extraction draft, human
verify -> invoice. No Tesseract/OCR provider here: images must land in
needs_review with NO invented fields."""
import io
import json
from pathlib import Path

import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.document_processing import extract_document, parse_invoice_text

PW = "StrongPass123"
SAMPLE = Path(__file__).resolve().parents[2] / "docs" / "samples" / "sample-invoice.pdf"
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000000020001e221bc330000000049454e44ae426082")


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "max_upload_mb", 10)
    monkeypatch.setattr(settings, "ocr_provider", "")
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "llm_model", "gemini-test")
    monkeypatch.setattr(settings, "llm_api_key", "")
    return tmp_path


VISION_FIELDS = {
    "invoice_number": "IMG-100",
    "customer_name": "Bilal Stores",
    "issue_date": "2026-12-10",
    "due_date": "2026-12-25",
    "currency_code": "PKR",
    "subtotal": "1000.00",
    "discount_total": None,
    "tax_total": None,
    "total": "1000.00",
    "line_items": [{
        "description": "Widget",
        "quantity": "2",
        "unit": None,
        "unit_price": "500.00",
        "discount_amount": None,
        "tax_amount": None,
        "line_total": "1000.00",
    }],
}


class MockVisionResponse:
    def __init__(self, content, status_code=200):
        self.content = content
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            request = httpx.Request("POST", "https://example.test/chat/completions")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError(
                "provider error", request=request, response=response)

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


def vision_content(payload):
    return json.dumps(payload)


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def setup_owner(client, email="owner@example.pk", biz="Ali Traders"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": "Owner", "email": email, "password": PW})
    token = r.json()["access_token"]
    b = client.post("/api/v1/businesses", headers=auth(token),
                    json={"name": biz, "business_type": "wholesaler"}).json()
    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": b["business"]["id"]}).json()
    return sel["access_token"]


def make_pdf(lines) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = A4[1] - 70
    for line in lines:
        c.setFont("Helvetica", 12)
        c.drawString(60, y, line)
        y -= 22
    c.showPage(); c.save()
    return buf.getvalue()


def make_scanned_pdf() -> bytes:
    image_buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(image_buffer, format="PNG")
    pdf_buffer = io.BytesIO()
    c = canvas.Canvas(pdf_buffer, pagesize=A4)
    c.drawImage(ImageReader(io.BytesIO(image_buffer.getvalue())),
                40, 40, width=100, height=100)
    c.save()
    return pdf_buffer.getvalue()


def upload(client, token, data, name="invoice.pdf", mime="application/pdf"):
    return client.post("/api/v1/documents/upload", headers=auth(token),
                       files={"file": (name, data, mime)})


def test_parser_date_formats_and_no_guessing():
    r = parse_invoice_text(
        "Invoice Number: A-1\nCustomer: X Traders\nDate: 01/02/2026\n"
        "Due Date: 2026-03-04\nTotal: Rs 1,250.50")
    assert r.fields["issue_date"]["value"] == "2026-02-01"
    assert r.fields["due_date"]["value"] == "2026-03-04"
    assert r.fields["total"]["value"] == "1250.50"
    r2 = parse_invoice_text("hello world, no invoice here")
    assert r2.fields == {} and r2.line_items == []
    assert any("Missing required" in w for w in r2.warnings)


def test_sample_pdf_upload_extraction_and_verify(client):
    token = setup_owner(client)
    r = upload(client, token, SAMPLE.read_bytes(), "sample-invoice.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "needs_review"
    assert "storage_key" not in doc and "checksum" not in doc
    assert doc["duplicate_warning"] is False
    fields = doc["extraction"]["fields"]
    assert fields["invoice_number"]["value"] == "SAMPLE-INV-001"
    assert fields["customer_name"]["value"] == "Bilal Stores"
    assert fields["issue_date"]["value"] == "2026-12-10"
    assert fields["due_date"]["value"] == "2026-12-25"
    assert fields["currency_code"]["value"] == "PKR"
    assert fields["subtotal"]["value"] == "75000.00"
    assert fields["discount_total"]["value"] == "5000.00"
    assert fields["total"]["value"] == "70000.00"
    assert len(doc["extraction"]["line_items"]) == 2
    assert doc["extraction"]["warnings"] == []
    # Extraction alone creates NO invoice.
    invs = client.get("/api/v1/invoices", headers=auth(token)).json()
    assert invs["total"] == 0
    # Verify without explicit customer choice -> 422.
    r = client.post(f"/api/v1/documents/{doc['id']}/verify",
                    headers=auth(token), json={})
    assert r.status_code == 422, r.text
    # Explicit create_customer -> invoice with correct totals + link.
    r = client.post(f"/api/v1/documents/{doc['id']}/verify",
                    headers=auth(token), json={"create_customer": True})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["document"]["status"] == "verified"
    inv = out["invoice"]
    assert inv["invoice_number"] == "SAMPLE-INV-001"
    assert inv["customer_name"] == "Bilal Stores"
    assert inv["subtotal"] == "75000.00" and inv["total"] == "70000.00"
    assert inv["document_id"] == doc["id"] and len(inv["items"]) == 2
    assert inv["lifecycle"] == "issued"
    # Double verify blocked.
    r = client.post(f"/api/v1/documents/{doc['id']}/verify",
                    headers=auth(token), json={"create_customer": True})
    assert r.status_code == 409


def test_generated_pdf_verify_existing_customer(client):
    token = setup_owner(client)
    cust = client.post("/api/v1/customers", headers=auth(token),
                       json={"name": "Bilal Stores"}).json()
    pdf = make_pdf(["Customer: Bilal Stores", "Invoice Number: INV-900",
                    "Issue Date: 2026-12-01", "Due Date: 2026-12-15",
                    "Currency: PKR", "Goods  2 x 10,000.00 = 20,000.00",
                    "Subtotal: PKR 20,000.00", "Grand Total: PKR 20,000.00"])
    doc = upload(client, token, pdf).json()
    r = client.post(f"/api/v1/documents/{doc['id']}/verify", headers=auth(token),
                    json={"customer_id": cust["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["invoice"]["total"] == "20000.00"


def test_upload_validation(client, monkeypatch):
    token = setup_owner(client)
    # Unsupported extension
    r = upload(client, token, b"hello", "notes.txt", "text/plain")
    assert r.status_code == 415
    # Signature mismatch: text renamed .pdf
    r = upload(client, token, b"not a pdf at all", "fake.pdf")
    assert r.status_code == 415
    # PNG bytes named .pdf
    r = upload(client, token, PNG_1PX, "fake.pdf")
    assert r.status_code == 415
    # Oversized (limit forced to 0 MB for the test)
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    r = upload(client, token, SAMPLE.read_bytes(), "sample-invoice.pdf")
    assert r.status_code == 413


def test_duplicate_checksum_warning(client):
    token = setup_owner(client)
    data = SAMPLE.read_bytes()
    first = upload(client, token, data, "sample-invoice.pdf").json()
    second = upload(client, token, data, "copy.pdf").json()
    assert second["duplicate_warning"] is True
    assert second["duplicate_document_id"] == first["id"]


def test_image_without_ocr_provider_needs_manual_review(client):
    token = setup_owner(client)
    r = upload(client, token, PNG_1PX, "scan.png", "image/png")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "needs_review"
    assert doc["ocr_available"] is False
    assert doc["vision_ocr_available"] is False
    assert "Gemini vision OCR is not configured" in doc["failure_reason"]
    assert doc["extraction"]["provider"] == "unavailable"
    assert doc["extraction"]["fields"] == {}  # nothing invented
    assert doc["extraction"]["line_items"] == []
    # Human can fill fields manually, then verify.
    r = client.patch(f"/api/v1/documents/{doc['id']}/extraction",
                     headers=auth(token), json={"fields": {
                         "invoice_number": "IMG-1", "customer_name": "Manual Co",
                         "issue_date": "2026-12-05", "due_date": "2026-12-20",
                         "currency_code": "PKR", "subtotal": "5000.00",
                         "total": "5000.00"}})
    assert r.status_code == 200, r.text
    assert r.json()["fields"]["total"] == {"value": "5000.00",
                                           "confidence": 1.0, "corrected": True}
    r = client.post(f"/api/v1/documents/{doc['id']}/verify", headers=auth(token),
                    json={"create_customer": True})
    assert r.status_code == 201, r.text
    assert r.json()["invoice"]["total"] == "5000.00"


def test_gemini_vision_success_uses_base64_and_validates_fields(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    requests = []

    def post(url, **kwargs):
        requests.append((url, kwargs))
        return MockVisionResponse(vision_content(VISION_FIELDS))

    monkeypatch.setattr("app.document_processing.httpx.post", post)
    result = extract_document(PNG_1PX, "image/png")

    assert result.provider == "gemini_vision"
    assert result.failure_reason is None
    assert result.fields["invoice_number"] == {
        "value": "IMG-100", "confidence": 0.8}
    assert result.fields["currency_code"]["value"] == "PKR"
    assert "discount_total" not in result.fields
    assert "tax_total" not in result.fields
    assert result.line_items[0]["discount_amount"] is None
    assert result.review_required is True
    assert len(requests) == 1
    url, request = requests[0]
    assert url.endswith("/chat/completions")
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["temperature"] == 0
    assert request["json"]["response_format"] == {"type": "json_object"}
    content = request["json"]["messages"][0]["content"]
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith(
        "data:image/png;base64,")


def test_gemini_vision_null_fields_remain_missing(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    payload = {**VISION_FIELDS, "invoice_number": None, "due_date": None,
               "line_items": None}
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: MockVisionResponse(vision_content(payload)))

    result = extract_document(PNG_1PX, "image/png")

    assert "invoice_number" not in result.fields
    assert "due_date" not in result.fields
    assert result.line_items == []
    assert any("Missing required field: invoice number" in w
               for w in result.warnings)
    assert any("No line items" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("content", "status_code", "message"),
    [
        ("not JSON", 200, "invalid JSON"),
        (vision_content(VISION_FIELDS), 429, "rate limited"),
    ],
)
def test_gemini_vision_provider_failures_need_manual_review(
        monkeypatch, content, status_code, message):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: MockVisionResponse(content, status_code))

    result = extract_document(PNG_1PX, "image/png")

    assert result.provider == "gemini_vision"
    assert result.fields == {}
    assert result.line_items == []
    assert message in result.failure_reason
    assert result.warnings == [result.failure_reason]


def test_gemini_vision_no_key_does_not_make_http_request(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: pytest.fail("HTTP must not be called without a key"))

    result = extract_document(PNG_1PX, "image/png")

    assert result.provider == "unavailable"
    assert result.fields == {}
    assert "LLM_API_KEY" in result.failure_reason


def test_gemini_vision_network_failure_needs_manual_review(monkeypatch):
    import httpx

    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            httpx.ConnectError("connection failed")))

    result = extract_document(PNG_1PX, "image/png")

    assert result.provider == "gemini_vision"
    assert result.fields == {}
    assert "could not reach the provider" in result.failure_reason


def test_gemini_vision_invalid_dates_and_amounts_are_dropped(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    payload = {
        **VISION_FIELDS,
        "issue_date": "2026-02-31",
        "total": "-100",
        "line_items": [],
    }
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: MockVisionResponse(vision_content(payload)))

    result = extract_document(PNG_1PX, "image/png")

    assert "issue_date" not in result.fields
    assert "total" not in result.fields
    assert any("Invalid issue date" in w for w in result.warnings)
    assert any("Invalid total" in w for w in result.warnings)


def test_scanned_pdf_sends_first_embedded_page_image_to_gemini(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    requests = []

    def post(url, **kwargs):
        requests.append(kwargs)
        return MockVisionResponse(vision_content(VISION_FIELDS))

    monkeypatch.setattr("app.document_processing.httpx.post", post)

    result = extract_document(make_scanned_pdf(), "application/pdf")

    assert result.provider == "gemini_vision"
    assert result.fields["invoice_number"]["value"] == "IMG-100"
    assert requests[0]["json"]["messages"][0]["content"][1]["image_url"][
        "url"].startswith("data:image/png;base64,")


def test_webp_upload_is_supported_and_uses_vision(client, monkeypatch):
    token = setup_owner(client)
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    image_buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(image_buffer, format="WEBP")
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: MockVisionResponse(vision_content(VISION_FIELDS)))

    response = upload(client, token, image_buffer.getvalue(), "invoice.webp",
                      "image/webp")

    assert response.status_code == 201, response.text
    assert response.json()["mime_type"] == "image/webp"
    assert response.json()["vision_ocr_available"] is True
    assert response.json()["extraction"]["provider"] == "gemini_vision"
    invoices = client.get("/api/v1/invoices", headers=auth(token)).json()
    assert invoices["total"] == 0
    documents = client.get("/api/v1/documents", headers=auth(token)).json()
    assert documents["vision_ocr_available"] is True


def test_scanned_pdf_without_embedded_image_stays_manual(client, monkeypatch):
    token = setup_owner(client)
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    pdf = make_pdf([])
    monkeypatch.setattr(
        "app.document_processing.httpx.post",
        lambda *args, **kwargs: pytest.fail("No image means no provider call"))

    response = upload(client, token, pdf, "blank-scan.pdf")

    assert response.status_code == 201, response.text
    assert "no embedded image" in response.json()["failure_reason"]


def test_verify_missing_and_arithmetic_mismatch(client):
    token = setup_owner(client)
    pdf = make_pdf(["Invoice Number: INV-BAD", "Issue Date: 2026-12-01",
                    "Currency: PKR", "Subtotal: PKR 10,000.00",
                    "Grand Total: PKR 9,000.00"])  # no customer, bad arithmetic
    doc = upload(client, token, pdf).json()
    r = client.post(f"/api/v1/documents/{doc['id']}/verify", headers=auth(token),
                    json={"create_customer": True, "customer_name": "X Co"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "EXTRACTION_REVIEW_REQUIRED"
    # Fix arithmetic via correction, then verify succeeds.
    client.patch(f"/api/v1/documents/{doc['id']}/extraction", headers=auth(token),
                 json={"fields": {"total": "10000.00"}})
    r = client.post(f"/api/v1/documents/{doc['id']}/verify", headers=auth(token),
                    json={"create_customer": True, "customer_name": "X Co"})
    assert r.status_code == 201, r.text
    # Missing required field entirely
    pdf2 = make_pdf(["Customer: Y Co", "Currency: PKR"])
    doc2 = upload(client, token, pdf2, "thin.pdf").json()
    r = client.post(f"/api/v1/documents/{doc2['id']}/verify", headers=auth(token),
                    json={"create_customer": True})
    assert r.status_code == 422
    assert "invoice_number" in str(r.json()["error"]["details"])


def test_retry_increments_attempt_and_reject(client):
    token = setup_owner(client)
    doc = upload(client, token, SAMPLE.read_bytes(), "sample-invoice.pdf").json()
    assert doc["extraction"]["attempt_number"] == 1
    r = client.post(f"/api/v1/documents/{doc['id']}/retry", headers=auth(token))
    assert r.status_code == 200, r.text
    assert r.json()["extraction"]["attempt_number"] == 2
    r = client.post(f"/api/v1/documents/{doc['id']}/reject", headers=auth(token))
    assert r.json()["status"] == "rejected"
    r = client.post(f"/api/v1/documents/{doc['id']}/verify", headers=auth(token),
                    json={"create_customer": True})
    assert r.status_code == 409


def test_cross_tenant_document_isolation(client):
    token_a = setup_owner(client, "a@example.pk", "A Traders")
    token_b = setup_owner(client, "b@example.pk", "B Traders")
    doc = upload(client, token_a, SAMPLE.read_bytes(), "sample-invoice.pdf").json()
    for method, path, kwargs in [
            ("get", f"/api/v1/documents/{doc['id']}", {}),
            ("get", f"/api/v1/documents/{doc['id']}/extraction", {}),
            ("post", f"/api/v1/documents/{doc['id']}/retry", {}),
            ("post", f"/api/v1/documents/{doc['id']}/reject", {}),
            ("post", f"/api/v1/documents/{doc['id']}/verify",
             {"json": {"create_customer": True}}),
            ("patch", f"/api/v1/documents/{doc['id']}/extraction",
             {"json": {"fields": {"total": "1.00"}}})]:
        r = getattr(client, method)(path, headers=auth(token_b), **kwargs)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
        assert "Bilal" not in r.text and "SAMPLE" not in r.text
    lst = client.get("/api/v1/documents", headers=auth(token_b)).json()
    assert lst["total"] == 0
    lst_a = client.get("/api/v1/documents?status=needs_review",
                       headers=auth(token_a)).json()
    assert lst_a["total"] == 1
