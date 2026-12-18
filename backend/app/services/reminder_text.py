"""Reminder message templates EN / Urdu / Roman Urdu (shared by agent + API).
Amounts always come from verified invoice records — never invented."""
from app.finance import money

REMINDER_TEMPLATES = {
    "en": ("Dear {customer}, this is a friendly reminder from {business}. "
           "Invoice {invoice} of {currency} {total} was due on {due}. "
           "The outstanding balance is {currency} {outstanding}. "
           "Please arrange payment at your earliest convenience. Thank you."),
    "ur-roman": ("Assalam-o-Alaikum {customer}, ye {business} ki taraf se "
                 "payment ki yaad-dehani hai. Invoice {invoice} "
                 "({currency} {total}) ki due date {due} thi. "
                 "Baqi raqam {currency} {outstanding} hai. "
                 "Barah-e-karam jald adaigi kar dein. Shukriya."),
    "ur": ("السلام علیکم {customer}، یہ {business} کی طرف سے ادائیگی کی یاد دہانی ہے۔ "
           "انوائس {invoice} ({currency} {total}) کی آخری تاریخ {due} تھی۔ "
           "بقایا رقم {currency} {outstanding} ہے۔ براہ کرم جلد ادائیگی کر دیں۔ شکریہ۔"),
}
LANGUAGES = tuple(REMINDER_TEMPLATES)


def fmt(v) -> str:
    return f"{money(v):,.2f}"


def render_reminder(language: str, *, customer: str, business: str,
                    invoice_number: str, currency: str, total, due_date,
                    outstanding) -> str:
    lang = language if language in REMINDER_TEMPLATES else "en"
    return REMINDER_TEMPLATES[lang].format(
        customer=customer, business=business, invoice=invoice_number,
        currency=currency, total=fmt(total), due=str(due_date),
        outstanding=fmt(outstanding))
