# fx-backtester performance benchmark (T8, AC8)

Acceptance criterion AC8: 1,000,000 synthetic M1 candles through
`compute_signals` (`SmaCross`), `backtest_signals` and `compute_stats`
complete in under 5 seconds (excluding report writing), on the dev
machine. See `scripts/benchmark.py` and `tests/perf/test_benchmark.py`.

Run with `python scripts/benchmark.py --record` to append a new row below.
Each row is a real measured run; numbers are never hand-edited.

| recorded (UTC) | machine | python | numpy | platform | candles | compute_signals (s) | backtest_signals (s) | compute_stats (s) | total (s) | budget (s) | pass |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-30T16:34:35Z | docker-sandbox | 3.13.18 | 2.5.5 | Linux-7.2.12-orbstack-00394-gbecdd6130068-aarch64-with-glibc2.41 | 1000000 | 0.0211 | 0.0014 | 0.0007 | 0.0232 | 5.0 | yes |
| 2026-11-30T16:38:40Z | a886f53128e6-tester-review | 3.13.18 | 2.5.5 | Linux-7.2.12-orbstack-00394-gbecdd6130068-aarch64-with-glibc2.41 | 1000000 | 0.0487 | 0.0013 | 0.0006 | 0.0506 | 5.0 | yes |
