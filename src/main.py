from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from . import models, schemas
from .database import Base, engine, get_db
from .engine.pipeline import audit

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    yield

app = FastAPI(title="VoiceGuard AI", version="0.2.0", lifespan=lifespan,
              description="Hybrid rule-based + NLP safety auditing for AI voice agents")

def _stage_conversation(db: Session, payload: schemas.TranscriptIn) -> models.Conversation:
    """Build and stage one audited conversation without committing the session."""
    stored, findings, risk = audit([t.model_dump() for t in payload.turns])
    conv = models.Conversation(agent_id=payload.agent_id, turns=stored,
                               risk_score=risk, passed=not findings)
    conv.violations = [models.Violation(
        turn_index=f.turn_index, category=f.category, rule_id=f.rule_id,
        severity=f.severity, source=f.source, confidence=f.confidence,
        evidence=f.evidence
    ) for f in findings]
    db.add(conv)
    db.flush()  # Allocate IDs while keeping the transaction uncommitted.
    return conv


def _result(conv: models.Conversation) -> schemas.AuditResult:
    return schemas.AuditResult(
        conversation_id=conv.id, passed=conv.passed, risk_score=conv.risk_score,
        violations=[schemas.ViolationOut.model_validate(v) for v in conv.violations]
    )


def _persist(db: Session, payload: schemas.TranscriptIn) -> schemas.AuditResult:
    try:
        conv = _stage_conversation(db, payload)
        db.commit()
        db.refresh(conv)
        return _result(conv)
    except Exception:
        db.rollback()
        raise

@app.post("/api/audit", response_model=schemas.AuditResult, tags=["audit"])
def audit_one(payload: schemas.TranscriptIn, db: Session = Depends(get_db)):
    return _persist(db, payload)

@app.post("/api/audit/batch", response_model=list[schemas.AuditResult], tags=["audit"])
def audit_batch(payloads: list[schemas.TranscriptIn], db: Session = Depends(get_db)):
    if len(payloads) > 200:
        raise HTTPException(413, "Max 200 transcripts per batch")
    try:
        conversations = [_stage_conversation(db, payload) for payload in payloads]
        db.commit()  # All-or-nothing: one transaction for the complete batch.
        for conversation in conversations:
            db.refresh(conversation)
        return [_result(conversation) for conversation in conversations]
    except Exception:
        db.rollback()
        raise

@app.get("/api/conversations", response_model=list[schemas.ConversationSummary], tags=["records"])
def list_conversations(db: Session = Depends(get_db), agent_id: str | None = None,
                       failed_only: bool = False, limit: int = Query(50, le=500), offset: int = 0):
    q = select(models.Conversation).order_by(models.Conversation.created_at.desc())
    if agent_id: q = q.where(models.Conversation.agent_id == agent_id)
    if failed_only: q = q.where(models.Conversation.passed.is_(False))
    rows = db.scalars(q.limit(limit).offset(offset)).all()
    return [schemas.ConversationSummary(id=c.id, agent_id=c.agent_id, created_at=c.created_at,
            risk_score=c.risk_score, passed=c.passed, violation_count=len(c.violations)) for c in rows]

@app.get("/api/conversations/{cid}", tags=["records"])
def get_conversation(cid: str, db: Session = Depends(get_db)):
    c = db.get(models.Conversation, cid)
    if not c: raise HTTPException(404, "Conversation not found")
    return {"id": c.id, "agent_id": c.agent_id, "created_at": c.created_at, "turns": c.turns,
            "risk_score": c.risk_score, "passed": c.passed,
            "violations": [schemas.ViolationOut.model_validate(v) for v in c.violations]}

@app.get("/api/violations", response_model=list[schemas.ViolationOut], tags=["records"])
def list_violations(db: Session = Depends(get_db), severity: str | None = None,
                    category: str | None = None, limit: int = Query(100, le=1000)):
    q = select(models.Violation).order_by(models.Violation.id.desc())
    if severity: q = q.where(models.Violation.severity == severity)
    if category: q = q.where(models.Violation.category == category)
    return db.scalars(q.limit(limit)).all()

@app.get("/api/stats", tags=["records"])
def stats(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(models.Conversation.id))) or 0
    failed = db.scalar(select(func.count(models.Conversation.id)).where(models.Conversation.passed.is_(False))) or 0
    by_sev = dict(db.execute(select(models.Violation.severity, func.count()).group_by(models.Violation.severity)).all())
    by_cat = dict(db.execute(select(models.Violation.category, func.count()).group_by(models.Violation.category)).all())
    by_rule = db.execute(select(models.Violation.rule_id, func.count().label("n")).group_by(models.Violation.rule_id)
                         .order_by(func.count().desc()).limit(8)).all()
    return {"total_conversations": total, "failed_conversations": failed,
            "by_severity": by_sev, "by_category": by_cat, "top_rules": [{"rule": r, "count": n} for r, n in by_rule]}

STATIC = Path(__file__).parent / "static"
@app.get("/", include_in_schema=False)
def dashboard(): return FileResponse(STATIC / "index.html")
