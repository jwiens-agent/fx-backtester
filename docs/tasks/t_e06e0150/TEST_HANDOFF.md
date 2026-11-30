# TEST_HANDOFF — T13 correction round 1 (card t_e06e0150)

Branch: `feat/t13-discovery`. Head after this round:
`ad9752d29ce9a4d0fbe61edc1b96ac17ac204766` (verify with `git log -1`).
PR: https://github.com/jwiens-agent/fx-backtester/pull/13 (draft, base
`main`). Architect decision implemented:
https://github.com/jwiens-agent/fx-backtester/pull/13#issuecomment-7283799986

This handoff covers only what changed in this round (R1-R5). The
original T13 handoff, `docs/tasks/t_e64c93d4/TEST_HANDOFF.md`, is still
valid for everything else (setup, the full original test list, the
manual CLI exercise) and is unchanged.

## Setup (exactly as typed)

```
python3 -m venv .venv
.venv/bin/pip install --editable ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` →
62 files already formatted; `pytest -q` → **913 passed**, 0 failed, 0
skipped. (Same total as last round: R2/R3 remove 9 tests from
`tests/test_t13_tester_handoff.py`, R1/R4 add 9 new tests to
`tests/test_discovery.py`.)

## What changed (R1-R5)

- `src/fxbt/discovery.py`:
  - `_is_algo_class` (R1): now imports `Algorithm` from `fxbt.algorithm`
    and uses the runtime's own rule — `callable(signals)`, or
    `callable(on_candle) and on_candle is not Algorithm.on_candle`.
  - `discover()`'s per-file `try/except` (R4): a new `except SystemExit
    as exc` branch before the general `except Exception`, and the
    general branch now does `str(exc) or type(exc).__name__` instead of
    bare `str(exc)`.
  - `algorithm.py` was **not** touched (per the card's explicit
    instruction); the predicate is duplicated in `discovery.py` rather
    than factored out, by design.
- `tests/test_discovery.py`: 9 new tests (5 for R1, 4 for R4), added
  right after the existing "User algorithms" section.
- `tests/test_t13_tester_handoff.py` (R2/R3): `test_frozen_file_matches_origin_main`
  (×7 parametrized), `_origin_main_available`,
  `test_mutant_dropping_module_identity_check_is_caught`,
  `test_mutant_dropping_duplicate_check_is_caught`, `_run_against_mutant`
  and `_DISCOVERY_SRC` are all deleted. 6 tests remain in this file (the
  3 coverage-gap tests, the 2 CLI-dispatch tests, and the
  module-identity `load_by_source` test).
- `docs/tasks/t_e64c93d4/TEST_REPORT.md` (R5): new "Correction round 1
  update" section with the offline-only confirmation line, this round's
  head SHA, refreshed counts, and the mutant-kill record for R1/R4.

No frozen file was touched: `docs/PLAN.md`, `SPEC.md`, `algorithm.py`,
`src/fxbt/cli.py`, `__init__.py`, `__main__.py`, `tests/conftest.py`,
`pyproject.toml`, `.github`, `README.md` are all byte-identical to
`origin/main`. Verify:

```
git diff origin/main...HEAD -- docs/PLAN.md SPEC.md src/fxbt/algorithm.py \
  src/fxbt/__init__.py src/fxbt/cli.py src/fxbt/__main__.py \
  tests/conftest.py pyproject.toml .github README.md
```

Expected: empty output.

## Test cases (what / input / exact expected / AC covered)

All in `tests/test_discovery.py` unless noted.

### R1 (architect decision test list (a)-(e))

1. **`test_bare_algorithm_subclass_with_no_override_is_not_listed`** —
   (a) Input: `algos/helper_base.py` with `class Base(Algorithm)` and no
   own `signals`/`on_candle`. Expected: `set(registry) == {"sma_cross"}`;
   `"base" not in registry`. Fails under the pre-R1 `_is_algo_class` (the
   old code lists `base` because it inherits the `on_candle` stub).

2. **`test_two_files_each_with_a_helper_base_do_not_collide`** — (b)
   Input: two files, each `class Base(Algorithm): pass` plus a real
   subclass with its own `signals`. Expected:
   `set(registry) == {"sma_cross", "real_one", "real_two"}`, no
   `DiscoveryError` raised, `"base" not in registry`. Fails under the
   pre-R1 code with `DiscoveryError: duplicate algorithm name 'base'`.

3. **`test_subclass_inheriting_a_real_on_candle_from_user_base_is_listed`**
   — (c) Input: `class BaseWithLogic(Algorithm)` with a real
   `on_candle`, and `class ChildNoOverride(BaseWithLogic): pass` (no
   override). Expected: both `"child_no_override"` and
   `"base_with_logic"` are in the registry (the inherited `on_candle` is
   real, not the `Algorithm` stub, so it counts).

4. **`test_duck_typed_class_with_only_on_candle_is_still_listed`** — (d)
   Input: a plain class (no `Algorithm` base) with only `on_candle`.
   Expected: `"duck_on_candle" in registry`. Confirms R1 did not break
   plain duck typing for classes that never touch `Algorithm` at all.

5. **`test_every_discovered_class_is_runnable_via_compute_signals`** —
   (e) parity check. Input: a mix of a helper-base-plus-real-subclass
   file and a duck-typed `on_candle`-only file, discovered together with
   `sma_cross`. Expected: every single `AlgoInfo.cls` returned by
   `discover()` can be instantiated and passed to
   `fxbt.algorithm.compute_signals(cls(), synthetic_candles(5, start=...))`
   without raising `TypeError: ... has neither a callable signals() nor
   on_candle() method`. This is the test most directly showing R1 fixes
   the discovery/runtime mismatch the architect reproduced.

### R4 (SystemExit and empty-message handling)

6. **`test_user_file_calling_sys_exit_is_reported_not_propagated`** —
   Input: `algos/exits.py` with `sys.exit(3)` at module level, plus a
   valid `algos/good.py`. Expected: `discover()` does not raise/exit;
   `"good"` and `"sma_cross"` are both in the registry;
   `registry.errors` has exactly one entry whose `.path` is the broken
   file and whose `.message` mentions `3`. Fails under the pre-R4 code
   (uncaught `SystemExit` propagates straight out of `discover()`).

7. **`test_user_file_calling_bare_sys_exit_is_reported`** — same, with a
   bare `sys.exit()` (no code / `None`). Expected: `"sma_cross"` still
   discovered, exactly one file error recorded for the broken path.

8. **`test_keyboard_interrupt_during_import_propagates`** — Input: a
   user file that does `raise KeyboardInterrupt()`. Expected:
   `discover()` itself raises `KeyboardInterrupt` (via
   `pytest.raises(KeyboardInterrupt)`) — it is **not** swallowed or
   converted into a file error. This is the negative case: confirms R4's
   new `except SystemExit` branch did not accidentally widen to catch
   `BaseException`.

9. **`test_exception_with_empty_str_is_reported_as_type_name`** — Input:
   a user file that does `raise RuntimeError()` (empty message).
   Expected: exactly one file error recorded, and
   `registry.errors[0].message == "RuntimeError"` (not `""`). Fails
   under the pre-R4 code, which would record an empty message.

## Edge cases and failure paths explicitly checked

- A helper base class defined alone, and two independent files each
  defining the *same*-named helper base class — cases 1, 2.
- A real (non-stub) inherited `on_candle`, vs. an inherited stub — case 3
  vs. case 1.
- Duck typing with no `Algorithm` base at all is unaffected — case 4.
- Every discovered class (built-in and user, across all the above
  shapes) is actually runnable, not just "discoverable" — case 5.
- `sys.exit(<int>)` and bare `sys.exit()` (code `None`) — cases 6, 7.
- `KeyboardInterrupt` is the one thing that must NOT be caught — case 8.
- An exception raised with zero arguments / empty `str()` — case 9.

## Independent verification the tester should do

1. Run the full suite as above and confirm **913 passed**, 0 skipped
   (note: 0 skipped now, vs. 7 skipped in CI before R2's deletion — the
   skipped frozen-file tests are simply gone).
2. Reproduce the R1 mutant: in `src/fxbt/discovery.py`, revert
   `_is_algo_class` to
   `isinstance(obj, type) and obj.__module__ == module_name and not
   obj.__name__.startswith("_") and (callable(getattr(obj, "signals",
   None)) or callable(getattr(obj, "on_candle", None)))` (drop the
   `Algorithm.on_candle` identity check entirely), rerun
   `tests/test_discovery.py -k "bare_algorithm_subclass or
   two_files_each or every_discovered"`, confirm all three fail. Revert
   (`git checkout -- src/fxbt/discovery.py`).
3. Reproduce the R4 mutant: revert the `except SystemExit` branch and the
   `str(exc) or type(exc).__name__` fallback back to a single
   `except Exception as exc: ... str(exc)`, rerun
   `tests/test_discovery.py -k "sys_exit or empty_str or
   keyboard_interrupt"`, confirm the `sys_exit`/`empty_str` tests fail
   and `keyboard_interrupt` still passes (proving `KeyboardInterrupt`
   handling never depended on this branch). Revert.
4. Confirm the two R2/R3 test classes are actually gone:
   `grep -rn "test_frozen_file_matches_origin_main\|test_mutant_dropping"
   tests/` should return nothing.
5. Confirm CI is green on the exact head SHA for jobs `lint`,
   `test (3.11)`, `test (3.13)`, `ci`:
   ```
   gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=ad9752d29ce9a4d0fbe61edc1b96ac17ac204766"
   ```
6. Confirm no frozen file was touched (see the `git diff` command in
   "What changed" above) — empty output expected.
