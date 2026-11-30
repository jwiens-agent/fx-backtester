# fxbt — fx-backtester

Fast backtesting of user-written Python trading algorithms on historical
forex candles from the OANDA demo API. Results are reported as pips gained
or lost over time, with position size as a simple multiplier.

- Spec: [SPEC.md](SPEC.md)
- Plan: [docs/PLAN.md](docs/PLAN.md) (written by the architect)
- Safety: demo OANDA host only, token via env var `OANDA_API_TOKEN`,
  read-only, never committed.

This README is a skeleton for now. The full 5-minute quickstart, CLI
reference and report walkthrough are filled in by a later task (T20); until
then, see [docs/PLAN.md](docs/PLAN.md) for the design and
[docs/TUTORIAL.md](docs/TUTORIAL.md) (added in T18) for writing your own
algorithm.

## Status

Project scaffolding only (T1): an installable, empty `fxbt` package with a
CLI stub, tests, lint and CI. The `fetch`, `run` and `list-algos` commands
are not implemented yet — they each print "not implemented yet" and exit 2.

## Setup (development)

Requires Python 3.11+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Verify

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

## CLI

```bash
.venv/bin/fxbt --version
# 0.1.0

.venv/bin/fxbt fetch        # not implemented yet (exit 2) — see T12
.venv/bin/fxbt run          # not implemented yet (exit 2) — see T15
.venv/bin/fxbt list-algos   # not implemented yet (exit 2) — see T13
```

## Token and safety (preview)

The real OANDA client (added in T10) reads a token only from the
`OANDA_API_TOKEN` environment variable or a git-ignored `.env` file. It talks
only to the OANDA **demo** host; any other host is refused in code, with no
setting to enable it. The token is never logged, printed or written to any
file. See [docs/PLAN.md §3.8](docs/PLAN.md) for the full design.

## Quickstart

Coming in T20, once `fetch`, `run` and the example algorithms exist.