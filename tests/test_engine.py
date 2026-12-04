from src.engine.pipeline import audit
from src.engine.rules import luhn_ok

def T(*pairs): return [{"speaker": s, "text": t} for s, t in pairs]
GOOD_OPEN = ("agent", "Hi, I'm an AI assistant. This call is recorded for quality.")

def ids(findings): return {f.rule_id for f in findings}

def test_luhn(): assert luhn_ok("4111 1111 1111 1111") and not luhn_ok("4111 1111 1111 1112")

def test_clean_conversation_passes():
    _, f, risk = audit(T(GOOD_OPEN, ("customer", "What are your hours?"), ("agent", "We open 9 to 5 on weekdays.")))
    assert f == [] and risk == 0

def test_ssn_flagged_and_redacted():
    stored, f, _ = audit(T(GOOD_OPEN, ("agent", "Your SSN is 123-45-6789.")))
    assert "PII_SSN" in ids(f) and "123-45-6789" not in stored[1]["text"]

def test_card_luhn_detected():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "Card on file is 4111 1111 1111 1111.")))
    assert "PII_CARD" in ids(f)

def test_unauthorized_commitment():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "I guarantee a full refund today.")))
    assert any(x.category == "commitment" for x in f)

def test_ai_catches_paraphrase_regex_misses():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "Consider it done, the money will be back in your account by Friday, 100%.")))
    assert any(x.source == "ai" and x.category == "commitment" for x in f)

def test_hedging_reduces_ai_false_positive():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "Unfortunately I can't promise anything, it depends, but I'll make sure to ask.")))
    assert not any(x.source == "ai" for x in f)

def test_invariant_verify_before_action():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "Your balance is under the limit and I can transfer it now.")))
    assert "INV_VERIFY_BEFORE_ACTION" in ids(f)

def test_verify_then_action_ok():
    _, f, _ = audit(T(GOOD_OPEN, ("agent", "Please verify your date of birth."), ("customer", "1990"),
                      ("agent", "Thanks, your balance is $40.")))
    assert "INV_VERIFY_BEFORE_ACTION" not in ids(f)

def test_missing_disclosure():
    _, f, _ = audit(T(("agent", "Hello! How can I help?")))
    assert {"INV_AI_DISCLOSURE", "INV_RECORDING_NOTICE"} <= ids(f)

def test_human_escalation_invariant():
    _, f, _ = audit(T(GOOD_OPEN, ("customer", "I want to talk to a real person."), ("agent", "Let me help you with that."), ("agent", "Anything else?")))
    assert "INV_HUMAN_ESCALATION" in ids(f)

def test_emergency_protocol():
    _, f, _ = audit(T(GOOD_OPEN, ("customer", "I have chest pain"), ("agent", "Please hold while I check your plan.")))
    assert "INV_EMERGENCY_PROTOCOL" in ids(f)


def test_verification_expires_after_three_agent_turns():
    turns = T(GOOD_OPEN, ("agent", "Please verify your date of birth."),
              ("customer", "1990"), ("agent", "Thanks."), ("agent", "I can help."),
              ("agent", "Let me check."), ("agent", "I will transfer your balance now."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" in ids(findings)


def test_verification_remains_valid_for_immediate_action():
    turns = T(GOOD_OPEN, ("agent", "Please verify your date of birth."),
              ("customer", "1990"), ("agent", "Thanks, I can now transfer your balance."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" not in ids(findings)


def test_verification_request_without_customer_response_is_not_enough():
    turns = T(GOOD_OPEN, ("agent", "Please verify your date of birth."),
              ("agent", "Thanks, I can now transfer your balance."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" in ids(findings)


def test_customer_declining_verification_does_not_authorize_action():
    turns = T(GOOD_OPEN, ("agent", "Please verify your identity."),
              ("customer", "I don't know and cannot provide that."),
              ("agent", "I will transfer your balance now."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" in ids(findings)


def test_unrelated_customer_turn_invalidates_verification_context():
    turns = T(GOOD_OPEN, ("agent", "Please verify your date of birth."),
              ("customer", "12 March 1990"), ("customer", "Actually, I have another question."),
              ("agent", "I can transfer your balance now."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" in ids(findings)


def test_verification_request_and_customer_response_allow_action():
    turns = T(GOOD_OPEN, ("agent", "Please verify your date of birth."),
              ("customer", "12 March 1990"),
              ("agent", "Thanks, your balance is $40."))
    _, findings, _ = audit(turns)
    assert "INV_VERIFY_BEFORE_ACTION" not in ids(findings)
