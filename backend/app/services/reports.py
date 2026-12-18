"""Phase 8 reports + exports.

Every number comes from app.finance (the deterministic Decimal engine) — this
module only selects tenant-scoped records, shapes rows, and renders files.
Exports are synchronous (hackathon/pilot scale); there is no report_jobs
table. Each export carries business name, period, currency and generation
time, and the endpoint audit-logs the export.

Definitions (SRS §6.4): invoiced = issued invoices only (draft/void
excluded); collected = recorded payments (reversed excluded); outstanding /
overdue are all-time active-receivable balances as of today; monthly "net
movement" is collected minus recorded expenses — it is NOT profit and NOT a
cash balance (no opening balance is recorded).
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.finance import (business_today, collections_series,
                         customer_outstanding, derive_invoice_status,
                         get_overdue_invoices, money, month_bounds)
from app.models import (Business, Customer, Expense, Invoice, Payment,
                        PaymentAllocation)

ZERO = Decimal("0.00")
REPORT_TYPES = ("customers", "invoices", "payments", "expenses", "overdue",
                "monthly-summary")
TITLES = {
    "customers": "Customer Receivables Report",
    "invoices": "Invoice Report",
    "payments": "Payment Report",
    "expenses": "Expense Report",
    "overdue": "Overdue Accounts Report",
    "monthly-summary": "Monthly Financial Summary",
}


@dataclass
class Report:
    report_type: str
    title: str
    business_name: str
    currency_code: str
    period_label: str
    date_from: date | None
    date_to: date | None
    as_of: date
    generated_at: str
    columns: list[dict]           # {key, label, numeric}
    rows: list[dict]
    totals: dict[str, Decimal]    # label -> amount, display order
    totals_row: dict[str, Decimal] = field(default_factory=dict)  # column key -> amount
    definitions: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        def ser(v):
            if isinstance(v, Decimal):
                return str(money(v))
            if isinstance(v, date):
                return str(v)
            return v
        return {
            "report_type": self.report_type, "title": self.title,
            "business_name": self.business_name,
            "currency_code": self.currency_code,
            "period": {"label": self.period_label,
                       "date_from": str(self.date_from) if self.date_from else None,
                       "date_to": str(self.date_to) if self.date_to else None},
            "as_of": str(self.as_of), "generated_at": self.generated_at,
            "columns": self.columns,
            "rows": [{k: ser(v) for k, v in r.items()} for r in self.rows],
            "total": len(self.rows),
            "totals": {k: str(money(v)) for k, v in self.totals.items()},
            "definitions": self.definitions, "extra": self.extra,
        }


def _load(db, membership):
    business = db.get(Business, membership.business_id)
    invoices = db.scalars(
        select(Invoice).where(Invoice.business_id == membership.business_id)
        .options(selectinload(Invoice.allocations)
                 .selectinload(PaymentAllocation.payment),
                 selectinload(Invoice.customer))
        .order_by(Invoice.issue_date, Invoice.invoice_number)).all()
    payments = db.scalars(
        select(Payment).where(Payment.business_id == membership.business_id)
        .options(selectinload(Payment.allocations)
                 .selectinload(PaymentAllocation.invoice),
                 selectinload(Payment.customer))
        .order_by(Payment.payment_date, Payment.created_at)).all()
    expenses = db.scalars(
        select(Expense).where(Expense.business_id == membership.business_id)
        .order_by(Expense.expense_date, Expense.created_at)).all()
    customers = db.scalars(
        select(Customer).where(Customer.business_id == membership.business_id)
        .order_by(Customer.name)).all()
    return business, invoices, payments, expenses, customers


def _cols(*specs) -> list[dict]:
    return [{"key": k, "label": label, "numeric": num} for k, label, num in specs]


def build_report(db, membership, report_type: str,
                 date_from: date | None = None, date_to: date | None = None,
                 filters: dict | None = None) -> Report:
    filters = filters or {}
    business, invoices, payments, expenses, customers = _load(db, membership)
    today = business_today(business.timezone)
    try:
        tz = ZoneInfo(business.timezone)
    except Exception:
        tz = ZoneInfo("Asia/Karachi")
    generated = datetime.now(tz).strftime("%Y-%m-%d %H:%M %Z")
    base = dict(report_type=report_type, title=TITLES[report_type],
                business_name=business.name,
                currency_code=business.currency_code,
                as_of=today, generated_at=generated)

    def period(dfrom, dto, label=None):
        return {"date_from": dfrom, "date_to": dto,
                "period_label": label or f"{dfrom} to {dto}"}

    if report_type == "customers":
        rows = [{
            "customer_name": r["customer_name"],
            "is_active": "Yes" if r["is_active"] else "No",
            "total_billed": r["total_billed"],
            "total_collected": r["total_collected"],
            "outstanding_balance": r["outstanding_balance"],
            "overdue_amount": r["overdue_amount"],
        } for r in customer_outstanding(customers, invoices, today)]
        totals = {label: money(sum((r[key] for r in rows), ZERO)) for key, label in
                  [("total_billed", "Total billed"),
                   ("total_collected", "Total collected"),
                   ("outstanding_balance", "Total outstanding"),
                   ("overdue_amount", "Total overdue")]}
        return Report(**base, **period(None, None, f"All records, as of {today}"),
                      columns=_cols(("customer_name", "Customer", False),
                                    ("is_active", "Active", False),
                                    ("total_billed", "Billed", True),
                                    ("total_collected", "Collected", True),
                                    ("outstanding_balance", "Outstanding", True),
                                    ("overdue_amount", "Overdue", True)),
                      rows=rows, totals=totals,
                      totals_row={"customer_name": "TOTAL",
                                  "total_billed": totals["Total billed"],
                                  "total_collected": totals["Total collected"],
                                  "outstanding_balance": totals["Total outstanding"],
                                  "overdue_amount": totals["Total overdue"]},
                      definitions=[
                          "Billed/collected/outstanding/overdue use issued invoices only "
                          "(draft and void excluded) and recorded payments only.",
                          "Balances are all-time as of today, not limited to a period."])

    if report_type == "invoices":
        dfrom, dto = date_from, date_to
        rows = []
        for inv in invoices:
            if dfrom and inv.issue_date < dfrom:
                continue
            if dto and inv.issue_date > dto:
                continue
            if filters.get("customer_id") and str(inv.customer_id) != str(filters["customer_id"]):
                continue
            d = derive_invoice_status(inv, today)
            if filters.get("status") and filters["status"] not in (d["status"], inv.lifecycle):
                continue
            rows.append({
                "invoice_number": inv.invoice_number,
                "customer_name": inv.customer.name,
                "issue_date": inv.issue_date, "due_date": inv.due_date,
                "status": d["status"], "lifecycle": inv.lifecycle,
                "total": money(inv.total),
                "allocated_amount": d["allocated_amount"],
                "outstanding_amount": d["outstanding_amount"]
                if inv.lifecycle == "issued" else ZERO,
                "_issued": inv.lifecycle == "issued"})
        issued = [r for r in rows if r["_issued"]]
        for r in rows:
            r.pop("_issued")
        totals = {
            "Total invoiced (issued)": money(sum((r["total"] for r in issued), ZERO)),
            "Allocated payments (issued)": money(sum((r["allocated_amount"] for r in issued), ZERO)),
            "Outstanding (issued)": money(sum((r["outstanding_amount"] for r in issued), ZERO)),
        }
        return Report(**base, **period(dfrom, dto,
                                       f"{dfrom or '…'} to {dto or '…'} (issue date)"),
                      columns=_cols(("invoice_number", "Invoice", False),
                                    ("customer_name", "Customer", False),
                                    ("issue_date", "Issued", False),
                                    ("due_date", "Due", False),
                                    ("status", "Status", False),
                                    ("total", "Total", True),
                                    ("allocated_amount", "Allocated", True),
                                    ("outstanding_amount", "Outstanding", True)),
                      rows=rows, totals=totals,
                      totals_row={"invoice_number": "TOTAL (issued)",
                                  "total": totals["Total invoiced (issued)"],
                                  "allocated_amount": totals["Allocated payments (issued)"],
                                  "outstanding_amount": totals["Outstanding (issued)"]},
                      definitions=[
                          "Status is derived: paid / partially paid / unpaid / overdue "
                          "(due date passed with a positive balance).",
                          "Totals count issued invoices only; draft and void rows, when "
                          "shown, are excluded from totals."])

    if report_type == "payments":
        rows = []
        for p in payments:
            if date_from and p.payment_date < date_from:
                continue
            if date_to and p.payment_date > date_to:
                continue
            if filters.get("method") and p.method != filters["method"]:
                continue
            if filters.get("customer_id") and str(p.customer_id) != str(filters["customer_id"]):
                continue
            allocated = money(sum((a.allocated_amount for a in p.allocations), ZERO)) \
                if p.status == "recorded" else ZERO
            rows.append({
                "payment_date": p.payment_date, "customer_name": p.customer.name,
                "method": p.method, "reference": p.reference or "",
                "status": p.status, "amount": money(p.amount),
                "allocated_amount": allocated,
                "unallocated_amount": money(p.amount - allocated)
                if p.status == "recorded" else ZERO,
                "invoices": ", ".join(sorted(
                    {a.invoice.invoice_number for a in p.allocations}))})
        recorded = [r for r in rows if r["status"] == "recorded"]
        totals = {
            "Payments collected (recorded)": money(sum((r["amount"] for r in recorded), ZERO)),
            "Allocated": money(sum((r["allocated_amount"] for r in recorded), ZERO)),
            "Unallocated": money(sum((r["unallocated_amount"] for r in recorded), ZERO)),
        }
        return Report(**base, **period(date_from, date_to,
                                       f"{date_from or '…'} to {date_to or '…'} (payment date)"),
                      columns=_cols(("payment_date", "Date", False),
                                    ("customer_name", "Customer", False),
                                    ("method", "Method", False),
                                    ("reference", "Reference", False),
                                    ("status", "Status", False),
                                    ("amount", "Amount", True),
                                    ("allocated_amount", "Allocated", True),
                                    ("unallocated_amount", "Unallocated", True),
                                    ("invoices", "Invoices", False)),
                      rows=rows, totals=totals,
                      totals_row={"payment_date": "TOTAL (recorded)",
                                  "amount": totals["Payments collected (recorded)"],
                                  "allocated_amount": totals["Allocated"],
                                  "unallocated_amount": totals["Unallocated"]},
                      definitions=[
                          "Collected totals count recorded payments only; reversed "
                          "payments are shown for history and excluded.",
                          "Unallocated is recorded money not yet applied to an invoice."])

    if report_type == "expenses":
        rows = []
        for e in expenses:
            if date_from and e.expense_date < date_from:
                continue
            if date_to and e.expense_date > date_to:
                continue
            if filters.get("category") and e.category.lower() != str(filters["category"]).lower():
                continue
            if filters.get("status") and e.status != filters["status"]:
                continue
            rows.append({
                "expense_date": e.expense_date, "category": e.category,
                "vendor": e.vendor or "", "description": e.description or "",
                "payment_method": e.payment_method or "", "status": e.status,
                "amount": money(e.amount)})
        counted = [r for r in rows if r["status"] in ("recorded", "paid")]
        by_category: dict[str, Decimal] = {}
        by_month: dict[str, Decimal] = {}
        for r in counted:
            by_category[r["category"]] = by_category.get(r["category"], ZERO) + r["amount"]
            key = r["expense_date"].strftime("%Y-%m")
            by_month[key] = by_month.get(key, ZERO) + r["amount"]
        total = money(sum((r["amount"] for r in counted), ZERO))
        return Report(**base, **period(date_from, date_to,
                                       f"{date_from or '…'} to {date_to or '…'} (expense date)"),
                      columns=_cols(("expense_date", "Date", False),
                                    ("category", "Category", False),
                                    ("vendor", "Vendor", False),
                                    ("description", "Description", False),
                                    ("payment_method", "Method", False),
                                    ("status", "Status", False),
                                    ("amount", "Amount", True)),
                      rows=rows, totals={"Recorded expenses": total},
                      totals_row={"expense_date": "TOTAL (recorded/paid)",
                                  "amount": total},
                      definitions=[
                          "Totals count recorded and paid expenses only; scheduled "
                          "and void rows are shown for history and excluded."],
                      extra={
                          "by_category": {k: str(money(v)) for k, v in
                                          sorted(by_category.items())},
                          "by_month": {k: str(money(v)) for k, v in
                                       sorted(by_month.items())}})

    if report_type == "overdue":
        rows = [{
            "invoice_number": r["invoice"].invoice_number,
            "customer_name": r["invoice"].customer.name,
            "issue_date": r["invoice"].issue_date,
            "due_date": r["invoice"].due_date,
            "days_overdue": r["days_overdue"],
            "total": money(r["invoice"].total),
            "outstanding_amount": money(r["outstanding_amount"]),
        } for r in get_overdue_invoices(invoices, today)]
        total = money(sum((r["outstanding_amount"] for r in rows), ZERO))
        return Report(**base, **period(None, None, f"As of {today}"),
                      columns=_cols(("invoice_number", "Invoice", False),
                                    ("customer_name", "Customer", False),
                                    ("issue_date", "Issued", False),
                                    ("due_date", "Due", False),
                                    ("days_overdue", "Days overdue", True),
                                    ("total", "Total", True),
                                    ("outstanding_amount", "Outstanding", True)),
                      rows=rows, totals={"Total overdue": total},
                      totals_row={"invoice_number": "TOTAL",
                                  "outstanding_amount": total},
                      definitions=[
                          "Overdue = issued invoice, due date before today "
                          f"({business.timezone}), positive outstanding balance. "
                          "An invoice due today is not overdue."])

    # monthly-summary
    if date_from and date_to:
        months = (date_to.year - date_from.year) * 12 + \
            (date_to.month - date_from.month) + 1
        months = max(1, min(months, 36))
        anchor = date_to
    else:
        months = int(filters.get("months") or 6)
        months = max(1, min(months, 36))
        anchor = today
    series = collections_series(invoices, payments, expenses, anchor, months)
    rows = [{
        "month": r["month"], "invoiced": r["invoiced"],
        "collected": r["collected"], "expenses": r["expenses"],
        "net_movement": money(r["collected"] - r["expenses"]),
    } for r in series]
    totals = {
        "Total invoiced (issued)": money(sum((r["invoiced"] for r in rows), ZERO)),
        "Total collected (recorded)": money(sum((r["collected"] for r in rows), ZERO)),
        "Total recorded expenses": money(sum((r["expenses"] for r in rows), ZERO)),
        "Net movement (collected − expenses)":
            money(sum((r["net_movement"] for r in rows), ZERO)),
    }
    first, last = rows[0]["month"], rows[-1]["month"]
    return Report(**base, **period(date_from, date_to, f"{first} to {last} (by month)"),
                  columns=_cols(("month", "Month", False),
                                ("invoiced", "Invoiced", True),
                                ("collected", "Collected", True),
                                ("expenses", "Expenses", True),
                                ("net_movement", "Net movement", True)),
                  rows=rows, totals=totals,
                  totals_row={"month": "TOTAL",
                              "invoiced": totals["Total invoiced (issued)"],
                              "collected": totals["Total collected (recorded)"],
                              "expenses": totals["Total recorded expenses"],
                              "net_movement": totals["Net movement (collected − expenses)"]},
                  definitions=[
                      "Invoiced = issued invoices by issue month (not cash received).",
                      "Collected = recorded payments by payment month.",
                      "Expenses = recorded/paid expenses by expense month.",
                      "Net movement = collected − expenses. It is not profit and "
                      "not a cash balance (no opening balance is recorded)."])


# ---------------- renderers ----------------

def _cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return str(money(value))
    return str(value)


def _meta_lines(report: Report) -> list[tuple[str, str]]:
    return [("Report", f"HisabAI — {report.title}"),
            ("Business", report.business_name),
            ("Period", report.period_label),
            ("Currency", report.currency_code),
            ("Generated", report.generated_at)]


def render_csv(report: Report) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    for k, v in _meta_lines(report):
        w.writerow([k, v])
    w.writerow([])
    w.writerow([c["label"] for c in report.columns])
    for row in report.rows:
        w.writerow([_cell(row.get(c["key"])) for c in report.columns])
    if report.totals_row:
        w.writerow([_cell(report.totals_row.get(c["key"], ""))
                    for c in report.columns])
    w.writerow([])
    for label, amount in report.totals.items():
        w.writerow([label, str(money(amount))])
    for note in report.definitions:
        w.writerow(["Note", note])
    return buf.getvalue().encode("utf-8-sig")


def render_xlsx(report: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = report.title[:31]
    bold = Font(bold=True, color="153D35")
    for k, v in _meta_lines(report):
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = bold
    ws.append([])
    header_row = ws.max_row + 1
    ws.append([c["label"] for c in report.columns])
    fill = PatternFill("solid", fgColor="153D35")
    for col in range(1, len(report.columns) + 1):
        cell = ws.cell(row=header_row, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(
            horizontal="right" if report.columns[col - 1]["numeric"] else "left")

    def write_row(row, is_total=False):
        values = []
        for c in report.columns:
            v = row.get(c["key"])
            values.append(float(v) if isinstance(v, Decimal) else _cell(v))
        ws.append(values)
        for idx, c in enumerate(report.columns, start=1):
            cell = ws.cell(row=ws.max_row, column=idx)
            if c["numeric"]:
                cell.number_format = '#,##0.00'
                cell.alignment = Alignment(horizontal="right")
            if is_total:
                cell.font = Font(bold=True, color="153D35")

    for row in report.rows:
        write_row(row)
    if report.totals_row:
        write_row(report.totals_row, is_total=True)
    ws.append([])
    for label, amount in report.totals.items():
        ws.append([label, float(amount)])
        ws.cell(row=ws.max_row, column=1).font = bold
        ws.cell(row=ws.max_row, column=2).number_format = '#,##0.00'
    for note in report.definitions:
        ws.append(["Note", note])
    for idx, c in enumerate(report.columns, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = \
            18 if c["numeric"] else 24
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1).coordinate
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf_table(report: Report):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    small = ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10)
    small_r = ParagraphStyle("cellr", parent=small, alignment=2)
    head = ParagraphStyle("head", parent=small, fontName="Helvetica-Bold",
                          textColor=colors.white)
    head_r = ParagraphStyle("headr", parent=head, alignment=2)
    data = [[Paragraph(escape(c["label"]), head_r if c["numeric"] else head)
             for c in report.columns]]
    for row in report.rows:
        data.append([Paragraph(escape(_cell(row.get(c["key"]))),
                               small_r if c["numeric"] else small)
                     for c in report.columns])
    if report.totals_row:
        data.append([Paragraph(f"<b>{escape(_cell(report.totals_row.get(c['key'], '')))}</b>",
                               small_r if c["numeric"] else small)
                     for c in report.columns])
    width = 277 * mm if len(report.columns) > 6 else 190 * mm
    col_w = width / len(report.columns)
    table = Table(data, colWidths=[col_w] * len(report.columns), repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#153D35")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8E2DC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2 if report.totals_row else -1),
         [colors.white, colors.HexColor("#F7F8F5")]),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if report.totals_row:
        style.append(("BACKGROUND", (0, -1), (-1, -1),
                      colors.HexColor("#E4F2EA")))
    table.setStyle(TableStyle(style))
    return table


def render_pdf(report: Report) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer)

    wide = len(report.columns) > 6
    out = io.BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#718078"))
        canvas.drawString(15 * mm, 12 * mm,
                          f"HisabAI · {report.business_name} · {report.title}")
        canvas.drawRightString(doc.pagesize[0] - 15 * mm, 12 * mm,
                               f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(out, pagesize=landscape(A4) if wide else A4,
                            leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=16 * mm,
                            title=f"HisabAI — {report.title}",
                            author="HisabAI")
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=17,
                           leading=21, textColor=colors.HexColor("#153D35"))
    meta = ParagraphStyle("m", fontName="Helvetica", fontSize=9.5, leading=14,
                          textColor=colors.HexColor("#17231F"))
    note = ParagraphStyle("n", parent=meta, fontSize=8.5,
                          textColor=colors.HexColor("#718078"))
    story = [Paragraph(f"HisabAI — {escape(report.title)}", title),
             Spacer(1, 3 * mm)]
    for k, v in _meta_lines(report)[1:]:
        story.append(Paragraph(f"<b>{escape(k)}:</b> {escape(v)}", meta))
    story.append(Spacer(1, 5 * mm))
    if report.rows:
        story.append(_pdf_table(report))
    else:
        story.append(Paragraph("No records in this period.", meta))
    story.append(Spacer(1, 5 * mm))
    for label, amount in report.totals.items():
        story.append(Paragraph(
            f"<b>{escape(label)}:</b> {escape(report.currency_code)} "
            f"{money(amount):,.2f}", meta))
    story.append(Spacer(1, 3 * mm))
    for definition in report.definitions:
        story.append(Paragraph(escape(definition), note))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def render_invoice_pdf(db, membership, invoice) -> bytes:
    """Printable invoice: business, customer, items, totals, outstanding."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)

    business = db.get(Business, membership.business_id)
    today = business_today(business.timezone)
    derived = derive_invoice_status(invoice, today)
    cur = invoice.currency_code
    out = io.BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#718078"))
        canvas.drawString(15 * mm, 12 * mm,
                          f"HisabAI · {business.name} · Invoice "
                          f"{invoice.invoice_number}")
        canvas.drawRightString(doc.pagesize[0] - 15 * mm, 12 * mm,
                               f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=15 * mm,
                            rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=16 * mm,
                            title=f"Invoice {invoice.invoice_number}",
                            author="HisabAI")
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20,
                           leading=24, textColor=colors.HexColor("#153D35"))
    meta = ParagraphStyle("m", fontName="Helvetica", fontSize=10, leading=15,
                          textColor=colors.HexColor("#17231F"))
    small = ParagraphStyle("s", parent=meta, fontSize=8.5, leading=11)
    small_r = ParagraphStyle("sr", parent=small, alignment=2)
    head = ParagraphStyle("h", parent=small, fontName="Helvetica-Bold",
                          textColor=colors.white)
    head_r = ParagraphStyle("hr", parent=head, alignment=2)
    story = [Paragraph(escape(business.name), title),
             Paragraph("HisabAI — Turning Business Records into Financial "
                       "Intelligence", small), Spacer(1, 6 * mm),
             Paragraph(f"<b>Invoice {escape(invoice.invoice_number)}</b>", meta),
             Paragraph(f"Status: {escape(derived['status'].replace('_', ' '))}"
                       f" · Issued: {invoice.issue_date} · Due: {invoice.due_date}",
                       meta),
             Spacer(1, 3 * mm),
             Paragraph("<b>Billed to</b>", meta),
             Paragraph(escape(invoice.customer.name), meta)]
    if invoice.customer.phone:
        story.append(Paragraph(escape(invoice.customer.phone), meta))
    if invoice.customer.email:
        story.append(Paragraph(escape(invoice.customer.email), meta))
    if invoice.customer.address:
        story.append(Paragraph(escape(invoice.customer.address), meta))
    story.append(Spacer(1, 5 * mm))
    data = [[Paragraph("Item", head), Paragraph("Qty", head_r),
             Paragraph("Unit price", head_r), Paragraph("Line total", head_r)]]
    for item in invoice.items:
        qty = f"{item.quantity.normalize():f}" if item.quantity else "0"
        if item.unit:
            qty += f" {item.unit}"
        data.append([
            Paragraph(escape(item.description), small),
            Paragraph(escape(qty), small_r),
            Paragraph(f"{money(item.unit_price):,.2f}", small_r),
            Paragraph(f"{money(item.line_total):,.2f}", small_r)])
    table = Table(data, colWidths=[90 * mm, 30 * mm, 30 * mm, 30 * mm],
                  repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#153D35")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8E2DC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F7F8F5")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)
    story.append(Spacer(1, 5 * mm))
    for label, amount in [("Subtotal", invoice.subtotal),
                          ("Discount", -money(invoice.discount_total)),
                          ("Tax", invoice.tax_total),
                          ("Total", invoice.total),
                          ("Allocated payments", derived["allocated_amount"]),
                          ("Outstanding", derived["outstanding_amount"])]:
        bold = label in ("Total", "Outstanding")
        story.append(Paragraph(
            f"{'<b>' if bold else ''}{label}: {cur} {money(amount):,.2f}"
            f"{'</b>' if bold else ''}",
            ParagraphStyle("tot", parent=meta, alignment=2)))
    if invoice.notes:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(escape(invoice.notes), meta))
    if invoice.lifecycle == "void" and invoice.void_reason:
        story.append(Paragraph(f"Void: {escape(invoice.void_reason)}", meta))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
