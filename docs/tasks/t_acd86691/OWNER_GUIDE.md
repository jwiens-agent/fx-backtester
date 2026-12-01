# Owner guide — T20: README quickstart and final traceability

## What changed and why

The README was a T1-era skeleton ("not implemented yet", "Project
scaffolding only"). Now that `fetch`, `run`, `list-algos` and all three
example algorithms exist (T1–T19), T20 replaces the whole file with the
real thing: setup, how to get an OANDA demo token and the safety notes,
a 5-minute quickstart (synthetic first, then a real fetch+run), a CLI
reference taken verbatim from `--help`, the report directory layout, and
links to the tutorial/benchmark/smoke-test docs. It also adds two
ready-made demo configs (`examples/configs/{synthetic_demo,oanda_demo}.yaml`,
each 3 algorithms × 2 instruments × 2 granularities = 12 runs) and two new
test files that hold the README and the public Python API to the same
standard every other doc/test in this repo is held to: real output,
nothing invented.

This is a **docs + tests only** change. No file under `src/fxbt/` was
touched; `docs/PLAN.md` and `SPEC.md` are unchanged.

**Round 1 correction (card t_d60b83f3, PR #22):** the marked quickstart's
`--out` collided with README §1's `reports/` subdirectories when the
README is followed in order (R1); bare `fxbt` in the quickstart commands
would exit 127 before the venv is activated (R2); and the round-1 tester
report had to add the filled-in §6 table (R3). This file's traceability
table below, and `docs/tasks/t_d60b83f3/OWNER_GUIDE.md`, reflect those
fixes.

## How to run it on the Mac

```bash
cd fx-backtester   # this repo, on the feat/t20-readme branch
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # Windows: .venv\Scripts\activate
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check`/`ruff format --check` print nothing but
"All checks passed!"/no reformat diffs, and `pytest -q` prints
`1403 passed` (no failures, no skips, no `perf` deselection needed —
`-q` alone runs everything including the `perf`-marked benchmark test).

## Step-by-step manual checks

1. **The README's marked quickstart command, run by hand.** From the repo
   root, after the dev install above:

   ```bash
   .venv/bin/fxbt run examples/configs/synthetic_demo.yaml --out /tmp/t20-check
   ```

   (The README itself uses `--out reports/synthetic_demo`, its own
   directory distinct from the three per-algorithm `--out` dirs used just
   above it in §1 — `reports/sma_cross`, `reports/rsi_reversion`,
   `reports/donchian_atr` — so the quickstart still works when run right
   after §1, in one directory, in document order.)

   Expected: prints `/tmp/t20-check` then a 12-row table (`RUN_ID STATUS
   TRADES TOTAL_PIPS ERROR`), every row `STATUS=ok`, exit code `0`
   (`echo $?`). The table should match the one in README.md's
   `<!-- readme:quickstart -->` block exactly (same run IDs, trade counts
   and pips — this is seeded synthetic data, fully deterministic).
   `ls /tmp/t20-check` should show `batch.json`, `summary.csv`,
   `summary.json`, `summary.html` and a `runs/` directory with exactly 12
   subdirectories, each containing `run.json`, `trades.csv`,
   `equity.csv`, `report.html`.

2. **`fxbt --help` / `fxbt fetch --help` / `fxbt run --help` /
   `fxbt list-algos --help`.** Run each by hand and diff by eye against
   the `<details>` blocks in README.md's "CLI reference" section — they
   should be character-for-character identical (this is the real
   `--help` text, not paraphrased).

3. **Open a report in a browser.** `open /tmp/t20-check/runs/000-sma_cross-EUR_USD-H1-20240101-20240301/report.html`
   (or double-click it in Finder). Expected: a self-contained page (no
   network requests when opened via `file://`, DevTools Network tab
   stays empty) with a stats table and an inline SVG step chart of
   cumulative pips. `open /tmp/t20-check/summary.html` similarly — a
   sortable 12-row table; click a column header to confirm sorting
   works, and click a run's `report.html` link to confirm it opens the
   matching run.

4. **The fresh-venv, no-dev-extras check (what the tester must repeat).**
   In a brand-new empty directory, with a brand-new venv (not the repo's
   `.venv`):

   ```bash
   python3 -m venv /tmp/fxbt-owner-check
   /tmp/fxbt-owner-check/bin/pip install -e /path/to/fx-backtester
   ```

   (no `[dev]` — this installs `numpy`/`httpx`/`PyYAML` and the `fxbt`
   console script only, no `pytest`/`ruff`). Then, from a directory that
   has a copy of `examples/configs/`:

   ```bash
   /tmp/fxbt-owner-check/bin/fxbt run examples/configs/synthetic_demo.yaml --out reports
   ```

   Expected: identical 12-row `ok` table and exit 0, exactly as in step 1
   — confirming the README's claim that the dev extra is not required to
   run the quickstart. I ran exactly this (`/root/fresh_check` in the
   sandbox, since `/tmp` here is a `noexec` mount) and it matched
   byte-for-byte.

5. **The two new test files, individually.**

   ```bash
   .venv/bin/pytest tests/test_readme_quickstart.py tests/test_public_api.py -v
   ```

   Expected: all pass (22 tests as of this writing — see
   `docs/tasks/t_acd86691/TEST_HANDOFF.md` for the exact list and what
   each one checks).

6. **A real demo token, if you have one.** This is the one thing I could
   not verify myself — I have never run anything in this repository
   against the real OANDA API. If you have a demo token:

   ```bash
   export OANDA_API_TOKEN=<your token>
   .venv/bin/python scripts/smoke_test.py
   ```

   Expected per `scripts/smoke_test.py`'s own design (T19): prints
   `token: set (N chars)` (never the token itself), fetches real candles,
   runs `sma_cross` twice (the second time against a transport that
   fails on any request, printing `cache check: 0 request(s) made`), and
   prints both runs' report paths and stats. This exercises AC11, which
   this task does not and cannot verify on its own.

## Files worth reading, in order

1. **`README.md`** — the whole deliverable. Read top to bottom; the
   `<!-- readme:quickstart -->`/`<!-- /readme:quickstart -->` marked
   block is the one piece of it mechanically checked by a test (see
   below); everything else is accurate prose checked by hand against the
   real CLI output while writing it.
2. **`examples/configs/synthetic_demo.yaml`** — the config the marked
   quickstart block runs: 3 algorithms × 2 instruments (`EUR_USD`,
   `USD_JPY`) × 2 granularities (`H1`, `M15`) × 1 range = 12 runs,
   `data.source: synthetic` (no token, no network, no cache needed).
3. **`examples/configs/oanda_demo.yaml`** — the same shape against real
   OANDA data; its header comment spells out exactly what it needs (a
   token, and either a pre-filled cache or network access) and that it
   has never actually been run here.
4. **`tests/test_readme_quickstart.py`** — extracts the marked block from
   `README.md`, runs its documented `fxbt run ...` command through
   `subprocess` in a tmp dir (with `examples/configs/` copied in), and
   checks the 12 run directories, the 4 summary files, and exit code 0.
   Also checks both demo configs load (`fxbt.load_config`) and plan
   (`fxbt.batch.plan`) to exactly 12 runs each, and that
   `synthetic_demo.yaml`/`oanda_demo.yaml` really have `data.source`
   `synthetic`/`oanda` respectively.
5. **`tests/test_public_api.py`** — every name in `docs/PLAN.md` §3.9
   (`fxbt.Candles`, ..., `fxbt.assert_no_lookahead`, 17 names) resolves
   to a real class/function (not faked), `fxbt.indicators` is a real
   module with the expected functions on it, a tiny real round trip
   (`synthetic_candles` → `compute_signals` → `backtest_signals` →
   `compute_stats`/`equity_curve` → `assert_no_lookahead`) actually
   works end to end, and an autouse fixture restores `fxbt.__dict__`
   after every test in this file so its own real-attribute-access
   caching (`fxbt.__getattr__` caches into `fxbt.__dict__`) never leaks
   into `tests/test_public_api_lazy.py`'s monkeypatch-based tests (that
   file tests the *mechanism*; this one tests the *result*; running
   alphabetically before it, uncorrected, would have broken it — this
   was caught and fixed in this same task before handoff, not left for
   the tester to find).

## Traceability table (SPEC.md acceptance criteria, filled in)

This is the §6 table from `docs/PLAN.md`, filled in with concrete
evidence as of this task's final head. **I verified everything marked
"developer-verified" myself, directly, while doing this work** (commands
actually run, test files actually executed — nothing in this table is
invented). Everything marked "prior task" is carried over from earlier
accepted work, which I did not re-derive from scratch but did re-run the
full test suite against (1401 passed, including all of it) as part of
this task. **AC11 is owner-run and explicitly NOT verified here or by
any test in this repo** — see the note under it.

| SPEC AC | Status | Evidence |
|---|---|---|
| **1** — `pip install -e .` on 3.11+; README setup/token/5-min quickstart | **developer-verified (this task, corrected in round 1)** | Fresh venv, no dev extras, `pip install -e .` then `fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo` — 12/12 `ok`, exit 0, byte-identical to the README (run in `/root/fresh_check` in this sandbox since `/tmp` here is `noexec`). `tests/test_readme_quickstart.py::test_readme_quickstart_command_produces_12_runs_and_summary_exit_0`, `::test_readme_quickstart_output_matches_doc_summary_table` and the round-1 doc-order regression test `::test_section1_then_quickstart_run_in_document_order` (README §1's three commands followed by the marked quickstart, in one directory, in document order) run the same commands from the dev venv in CI/offline. CI install step installs with `[dev]` on 3.11 and 3.13 (prior task, T1); this task's fresh-venv check additionally confirms the *undecorated* `pip install -e .` the README documents. Round 1 also added `source .venv/bin/activate` to Setup, since the quickstart's bare `fxbt` otherwise exits 127 (`command not found`). |
| **2** — `fxbt fetch` pagination/retry/cache reuse, mocked HTTP | prior task (T10, T11, T12) | `tests/oanda/test_fetcher.py`, `tests/cli/test_fetch_cli.py` (MockTransport pagination, retry, zero-request cache reuse). Not re-derived in this task; re-run as part of the full suite (1401 passed). |
| **3** — live host rejected; token never in logs/output/files | prior task (T10, T12, T15) + **developer-verified (this task, scope check only)** | `tests/oanda/test_client.py` (host guard, canary-token redaction); end-to-end canary scans `tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2` and `tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files` (round 1, m8: these were under-cited before). This task's own new files (`README.md`, the two demo configs, the two new test files) were scanned by eye for the canary pattern and for any real-looking token — none present; `tests/test_repo_hygiene.py` (prior task) covers the whole tracked tree including these new files and passes. |
| **4** — new algorithm ≤~20 lines in `algos/`, tutorial | prior task (T13, T18) | `tests/test_tutorial.py` (extracts and runs the tutorial's own ≤20-line example). Unchanged by this task; `docs/TUTORIAL.md` was read but not edited. |
| **5** — `fxbt run` on ≥2×2×1 → per-run reports + summary | prior task (T14, T15) + **developer-verified (this task)** | `tests/e2e/test_run_batch.py` (prior task, OANDA-source E2E with a pre-filled mocked cache). This task additionally ran the synthetic 2×2×3=12-run demo config by hand multiple times (dev venv, fresh venv, and inside `tests/test_readme_quickstart.py`) and inspected every one of the 12 run directories' 4 files plus the 4 batch-level summary files for presence and structure. |
| **6** — accounting correct on hand-computed cases | prior task (T4, T5) | `tests/test_engine.py`, `tests/test_stats.py` (the §3.5/§3.6 hand-computed tables). Unchanged by this task. |
| **7** — offline HTML + stats; CSV/JSON match | prior task (T9, T15) + **developer-verified (this task, spot check)** | `tests/report/test_run_report.py` (prior task). This task opened `report.html` and `summary.html` from the 12-run demo batch, confirmed no `http(s)://` references and a visible chart/table (visual spot check, not a new automated test — the automated check is the prior task's). |
| **8** — 1M synthetic candles < 5s, recorded | prior task (T8) | `tests/perf/test_benchmark.py` + `docs/BENCHMARK.md` (two recorded rows, both well under budget: 0.0232s and 0.0506s total). Unchanged by this task; re-ran as part of the full suite (included in the 1401). |
| **9** — 3 examples E2E on synthetic data in CI, non-empty reports | prior task (T15, T16, T17) + **developer-verified (this task)** | `tests/examples/test_{sma_cross,rsi_reversion,donchian_atr}.py` (prior task, per-example E2E), plus the sma_cross-specific batch E2E `tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run` (round 1, m8: corrected the citation, which previously pointed at `tests/examples/test_sma_cross.py`, a file with no `run_batch`/report test). This task ran all three individually via the flags form (README §1) and together via the 12-run demo config — every one of the 12 runs has ≥1 trade (`total_pips` nonzero in every row of the real output above) and a non-empty `report.html`/`trades.csv`. |
| **10** — CI runs tests + lint on every PR | prior task (T1) + **developer-verified (this task, re-confirmed)** | `.github/workflows/ci.yml` (prior task, unchanged). This PR's own CI run (see below) confirms `lint`, `test (3.11)`, `test (3.13)`, `ci` all green on this task's exact head. |
| **11** — owner smoke-test script with a demo token, not in CI | prior task (T19) code; **NOT verified here or by CI, by design** | `tests/test_smoke_script.py` (prior task) covers `scripts/smoke_test.py`'s logic fully offline with the canary token and a mocked transport — that is the *only* automated coverage this acceptance criterion has or can have, since it is explicitly "owner runs it with their own real token, not run in CI." **Nothing in this repository — not this task, not any prior task, not CI — has ever actually made a request to the real OANDA API.** Running `scripts/smoke_test.py` with a real `OANDA_API_TOKEN` is the owner's own step; see "Step-by-step manual checks" §6 above. |
| **Owner addition** — an example uses volume | prior task (T17) | `tests/examples/test_donchian_atr.py` (volume-confirmation tests: same OHLC, different volume ⇒ different signal). Unchanged by this task. |

### A note on what "developer-verified" means above

Every row I marked developer-verified corresponds to a command I
actually ran during this task and saw the real output of (all captured
in this PR's description and in `README.md` itself — the exact pips,
trade counts and `--help` text in the README are pasted from real runs,
not written from memory or inference). Rows marked "prior task" are
carried over from earlier accepted PRs; I re-ran the *entire* suite
(1401 tests) as part of this task and it passed, but I did not
independently re-derive each of those prior ACs' evidence from scratch —
that was this task's predecessors' job, already reviewed and accepted.
The tester is expected to independently reproduce this table's row for
AC1/AC5/AC9/AC10 at minimum, since those are the ones this task's own
new tests and new fresh-venv check most directly exercise.

## Known limits, and anything not tested

- **AC11 (real OANDA) is categorically not tested anywhere in this repo.**
  This is by design (see the SPEC and the table above), not an oversight,
  but it is worth repeating plainly: no fetch, no run, no smoke test has
  ever hit `api-fxpractice.oanda.com` from this codebase. The owner is
  the only one who can close that loop, with their own token.
- `examples/configs/oanda_demo.yaml` is provided but has never been run,
  for the same reason — its header comment says so.
- The README's "real fetch + run" section (quickstart step 2) documents
  the commands but is not run by any test — it cannot be, without a real
  token. Only its *shape* (same flags as the verified synthetic command,
  minus `--synthetic`) was checked for internal consistency, not its
  actual behavior against OANDA.
- `report.html`/`summary.html` visual checks (AC7) in this task were a
  by-eye spot check during manual verification, not a new automated
  assertion — the automated HTML-structure checks are the prior task's
  (`tests/report/test_run_report.py`), unchanged here.
- Carried-over, previously recorded limitations (not re-investigated by
  this task, listed here only for completeness per the architect's
  request for a consolidated view): T15's open follow-ups around worker
  crashes and non-`ValueError`/`TypeError` constructor exceptions; T16's
  exit-tie behavior on grid-rounded prices; `--out` is checked before
  parameter validation (documented in this README's "Important notes");
  `list-algos` shows a required (no-default) parameter as `=None`.
