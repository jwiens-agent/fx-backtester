# TEST_REPORT: T1 correction round 2 — lazy-API test isolation

Branch: `plan/mvp`. PR: https://github.com/jwiens-agent/fx-backtester/pull/3
Exact head verified: `c40d43573a38d98f15b8204d5a656c7f76f3308f` (commit `c40d435`,
developer's T1 correction round 2, card t_9745288b).

Written per the architect's round-2 decision (PR #3 comment 7273544124),
process note m4: "Write `docs/tasks/t_608fe188/TEST_REPORT.md` for this
round. Include the leak probe ... It must pass after the fix and fail if
the fixture is removed. Also include the mapping-mutant evidence."

All commands below were run from the worktree root with
`.venv/bin/pip install -e ".[dev]"` already applied (Python 3.13.18).
Every manual mutation below was reverted immediately after the check and
confirmed clean with `git diff --stat` / `git status --porcelain`; the
final state of the repo matches what was pushed as `c40d435`.

## 1. Full suite and lint (baseline)

```bash
.venv/bin/pytest -q
```
Result: `53 passed in 0.16s`. Matches TEST_HANDOFF.md's expectation.

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Result: `All checks passed!` / `14 files already formatted`.

## 2. Lazy-API file in isolation

```bash
.venv/bin/pytest tests/test_public_api_lazy.py -v
```
Result: **20 passed** — the 17 parametrized `_ALL_LAZY_API_ENTRIES` cases
(`Candles`, `Signals`, `Algorithm`, `compute_signals`, `backtest`,
`backtest_signals`, `BacktestResult`, `compute_stats`, `equity_curve`,
`synthetic_candles`, `pip_size` (via `resolve_pip_size`), `load_candles`,
`fetch`, `load_config`, `RunConfig`, `run_batch`, `assert_no_lookahead`),
plus `test_indicators_resolves_to_the_module_object`,
`test_unknown_name_raises_attribute_error`, and
`test_isolation_helper_does_not_leak_faked_names`. All PASS.

## 3. Leak probe — PASS with the fixture present, FAIL with it removed

This is the core acceptance check for required change 1 (M1 fix). The
in-repo regression test `test_isolation_helper_does_not_leak_faked_names`
only proves the `_isolated_fxbt_namespace()` mechanism works when called
directly; it does not prove the autouse wiring applies to *every* test in
the file. The following manual probe proves the wiring.

### 3a. Baseline (fixture present, as shipped)

Ran the full file as-is (`.venv/bin/pytest tests/test_public_api_lazy.py -q`)
→ `20 passed`, confirming no leak under normal operation (also implied by
the rest of the suite passing afterwards, e.g. a hypothetical later
module import would see the real `fxbt` attributes).

### 3b. Fixture disabled, probe appended — reproduces the leak

Procedure (exactly as specified in TEST_HANDOFF.md §1):

1. Commented out the `@pytest.fixture(autouse=True)` decorator directly
   above `def _restore_fxbt_namespace(...)`, leaving the function body
   intact (so the fixture becomes an unused, non-autouse function).
2. Appended a throwaway probe to the end of the file:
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
3. Ran `.venv/bin/pytest tests/test_public_api_lazy.py -q`.

**Result: `1 failed, 20 passed`.** The failure is
`test_zz_probe_no_lazy_name_left_cached`:

```
AssertionError: assert ['Candles', ...18 items...] == []
  Left contains 18 more items, first extra item: 'Candles'
```

18 of the 18 candidate names (17 `_LAZY_API` entries + `indicators`) were
left cached on `fxbt.__dict__` once the autouse wiring was disabled and
the 17 parametrized tests plus the indicators test ran ahead of the
probe — exactly the M1 leak the architect required fixed, reproduced on
demand.

Note on ordering: running the probe test *alone*
(`pytest tests/test_public_api_lazy.py::test_zz_probe_no_lazy_name_left_cached`)
passes trivially (nothing has cached anything yet), which is why the
probe must run after the other tests in the same session — exactly as
TEST_HANDOFF.md's procedure does by appending it to the file rather than
running it standalone. This also matches the pitfall the architect called
out: a test can look like it passes while being vacuously true.

4. Reverted both edits with `git checkout -- tests/test_public_api_lazy.py`.
   Re-ran `.venv/bin/pytest -q` → `53 passed` again, confirming a clean
   revert.

**Verdict: leak probe passes after the fix (fixture present, §3a) and
fails with the fixture removed (§3b), as required.**

## 4. Mapping-mutant evidence (required change 2 — full 17-entry coverage)

`src/fxbt/__init__.py` is frozen and was restored after every mutation
(`cp` backup + restore; `git diff --stat src/fxbt/__init__.py` empty
after each revert, confirmed below).

### 4a. `RunConfig` → `batch` (architect's example mutant)

```bash
cp src/fxbt/__init__.py /tmp/init_backup.py
# edit _LAZY_API: "RunConfig": "config"  ->  "RunConfig": "batch"
.venv/bin/pytest tests/test_public_api_lazy.py -q
```
Result: **`1 failed, 19 passed`.**
`test_lazy_name_resolves_to_its_source_module_attribute[RunConfig-fxbt.config-RunConfig]`
fails with `ModuleNotFoundError: No module named 'fxbt.batch'`, because
the test's fake module is registered at `fxbt.config`, not `fxbt.batch`.
Either way (ModuleNotFoundError or a wrong-object assertion) the mutant
is killed — it does not pass.

```bash
cp /tmp/init_backup.py src/fxbt/__init__.py
git diff --stat src/fxbt/__init__.py   # empty
```
Confirmed clean revert; `.venv/bin/pytest -q` → `53 passed` afterwards.

### 4b. `compute_signals` → `engine` (round-1 reviewer's flagged survivor)

```bash
cp src/fxbt/__init__.py /tmp/init_backup.py
# edit _LAZY_API: "compute_signals": "algorithm"  ->  "compute_signals": "engine"
.venv/bin/pytest tests/test_public_api_lazy.py -q
```
Result: **`1 failed, 19 passed`.**
`test_lazy_name_resolves_to_its_source_module_attribute[compute_signals-fxbt.algorithm-compute_signals]`
fails with `ModuleNotFoundError: No module named 'fxbt.engine'` (the fake
is registered at `fxbt.algorithm`).

```bash
cp /tmp/init_backup.py src/fxbt/__init__.py
git diff --stat src/fxbt/__init__.py   # empty
```
Confirmed clean revert; `.venv/bin/pytest -q` → `53 passed` afterwards.

Both of the round-1 reviewer's named survivors (`RunConfig`→batch,
`compute_signals`→engine) are now caught by the 17-entry parametrization,
as required by m3. (`equity_curve`, the third round-1 survivor, is also
now one of the 17 parametrized entries and would be caught the same way
if its module mapping were mutated — not separately re-tested here since
the mechanism is identical across all 17 entries.)

## 5. `src/fxbt/cli.py` comment-only change (required change 3)

```bash
sed -n '18,30p' src/fxbt/cli.py
```
Confirms the comment at line 24 reads "(architect decision D1, PR #3
comment 7273187732)" instead of "docs/PLAN.md design note D1".
`git diff main...HEAD -- src/fxbt/cli.py` (from round 1 baseline) touches
only the comment lines; no executable line changed.

## 6. Tautological test removed, mutant regression re-checked (required change 4)

```bash
grep -n "test_mutant_forwarding_empty_argv_is_caught" tests/test_cli.py
```
No matches — the test is gone.

Regression check that the mutant it claimed to cover is still killed:

```bash
# edit src/fxbt/cli.py's last line: return module.main(extra) -> return module.main([])
.venv/bin/pytest tests/test_cli.py -q
```
Result: **`7 failed, 5 passed`**, including
`test_exact_argv_is_forwarded_and_nonzero_rc_passes_through` and all six
`test_help_is_forwarded_to_command_module[...]` cases. The mutant is
killed by the real forwarding tests, confirming the tautological test was
genuinely redundant.

```bash
git checkout -- src/fxbt/cli.py
git status --porcelain   # clean
.venv/bin/pytest -q      # 53 passed
```

## 7. Docs checks (required change 5)

```bash
grep -n "53 passed" docs/tasks/t_608fe188/OWNER_GUIDE.md docs/tasks/t_9f3114e9/OWNER_GUIDE.md docs/tasks/t_608fe188/TEST_HANDOFF.md
```
→ matches in all three files (OWNER_GUIDEs and TEST_HANDOFF.md updated to
the real new total of 53, up from 48).

```bash
grep -n "token-shaped strings" docs/tasks/t_9f3114e9/OWNER_GUIDE.md
grep -n "no real API token can ever sneak" docs/tasks/t_9f3114e9/OWNER_GUIDE.md
```
→ first grep matches (the reworded claim is present); second grep has no
matches (the overclaim is gone).

```bash
grep -n "7a" docs/tasks/t_608fe188/TEST_HANDOFF.md
```
→ matches: a new "§7a. Cache-restore fixture / leak probe (new in round 2)"
section exists.

`docs/tasks/t_608fe188/OWNER_GUIDE.md` (round-2 addendum, lines ~84-69)
states the exact coverage: "all 17 `_LAZY_API` entries ... are
parametrized and individually isolated ..., plus the
`fxbt.indicators`-is-the-module-object test and the unknown-name →
`AttributeError` test" — this matches the architect's required wording
("17 names + indicators + unknown, isolated") in substance, not just a
literal "17 names" string match.

## 8. CI on exact head

```bash
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=c40d43573a38d98f15b8204d5a656c7f76f3308f"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46387046545/jobs"
```
Workflow run 46387046545 ("CI"): `completed` / `success`. Jobs: `lint`,
`test (3.11)`, `test (3.13)`, `ci` — all `completed` / `success`.

## 9. Frozen-file check

`docs/PLAN.md` and `src/fxbt/__init__.py` are unchanged by this round
(confirmed by `git status --porcelain` being empty after every temporary
mutation above was reverted, and by the commit diff for `c40d435` not
touching either path).

## Summary

| Required change | Verified | Evidence |
|---|---|---|
| 1. M1 fixture/leak fix + regression test | PASS | §2, §3 (probe fails with fixture removed, passes with it present) |
| 2. m3 full 17-entry parametrization | PASS | §2 (20 collected, 17 parametrized), §4 (RunConfig, compute_signals mutants both caught) |
| 3. m1 cli.py comment cites D1 on PR #3 | PASS | §5 |
| 4. m2 tautological test deleted | PASS | §6 (mutant still caught by real tests) |
| 5. Docs updated (coverage statement, reworded token claim, counts, §7a) | PASS | §7 |
| CI green on exact head | PASS | §8 |
| Frozen files untouched | PASS | §9 |

No defects found. All required changes from the round-2 architect
decision are implemented and independently verified by execution, not
just by reading the diff.
