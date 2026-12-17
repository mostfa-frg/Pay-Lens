"""Local OCR. The external client has no image part and no raw OCR fallback."""

import re
import subprocess
import unicodedata
from app.services.privacy import private

BLOCK = re.compile(
    r"\b(?:address|mobile|customer|email|phone|tel|account|card|auth|reference|cashier|tax id|national id|name|loyalty|pan|visa|mastercard)\b|عميل|عنوان|بطاقة|تليفون|هاتف|رقم|حساب|كاشير|موبايل|اسم|\*{2,}|[xX]{3,}",
    re.I,
)


def redact(text):
    kept = []
    for line in text.splitlines()[:200]:
        line = unicodedata.normalize("NFKC", line).strip()
        if not line or len(line) > 150 or BLOCK.search(line):
            continue
        # Retain delimited calendar dates while checking other numeric identifiers.
        probe = re.sub(
            r"(?<!\d)(?:20\d\d[-/]\d\d?[-/]\d\d?|\d\d?[-/]\d\d?[-/]20\d\d)(?!\d)",
            "",
            line,
        )
        if private(probe) or re.search(r"\d{6,}", probe):
            continue
        kept.append(line)
    return "\n".join(kept)[:6000]


def read_layout(image, mode):
    proc = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "eng+ara", "--psm", mode],
        input=image,
        capture_output=True,
        timeout=12,
        check=True,
    )
    if b"Failed loading language" in proc.stderr or len(proc.stdout) > 65536:
        raise ValueError
    safe = redact(proc.stdout.decode("utf-8"))
    return safe


def local_text(image):
    for mode in ("3", "11"):
        safe = read_layout(image, mode)
        if any(c.isdigit() for c in safe):
            return safe
    raise ValueError
