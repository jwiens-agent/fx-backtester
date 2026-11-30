# fx-backtester

Fast backtesting of user-written Python trading algorithms on historical forex candles from the OANDA demo API. Results are reported as pips gained or lost over time, with position size as a simple multiplier.

- Spec: SPEC.md
- Plan: docs/PLAN.md (written by the architect)
- Safety: demo OANDA host only, token via env var `OANDA_API_TOKEN`, read-only, never committed.
- Autonomy: owner pre-approved all spec/plan/PR merges for the v1 MVP (correction cycles capped at 5 per task). Merges still require green CI.
