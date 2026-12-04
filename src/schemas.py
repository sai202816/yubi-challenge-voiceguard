from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

class Turn(BaseModel):
    speaker: Literal["agent", "customer"]
    text: str = Field(min_length=1, max_length=5000)

class TranscriptIn(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    turns: list[Turn] = Field(min_length=1, max_length=500)

class ViolationOut(BaseModel):
    id: int | None = None
    turn_index: int
    category: str
    rule_id: str
    severity: str
    source: str
    confidence: float
    evidence: str
    model_config = {"from_attributes": True}

class AuditResult(BaseModel):
    conversation_id: str
    passed: bool
    risk_score: float
    violations: list[ViolationOut]

class ConversationSummary(BaseModel):
    id: str
    agent_id: str
    created_at: datetime
    risk_score: float
    passed: bool
    violation_count: int
