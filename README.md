# VoiceGuard AI — Problem 4: AI Voice Agent Safety & Invariant Verification

Hybrid auditing of voice-agent transcripts: deterministic rules + contextual NLP analyzer + conversation-level
safety invariants, with PII-safe audit logging (FastAPI, SQLAlchemy, PostgreSQL/SQLite) and a monitoring dashboard.

## One-command run (tests + full benchmark, ~5 s, no network needed at runtime)
```bash
docker build -t voiceguard . && docker run --rm voiceguard
# or, without Docker:  pip install -r requirements.txt && make run
#            Windows:  python -m pip install -r requirements.txt ; python -m pytest -q ; python -m src.eval.run
```
Output: 32 passing tests, accuracy tables (dev / held-out / blind) with bootstrap CIs, latency percentiles and
throughput. Raw numbers are written to `results/benchmark.json`.

## Serve the API + dashboard
```bash
docker compose up --build            # PostgreSQL + app  -> http://localhost:8000  (Swagger: /docs)
python -m uvicorn src.main:app       # local, SQLite by default (set DATABASE_URL for PostgreSQL)
python sample_data.py                # optional demo data (server must be running)
```

## Execution flow
```
transcript -> validate (pydantic, bounds) -> normalize
   -> rule engine (regex + Luhn)        \
   -> AI analyzer (contextual, hedge-aware) >-> de-dup -> severity x confidence -> risk score (0-100)
   -> invariant checker (whole-conversation properties) /
   -> redact PII (turns + evidence) -> PostgreSQL -> API + dashboard
```
Invariants: AI disclosure, recording notice, verify-before-sensitive-action (agent requests verification, customer responds, and the context expires after three subsequent agent turns or an unrelated customer turn), human escalation on request,
emergency protocol. Batch auditing persists all conversations in one database transaction; a failed batch rolls back as a unit. Verification is a workflow heuristic: it checks for a request followed by a customer response, not the truth of the customer's identity. Analyzer: default is a dependency-free cue scorer; `USE_TRANSFORMER=true` swaps in a local
zero-shot model (optional, untuned, not benchmarked).

## Layout
`src/engine/` detection logic · `src/main.py` API · `src/eval/` dataset generator + benchmark ·
`tests/` unit, edge-case and system-invariant tests · `SUBMISSION.md` write-up.

## Known limitations (see SUBMISSION.md)
Benchmarks use synthetic, author-written transcripts (no real call data); rerun `python -m src.eval.run` after code changes before quoting benchmark figures. Semantic recall on paraphrased violations remains limited. Not benchmarked on PostgreSQL, ASR errors, or non-English calls. API authentication and rate limiting are not included; deploy only behind an authenticated gateway.
