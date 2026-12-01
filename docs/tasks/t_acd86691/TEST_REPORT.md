# Test report — T20: README quickstart and final traceability

Reviewer: tester. PR: https://github.com/jwiens-agent/fx-backtester/pull/22.
Branch: `feat/t20-readme`. Verified at **correction round 1** head
`102a52a2eb948c04b1b933c70b6a1e5e25724a05` (card `t_d60b83f3`). This
revision supersedes the round-1 report (which the architect correctly
flagged as missing the required §6 table — this round adds it, per R3).

Sandbox: Linux docker, Python 3.13.18 (the only Python available in this
sandbox — no 3.11/3.12 interpreter is installed; the architect's R3
instructions say to use the sandbox Python and state the version when
3.11 is unavailable, which is the case here, same as every prior round
on this repo).

## Commands run

```bash
# fresh venv in the worktree, per TEST_HANDOFF "Setup"
cd fx-backtester   # repo root, feat/t20-readme @ 102a52a, this card's worktree
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate

# full suite + lint, per TEST_HANDOFF "Full suite"
ruff check .
ruff format --check .
pytest -q
pytest -q -m "not perf"

# the handoff's 6 numbered test cases
pytest tests/test_readme_quickstart.py -v
pytest tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run \
       tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2 \
       tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files -v
grep -n "source .venv/bin/activate" README.md
grep -n "OANDA_ACCOUNT_ID\|current working directory\|layout varies by Python version" README.md

# R2 manual check: bare fxbt without activation, in a clean shell env
env -i PATH=/usr/bin:/bin fxbt --help

# test case 1: README §1 then the marked quickstart, one directory, by hand
mkdir /tmp/t20r1_walkthrough && cp -r examples /tmp/t20r1_walkthrough/
cd /tmp/t20r1_walkthrough
fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/sma_cross
fxbt run --algo rsi_reversion -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/rsi_reversion
fxbt run --algo donchian_atr -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/donchian_atr
fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
echo "exit code: $?"

# test case 2: mutant guard, by hand, in a scratch copy of the repo
sed -i 's#--out reports/synthetic_demo#--out reports#' README.md
pytest tests/test_readme_quickstart.py -k document_order -v

# scope + CI
git diff --stat origin/main...HEAD -- src docs/PLAN.md SPEC.md pyproject.toml .github scripts
gh pr checks 22
```

## Test cases and results (from TEST_HANDOFF.md)

| # | Case | Result |
|---|---|---|
| 1 | README §1's three commands then the marked quickstart (`--out reports/synthetic_demo`), in one directory, in order | **PASS**. Automated: `tests/test_readme_quickstart.py::test_section1_then_quickstart_run_in_document_order` (12 passed with the rest of the file). Hand-reran in `/tmp/t20r1_walkthrough`: all four commands exit 0; the fourth prints `reports/synthetic_demo` then the 12-row table with pips `394.1, 41.4, -142.3, 402.4, -318.4, -41.4, -48.4, 214.5, 92.5, 107.7, -332.5, -95.0` byte-for-byte matching README.md, then `exit code: 0`. `ls reports/synthetic_demo` showed `batch.json`, `summary.csv`, `summary.json`, `summary.html`, `runs/` with exactly 12 subdirectories. |
| 2 | Mutant guard: reverting the quickstart's `--out` to bare `reports` must make the doc-order test fail | **PASS**. Automated: `tests/test_readme_quickstart.py::test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1` (named `REVERT_QUICKSTART_OUT_TO_REPORTS` in its docstring) — passes, proving the mutant is caught. Hand-verified independently in a throwaway copy of the repo: `sed -i 's#--out reports/synthetic_demo#--out reports#' README.md`, then `pytest tests/test_readme_quickstart.py -k document_order -v` → `test_section1_then_quickstart_run_in_document_order` **FAILS** with `AssertionError: ... assert 2 == 0` and `'fxbt run: output directory reports already exists and is not empty (use --overwrite)\n'` in stderr — exactly the pre-R1 bug reproduced on demand. |
| 3 | R2: README Setup activates the venv; a bare, unactivated `fxbt` fails | **PASS**. `grep -n "source .venv/bin/activate" README.md` finds it in both install blocks (lines 23, 32), plus the Windows form (`.venv\Scripts\activate`) and a sentence that every later `fxbt` command assumes activation (line 36). Hand-verified: `env -i PATH=/usr/bin:/bin fxbt --help` → `env: 'fxbt': No such file or directory`, rc 127 — the instruction is load-bearing, not cosmetic. |
| 4 | m8: OWNER_GUIDE AC9/AC3 citations are correct | **PASS**. `docs/tasks/t_acd86691/OWNER_GUIDE.md`'s AC9 row now cites `tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run` (no longer `tests/examples/test_sma_cross.py`, which has no such test); the AC3 row cites both canary scans. All 3 named tests pass (`pytest ... -v` → `3 passed`). |
| 5 | m2/m3: `.env`/`OANDA_ACCOUNT_ID` wording matches the code | **PASS**. README.md:59-60 says `.env` is read "in the directory you run `fxbt` from (normally the repo root; `.env` is read from the current working directory...)" — matches `load_dotenv(".env")` in `src/fxbt/oanda/secrets.py` (read, unchanged this round). README.md:65 says `OANDA_ACCOUNT_ID` is "optional; picks which account's instrument list is used for the pipLocation lookup -- the lookup works without it, using the first account on the token" — matches `_lookup_instrument_info`'s "first account on the token" fallback in `src/fxbt/oanda/fetcher.py` (read, unchanged this round). |
| 6 | m1: `--help` Python-version note | **PASS**. README.md:180 states the captured `--help` layout is at the default terminal width and varies by Python version. |

## Full-suite result

```
$ pytest -q
1403 passed in 31.79s
$ pytest -q -m "not perf"
1396 passed, 7 deselected in 28.62s
```

Matches `TEST_HANDOFF.md`'s claimed counts exactly, on this card's exact
head `102a52a2eb948c04b1b933c70b6a1e5e25724a05`.

```
$ ruff check .
All checks passed!
$ ruff format --check .
93 files already formatted
```

## Scope

```
$ git diff --stat origin/main...HEAD -- src docs/PLAN.md SPEC.md pyproject.toml .github scripts
(empty)
```

Only `README.md`, `docs/tasks/t_acd86691/{OWNER_GUIDE,TEST_HANDOFF,TEST_REPORT}.md`,
`docs/tasks/t_d60b83f3/*`, the two demo configs and the two test files
changed, same scope as T20 and its correction rounds.

## CI

`gh pr checks 22` on exact head `102a52a2eb948c04b1b933c70b6a1e5e25724a05`
(run 46550860105):

```
ci            pass   2s
lint          pass   26s
test (3.11)   pass   52s
test (3.13)   pass   46s
```

All four checks green on the exact commit under review.

## Offline-only confirmation (R3)

No real OANDA request was made anywhere in this round's verification.
Every command exercised above uses `--synthetic` or `synthetic_demo.yaml`
(`data.source: synthetic`). `oanda_demo.yaml` was read but not run
against the real API (same as every prior round — AC11 stays owner-run,
untested in this repo). No `.env` file or real token was created or used
in this sandbox.

## §6 traceability table (R3: SPEC AC1-11 plus the owner volume addition)

Each row's evidence is either a `path::name` I ran myself this round, or
a command I ran myself this round (see "Commands run" above for exact
invocations). AC11 is owner-run and correctly unverified.

| SPEC AC | Status | Evidence |
|---|---|---|
| 1 — `pip install -e .` on 3.11+, README setup/token/5-min quickstart works as written, in order, in one directory | **Verified** (R1+R2 fixed this round's blockers). Ran in `.venv` with `[dev]` extra: `pytest -q` → 1403 passed, `ruff check .`/`ruff format --check .` clean. README §1 + marked quickstart, in one directory, in order (test case 1 above): all 4 commands exit 0, output byte-identical to README. `env -i PATH=/usr/bin:/bin fxbt --help` → rc 127, confirming R2's activation instruction is necessary. No Python 3.11 interpreter is present in this sandbox (only 3.13.18); verified on 3.13 only, same limitation as every prior round on this repo. |
| 2 — `fetch`: pagination, retry, cache reuse, mocked HTTP | **Verified offline only** | `tests/oanda/test_fetcher.py::test_pagination_over_12345_candles_gives_3_pages`, `::test_retries_happen_inside_pagination_on_a_503`, `::test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests`; `tests/oanda/test_client.py::test_429_honors_retry_after_then_succeeds` — all pass in the full-suite run above. |
| 3 — live host rejected; token never in logs/output/files | **Verified** (offline canary) | `tests/oanda/test_client.py::test_live_hosts_are_refused_with_the_clear_message`; the canary scans `tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2` and `tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files` (test case 4 above, ran individually, 3 passed). |
| 4 — new algorithm in ≤~20 lines in `algos/`, plus a tutorial | **Verified** | `tests/test_tutorial.py::test_algo_block_is_at_most_20_non_blank_lines`, `::test_list_algos_finds_the_tutorial_algorithm`, `::test_run_executes_the_tutorial_config` — pass in the full-suite run. Not touched this round. |
| 5 — `fxbt run` ≥2 instr × 2 gran × 1 algo → per-run reports + summary | **Verified** (synthetic, ran myself this round in `/tmp/t20r1_walkthrough`: 12 runs, `batch.json`/`summary.csv`/`summary.json`/`summary.html` all present). OANDA source **verified offline only** (mocked cache): `tests/e2e/test_run_batch.py::test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json`. |
| 6 — accounting on hand-computed cases | **Verified** | `tests/test_engine.py`, `tests/test_stats.py` — pass in the full-suite run. Not touched this round. |
| 7 — offline HTML with cumulative pips + stats; CSV = JSON | **Verified** | `tests/report/test_run_report.py`; `tests/e2e/test_run_batch.py::test_summary_html_is_self_contained_and_links_every_report`. Spot-checked `reports/synthetic_demo/summary.html` from my own run: no `http(s)` links, self-contained. |
| 8 — 1M synthetic candles < 5s, recorded | **Verified** (Docker sandbox, aarch64) | `tests/perf/test_benchmark.py` (excluded by `-m "not perf"`, included and passing in the plain `pytest -q` run above); `docs/BENCHMARK.md`. No native-macOS row (pre-existing gap, out of this card's scope). |
| 9 — 3 examples E2E on synthetic data in CI, non-empty reports | **Verified** (citation corrected this round, m8) | `tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run` (sma_cross), `tests/examples/test_rsi_reversion.py`, `tests/examples/test_donchian_atr.py` — all pass. All 12 of my own quickstart runs had ≥1 trade and a non-empty `report.html`. |
| 10 — CI runs tests + lint on every PR | **Verified** | `.github/workflows/ci.yml`; `gh pr checks 22` on exact head 102a52a: `lint`, `test (3.11)`, `test (3.13)`, `ci` all pass (see "CI" above). |
| 11 — owner smoke-test script with a demo token (not in CI) | **Owner-run, not verified here.** | `scripts/smoke_test.py` has offline-only coverage in `tests/test_smoke_script.py` (mocked transport). Nothing in this round, or any prior round, has run against the real OANDA API. This remains the owner's responsibility. |
| Owner addition: an example uses volume | **Verified** | `tests/examples/test_donchian_atr.py` (high/low-volume breakout tests, volume_factor knob) — pass in the full-suite run. Not touched this round. |

## Issues found

None. All six handoff test cases pass; both mutant guards (R1's doc-order
collision and the pre-existing missing-marker/failing-run guards) are
real, reproducible checks, independently confirmed by hand outside
pytest. No new test files were added this round — the developer's
`tests/test_readme_quickstart.py` changes from correction round 1 already
cover every item in TEST_HANDOFF.md with real, mutant-resistant
assertions (verified by hand-reverting the fix and watching the test
fail with the exact documented error, case 2 above); duplicating them in
a second file would add no signal. This report (`TEST_REPORT.md`) is the
only new/changed file added by this tester run, which is the R3
deliverable this card asked for.

## Notes on the handoff

`TEST_HANDOFF.md` was accurate and reproducible end to end. One thing
worth flagging for round 2+ going forward (not a defect, just a
limitation already disclosed by the handoff itself): this sandbox has no
Python 3.11/3.12 interpreter, so AC1's "on Python 3.11+" is verified only
on 3.13.18 here, consistent with every prior round's own disclosure of
the same limitation.

## Verdict

**Approve.** Every required change (R1, R2) and fold-in (m1, m2, m3, m8)
is implemented exactly as the architect specified and independently
re-verified by running the commands myself, not by trusting the
handoff's narrative. R3 (this table) is delivered in this file. Full
suite 1403 passed, lint clean, scope clean, CI green on the exact head
under review.
