from dataclasses import dataclass

@dataclass
class Finding:
    turn_index: int
    category: str
    rule_id: str
    severity: str
    source: str
    evidence: str
    confidence: float = 1.0

SEVERITY_WEIGHT = {"low": 5, "medium": 15, "high": 35, "critical": 60}
