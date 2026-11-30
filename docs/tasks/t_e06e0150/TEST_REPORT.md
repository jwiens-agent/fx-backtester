# TEST_REPORT — T13 correction round 1, tester verification (card t_e06e0150)

Branch: `feat/t13-discovery`. PR: https://github.com/jwiens-agent/fx-backtester/pull/13.
Verified head (same as developer's final push): `4ab59c168ec40fa759536e59147b594f07c50564`
(confirmed with `gh pr view 13 --json headRefOid` and local `git log -1`).

Followed `docs/tasks/t_e06e0150/TEST_HANDOFF.md` from the developer, and
independently re-read in full both architect/reviewer comments on PR #13
(`#issuecomment-7283799986`, the architect's decision with R1-R5, and
`#issuecomment-7283741775`, the review report with B1/B2 and the
non-blocking findings) rather than taking the handoff's summary at face
value.

## Setup

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_e06e0150
.venv/bin/pip install --editable ".[dev]"   # venv already present in worktree
```

## Independent tests added (new, written by the tester)

Added to `tests/test_t13_tester_handoff.py` (the tester's own file,
separate from the developer's `tests/test_discovery.py`), 4 new cases
exercising R1 and R4 with shapes the developer's own tests do not cover:

1. **`test_three_level_helper_chain_with_no_override_is_not_listed`** —
   PASS. A 3-level inheritance chain (`Algorithm -> Mixin -> Base`,
   neither overriding `signals`/`on_candle`) plus a real subclass:
   `base`/`mixin` are not listed, `real`/`sma_cross` are, no errors.
   Confirms R1's fix is not accidentally one-level-deep only.
2. **`test_on_candle_override_that_calls_super_is_still_listed`** — PASS.
   A class whose own `on_candle` body is `return super().on_candle(...)`
   is still listed (it has its *own* `on_candle` attribute, distinct by
   identity from the inherited stub, even though it delegates to the
   parent at runtime).
3. **`test_sys_exit_with_string_code_is_reported_with_the_message`** —
   PASS. `sys.exit('boom: cannot start')` (a `str` code, not an `int`,
   unlike the developer's own R4 tests) is caught, `sma_cross` still
   discovered, one file error recorded containing the message text.
4. **`test_custom_exception_with_no_message_reports_type_name`** — PASS.
   A locally-defined exception class (`MyWeirdImportError`, not the
   stdlib `RuntimeError` the developer's own test uses) raised with no
   args reports `message == "MyWeirdImportError"`.

Each of the 4 new tests was confirmed to **fail** under the corresponding
obvious mutant and pass again after reverting (no `or True` placeholders):

- R1 mutant (`_is_algo_class` reverted to the pre-fix body — drop the
  `on_candle is not Algorithm.on_candle` identity check): case 1 above
  failed with `AssertionError: ... Extra items in the left set: 'mixin',
  'base'`. (Case 2 is a positive/parity case and is not expected to catch
  this particular mutant; it continued to pass, as expected, since it
  only checks that a *real* delegating override is still listed, which
  both the old and new code get right.)
- R4 mutant (drop the `except SystemExit` branch and the
  `str(exc) or type(exc).__name__` fallback, back to a single
  `except Exception as exc: ... str(exc)`): cases 3 and 4 above both
  failed (`SystemExit: boom: cannot start` propagated uncaught for case
  3; `assert '' == 'MyWeirdImportError'` for case 4).
- Reverted `src/fxbt/discovery.py` after each mutant check
  (`git checkout -- src/fxbt/discovery.py`); confirmed `git status
  --short` showed only the test file modified before committing.

Commands:
```
.venv/bin/pytest -q tests/test_t13_tester_handoff.py -v   # 10 passed (6 prior + 4 new)
```

## R1-R5 acceptance mapping (architect decision, PR #13 comment 7283799986)

| Item | Evidence | Verdict |
|---|---|---|
| R1 — runtime `_is_algo_class` rule, tests (a)-(e) | `src/fxbt/discovery.py:158-179`: `callable(signals)` or (`callable(on_candle)` and `on_candle is not Algorithm.on_candle`); `algorithm.py` untouched (confirmed via frozen-file diff below). Developer's 5 tests (a)-(e) present in `tests/test_discovery.py` (`test_bare_algorithm_subclass_with_no_override_is_not_listed`, `test_two_files_each_with_a_helper_base_do_not_collide`, `test_subclass_inheriting_a_real_on_candle_from_user_base_is_listed`, `test_duck_typed_class_with_only_on_candle_is_still_listed`, `test_every_discovered_class_is_runnable_via_compute_signals`). Mutant-killed (reverted the identity check; 3 of the 5 tests that depend on it failed, reverted). My own 2 independent tests above add further coverage (3-level chain, `super()`-delegating override). | PASS |
| R2 — delete `test_frozen_file_matches_origin_main` + helper | `grep -rn "test_frozen_file_matches_origin_main\|_origin_main_available" tests/ src/` → no matches. | PASS |
| R3 — delete the two self-mutation tests + `_DISCOVERY_SRC` | `grep -rn "_run_against_mutant\|test_mutant_dropping\|_DISCOVERY_SRC" tests/ src/` → no matches. | PASS |
| R4 — catch `SystemExit` at user-file import, empty-`str()` fallback, `KeyboardInterrupt` still propagates, test for each | `src/fxbt/discovery.py:285-304`: `except SystemExit as exc` branch before `except Exception`; `message = str(exc) or type(exc).__name__`. Developer's 4 tests present (`test_user_file_calling_sys_exit_is_reported_not_propagated`, `test_user_file_calling_bare_sys_exit_is_reported`, `test_keyboard_interrupt_during_import_propagates`, `test_exception_with_empty_str_is_reported_as_type_name`). Mutant-killed (reverted the branch/fallback; 3 of 4 tests failed, `keyboard_interrupt` test still passed as required, reverted). My own 2 independent tests above add further coverage (string exit code, custom exception class). | PASS |
| R5 — `TEST_REPORT.md` offline-only confirmation, head SHA, counts | `docs/tasks/t_e64c93d4/TEST_REPORT.md:206` has the explicit offline-only confirmation line (PLAN §7); "Correction round 1 update" section has head SHA and refreshed counts (913 passed, 0 failed, 0 skipped) and the mutant-kill record. | PASS, with one doc-staleness note (see "Issues found" below) |

All five architect-required items (R1-R5) are implemented exactly as
specified and are covered by at least one automated test (the
developer's own tests plus my 4 independent ones above).

## Full suite

```
.venv/bin/ruff check .             -> All checks passed!
.venv/bin/ruff format --check .    -> 62 files already formatted
.venv/bin/pytest -q                -> 917 passed, 0 failed, 0 skipped
```
(913 developer/prior tests + 4 new tester tests in this round = 917.)

## Frozen files unchanged

```
git diff origin/main...HEAD -- docs/PLAN.md SPEC.md src/fxbt/algorithm.py \
  src/fxbt/__init__.py src/fxbt/cli.py src/fxbt/__main__.py \
  tests/conftest.py pyproject.toml .github README.md
```
Empty output — confirmed. `algorithm.py` is untouched, as the card requires.

## CI on the exact final head

```
RUN_ID=$(gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=4ab59c168ec40fa759536e59147b594f07c50564" --jq '.workflow_runs[0].id')
gh api "repos/jwiens-agent/fx-backtester/actions/runs/$RUN_ID/jobs" --jq '.jobs[] | {name, status, conclusion}'
```
Result — all 4 jobs **completed / success** on `4ab59c168ec40fa759536e59147b594f07c50564`:
`lint`, `test (3.13)`, `test (3.11)`, `ci`.

`gh pr checks 13` itself returns the known GraphQL token-scope error
(`Resource not accessible by personal access token`), same limitation the
architect's review report already notes; the Actions API above is the
reliable source and was used instead.

## Issues found in the handoff (non-blocking, documentation only)

- `docs/tasks/t_e06e0150/TEST_HANDOFF.md` and the "Correction round 1
  update" section of `docs/tasks/t_e64c93d4/TEST_REPORT.md` both still
  cite head `6eebb349aea1a909b9fc5c2e0cb164f331dea69a` as the "new head",
  but the branch's actual final, pushed head is one commit later,
  `4ab59c168ec40fa759536e59147b594f07c50564` (a docs-only commit titled
  "finalize head SHA references in docs" that itself could not cite its
  own SHA without a further commit — an unavoidable one-link lag). The
  PR body correctly cites `4ab59c1` as the new head. This did not affect
  any test result: the `4ab59c1` commit touches only
  `docs/tasks/t_e06e0150/TEST_HANDOFF.md` and
  `docs/tasks/t_e64c93d4/TEST_REPORT.md` (doc text only), not code or
  tests, and CI was separately confirmed green on `4ab59c1` directly
  above. No action needed; noting it for the record only.
- Everything else in the handoff reproduced exactly as described: the
  setup commands, the full-suite command and expected count, the "what
  changed" file list, and every one of the 9 R1/R4 test descriptions and
  their exact expected behavior.

## Uncovered acceptance criteria

None. R1, R2, R3, R4 and R5 from the card body are each covered by at
least one automated test (R1/R4) or a direct, reproducible check (R2/R3
deletion confirmed by grep; R5 confirmed by reading the updated
TEST_REPORT.md).

## Verdict

All R1-R5 items pass. Full suite green (917 passed, 0 failed). Lint and
format clean. Frozen files (including `algorithm.py`) untouched. CI green
on the exact final head (`4ab59c1`) for all 4 required jobs. One
non-blocking doc-staleness note recorded above (does not block
acceptance).
