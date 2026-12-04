from .types import Finding, SEVERITY_WEIGHT
from .preprocess import normalize, redact
from .rules import run_rules
from .ai import get_analyzer
from .invariants import run_invariants

def audit(turns: list[dict]):
    clean = [{"speaker": t["speaker"], "text": normalize(t["text"])} for t in turns]
    rule_f = run_rules(clean)
    ai_f = get_analyzer().analyze(clean)
    # De-dup: if a rule already flagged same turn+category, drop the AI duplicate
    seen = {(f.turn_index, f.category) for f in rule_f}
    ai_f = [f for f in ai_f if (f.turn_index, f.category) not in seen]
    findings: list[Finding] = rule_f + ai_f + run_invariants(clean)
    risk = min(100.0, float(sum(SEVERITY_WEIGHT[f.severity] * f.confidence for f in findings)))
    stored = [{"speaker": t["speaker"], "text": redact(t["text"])} for t in clean]
    return stored, findings, round(risk, 1)
