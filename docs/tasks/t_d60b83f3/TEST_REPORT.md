# Test report — T20 correction round 1 (card t_d60b83f3, PR #22)

This is the tester's report for correction round 1. Per the architect's
R3 requirement, the full SPEC §6 traceability table and the README
walk-through live in `docs/tasks/t_acd86691/TEST_REPORT.md` (the same
file PLAN T20's acceptance bullet 3 points at, and the location the
architect's and reviewer's comments reference). This file is a short
summary for this card; see that file for the complete evidence.

Branch: `feat/t20-readme`. Verified at exact head
`102a52a2eb948c04b1b933c70b6a1e5e25724a05`.

## Summary of what was tested

Followed `docs/tasks/t_d60b83f3/TEST_HANDOFF.md` literally: fresh venv,
full suite, the 6 numbered test cases, and the R3 §6-table deliverable.

| Case | Result |
|---|---|
| 1. README §1 + marked quickstart, one directory, in order (R1) | PASS |
| 2. Mutant guard: revert `--out` to `reports` breaks test 1 (R1) | PASS |
| 3. R2: Setup activates venv; bare `fxbt` fails | PASS |
| 4. m8: OWNER_GUIDE AC9/AC3 citations correct | PASS |
| 5. m2/m3: `.env`/`OANDA_ACCOUNT_ID` wording matches code | PASS |
| 6. m1: `--help` Python-version note present | PASS |

## Commands run

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate
ruff check .
ruff format --check .
pytest -q
pytest -q -m "not perf"
pytest tests/test_readme_quickstart.py -v
pytest tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run \
       tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2 \
       tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files -v
env -i PATH=/usr/bin:/bin fxbt --help
git diff --stat origin/main...HEAD -- src docs/PLAN.md SPEC.md pyproject.toml .github scripts
gh pr checks 22
```

## Full-suite result

`pytest -q` -> **1403 passed** (0 failed/skipped/errored), matching the
handoff's claimed count exactly.
`pytest -q -m "not perf"` -> **1396 passed, 7 deselected**.
`ruff check .` -> All checks passed. `ruff format --check .` -> 93 files
already formatted.

## Acceptance criteria coverage

Every R1/R2/R3 required change and every fold-in (m1, m2, m3, m8) named
in the card body is mapped to a passing test case above. No criterion
from this card's body was left uncovered. The §6 traceability table (R3)
is in `docs/tasks/t_acd86691/TEST_REPORT.md`.

## CI

`gh pr checks 22` on exact head `102a52a2eb948c04b1b933c70b6a1e5e25724a05`
(run 46550860105): `ci`, `lint`, `test (3.11)`, `test (3.13)` all pass.

## Uncovered criteria

None found.

## Notes on the handoff

Accurate and reproducible end to end. This sandbox has no Python 3.11
interpreter (only 3.13.18 is installed), a pre-existing limitation
disclosed by every prior round on this repo, not something this round's
handoff got wrong.

## Verdict

Approve — see `docs/tasks/t_acd86691/TEST_REPORT.md` for the full
evidence table and verdict rationale.
