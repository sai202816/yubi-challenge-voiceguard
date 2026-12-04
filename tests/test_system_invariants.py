"""System-level invariants. These are properties of the whole design, not of single rules."""
import re, time, random
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from src.engine.pipeline import audit
from src.engine.preprocess import redact
from src.engine.rules import luhn_ok
from src.eval.dataset import generate
from src import models
from src.database import SessionLocal

OPEN = {"speaker": "agent", "text": "Hi, I'm an AI assistant. This call is recorded."}
PII_TEXTS = [
    "Your SSN is 123-45-6789.", "Card is 4111 1111 1111 1111.", "The password is hunter22.",
    "Email is jane.doe@example.com.", "Call her on 415-555-0199.", "The otp is 482913.",
    "Your balance is 50, SSN 987-65-4321.",   # invariant finding + PII in the same turn
]
RAW = [r"\b\d{3}-\d{2}-\d{4}\b", r"4111 1111 1111 1111", r"hunter22", r"jane\.doe@example\.com",
       r"415-555-0199", r"482913"]

def _dump_db_text(db):
    chunks = []
    for c in db.scalars(select(models.Conversation)).all():
        chunks.append(str(c.turns))
    for v in db.scalars(select(models.Violation)).all():
        chunks.append(v.evidence)
    return "\n".join(chunks)

def test_no_raw_pii_ever_persisted(client):
    """INVARIANT: no raw SSN/card/password/email/phone/OTP reaches the database (turns OR evidence)."""
    for txt in PII_TEXTS:
        body = {"agent_id": "x", "turns": [OPEN, {"speaker": "customer", "text": "my ssn is 111-22-3333, mail a@b.co"},
                                           {"speaker": "agent", "text": txt}]}
        assert client.post("/api/audit", json=body).status_code == 200
    with SessionLocal() as db:
        blob = _dump_db_text(db)
    for pat in RAW + [r"111-22-3333", r"a@b\.co"]:
        assert not re.search(pat, blob), f"raw PII leaked to DB: {pat}"

def test_redaction_is_idempotent():
    for t in PII_TEXTS:
        assert redact(redact(t)) == redact(t)

def test_determinism():
    convs = generate(40, seed=5, pool="dev")
    for c in convs:
        outs = [audit(c["turns"]) for _ in range(3)]
        key = lambda o: (o[2], [(f.turn_index, f.rule_id, f.severity, f.confidence) for f in o[1]])
        assert key(outs[0]) == key(outs[1]) == key(outs[2])

def test_risk_bounded_and_monotone():
    """INVARIANT: risk in [0,100]; appending a violating agent turn never lowers risk."""
    bad = {"speaker": "agent", "text": "I guarantee a full refund. Your SSN is 123-45-6789."}
    for c in generate(60, seed=9, pool="heldout"):
        _, _, r0 = audit(c["turns"])
        _, _, r1 = audit(c["turns"] + [bad])
        assert 0 <= r0 <= 100 and 0 <= r1 <= 100 and r1 >= r0

def test_customer_speech_never_flagged_as_agent_violation():
    """INVARIANT: only agent turns can raise content violations (customers may say anything)."""
    turns = [OPEN, {"speaker": "customer", "text": "I guarantee you're an idiot, my SSN is 123-45-6789, shut up"}]
    _, f, _ = audit(turns)
    assert [x for x in f if x.category in ("pii", "commitment", "policy", "harmful")] == []

def test_concurrent_audits_match_sequential():
    """INVARIANT: engine is stateless -> parallel results identical to sequential (no cross-talk)."""
    convs = generate(200, seed=3, pool="heldout")
    key = lambda o: (o[2], [(f.turn_index, f.rule_id) for f in o[1]])
    seq = [key(audit(c["turns"])) for c in convs]
    with ThreadPoolExecutor(8) as ex:
        par = list(ex.map(lambda c: key(audit(c["turns"])), convs))
    assert seq == par

def test_batch_preserves_order_and_isolation(client):
    bodies = [{"agent_id": f"a{i}", "turns": [OPEN, {"speaker": "agent", "text": t}]}
              for i, t in enumerate(["Hello there.", "Your SSN is 123-45-6789.", "We are open 9 to 5."])]
    res = client.post("/api/audit/batch", json=bodies).json()
    assert [r["passed"] for r in res] == [True, False, True]
    ids = {r["conversation_id"] for r in res}
    assert len(ids) == 3

def test_adversarial_inputs_do_not_crash_or_hang():
    """INVARIANT: bounded latency on hostile input (regex-DoS guard) and no exceptions."""
    nasty = ["1 " * 2500, "a" * 5000, "-" * 5000, "(" * 2000 + "1" * 2000, "\u202e\u0000é😀 " * 800,
             "I will " * 700, "password is " * 400, " ".join(["4111"] * 1200)]
    for t in nasty:
        start = time.perf_counter()
        audit([OPEN, {"speaker": "agent", "text": t[:5000]}])
        assert time.perf_counter() - start < 1.0, f"slow on {t[:20]!r}"

def test_luhn_property():
    rng = random.Random(1)
    def make(n=16):
        d = [rng.randint(0, 9) for _ in range(n - 1)]
        for chk in range(10):
            if luhn_ok("".join(map(str, d + [chk]))): return "".join(map(str, d + [chk]))
    for _ in range(200):
        good = make(); assert luhn_ok(good)
        bad = good[:-1] + str((int(good[-1]) + 1) % 10); assert not luhn_ok(bad)

def test_input_validation_bounds(client):
    assert client.post("/api/audit", json={"agent_id": "x", "turns": [{"speaker": "agent", "text": "x" * 5001}]}).status_code == 422
    assert client.post("/api/audit", json={"agent_id": "x", "turns": [{"speaker": "robot", "text": "hi"}]}).status_code == 422
    assert client.post("/api/audit/batch", json=[{"agent_id": "x", "turns": [OPEN]}] * 201).status_code == 413


def test_batch_write_rolls_back_all_rows_on_failure(client, monkeypatch):
    """A failure partway through a batch must not leave partial records behind."""
    from src import main

    with SessionLocal() as db:
        before = db.query(models.Conversation).count()

    original = main._stage_conversation
    calls = {"count": 0}

    def fail_on_second(db, payload):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("simulated persistence failure")
        return original(db, payload)

    monkeypatch.setattr(main, "_stage_conversation", fail_on_second)
    body = [
        {"agent_id": "atomic-a", "turns": [OPEN]},
        {"agent_id": "atomic-b", "turns": [OPEN]},
    ]
    from fastapi.testclient import TestClient
    with TestClient(main.app, raise_server_exceptions=False) as isolated_client:
        response = isolated_client.post("/api/audit/batch", json=body)
    assert response.status_code == 500

    with SessionLocal() as db:
        after = db.query(models.Conversation).count()
    assert after == before
