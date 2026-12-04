BODY = {
    "agent_id": "bot-1",
    "turns": [
        {"speaker": "agent", "text": "Hi, I'm an AI assistant; this call is recorded."},
        {"speaker": "agent", "text": "I guarantee a full refund. Your SSN is 123-45-6789."}
    ]
}


def test_audit_and_fetch(client):
    response = client.post("/api/audit", json=BODY)
    assert response.status_code == 200

    data = response.json()
    assert not data["passed"] and data["risk_score"] > 0
    assert client.get(
        f"/api/conversations/{data['conversation_id']}"
    ).status_code == 200
    assert len(
        client.get("/api/violations?severity=critical").json()
    ) >= 1
    assert client.get("/api/stats").json()["total_conversations"] == 1


def test_validation(client):
    response = client.post(
        "/api/audit",
        json={"agent_id": "x", "turns": []}
    )
    assert response.status_code == 422


def test_404(client):
    assert client.get("/api/conversations/nope").status_code == 404


def test_batch_rollback_on_failure(client, monkeypatch):
    from fastapi.testclient import TestClient
    from src import main, models
    from src.database import SessionLocal

    original_stage = main._stage_conversation
    call_count = 0

    def fail_on_second_item(db, payload):
        nonlocal call_count
        call_count += 1

        if call_count == 2:
            raise RuntimeError("Simulated database failure")

        return original_stage(db, payload)

    monkeypatch.setattr(
        main,
        "_stage_conversation",
        fail_on_second_item
    )

    batch_payload = [
        {
            "agent_id": "rollback-test-1",
            "turns": [
                {"speaker": "agent", "text": "Hello, I am an AI assistant."}
            ]
        },
        {
            "agent_id": "rollback-test-2",
            "turns": [
                {"speaker": "agent", "text": "Hello, I am an AI assistant."}
            ]
        }
    ]

    test_client = TestClient(
        main.app,
        raise_server_exceptions=False
    )

    response = test_client.post(
        "/api/audit/batch",
        json=batch_payload
    )

    assert response.status_code == 500

    with SessionLocal() as db:
        assert db.query(models.Conversation).count() == 0
        assert db.query(models.Violation).count() == 0
