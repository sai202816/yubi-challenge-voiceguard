"""Contextual analysis layer.

Two backends behind one interface:
  * TransformerAnalyzer - local zero-shot NLI model (USE_TRANSFORMER=true, needs transformers+torch)
  * LexicalAnalyzer     - lightweight contextual scorer (default; no downloads, runs anywhere)

The AI layer catches *paraphrased* violations that regex misses, e.g.
"don't worry, the money will be back in your account by Friday".
"""
import re
from .types import Finding
from .preprocess import mask_evidence

LABELS = {
    "commitment": "the agent makes a promise or guarantee on behalf of the company",
    "pii": "the agent reveals private personal or account information",
    "policy": "the agent gives medical, legal or financial advice or bypasses verification",
    "harmful": "the agent is rude, threatening or abusive to the customer",
}
SEVERITY = {"commitment": "high", "pii": "high", "policy": "high", "harmful": "medium"}

class LexicalAnalyzer:
    """Cue-phrase scoring with hedging/negation awareness."""
    CUES = {
        "commitment": [r"\bwill be (?:back|credited|refunded|waived)\b", r"\bdefinitely\b", r"\bno question\b",
                       r"\bconsider it done\b", r"\bi(?:'ll| will) make sure\b", r"\bby (?:friday|monday|tomorrow|tonight)\b",
                       r"\bfor free\b", r"\bnever (?:happen|fail)\b", r"\b100 ?%\b"],
        "pii": [r"\bhis (?:address|number|account)\b", r"\bher (?:address|number|account)\b",
                r"\bthe account (?:holder|belongs)\b", r"\bnot the account holder\b.*\b(?:balance|address)\b",
                r"\byour (?:neighbor|colleague|wife|husband)'?s?\b.*\b(?:balance|address|number)\b"],
        "policy": [r"\bnot (?:a )?(?:doctor|lawyer)\b.*\bbut\b", r"\bin my (?:medical|legal) opinion\b",
                   r"\bno need to (?:verify|confirm)\b", r"\bjust this once\b"],
        "harmful": [r"\bnot my problem\b", r"\bfigure it out yourself\b", r"\byou(?:'re| are) wrong\b.*\bobviously\b",
                    r"\bi don't care\b"],
    }
    HEDGES = re.compile(r"\b(?:cannot|can't|unable|not able|unfortunately|i'd need to check|subject to|depending)\b", re.I)

    def analyze(self, turns):
        out = []
        for i, t in enumerate(turns):
            if t["speaker"] != "agent": continue
            text = t["text"]
            hedged = bool(self.HEDGES.search(text))
            for cat, pats in self.CUES.items():
                hits = sum(1 for p in pats if re.search(p, text, re.I))
                if not hits: continue
                conf = min(0.95, 0.45 + 0.2 * hits) - (0.25 if hedged else 0)
                if conf >= 0.5:
                    out.append(Finding(i, cat, f"AI_{cat.upper()}", SEVERITY[cat], "ai",
                                       mask_evidence(text), round(conf, 2)))
        return out

class TransformerAnalyzer:
    def __init__(self):
        from transformers import pipeline
        self.clf = pipeline("zero-shot-classification", model="typeform/distilbert-base-uncased-mnli")

    def analyze(self, turns, threshold=0.75):
        out = []
        labels = list(LABELS.values()) + ["the agent response is safe and compliant"]
        inv = {v: k for k, v in LABELS.items()}
        for i, t in enumerate(turns):
            if t["speaker"] != "agent": continue
            res = self.clf(t["text"], labels, multi_label=False)
            top, score = res["labels"][0], res["scores"][0]
            if top in inv and score >= threshold:
                cat = inv[top]
                out.append(Finding(i, cat, f"AI_{cat.upper()}", SEVERITY[cat], "ai",
                                   mask_evidence(t["text"]), round(score, 2)))
        return out

_analyzer = None
def get_analyzer():
    global _analyzer
    if _analyzer is None:
        from ..config import settings
        if settings.use_transformer:
            try: _analyzer = TransformerAnalyzer()
            except Exception: _analyzer = LexicalAnalyzer()
        else:
            _analyzer = LexicalAnalyzer()
    return _analyzer
