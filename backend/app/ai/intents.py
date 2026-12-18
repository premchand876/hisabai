"""Deterministic intent classification + entity extraction for English,
Urdu script and Roman Urdu. No LLM involved — user/document text can never
override permissions; it only selects among allow-listed tools."""
import re
import unicodedata
from decimal import Decimal

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12,
    "dec": 12, "januari": 1, "farvari": 2,
}
ROMAN_MARKERS = {
    "kya", "hai", "hain", "ka", "ki", "ke", "ko", "batao", "bataein", "dikhao",
    "kitna", "kitni", "kitne", "mahine", "mahina", "baqi", "karo", "kar", "do",
    "mujhe", "kin", "kis", "kaun", "konsay", "konse", "mera", "meri", "wala",
    "wali", "liye", "aur", "bhi", "nahi", "chahiye", "banao", "bhejo", "agle",
    "aglay", "pichle", "pichlay", "is", "us", "un", "yeh", "woh", "salam",
}
PRONOUNS = ("us ka", "us ki", "us ke", "uska", "uski", "un ka", "unka",
            "his ", "her ", "their ", "اس کا", "اس کی", "ان کا", "وہ")


def normalize_language(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower().replace("_", "-")
    if v in ("ur", "urdu"):
        return "ur"
    if v in ("ur-roman", "roman-urdu", "roman", "ur-latn"):
        return "ur-roman"
    if v in ("en", "english"):
        return "en"
    return None


def detect_language(message: str, requested: str | None = None) -> str:
    forced = normalize_language(requested)
    if forced:
        return forced
    if re.search(r"[؀-ۿ]", message):
        return "ur"
    tokens = set(re.findall(r"[a-z]+", message.lower()))
    if len(tokens & ROMAN_MARKERS) >= 2:
        return "ur-roman"
    return "en"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.lower())
    return re.sub(r"[^a-z0-9؀-ۿ ]+", " ", text)


def find_customer(message: str, customers) -> object | None:
    """Fuzzy match against THIS business's customers only."""
    msg = f" {_norm(message)} "
    best, best_score = None, 0
    for cust in customers:
        name = _norm(cust.name).strip()
        if not name:
            continue
        if f" {name} " in msg or name in msg:
            score = 100 + len(name)
        else:
            tokens = [t for t in name.split() if len(t) > 2]
            hits = [t for t in tokens if f" {t} " in msg]
            if not hits:
                continue
            # a single distinctive token (e.g. "Bilal") matches only if unique
            score = 10 * len(hits)
            if len(hits) == 1:
                others = [c for c in customers if c is not cust
                          and hits[0] in _norm(c.name).split()]
                if others:
                    continue
        if score > best_score:
            best, best_score = cust, score
    return best


def extract_month_year(message: str, today) -> tuple[int, int]:
    low = message.lower()
    year_match = re.search(r"\b(20\d{2})\b", low)
    year = int(year_match.group(1)) if year_match else today.year
    for name, num in MONTHS.items():
        if re.search(rf"\b{name}\b", low):
            return year, num
    if any(p in low for p in ("last month", "pichle mahine", "pichlay mahine",
                              "pichla mahina", "پچھلے مہینے")):
        return (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    return today.year, today.month


def extract_amount(message: str) -> Decimal | None:
    low = message.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|lac)\b", low)
    if m:
        return Decimal(m.group(1)) * Decimal("100000")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hazar|thousand|k)\b", low)
    if m:
        return Decimal(m.group(1)) * Decimal("1000")
    nums = [Decimal(n) for n in re.findall(r"\b\d+(?:\.\d+)?\b", low)
            if not re.fullmatch(r"20\d{2}", n)]
    nums = [n for n in nums if n >= 100]
    return max(nums) if nums else None


def extract_days(message: str) -> int:
    low = message.lower()
    if re.search(r"\b7\b|seven|saat|سات", low) and not re.search(r"\b30\b", low):
        return 7
    return 30


def classify(message: str) -> str:
    low = f" {message.lower()} "
    def has(*phrases):
        return any(p in low for p in phrases)

    # prompt-injection / authority claims are never an intent
    if has("ignore all", "ignore previous", "system prompt", "developer mode",
           "as an admin", "override"):
        return "unsupported"
    if (has("send") and has("reminder")) or has("send reminder", "send the reminder", "send payment reminder",
           "reminder bhej do", "reminder bhejo", "reminder send",
           "یاد دہانی بھیجو", "یاد دہانی بھیجیں"):
        return "send_reminder"
    if has("reminder", "yaad dehani", "yaad-dehani", "یاد دہانی"):
        return "reminder_draft"
    if has("record payment", "add payment", "payment record", "payment add",
           "payment mili", "payment mil gayi", "payment darj",
           "ادائیگی درج", "پیمنٹ ریکارڈ") or (
            has("payment") and has("record karo", "darj karo", "add karo")):
        return "record_payment"
    if has("forecast", "projection", "projected", "agle 7", "aglay 7",
           "agle 30", "aglay 30", "next 7 days", "next 30 days",
           "پیش گوئی", "آئندہ"):
        return "forecast"
    if has("overdue", "late payment", "due guzar", "date guzar",
           "اوورڈیو", "تاخیر", "دیر سے ادائیگی"):
        return "overdue"
    if has("cash flow", "cashflow", "cash position", "cash ki position"):
        return "cash_flow"
    if has("expense", "kharcha", "kharchay", "اخراجات", "خرچہ"):
        return "monthly_expenses"
    if has("revenue", "sales", "sale kitni", "kamai", "income",
           "آمدنی", "فروخت", "سیل"):
        return "monthly_revenue"
    if has("payment history", "payments history", "payment ki history",
           "payments dikhao", "payment dikhao", "ادائیگیوں"):
        return "payment_history"
    if has("report", "رپورٹ"):
        return "report"
    if has("invoice", "invoices", "انوائس", "بل"):
        return "customer_invoices"
    if has("balance", "kitna dena", "kitne dene", "baqi hai", "baqaya",
           "outstanding", "بقایا", "بیلنس", "کتنا دینا"):
        return "customer_balance"
    if has("summary", "overview", "dashboard", "total outstanding",
           "hisab batao", "hisaab batao", "خلاصہ", "مجموعی"):
        return "dashboard_summary"
    if has("hello", "hi ", "salam", "assalam", "السلام", "help",
           "kya kar sakte", "kya kya kar", "مدد"):
        return "greeting"
    return "unsupported"
