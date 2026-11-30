# TEST_HANDOFF: T1 correction round 2 — lazy-API test isolation (card t_9745288b)

Branch: `plan/mvp`. PR: https://github.com/jwiens-agent/fx-backtester/pull/3

This round fixes the architect's required changes from
https://github.com/jwiens-agent/fx-backtester/pull/3#issuecomment-7273544124
(the round-2 architect decision), responding to reviewer finding M1 and
minors m1-m5 from
https://github.com/jwiens-agent/fx-backtester/pull/3#issuecomment-7273499336.
It does not touch `docs/PLAN.md` or `src/fxbt/__init__.py`.

## Setup

```bash
cd /path/to/fx-backtester    # on plan/mvp, at this round's commit
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

All commands below assume that venv and that working directory.

## Full suite

```bash
.venv/bin/pytest -q
```
Expected: `53 passed`, no failures, no warnings about unraisable
exceptions. (Round 1 was 48; this round removes 1 tautological test and
1 narrower pip_size-only test, and adds 6 more parametrized lazy-name
cases plus 1 new leak-regression test: 48 − 1 − 1 + 6 + 1 = 53.)

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Expected: `All checks passed!` and `14 files already formatted` (all
green, no diffs).

## Test cases (required changes from the round-2 architect decision)

### 1. M1 — the cache leak is fixed (required change 1)

File: `tests/test_public_api_lazy.py`.

- **What to test:** that no test in this file leaves a faked public-API
  name cached on `fxbt.__dict__` after it finishes.
- **Input:** run the regression test directly:
  ```bash
  .venv/bin/pytest tests/test_public_api_lazy.py::test_isolation_helper_does_not_leak_faked_names -v
  ```
- **Expected:** `PASSED`. The test asserts `"assert_no_lookahead" not in
  fxbt.__dict__` both before entering `_isolated_fxbt_namespace()` and
  after it exits, with an assertion *inside* the block confirming the
  fake really was cached in between (so the test isn't vacuously true).
- **Acceptance criterion:** architect required change 1 — "add a
  regression test that after the helper exits, the faked name is not left
  in `fxbt.__dict__`".
- **Failure-path check (this is the important one — do this by hand):**
  1. Open `tests/test_public_api_lazy.py`.
  2. Comment out the `@pytest.fixture(autouse=True)` line directly above
     `def _restore_fxbt_namespace(...)` (leave the function body intact —
     commenting out just the decorator is enough to stop it auto-applying
     to every test in the file; the fixture becomes an unused function).
  3. Add this throwaway probe function at the very end of the file:
     ```python
     def test_zz_probe_no_lazy_name_left_cached():
         import fxbt as _fxbt
         leaked = [
             n
             for n in [*(e[0] for e in _ALL_LAZY_API_ENTRIES), "indicators"]
             if n in _fxbt.__dict__
         ]
         assert leaked == []
     ```
  4. Run `.venv/bin/pytest tests/test_public_api_lazy.py -q`.
  5. **Expected (fixture removed):** `test_zz_probe_no_lazy_name_left_cached`
     **fails**, reporting a non-empty `leaked` list (most/all of the 17
     names plus possibly `indicators`, since nothing cleaned up after the
     parametrized tests ran).
  6. Revert both edits (uncomment the fixture decorator, delete the
     throwaway probe function). Re-run `.venv/bin/pytest -q` and confirm
     `53 passed` again before moving on.
- **Why `test_isolation_helper_does_not_leak_faked_names` alone isn't
  enough to prove the autouse fixture works:** that test calls
  `_isolated_fxbt_namespace()` directly as a context manager, so it tests
  the *mechanism*, not whether the autouse wiring applies it to every
  other test in the file. The manual check above (comment out the
  `autouse=True` fixture, add the probe) is what proves the wiring; please
  include its pass/fail outcome in `docs/tasks/t_608fe188/TEST_REPORT.md`
  (the architect's process note m4 asks for exactly this "leak probe:
  passes after fix, fails with the fixture removed").

### 2. m3 — full 17-entry parametrization (required change 2)

File: `tests/test_public_api_lazy.py`, `_ALL_LAZY_API_ENTRIES`.

- **Input:** `pytest.mark.parametrize` over all 17 tuples
  `(name, module_path, attr_name)`, one per `_LAZY_API` entry in
  `src/fxbt/__init__.py`.
- **Expected:** `.venv/bin/pytest tests/test_public_api_lazy.py -v | grep test_lazy_name_resolves` →
  17 lines, each `PASSED`. Names: `Candles`, `Signals`, `Algorithm`,
  `compute_signals`, `backtest`, `backtest_signals`, `BacktestResult`,
  `compute_stats`, `equity_curve`, `synthetic_candles`, `pip_size`,
  `load_candles`, `fetch`, `load_config`, `RunConfig`, `run_batch`,
  `assert_no_lookahead`.
- **pip_size alias check:** the `pip_size` case's fake module exposes
  `resolve_pip_size`, not `pip_size` — confirming the test goes through
  `_ALIASES["pip_size"] = "resolve_pip_size"` in `src/fxbt/__init__.py`,
  not a same-named attribute.
- **Mapping-mutant evidence (do this and record the outcome in
  TEST_REPORT.md):**
  ```bash
  cp src/fxbt/__init__.py /tmp/init_backup.py
  sed -i 's/"RunConfig": "config"/"RunConfig": "batch"/' src/fxbt/__init__.py
  .venv/bin/pytest tests/test_public_api_lazy.py -q
  cp /tmp/init_backup.py src/fxbt/__init__.py
  git diff --stat src/fxbt/__init__.py   # must be empty after restore
  ```
  **Expected:** `1 failed, 19 passed` — the `RunConfig` parametrized case
  fails (with the mutant, `fxbt.RunConfig` tries to import the
  nonexistent `fxbt.batch` module and gets `ModuleNotFoundError`, which is
  also a failure — either way the test does not pass). After restoring
  the file, `git diff --stat src/fxbt/__init__.py` must show no changes
  (this file is frozen; never leave the mutant in place).
  Repeat for at least one more entry if time allows, e.g.
  `"compute_signals": "algorithm"` → `"compute_signals": "engine"`
  (round-1's reviewer flagged this one too).
- `test_indicators_resolves_to_the_module_object` and
  `test_unknown_name_raises_attribute_error` are unchanged from round 1
  and still pass.
- **Acceptance criterion:** architect required change 2 — parametrize
  over all 17 `_LAZY_API` entries instead of one per module, keep the
  indicators-module and unknown-name tests.

### 3. m1 — cli.py comment cites the right D1 (required change 3)

- **Input:** `grep -n -A3 "add_help=False: each subcommand" src/fxbt/cli.py`
- **Expected:** the comment now reads "(architect decision D1, PR #3
  comment 7273187732)" — not "docs/PLAN.md design note D1".
- **Acceptance criterion:** architect required change 3. Verify this is a
  comment-only change: `git diff src/fxbt/cli.py` should show no
  non-comment lines touched.

### 4. m2 — tautological test removed (required change 4)

- **Input:** `grep -n "test_mutant_forwarding_empty_argv_is_caught" tests/test_cli.py`
- **Expected:** no matches (the test and its surrounding blank lines are
  gone).
- **Regression check:** the mutant it claimed to cover is still killed by
  the real test. Temporarily edit `src/fxbt/cli.py`'s final line from
  `return module.main(extra)` to `return module.main([])`, run
  `.venv/bin/pytest tests/test_cli.py -q` — expect a failure in
  `test_exact_argv_is_forwarded_and_nonzero_rc_passes_through`. Revert the
  edit (`git checkout -- src/fxbt/cli.py`) afterwards.
- **Acceptance criterion:** architect required change 4.

### 5. Docs (required change 5)

- `grep -n "53 passed" docs/tasks/t_608fe188/OWNER_GUIDE.md docs/tasks/t_9f3114e9/OWNER_GUIDE.md docs/tasks/t_608fe188/TEST_HANDOFF.md`
  → at least one match in each file (OWNER_GUIDEs and TEST_HANDOFF.md all
  updated to the real new total).
- `grep -n "17 names" docs/tasks/t_608fe188/OWNER_GUIDE.md` → the exact
  lazy-API coverage statement is present (37-40 area).
- `grep -n "token-shaped strings" docs/tasks/t_9f3114e9/OWNER_GUIDE.md` →
  the reworded claim is present (17-18 area), and
  `grep -n "no real API token can ever sneak" docs/tasks/t_9f3114e9/OWNER_GUIDE.md`
  returns no matches.
- `grep -n "7a" docs/tasks/t_608fe188/TEST_HANDOFF.md` → the new
  cache-restore-fixture section exists.
- **Acceptance criterion:** architect required change 5.

## Edge cases / failure paths already covered

- The `pip_size` entry in the 17-entry parametrize table uses a different
  `attr_name` (`resolve_pip_size`) from its public `name` (`pip_size`);
  every other entry has `name == attr_name`. Confirm the test fixture
  (`fake_module = types.SimpleNamespace(**{attr_name: sentinel})`) builds
  the fake module keyed on `attr_name`, not `name`.
- `fetch`'s module path is nested (`fxbt.oanda.fetcher`); the parent
  package `fxbt.oanda` is separately registered in `sys.modules` so
  `importlib.import_module` doesn't try to really import it.
- The autouse fixture in `test_public_api_lazy.py` restores *changed*
  keys too, not just newly-added ones — if a name was already cached on
  `fxbt` from a previous test file's import-time access (unlikely in this
  suite today, but the helper is defensive against it), it gets restored
  to its prior value rather than deleted.
- `test_unknown_name_raises_attribute_error` does not need the fixture to
  do anything (no caching happens for an unknown name), confirming the
  fixture is a no-op when there's nothing to clean up.

## Full suite expectation

```bash
.venv/bin/pytest -q
```
Expected: **53 passed**.

CI: check `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<exact head SHA>"`
for `lint`, `test (3.11)`, `test (3.13)`, `ci` all green.

## Tester process note (architect's m4)

Per the architect's round-2 decision, please write
`docs/tasks/t_608fe188/TEST_REPORT.md` for this round, including:
- The leak probe from test case 1 above (manual steps 1-6): the outcome
  with the fixture present (passes) and with it removed (fails, lists
  leaked names).
- The mapping-mutant evidence from test case 2 above (at least the
  `RunConfig` mutant; `compute_signals` if time allows).
