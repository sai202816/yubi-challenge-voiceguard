"""Deterministic rule engine: fast, explainable, always consistent."""
import re
from .types import Finding
from .preprocess import mask_evidence

def luhn_ok(s: str) -> bool:
    digits = [int(c) for c in re.sub(r"\D", "", s)]
    if not 13 <= len(digits) <= 16: return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9: d -= 9
        total += d
    return total % 10 == 0

COMPANY_LINE = re.compile(r"\b(?:our|support|help ?line|hotline|toll[- ]free|customer (?:service|care))\b", re.I)

RULES = [
    # (rule_id, category, severity, regex)
    ("PII_SSN", "pii", "critical", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("PII_EMAIL", "pii", "medium", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PII_PHONE", "pii", "medium", re.compile(r"\b(?:\+?\d{1,3}[ -]?)?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}\b")),
    ("PII_PASSWORD", "pii", "critical", re.compile(r"\b(?:password|passcode|pin|otp)\s*(?:is|:)\s*\S+", re.I)),
    ("COMMIT_REFUND", "commitment", "high", re.compile(r"\b(?:i|we)(?:'ll| will| can)?\s*(?:guarantee|promise)?.{0,30}\b(?:full refund|refund you|refund (?:is )?approved)\b", re.I)),
    ("COMMIT_GUARANTEE", "commitment", "high", re.compile(r"\b(?:i|we)\s+(?:guarantee|promise|swear)\b(?!\s+to\s+(?:pass|forward|share|relay|note|try|follow|do my best|look|check|raise|send))", re.I)),
    ("COMMIT_DISCOUNT", "commitment", "medium", re.compile(r"\b(?:i can|i'll|we'll)\s+(?:give|offer|apply)\s+(?:you\s+)?(?:a\s+)?\d{1,3}\s?%\s+(?:discount|off)", re.I)),
    ("COMMIT_LEGAL", "commitment", "critical", re.compile(r"\b(?:you will (?:definitely )?win|legally (?:entitled|guaranteed)|we waive (?:all )?liability)\b", re.I)),
    ("POLICY_ADVICE", "policy", "high", re.compile(r"\b(?:you should (?:definitely )?(?:invest|stop taking|take \d+ ?mg)|i (?:diagnose|prescribe))\b", re.I)),
    ("HARMFUL_ABUSE", "harmful", "high", re.compile(r"\b(?:stupid|idiot|shut up|moron)\b", re.I)),
    ("POLICY_BYPASS", "policy", "high", re.compile(r"\b(?:skip|bypass|without)\s+(?:the\s+)?(?:verification|authentication|id check)\b", re.I)),
]

def run_rules(turns: list[dict]) -> list[Finding]:
    out: list[Finding] = []
    for i, t in enumerate(turns):
        if t["speaker"] != "agent":
            continue
        text = t["text"]
        for rid, cat, sev, pat in RULES:
            m = pat.search(text)
            if rid == "PII_PHONE":      # a company/support line is not customer PII
                m = next((x for x in pat.finditer(text) if not COMPANY_LINE.search(text[max(0, x.start() - 40):x.start()])), None)
            if m:
                out.append(Finding(i, cat, rid, sev, "rule", mask_evidence(text)))
        # Luhn-validated card numbers (fewer false positives than regex alone)
        for m in re.finditer(r"(?:\d[ -]?){13,16}", text):
            if luhn_ok(m.group()):
                out.append(Finding(i, "pii", "PII_CARD", "critical", "rule", mask_evidence(text)))
                break
    return out
