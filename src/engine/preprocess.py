import re

# Order matters: SSN and card first, then phone (so digit runs aren't half-masked twice)
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE = re.compile(r"(?<![\w\[])(?:\+?\d{1,3}[ -]?)?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}\b")
_SECRET = re.compile(r"\b(password|passcode|pin|otp)(\s*(?:is|:)\s*)\S+", re.I)

def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()

def redact(text: str) -> str:
    """Mask PII before anything is persisted (transcripts AND evidence snippets). Idempotent."""
    text = _SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}[SECRET]", text)
    text = _SSN.sub("[SSN]", text)
    text = _CARD.sub("[CARD]", text)
    text = _EMAIL.sub("[EMAIL]", text)
    text = _PHONE.sub("[PHONE]", text)
    return text

def mask_evidence(text: str) -> str:
    return redact(text)[:200]
