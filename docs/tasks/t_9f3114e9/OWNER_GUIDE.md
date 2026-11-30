# OWNER_GUIDE: T1 — Project scaffolding and CI

Card: t_9f3114e9 · Branch: `plan/mvp` · PR: https://github.com/jwiens-agent/fx-backtester/pull/3

## What changed and why

This is the very first piece of real code for fx-backtester. Before this,
the repo only had the spec and the architect's plan — no package, no tests,
no CI. T1 builds the empty skeleton that every later task (T2 through T20)
will add real behavior to:

- An installable Python package `fxbt` with a console command `fxbt`.
- Three CLI subcommands (`fetch`, `run`, `list-algos`) that exist but are
  stubs for now — they just say "not implemented yet" and exit with code 2.
  Later tasks fill these in.
- A test suite (currently 53 tests) that proves the scaffolding works, that
  tests can't accidentally make a real network call in common ways, and
  that the tests check tracked files for token-shaped strings.
- A GitHub Actions CI workflow that lints and tests every pull request,
  on both Python 3.11 and 3.13.

Per the architect's plan, this had to be built directly on the `plan/mvp`
branch (the same branch as the planning document itself), because CI did
not exist until this task created it — see `docs/PLAN.md` §7.1 if you want
the reasoning.

## How to run it on the Mac

```bash
cd /path/to/fx-backtester    # on plan/mvp, at this task's commit
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Then look at:

```bash
.venv/bin/fxbt --version        # should print 0.1.0
.venv/bin/fxbt fetch            # should print "not implemented yet" and exit 2
.venv/bin/pytest -q             # should print "53 passed"
.venv/bin/ruff check .          # should print "All checks passed!"
```

## Step-by-step manual checks

1. Run `.venv/bin/fxbt --version` → expect `0.1.0`.
2. Run `.venv/bin/fxbt fetch`, `.venv/bin/fxbt run`,
   `.venv/bin/fxbt list-algos` → each should print `not implemented yet` to
   the terminal and exit with code 2 (`echo $?` right after to see the exit
   code).
3. Run `.venv/bin/pytest -q` → expect `53 passed` with no failures.
4. Run `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` →
   both should report success with no issues.
5. Open the pull request on GitHub (#3) and look at the "Checks" tab once
   this commit is pushed → expect four green checks: `lint`,
   `test (3.11)`, `test (3.13)`, and `ci`.

## Files worth reading, in order

1. `pyproject.toml` — the package definition: dependencies, the `fxbt`
   console command, and the lint/test tool configuration.
2. `src/fxbt/cli.py` — the command-line entry point; routes `fetch`/`run`/
   `list-algos` to their own stub modules.
3. `src/fxbt/commands/{fetch,run,list_algos}.py` — the three placeholder
   commands; each just prints "not implemented yet" and exits 2.
4. `src/fxbt/__init__.py` — the public Python API. It's mostly empty right
   now (lazy name lookups into modules that don't exist yet); later tasks
   add the real modules without ever touching this file again.
5. `tests/conftest.py` — the safety net that makes every test fail loudly
   if it tries to make a real network connection, so tests always run
   offline.
6. `tests/test_repo_hygiene.py` — checks that no real API token can ever be
   committed to the repo.
7. `.github/workflows/ci.yml` — what runs automatically on every pull
   request: lint, then tests on two Python versions, then an aggregator
   check named `ci` used for branch protection.
8. `README.md` — updated with the current setup/verify/CLI instructions
   (still a skeleton; the full quickstart comes later in T20).

## Known limits / not tested here

- `fetch`, `run` and `list-algos` do nothing real yet — that's expected;
  they're built in T12, T15 and T13 respectively.
- The Python API names in `fxbt/__init__.py` (e.g. `fxbt.Candles`,
  `fxbt.backtest`) will raise `ModuleNotFoundError` if accessed right now,
  because the modules they point to don't exist until later tasks create
  them. That's intentional and not re-tested until T20
  (`tests/test_public_api.py`).
- This task was built and tested locally only with Python 3.13 (the only
  interpreter available in this environment); Python 3.11 is only verified
  by CI's test matrix, not by a local run.
- No real OANDA token or network call is exercised anywhere in this task —
  there's nothing to fetch yet. The offline guard in `tests/conftest.py`
  blocks in-process `socket.connect`, `connect_ex`, `create_connection`
  and `getaddrinfo` to any non-loopback host during the pytest run;
  loopback (`127.0.0.1`/`::1`/`localhost`) is allowed through. `sendto`/UDP
  is not guarded (nothing in the plan uses it yet), and child processes
  started with `subprocess` are not covered by this guard at all — a
  subprocess-based test could still make a real network call.
