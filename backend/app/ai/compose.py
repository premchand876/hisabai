"""Grounded answer composition: every number comes from a tool result.
Templates in English / Roman Urdu / Urdu script."""
from decimal import Decimal

from app.finance import money

SUGGESTIONS = {
    "en": ["Which customers have overdue payments?",
           "What is Bilal Stores' balance?",
           "How much revenue did we make this month?",
           "Show the 30-day cash-flow forecast."],
    "ur-roman": ["Kin customers ki payment overdue hai?",
                 "Bilal Stores ka balance kitna hai?",
                 "Is mahine ki revenue kitni hai?",
                 "Aglay 30 din ka cash-flow forecast dikhao."],
    "ur": ["کن صارفین کی ادائیگی تاخیر کا شکار ہے؟",
           "اس مہینے کی آمدنی کتنی ہے؟",
           "آئندہ 30 دن کی پیش گوئی دکھائیں۔"],
}


def fmt(v, currency="PKR") -> str:
    return f"{currency} {money(v):,.2f}"


def _t(lang, en, roman, ur):
    return {"en": en, "ur-roman": roman, "ur": ur}.get(lang, en)


def compose(intent: str, result: dict | None, lang: str, currency: str) -> str:
    r = result or {}
    status = r.get("status")

    if intent == "greeting":
        return _t(lang,
            "Assalam-o-Alaikum! I answer finance questions from your verified "
            "HisabAI records — overdue customers, customer balances, monthly "
            "revenue and expenses, cash flow and forecasts — and I can draft "
            "payment reminders for your approval. Try: "
            + " ".join(f"“{s}”" for s in SUGGESTIONS["en"][:2]),
            "Assalam-o-Alaikum! Main aapke verified HisabAI records se finance "
            "sawalon ke jawab deta hoon — overdue customers, customer balance, "
            "mahine ki revenue/expenses, cash flow aur forecast — aur approval "
            "ke liye payment reminder draft bhi bana sakta hoon. Misal: "
            + " ".join(f"“{s}”" for s in SUGGESTIONS["ur-roman"][:2]),
            "السلام علیکم! میں آپ کے تصدیق شدہ HisabAI ریکارڈز سے مالی سوالات کے "
            "جواب دیتا ہوں — تاخیر شدہ ادائیگیاں، کسٹمر بیلنس، ماہانہ آمدنی و "
            "اخراجات، کیش فلو اور پیش گوئی — اور منظوری کے لیے ادائیگی کی یاد "
            "دہانی کا مسودہ بھی بنا سکتا ہوں۔")

    if intent == "unsupported":
        return _t(lang,
            "I can't help with that. I only answer finance questions from your "
            "HisabAI records and draft actions for your approval. You can ask: "
            + " ".join(f"“{s}”" for s in SUGGESTIONS["en"]),
            "Is mein main madad nahi kar sakta. Main sirf aapke HisabAI records "
            "se finance sawalon ke jawab deta hoon aur approval ke liye draft "
            "banata hoon. Aap ye pooch sakte hain: "
            + " ".join(f"“{s}”" for s in SUGGESTIONS["ur-roman"]),
            "اس میں میں مدد نہیں کر سکتا۔ میں صرف آپ کے HisabAI ریکارڈز سے مالی "
            "سوالات کے جواب دیتا ہوں اور منظوری کے لیے مسودہ بناتا ہوں۔")

    if status == "blocked":
        return r.get("reason", "That action is blocked.")
    if status == "not_found":
        return _t(lang,
            "I couldn't find that record in this business's data. "
            "Nothing was invented — please check the name and try again.",
            "Ye record is business ke data mein nahi mila. Kuch invent nahi "
            "kiya gaya — naam check karke dobara poochein.",
            "یہ ریکارڈ اس کاروبار کے ڈیٹا میں نہیں ملا۔ کچھ ایجاد نہیں کیا گیا — "
            "نام جانچ کر دوبارہ پوچھیں۔")

    if intent == "overdue":
        rows = r.get("invoices", [])
        if not rows:
            return _t(lang,
                "No overdue invoices found. No customer is past their due "
                "date with a balance in this business.",
                "Koi overdue invoice nahi mila. Is business mein kisi customer "
                "ki due date guzar kar balance baqi nahi hai.",
                "کوئی تاخیر شدہ انوائس نہیں ملی۔ اس کاروبار میں کسی صارف کا "
                "بقایا مقررہ تاریخ سے آگے نہیں ہے۔")
        lines = [f"• {i['customer_name']} — {i['invoice_number']}: "
                 f"{fmt(i['outstanding_amount'], currency)} outstanding, "
                 f"due {i['due_date']} ({i['days_overdue']} days overdue)"
                 for i in rows]
        head = _t(lang,
            f"{r['total']} overdue invoice(s), total outstanding "
            f"{fmt(r['total_outstanding'], currency)} as of {r['as_of']}:",
            f"{r['total']} overdue invoice hain, kul baqaya "
            f"{fmt(r['total_outstanding'], currency)} ({r['as_of']} tak):",
            f"{r['total']} تاخیر شدہ انوائس ہیں، کل بقایا "
            f"{fmt(r['total_outstanding'], currency)} ({r['as_of']} تک):")
        return head + "\n" + "\n".join(lines)

    if intent == "customer_balance":
        if status != "ok":
            return _t(lang, "Which customer's balance should I check? "
                            "Please name the customer.",
                      "Kis customer ka balance check karoon? Naam bata dein.",
                      "کس صارف کا بیلنس دیکھوں؟ نام بتائیں۔")
        b, name = r["balance"], r["customer"]["name"]
        return _t(lang,
            f"{name}: billed {fmt(b['total_billed'], currency)}, collected "
            f"{fmt(b['total_collected'], currency)}, outstanding "
            f"{fmt(b['outstanding_balance'], currency)}, overdue "
            f"{fmt(b['overdue_amount'], currency)}.",
            f"{name}: kul billed {fmt(b['total_billed'], currency)}, wasool "
            f"{fmt(b['total_collected'], currency)}, baqi "
            f"{fmt(b['outstanding_balance'], currency)}, overdue "
            f"{fmt(b['overdue_amount'], currency)}.",
            f"{name}: کل بل {fmt(b['total_billed'], currency)}، وصول "
            f"{fmt(b['total_collected'], currency)}، بقایا "
            f"{fmt(b['outstanding_balance'], currency)}، تاخیر شدہ "
            f"{fmt(b['overdue_amount'], currency)}۔")

    if intent == "customer_invoices":
        rows = r.get("invoices", [])
        name = (r.get("customer") or {}).get("name")
        if not rows:
            return _t(lang, "No invoices found" + (f" for {name}." if name else "."),
                      "Koi invoice nahi mila" + (f" {name} ke liye." if name else "."),
                      "کوئی انوائس نہیں ملی۔")
        lines = [f"• {i['invoice_number']} ({i['customer_name']}): "
                 f"{fmt(i['total'], currency)}, outstanding "
                 f"{fmt(i['outstanding_amount'], currency)}, due {i['due_date']}, "
                 f"status {i['status']}" for i in rows[:20]]
        return _t(lang, f"{r['total']} invoice(s):", f"{r['total']} invoice hain:",
                  f"{r['total']} انوائس ہیں:") + "\n" + "\n".join(lines)

    if intent == "payment_history":
        rows = r.get("payments", [])
        if not rows:
            return _t(lang, "No payments found in the records.",
                      "Records mein koi payment nahi mili.",
                      "ریکارڈز میں کوئی ادائیگی نہیں ملی۔")
        lines = [f"• {p['payment_date']} — {p['customer_name']}: "
                 f"{fmt(p['amount'], currency)} via {p['method']} ({p['status']})"
                 for p in rows[:20]]
        return _t(lang, f"{r['total']} payment(s):", f"{r['total']} payment hain:",
                  f"{r['total']} ادائیگیاں ہیں:") + "\n" + "\n".join(lines)

    if intent == "monthly_revenue":
        return _t(lang,
            f"For {r['year']}-{r['month']:02d}: invoiced "
            f"{fmt(r['invoiced_amount'], currency)} (issued invoices — not cash "
            f"received), collected {fmt(r['collected_amount'], currency)} "
            f"(payments actually received).",
            f"{r['year']}-{r['month']:02d} mein: invoiced "
            f"{fmt(r['invoiced_amount'], currency)} (ye cash nahi hai), wasool "
            f"{fmt(r['collected_amount'], currency)} (asal mein mili payment).",
            f"{r['year']}-{r['month']:02d} میں: انوائس شدہ "
            f"{fmt(r['invoiced_amount'], currency)} (یہ نقد نہیں)، وصول "
            f"{fmt(r['collected_amount'], currency)} (اصل موصولہ ادائیگی)۔")

    if intent == "monthly_expenses":
        cats = ", ".join(f"{k}: {fmt(v, currency)}"
                         for k, v in r.get("by_category", {}).items()) or "—"
        return _t(lang,
            f"Expenses for {r['year']}-{r['month']:02d}: total "
            f"{fmt(r['total'], currency)} across {r['count']} expense(s). "
            f"By category: {cats}.",
            f"{r['year']}-{r['month']:02d} ke expenses: kul "
            f"{fmt(r['total'], currency)}, {r['count']} expense. "
            f"Category wise: {cats}.",
            f"{r['year']}-{r['month']:02d} کے اخراجات: کل "
            f"{fmt(r['total'], currency)}، {r['count']} اخراجات۔ زمرہ وار: {cats}۔")

    if intent in ("cash_flow", "dashboard_summary", "report"):
        s = r.get("summary", {})
        if not s:
            return _t(lang, "No records yet in this business.",
                      "Is business mein abhi koi record nahi hai.",
                      "اس کاروبار میں ابھی کوئی ریکارڈ نہیں ہے۔")
        return _t(lang,
            f"This month: invoiced {fmt(s['total_invoiced'], currency)}, "
            f"collected {fmt(s['payments_collected'], currency)}, expenses "
            f"{fmt(s['recorded_expenses'], currency)}. Outstanding overall "
            f"{fmt(s['outstanding_receivables'], currency)} (overdue "
            f"{fmt(s['overdue_amount'], currency)}), expected collections "
            f"within 30 days {fmt(s['expected_collections'], currency)} "
            f"(expected, not guaranteed).",
            f"Is mahine: invoiced {fmt(s['total_invoiced'], currency)}, wasool "
            f"{fmt(s['payments_collected'], currency)}, expenses "
            f"{fmt(s['recorded_expenses'], currency)}. Kul baqi "
            f"{fmt(s['outstanding_receivables'], currency)} (overdue "
            f"{fmt(s['overdue_amount'], currency)}), aglay 30 din mein expected "
            f"collections {fmt(s['expected_collections'], currency)} "
            f"(expected hai, guaranteed nahi).",
            f"اس مہینے: انوائس شدہ {fmt(s['total_invoiced'], currency)}، وصول "
            f"{fmt(s['payments_collected'], currency)}، اخراجات "
            f"{fmt(s['recorded_expenses'], currency)}۔ کل بقایا "
            f"{fmt(s['outstanding_receivables'], currency)} (تاخیر شدہ "
            f"{fmt(s['overdue_amount'], currency)})۔")

    if intent == "forecast":
        return _t(lang,
            f"{r['days']}-day forecast (estimate only): expected inflows "
            f"{fmt(r['expected_inflows_total'], currency)}, expected outflows "
            f"{fmt(r['expected_outflows_total'], currency)}, projected net "
            f"movement {fmt(r['projected_net_movement'], currency)}. "
            "Assumptions: " + " ".join(r.get("assumptions", [])),
            f"{r['days']} din ka forecast (sirf estimate hai): expected inflows "
            f"{fmt(r['expected_inflows_total'], currency)}, expected outflows "
            f"{fmt(r['expected_outflows_total'], currency)}, projected net "
            f"movement {fmt(r['projected_net_movement'], currency)}. "
            "Assumptions: " + " ".join(r.get("assumptions", [])),
            f"{r['days']} دن کی پیش گوئی (صرف تخمینہ): متوقع آمد "
            f"{fmt(r['expected_inflows_total'], currency)}، متوقع اخراجات "
            f"{fmt(r['expected_outflows_total'], currency)}، متوقع خالص حرکت "
            f"{fmt(r['projected_net_movement'], currency)}۔")

    if intent == "reminder_draft":
        if status == "no_open_invoice":
            return _t(lang,
                "No open invoice with an outstanding balance was found, so "
                "there is nothing to remind about.",
                "Koi open invoice baqi balance ke saath nahi mila, to reminder "
                "ki zaroorat nahi hai.",
                "بقایا بیلنس والی کوئی کھلی انوائس نہیں ملی۔")
        inv = r["invoice"]
        return _t(lang,
            f"Draft reminder for {inv['customer_name']} (invoice "
            f"{inv['invoice_number']}, outstanding "
            f"{fmt(inv['outstanding_amount'], currency)}). Nothing has been "
            f"sent — it is saved pending your approval (Approvals screen).\n\n{r['draft_text']}",
            f"{inv['customer_name']} ke liye reminder draft tayyar hai "
            f"(invoice {inv['invoice_number']}, baqi "
            f"{fmt(inv['outstanding_amount'], currency)}). Kuch bheja nahi gaya "
            f"— approval ke liye save ho gaya hai (Approvals screen).\n\n{r['draft_text']}",
            f"{inv['customer_name']} کے لیے یاد دہانی کا مسودہ تیار ہے "
            f"(انوائس {inv['invoice_number']}، بقایا "
            f"{fmt(inv['outstanding_amount'], currency)})۔ کچھ نہیں بھیجا گیا۔"
            f"\n\n{r['draft_text']}")

    if intent == "record_payment":
        if status == "needs_customer":
            return _t(lang, "Which customer paid? Please name the customer "
                            "and the amount.",
                      "Kis customer ne payment ki? Naam aur raqam bata dein.",
                      "کس صارف نے ادائیگی کی؟ نام اور رقم بتائیں۔")
        if status == "needs_amount":
            return _t(lang, f"How much did {r['customer']['name']} pay?",
                      f"{r['customer']['name']} ne kitni payment ki?",
                      f"{r['customer']['name']} نے کتنی ادائیگی کی؟")
        return _t(lang,
            f"Proposed: record {fmt(r['amount'], currency)} from "
            f"{r['customer']['name']}. Nothing was recorded yet — approve "
            "it in Approvals to record it.",
            f"Proposal: {r['customer']['name']} se {fmt(r['amount'], currency)} "
            "record karein. Abhi kuch record nahi hua — "
            "Approvals mein approve karein to record ho jayegi.",
            f"تجویز: {r['customer']['name']} سے {fmt(r['amount'], currency)} "
            "درج کریں۔ ابھی کچھ درج نہیں ہوا۔")

    if intent == "send_reminder":
        if status in ("sent", "already_sent"):
            label = "SIMULATED (test mode — not real delivery)" \
                if r.get("simulated") else "sent"
            return _t(lang,
                f"Reminder {label}. Reference: "
                f"{r.get('provider_message_id')}.",
                f"Reminder {label}. Reference: "
                f"{r.get('provider_message_id')}.",
                f"یاد دہانی {label}۔ حوالہ: {r.get('provider_message_id')}۔")
        return r.get("reason", "Nothing was sent.")

    return _t(lang, "I couldn't answer that from the records.",
              "Records se is ka jawab nahi mil saka.",
              "ریکارڈز سے اس کا جواب نہیں مل سکا۔")
