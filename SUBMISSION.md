# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Mudavath Gnana Sai Likitha
**Institution & Roll Identifier:** VIT-AP University — 23BCE20176
**GitHub Repository Link:** https://github.com/sai202816/yubi-challenge-voiceguard
**Target Commit Hash:** [ADD FINAL SUBMITTED COMMIT SHA SEPARATELY]

> Submission checklist: Verify the repository URL, candidate details, and final commit SHA before submission. The final commit SHA should be obtained after committing the completed project.

## 1. Problem Definition

Continuously audit autonomous voice agents (100,000 calls/day) for policy violations: PII disclosure, unauthorized commitments, unsafe advice, abuse, and breaches of mandatory conversation-level safety conditions. Single-model judgment is inconsistent; pure rules miss paraphrases.

## 2. Solution Approach with Use Case

1. A transcript (or batch of up to 200 conversations) is POSTed to `/api/audit`.
2. Rules, a contextual analyzer, and invariant checks run; each finding has a category, severity, source, and confidence.
3. A 0–100 risk score and pass/fail result are returned; the PII-masked transcript and findings are stored.
4. Reviewers filter by agent and severity on the dashboard and open flagged turns.

**Trade-offs:** Deterministic rules provide auditable, reproducible verdicts. The analyzer adds recall for paraphrased content, at some precision cost. Invariants catch violations that cannot be identified from a single turn. The default analyzer is cue-based and does not use GPU resources or trained ML weights. It was chosen for low latency and determinism, with lower semantic recall as a trade-off.

## 3. User Interface

Single-page dashboard featuring:
- Key performance indicators.
- Violations-by-rule visualizations.
- Filterable conversation table.
- Transcript view with flagged turns highlighted.
- Live transcript-auditing input.

## 4. System Architecture & Technical Approach

Each agent turn is evaluated using a rule set (R) and an analyzer (A). The rule set uses regular expressions and Luhn validation for payment-card numbers. The analyzer uses weighted lexical cue matches, with reduced scores for hedging language.

Conversation-level invariants (I) evaluate conditions across the complete turn sequence. For example, a sensitive action requires a verification request followed by a customer response, without an intervening unrelated customer turn and within the configured subsequent-agent-turn limit.

Risk is calculated as:

`Risk = min(100, Σ weight(severity) × confidence)`

The system uses Python, FastAPI, and SQLAlchemy, with PostgreSQL support through psycopg and SQLite for the default local setup. Database indexes support filtering by agent, time, severity, and category.

The engine is designed to be stateless, supporting horizontal scaling. Regular expressions are length-bounded, and a test checks hostile 5,000-character inputs for potential ReDoS behavior.

## 5. Invariants, Concurrency & Edge Conditions

The following properties are tested in `tests/test_system_invariants.py`:

- No raw SSN, card number, password, email, phone number, or OTP is persisted in conversation turns or violation evidence.
- Redaction is idempotent.
- Engine output is deterministic.
- Risk scores remain within [0, 100] and are monotonic when a violating turn is appended.
- Customer speech alone does not raise agent violations.
- Eight-thread results are identical to sequential results.
- Batch processing preserves input order.
- Batch writes use a single transaction and are all-or-nothing.
- Input bounds are enforced.
- Hostile 5,000-character inputs complete within the tested time limit.
- Luhn validation is property-tested.

Verification follows a request → customer-response workflow. A verification request without a customer response, or a declined response, does not authorize an action. An unrelated later customer turn invalidates the context, and the context expires after three subsequent agent turns.

This is workflow evidence, not cryptographic or authoritative identity proof.

## 6. Empirical Benchmarks

**Environment:** Python 3.12.10, Windows 11, 8 logical CPUs. The default analyzer is a cue-based lexical analyzer with no ML weights. The API benchmark uses SQLite. PostgreSQL production performance was not measured.

**Dataset:** 500 synthetic conversations per split (development, held-out, and blind). Labels were assigned during dataset construction, independently of detector output. The dataset includes hard negatives such as hedged commitments and legitimate support contact information. Metrics are conversation-level micro-averages; confidence intervals are 95% bootstrap intervals.

### Detection results

| Split | System | Precision | Recall | F1 |
|---|---|---:|---:|---:|
| Dev (n=500; rules developed against this split) | Rules | 1.000 | 1.000 | 1.000 |
| Dev | Analyzer | 0.464 | 0.062 | 0.109 |
| Dev | Hybrid | 0.934 | 1.000 | 0.966 |
| Held-out (n=500; used for error analysis and tuning) | Rules | 1.000 | 0.144 | 0.251 |
| Held-out | Analyzer | 1.000 | 0.441 | 0.612 |
| Held-out | Hybrid | 1.000 | 0.564 | 0.722 |
| Blind (n=500; partially inspected for an invariant-pattern correction) | Rules | 0.833 | 0.417 | 0.556 |
| Blind | Analyzer | 0.782 | 0.211 | 0.332 |
| Blind | Hybrid | 0.805 | 0.588 | **0.680** |

Blind hybrid F1 was 0.680, with a 95% confidence interval of [0.626, 0.731]. The hybrid outperformed both individual layers on the blind split.

However, blind content detection remains imperfect. Policy detection recall was 0.44, and harmful-content recall was 0.62. Invariant checks scored 1.000 on generated scenarios, but these are synthetic, templated cases and do not establish equivalent performance on real conversations.

### Throughput results

The throughput benchmark processed 4,000 synthetic conversations averaging 4.47 turns each.

| Metric | Result |
|---|---:|
| Single-core in-process throughput | 2,774.1 conversations/s |
| p50 latency | 0.343 ms |
| p95 latency | 0.596 ms |
| p99 latency | 1.047 ms |
| Maximum observed latency | 17.399 ms |
| Four-worker throughput | 5,264.4 conversations/s |
| API throughput (TestClient + SQLite) | 434.7 conversations/s |

For context, 100,000 conversations per day corresponds to an average arrival rate of approximately 1.16 conversations/s. The local synthetic single-core microbenchmark is approximately 2,397 times that average rate.

This is a comparison of benchmark throughput with average theoretical load, not a production capacity guarantee. Bursts, network overhead, database contention, deployment configuration, and real-world transcript variability were not evaluated.

**Benchmark limitations:** No real-world call dataset, ASR error evaluation, non-English transcript evaluation, PostgreSQL production benchmark, or deployed production-load test was performed. Development results are not evidence of generalization because the rules were developed against that split. The held-out split was used for error analysis and tuning. The blind split was also inspected for an invariant-pattern correction, so it should not be described as a completely untouched test set.

## 7. Trade-Offs & Scalability Limits

Recall is the main weakness. On the blind split, policy detection recall was 0.44, meaning 56% of policy-positive conversations were missed. Harmful-content recall was 0.62. The hybrid system favours precision over recall, so it should be treated as an audit-support tool rather than a guarantee that all unsafe conversations will be detected.

At 10× the target workload (1 million calls/day, approximately 12 calls/s on average), the engine's local benchmark throughput suggests that database operations and deployment architecture deserve particular attention. Per-conversation synchronous database commits and JSON transcript rows can become bottlenecks.

Potential improvements include:
- Queue-based processing using Kafka or Amazon SQS.
- Stateless worker pools.
- Batched database inserts.
- Daily partitioning of the violations table.
- A read replica for dashboard queries.

A transformer-based analyzer would require GPU micro-batching and a confidence-gated second pass, potentially applied only to conversations not already flagged by deterministic rules.

These are proposed scaling improvements, not features validated under production load.

## 8. Operational Security and Limitations

The challenge deployment is a prototype. API authentication and rate limiting are not implemented.

Docker Compose reads database credentials from environment variables and provides disposable local defaults. These defaults must be replaced before any shared deployment.

Batch persistence is atomic within one database transaction.

The verification invariant requires an agent verification request followed by a customer response. Unrelated customer turns invalidate the context, and it expires after three subsequent agent turns. This is a workflow heuristic, not proof of identity verification.

The system has not been validated on real-world voice-agent traffic, ASR-corrupted transcripts, multilingual conversations, or production-scale PostgreSQL deployments.

## 9. AI Assistance Audit Log

**Tool:** Claude (Anthropic, claude.ai chat) generated most of the initial code, tests, and dataset generator. I ran and reviewed the implementation and its test results.

1. **PII leak:** Claude's first version claimed PII was masked before storage. A new invariant test found that invariant findings stored raw evidence (an SSN reached the database), and redaction covered only SSNs and cards. The fix was to route all evidence through `mask_evidence` and extend redaction to passwords, OTPs, emails, and phone numbers.

2. **Circular benchmark:** Initial results (rules F1 = 1.00) were misleading because phrases were written alongside the rules. Held-out and blind phrase pools were added to evaluate generalization more meaningfully. The held-out split was used for error analysis and tuning.

3. **Regex gap:** Inspection of the blind split exposed an unmatched recording-notice phrase ("call is being recorded"). A pattern was added to address it. Blind content metrics were unaffected, but the blind split was therefore partially inspected and must not be presented as a completely untouched test set.
