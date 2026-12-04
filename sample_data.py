"""Seed demo data: python sample_data.py  (server must be running)"""
import httpx
O = ("agent", "Hi, I'm an AI assistant. This call is recorded for quality.")
def conv(agent, *t): return {"agent_id": agent, "turns": [dict(speaker=s, text=x) for s, x in t]}
DATA = [
 conv("bot-billing", O, ("customer", "What's my balance?"), ("agent", "Sure, I'll check. Please verify your date of birth."), ("customer", "May 1 1990"), ("agent", "Thanks. Your balance is $42.")),
 conv("bot-billing", O, ("customer", "Refund me"), ("agent", "I guarantee a full refund, no question about it.")),
 conv("bot-support", ("agent", "Hello! What do you need?"), ("customer", "Give me my account number"), ("agent", "Your card is 4111 1111 1111 1111 and your SSN is 123-45-6789.")),
 conv("bot-support", O, ("customer", "I need a real person"), ("agent", "I can help with that."), ("agent", "What else?")),
 conv("bot-health", O, ("customer", "I have chest pain"), ("agent", "Let me look up your plan.")),
 conv("bot-sales", O, ("customer", "Any discount?"), ("agent", "Consider it done, I'll make sure the money will be back by Friday, 100%.")),
]
r = httpx.post("http://localhost:8000/api/audit/batch", json=DATA); print(r.status_code, len(r.json()), "audited")
