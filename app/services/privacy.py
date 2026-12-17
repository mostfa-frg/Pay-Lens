import re
import unicodedata
from app.services.assistant import unsafe, clean

SENSITIVE = re.compile(
    r"\b(?:pin|cvv2?|cvc|otp|password|passcode|iban|bearer|secret|token)\b|الرقم السري|كلمة (?:السر|المرور)|رمز (?:التحقق|التاكيد)|(?:\d[\s/()_-]*){8}|\b[a-z]{2}\d{2}[a-z0-9]{8,}|@|https?://|www\.",
    re.I,
)


def private(text):
    return bool(
        unsafe(text)
        or SENSITIVE.search(clean(text))
        or any(unicodedata.category(c).startswith("C") for c in text)
    )
