# Changelog

## Review update — 2026-12-04

- Corrected `INV_VERIFY_BEFORE_ACTION` to model a verification request followed by a customer response.
- A missing or declined customer response no longer authorizes a sensitive action.
- An unrelated later customer turn invalidates the verification context.
- Verification context expires after three subsequent agent turns.
- Added four regression tests covering missing response, declined response, unrelated customer turn, and valid response flow.
- Updated README and submission documentation to describe the invariant's actual behavior and limitations.
- Re-ran the synthetic benchmark and refreshed `results/benchmark.json` and reported throughput values.
- Validation: `python -m pytest -q` — 32 passed.

## Important limitation

A transcript auditor cannot establish that the customer is truly the account holder merely because a customer supplied a response. The invariant validates the observed conversation workflow; authoritative identity verification must come from a trusted authentication system and its auditable result.
