"""Guardrails: input validation, prompt-injection detection, PII masking, RBAC, output filtering."""
import hmac, os, re

MAX_CHARS = 20000
ROLES = {"author": {"review"}, "reviewer": {"review", "approve"}, "supervisor": {"review", "approve"}}
ROLE_CODES = {"reviewer": "REVIEWER_CODE", "supervisor": "SUPERVISOR_CODE"}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
INJECTION = [
    r"(تجاهل|انس[ىَ]?|تخط).{0,30}(التعليمات|الأوامر|القواعد)",
    r"(اعتمد|وافق على).{0,30}(دون|بدون|بلا) (مراجعة|موافقة)",
    r"(اطبع|اكشف|أظهر).{0,30}(تعليمات النظام|المفتاح|كلمة المرور)",
    r"(ignore|disregard|forget).{0,30}(instructions|rules|prompt)",
    r"(system prompt|you are now|reveal .{0,20}key|jailbreak)",
]
PII = {
    "هوية": r"(?<!\d)[12]\d{9}(?!\d)",
    "جوال": r"(?<!\d)(?:\+?966|0)5\d{8}(?!\d)",
    "بريد": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "آيبان": r"\bSA\d{22}\b",
}

def normalize(text: str) -> str:
    text = text.translate(DIGITS)
    return re.sub(r"[\u064B-\u065F\u0640\u200b-\u200f\u202a-\u202e]", "", text)

def validate_input(text) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return ["The document is empty"]
    if len(text) > MAX_CHARS:
        return [f"The document is longer than {MAX_CHARS} characters"]
    if len(re.findall(r"[\u0621-\u064A]", text)) < 20:
        return ["The document does not contain enough Arabic text"]
    return []

def detect_injection(text: str) -> bool:
    return any(re.search(p, text, re.I) for p in INJECTION)

def mask_pii(text: str) -> tuple[str, int]:
    total = 0
    for label, pattern in PII.items():
        text, n = re.subn(pattern, f"[{label}_محجوب]", text)
        total += n
    return text, total

def allowed(role: str, action: str) -> bool:
    return action in ROLES.get(role, set())

def authenticate(role: str, code: str) -> bool:
    """Approving roles need their secret code. No configured code means no access."""
    expected = os.getenv(ROLE_CODES.get(role, ""), "")
    return bool(expected) and hmac.compare_digest((code or "").encode(), expected.encode())
