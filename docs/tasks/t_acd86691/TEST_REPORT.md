# Test report — T20: README quickstart and final traceability

Reviewer: tester. PR: https://github.com/jwiens-agent/fx-backtester/pull/22
(draft). Branch: `feat/t20-readme`. Verified at developer head
`4c2afa4a5f909e3da218f2c97d91e464508f6f9a` (this report's own commit adds
only this file on top of that head).

Review lens: round 1 (0 prior `changes_requested` on this card) → **Artifact
lens**. I read `README.md`, `tests/test_readme_quickstart.py`,
`tests/test_public_api.py`, both demo configs, `TEST_HANDOFF.md` and
`OWNER_GUIDE.md` cold before comparing against the handoff narrative, then
independently executed every documented command myself (sandbox: Linux
docker, Python 3.13.18, `/tmp` and `/dev/shm` both `noexec`, so the
fresh-venv check was done under `/root`, same accommodation the handoff
made for itself).

## Commands run

```bash
# dev venv, built fresh for this review (not reusing the developer's .venv)
python3 -m venv .venv_test
.venv_test/bin/pip install -e ".[dev]"
.venv_test/bin/ruff check .
.venv_test/bin/ruff format --check .
.venv_test/bin/pytest -q
.venv_test/bin/pytest tests/test_readme_quickstart.py tests/test_public_api.py -v
.venv_test/bin/pytest tests/test_repo_hygiene.py -v
.venv_test/bin/fxbt --help
.venv_test/bin/fxbt fetch --help
.venv_test/bin/fxbt run --help
.venv_test/bin/fxbt list-algos --help

# fresh venv, no dev extras (separate from the repo's own .venv_test)
python3 -m venv /root/fresh_check_t20b
/root/fresh_check_t20b/bin/pip install -e <repo>
/root/fresh_check_t20b/bin/pip list   # confirm no pytest/ruff
mkdir /root/fresh_check_t20b_run && cp -r <repo>/examples .
cd /root/fresh_check_t20b_run
/root/fresh_check_t20b/bin/fxbt run examples/configs/synthetic_demo.yaml --out reports
echo "EXIT: $?"

# README §1 flags-form commands (the three individual example runs), in a
# separate tmp dir
fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -g H1 \
  --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/sma_cross
fxbt run --algo rsi_reversion -i EUR_USD -g H1 --from 2024-01-01 \
  --to 2024-03-01 --synthetic --out reports/rsi_reversion
fxbt run --algo donchian_atr -i EUR_USD -g H1 --from 2024-01-01 \
  --to 2024-03-01 --synthetic --out reports/donchian_atr

git diff --stat origin/main...feat/t20-readme -- src docs/PLAN.md SPEC.md pyproject.toml .github
gh pr checks 22
```

## Test cases and results

| # | Case | Result |
|---|---|---|
| 1 | README's marked `<!-- readme:quickstart -->` command, run verbatim via `subprocess` (`tests/test_readme_quickstart.py::test_readme_quickstart_command_produces_12_runs_and_summary_exit_0`) — 12 run dirs, exit 0, 4 summary files | **PASS**. Also hand-reran outside pytest in a fresh tmp dir; output byte-identical (mod whitespace) to the README table. |
| 2 | Same command's stdout table matches README's table line-for-line (`::test_readme_quickstart_output_matches_doc_summary_table`) | **PASS** |
| 3 | Both demo configs load + plan to 12 runs each (`::test_demo_config_loads_and_plans_to_12_runs[synthetic_demo.yaml]` / `[oanda_demo.yaml]`) | **PASS** |
| 4 | `synthetic_demo.yaml`/`oanda_demo.yaml` really have `data.source` `synthetic`/`oanda` | **PASS** (`::test_synthetic_demo_config_is_actually_synthetic`, `::test_oanda_demo_config_is_actually_oanda`) |
| 5 | Mutant guard: missing `<!-- readme:quickstart -->` marker fails loudly, not silently (`::test_quickstart_mutant_a_missing_marker_fails_loudly`) | **PASS**. Confirmed by inspection the assertion message names the real failure mode ("could not find a fenced code block"), not a vacuous pass. |
| 6 | Mutant guard: a genuinely failing `fxbt run` really returns nonzero, proving the suite's `returncode == 0` style is a real check (`::test_quickstart_mutant_b_a_failing_run_is_caught`) | **PASS** |
| 7 | Quickstart block documents exit code 0 / contains the right config + `--out` (`::test_quickstart_block_documents_a_zero_exit_code`, `::test_quickstart_block_runs_the_demo_config`) | **PASS** |
| 8 | All 17 PLAN §3.9 names resolve on `fxbt`, are present, not `None`, and are a class/callable (`tests/test_public_api.py`, 3 tests) | **PASS** |
| 9 | `fxbt.indicators` is a real module with `sma`/`rsi`/`atr`/`cross_above`/`cross_below` (`::test_indicators_is_a_public_module`) | **PASS** |
| 10 | Real round trip `synthetic_candles → compute_signals → backtest_signals → compute_stats/equity_curve → assert_no_lookahead` with no exception (`::test_candles_signals_backtest_engine_round_trip`) | **PASS** |
| 11 | Identity checks: `pip_size`/`RunConfig`/`load_config`/`fetch`/`run_batch`/`load_candles` alias the real backing functions, not re-implementations (6 tests) | **PASS** |
| 12 | Unknown name still raises `AttributeError` through the lazy mechanism (`::test_unknown_name_still_raises_attribute_error`) | **PASS** |
| 13 | `fxbt.__dict__` restore fixture prevents this file's real-attribute caching from leaking into `tests/test_public_api_lazy.py`'s monkeypatch tests | **PASS** — confirmed by running the full suite (alphabetical order puts `test_public_api.py` before `test_public_api_lazy.py`) with zero failures in either file. |
| 14 | Full suite | **PASS — `1401 passed`**, 0 failed/skipped/errored, matching the handoff's claimed count exactly. |
| 15 | Lint | **PASS** — `ruff check .` → `All checks passed!`; `ruff format --check .` → `93 files already formatted`, no diffs. |
| 16 | `tests/test_repo_hygiene.py` (whole tracked tree, including this task's new files, scanned for `.env` and token-shaped strings) | **PASS**, all 6 tests. |
| 17 | Fresh venv, **no** dev extras: `pip install -e .` installs only `numpy`/`httpx`/`PyYAML`/`anyio`(transitive)/`fxbt` — no `pytest`, no `ruff` | **PASS** — confirmed via `pip list` in a venv I built myself at `/root/fresh_check_t20b`, independent of the developer's own fresh-venv check. |
| 18 | Fresh-venv quickstart: `fxbt run examples/configs/synthetic_demo.yaml --out reports` from that fresh install | **PASS** — identical 12-row `ok` table, exit 0. |
| 19 | README §1 individual example commands (`sma_cross`, `rsi_reversion`, `donchian_atr` via the flags form) match the README's captured output | **PASS** — reran all three myself in a separate tmp dir; output byte-identical to README.md lines 91-104. |
| 20 | CLI reference `<details>` blocks match real `--help` output character-for-character | **PASS** — reran `fxbt --help`, `fxbt fetch --help`, `fxbt run --help`, `fxbt list-algos --help` myself and diffed by eye against README.md; identical, including the `--config` caveat text and all flag descriptions. Not separately automated (correctly documented as a by-hand check in TEST_HANDOFF.md item 7, since `--help` text is argparse-generated and already exercised indirectly by every CLI test). |
| 21 | Scope: no file under `src/fxbt/`, `docs/PLAN.md`, `SPEC.md`, `pyproject.toml` or `.github/` was touched by the developer's commit | **PASS** — `git diff --stat origin/main...feat/t20-readme -- src docs/PLAN.md SPEC.md pyproject.toml .github` is empty. |
| 22 | PR body accuracy | **PASS** — `gh pr view 22` confirms draft state, title, and a body ending `Kanban card: t_acd86691`; the traceability table in the PR body matches `docs/tasks/t_acd86691/OWNER_GUIDE.md` and correctly flags AC11 as owner-run/not verified anywhere in this repo. |

## Acceptance-criteria coverage

Mapping the card's stated T20 Build/Acceptance items (not the full SPEC
AC1-11 table, which is the OWNER_GUIDE's job and is itself one of this
card's deliverables — I independently re-verified its AC1/AC5/AC9/AC10 rows
above):

- README setup/token/safety notes/quickstart/CLI reference/report
  layout/links — **covered**, verified by reading + re-running every
  documented command (cases 17-20).
- `examples/configs/synthetic_demo.yaml` / `oanda_demo.yaml`, 3×2×2 shape —
  **covered** (cases 3, 4, and direct file inspection).
- `tests/test_readme_quickstart.py` extracting and running the marked block
  — **covered** (cases 1, 2, 5-7).
- `tests/test_public_api.py`, all 17 names + `fxbt.indicators` — **covered**
  (cases 8-13).
- OWNER_GUIDE traceability table — **covered** (case 22; contents spot-
  checked against SPEC.md's AC list, all 11 ACs + the owner-volume addition
  present, AC11 correctly flagged as owner-run and never tested anywhere in
  this repo — no overclaim found).
- Fresh-venv check — **covered** (cases 17-18, run independently of the
  developer's own check in a separate venv/directory).
- "Only edit docs/tests" scope constraint — **covered** (case 21).

No acceptance criterion in the card body was left uncovered.

## Full-suite result

```
.venv_test/bin/pytest -q
...
1401 passed in 26.17s
```

Matches the handoff's claimed `1401 passed` exactly, on the developer's
head `4c2afa4a5f909e3da218f2c97d91e464508f6f9a`.

## CI

`gh pr checks 22` on exact head `4c2afa4a5f909e3da218f2c97d91e464508f6f9a`:

```
ci            pass   2s
lint          pass   17s
test (3.11)   pass   44s
test (3.13)   pass   48s
```

All four checks green on the exact commit under review.

## Issues found

None. No test needed to be added or corrected; the developer's own mutant
guards (missing-marker, failing-run) are real checks, not vacuous ones, and
I independently exercised every documented command rather than trusting
the handoff's pasted output.

## Notes on the handoff

The handoff (`TEST_HANDOFF.md`) was accurate and reproducible end to end,
including correctly anticipating this sandbox's `/tmp` `noexec` mount and
giving a working alternative. Nothing in it was unclear or wrong.

## Verdict

**Approve.** This report adds no test files (the developer's own
`tests/test_readme_quickstart.py` and `tests/test_public_api.py` already
cover every acceptance criterion with real, mutant-resistant assertions,
and duplicating them would add no signal) — only this `TEST_REPORT.md`.
Pushed on top of the developer's exact head; see CI re-confirmation in the
PR after this push.
