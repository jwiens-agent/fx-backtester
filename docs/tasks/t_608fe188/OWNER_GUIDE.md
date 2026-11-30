# OWNER_GUIDE: T1 correction round 1 (card t_608fe188)

Branch: `plan/mvp` · PR: https://github.com/jwiens-agent/fx-backtester/pull/3

## What changed and why

The architect and reviewer found 8 small defects in T1's CLI and tests
before freezing those files (T1 writes `cli.py`, `__init__.py` and
`conftest.py` once; later tasks are not allowed to touch them again). This
round fixes all 8 on top of T1, without reopening PR #3 or touching
`docs/PLAN.md`:

1. `fxbt fetch --help` (and `-h`) used to be swallowed by argparse's empty
   stub subparser, printing a useless `usage: fxbt fetch [-h]` instead of
   reaching the real command. Fixed by passing `add_help=False` when the
   three subcommands are built, so `--help`/`-h` now get forwarded to the
   command module like every other option.
2. Added a test that proves exactly what argv gets forwarded to a command
   module (`fxbt fetch -i EUR_USD -g H1` → the command receives
   `["-i", "EUR_USD", "-g", "H1"]`), and that the command's own return code
   comes back unchanged. This is the contract every later task (fetch, run,
   list-algos) depends on.
3. `fxbt --bogus` used to silently print the full root usage and exit 2
   without saying what was wrong. Now it calls `parser.error(...)`, which
   prints "unrecognized arguments: --bogus" and still exits 2.
4. The three offline-guard tests used a bare `pytest.raises(OSError)`,
   which would also pass if the guard were removed and the machine simply
   had no network (DNS failure is also an `OSError`). They now match the
   guard's own error message, so they actually prove the guard did the
   blocking.
5. The guard did not cover `socket.socket.connect_ex`, a second, less
   common way to attempt a TCP connect. Added that guard plus a test.
6. The "no real token in the repo" check had no positive control — a
   broken detector would pass forever. Added a test that writes a
   token-shaped string to a temp file and asserts the detector catches it,
   plus a negative control using the documented test canary.
7. The lazy `fxbt.<name>` API (e.g. `fxbt.pip_size`, `fxbt.fetch`) had zero
   test coverage. Added tests using fake modules, so the name→module
   mapping and the special-cased `fxbt.indicators` and unknown-name
   behavior are all locked in now, before this file is frozen.
8. The T1 owner guide said "12 passed" and overclaimed "tests can never
   make a real network call." Updated the count to 48 and reworded the
   claim to state exactly what the guard covers and does not cover.

## How to run it on the Mac

```bash
cd /path/to/fx-backtester    # on plan/mvp, at this round's commit
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Then:

```bash
.venv/bin/pytest -q             # expect "48 passed"
.venv/bin/ruff check .          # expect "All checks passed!"
.venv/bin/ruff format --check . # expect no diffs
```

## Step-by-step manual checks

1. `.venv/bin/fxbt fetch --help` → prints `not implemented yet` to
   stderr and exits 2 (it now actually reaches the stub command instead of
   argparse's own help text). Same for `.venv/bin/fxbt run --help` and
   `.venv/bin/fxbt list-algos -h`.
2. `.venv/bin/fxbt --bogus; echo $?` → stderr shows
   `fxbt: error: unrecognized arguments: --bogus`, exit code `2`.
3. `.venv/bin/fxbt; echo $?` → unchanged: prints the full usage block to
   stderr, exit code `2`.
4. `.venv/bin/fxbt --version` → still prints `0.1.0`, exit `0`.
5. `.venv/bin/fxbt --help` → still lists `fetch`, `run`, `list-algos`
   under "positional arguments", exit `0`.
6. `.venv/bin/pytest -q` → `48 passed`.
7. On GitHub, open PR #3's "Checks" tab at this round's head commit →
   expect `lint`, `test (3.11)`, `test (3.13)`, `ci` all green.

## Files worth reading, in order

1. `src/fxbt/cli.py` — the three `add_help=False` additions, and the new
   `parser.error(...)` call when there's no subcommand but unrecognized
   extras.
2. `tests/test_cli.py` — new file. The spy-based tests for `--help`
   forwarding, exact argv forwarding, and the `--bogus`/bare-invocation
   behavior.
3. `tests/conftest.py` — the added `connect_ex` guard, alongside the
   existing `connect`/`create_connection`/`getaddrinfo` guards.
4. `tests/test_offline_guard.py` — `match=` added to the three existing
   `pytest.raises(OSError)` calls, plus a new `connect_ex` meta-test.
5. `tests/test_repo_hygiene.py` — the token scan moved into
   `_find_token_shaped_strings`, with new positive/negative/near-miss
   control tests.
6. `tests/test_public_api_lazy.py` — new file. Lazy-API tests with fake
   `sys.modules` entries.
7. `docs/tasks/t_9f3114e9/OWNER_GUIDE.md` — count and network-claim fixes.

## Known limits / not tested here

- `sendto`/UDP is still not guarded (accepted as non-blocking by the
  architect; nothing in the plan uses UDP).
- The offline guard is in-process only; `subprocess`-based tests (planned
  for T12, T15, T19) are not covered and must use their own safeguards
  (synthetic source, a pre-populated cache, or `--offline`).
- Non-blocking items left as-is per the architect: `__version__`/
  `pyproject.toml` version duplication, GitHub Actions pinned by tag
  (not SHA) with no `timeout-minutes`, and `README.md`'s missing trailing
  newline.
- This round was built and tested locally with Python 3.13 only (the only
  interpreter available in this sandbox); Python 3.11 coverage comes from
  CI's matrix, not a local run.
