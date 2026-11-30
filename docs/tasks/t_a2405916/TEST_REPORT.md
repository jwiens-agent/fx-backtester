# T2 correction round 2 — test report (card t_a2405916)

Verified at exact head `8d59ce94e5ac3a598d43d042019d41ecc452e1e2` on branch
`feat/t2-core-data` (PR #4, base/merge-base `main` unchanged since the prior
round). Verification was done by independent execution against
`docs/tasks/t_a2405916/TEST_HANDOFF.md`, not by re-reading the developer's
summary, plus the architect decision
(comment [7275148444](https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7275148444))
and review report
(comment [7275107494](https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7275107494)).

## Setup

```
cd fx-backtester/.worktrees/t_a2405916
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Succeeded offline from the venv's cache.

## Test cases, by acceptance criterion

| # | Criterion | Command | Result |
|---|---|---|---|
| MJ1 | `c[::-1]`, `c[3:0:-1]` raise; `c[::2]`, `c[2:8]` stay read-only increasing views | `pytest -q tests/test_candles.py -k getitem` | **PASS** — 7 passed |
| MJ2 | Variance-ratio regime test > 1.5 for seeds 0-4; drift_sd=0 mutant fails it | `pytest -q tests/test_synthetic.py -k variance_ratio` | **PASS** — 5 passed |
| m1 | Volume range-checked before int64 cast; `2.0**63` test | `pytest -q tests/test_candles.py -k volume` | **PASS** — 11 passed |
| m2 | isnat after conversion on all paths; datetime64 monotonic check; INT64_MIN test | `pytest -q tests/test_candles.py -k "time or 2d"` | **PASS** — 13 passed |
| m3 | pipLocation range [-10,0]; size 0<size<inf; RecursionError fallback | `pytest -q tests/test_instruments.py -k "pip_location or nested"` | **PASS** — 7 passed |
| m4 | Index/message-pinned tests, JSON-key bad-name test, wick-scale test | `pytest -q tests/test_instruments.py tests/test_synthetic.py -k "json_key or start_price_nan or n_as_bool or median_wick"` | **PASS** — 4 passed |
| m7 | numpy scalars accepted for start_price/n | `pytest -q tests/test_synthetic.py -k numpy` | **PASS** — 2 passed |

All counts match `TEST_HANDOFF.md`'s stated expectations exactly.

## Independent automated tests added

Added `tests/test_t2_round2_tester_verification.py` (9 cases), written
cold against the architect decision table rather than copied from the
developer's own test files, automating the manual probes below:
`test_mj1_full_reverse_slice_raises`,
`test_mj1_bounded_negative_step_slice_raises`,
`test_mj1_positive_step_two_is_still_a_valid_readonly_increasing_view`,
`test_mj1_explicit_bounds_with_step_two_is_a_valid_view_of_length_six`,
`test_mj2_drift_sd_zero_mutant_fails_the_variance_ratio_threshold` (runs
the real `fxbt.synthetic` source against a `drift_sd = 0.0` patched copy
in a subprocess and asserts every seed-0-4 ratio stays under 1.5 — proving
the real variance-ratio test would kill this mutant, independently of the
developer's own TEST_HANDOFF probe),
`test_m1_float_volume_at_int64_boundary_raises_with_index`,
`test_m1_float_volume_just_under_boundary_is_accepted` (a new edge case
not in the developer's suite: `2**63 - 1024` must still be *accepted*,
proving the boundary check isn't accidentally off-by-a-lot),
`test_m3_pip_location_far_out_of_range_falls_back`, and
`test_m3_deeply_nested_json_falls_back_without_recursion_error`.

```
.venv/bin/pytest -q tests/test_t2_round2_tester_verification.py -v
```
**9 passed.**

## Independent manual probes (not just re-running the pytest suite)

I re-derived each claim from first principles against the installed
package, rather than trusting the developer's narrative:

1. **MJ1.** `synthetic_candles(n=10, ...)[::-1]` and `[3:0:-1]` both raise
   `ValueError: Candles slicing requires a positive step (or none), got
   step=-1`. `c[::2]` shares memory with the parent (`np.shares_memory` ==
   `True`), is read-only (`flags.writeable` == `False`), and time is
   strictly increasing. Confirmed directly, matching the handoff.
2. **MJ2 mutant probe.** Copied `src/` to a scratch dir, patched
   `drift_sd = sigma / np.sqrt(_REGIME_LEN)` to `drift_sd = 0.0`, and ran the
   variance-ratio statistic for seeds 0-4 against the mutant with
   `PYTHONPATH` pointed at the mutant copy:
   ```
   0 1.0178566915616873
   1 1.057512492488711
   2 0.9868389110372379
   3 1.0131434117441889
   4 0.9603836332202721
   ```
   All 5 ratios are well under the 1.5 threshold (range 0.96-1.06), matching
   the architect's and developer's claimed range. This confirms
   `test_drift_regime_variance_ratio_exceeds_one_point_five` would fail
   against this mutant — the mutant is killed.
3. **m1 boundary.** Constructing a `Candles` with `volume=[1.0, 2.0**63,
   3.0]` raises `ValueError: volume: value exceeds int64 range at index 1`
   — a platform-independent rejection before any cast, as required.
4. **m3 deeply-nested JSON.** Wrote an `instruments.json` of `"[" * 100000`
   under a scratch `oanda/` cache dir and called `resolve_pip_size`
   directly: returns `(0.0001, 'fallback')`, no `RecursionError` escapes.
5. Read the actual test bodies for m4 (index assertions via
   `match=r"volume.*\b1\b"` / `\b2\b"`, the JSON-key name-validation test,
   the `start_price`/`n` message-specific tests, and the wick-scale ratio
   assertion `6.0 < ratio < 9.0`) and confirmed each one pins exactly what
   the architect decision required, not a weaker proxy.

## Full suite

```
.venv/bin/pytest -q
```
**291 passed**, 0 failed, 0 skipped, no warnings at the developer's head.
Matches `TEST_HANDOFF.md`. After adding this tester's own 9 verification
cases (below), the suite gives **300 passed**.

```
.venv/bin/pytest -q -m "not perf"
```
**285 passed, 6 deselected** at the developer's head. Matches.

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Both clean at the developer's head: "All checks passed!" / "24 files
already formatted". After adding the tester's test file (reformatted once
to satisfy the project's line-length rule): both clean again, "25 files
already formatted".

## Frozen files

```
git diff --stat origin/main -- docs/PLAN.md SPEC.md src/fxbt/__init__.py \
  src/fxbt/cli.py src/fxbt/__main__.py src/fxbt/commands tests/conftest.py \
  pyproject.toml .github README.md
```
Empty — no output. Confirmed unchanged.

Full diff vs `origin/main` at this head touches only docs under
`docs/tasks/{t_5ff5e04e,t_83a8c946,t_a2405916}/*`, `src/fxbt/{candles,
instruments,synthetic,timeutil}.py`, and `tests/*` — 18 files, all additions,
no frozen file among them. Verified with
`git diff --stat origin/main..8d59ce9`.

## CI (exact head)

```
SHA=8d59ce94e5ac3a598d43d042019d41ecc452e1e2
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=$SHA"
```
Workflow run **46398370997** (`CI`), conclusion `success`. Jobs:

| Job | Conclusion |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

All 4 required jobs green on the exact head.

## m5/m6 — docs and PR body refresh

- `docs/tasks/t_83a8c946/OWNER_GUIDE.md` and `TEST_REPORT.md`, and
  `docs/tasks/t_5ff5e04e/OWNER_GUIDE.md`, retain their original historical
  counts (238/266/116) but each now carries an explicit
  "Note (correction round 2, card t_a2405916): ... now 291 passed" pointer
  to the real current numbers, as the architect's instruction to "drop
  overclaims" required for the specific prose claims (continuity
  enforcement, "non-vacuous" coverage) — confirmed by `grep` and direct
  reading. This is an annotation strategy, not a silent rewrite, and it is
  disclosed in `OWNER_GUIDE.md`'s "Files worth reading" section; I consider
  it an acceptable way to "drop overclaims" without destroying the
  historical record of what each round actually verified at the time.
- PR #4 description: `gh pr view 4 --json body` no longer contains "116
  passed", the continuity-enforcement claim, or `_DEFAULT_SIGMA` — all
  three round-0 claims the architect named are gone, and the body's own
  "Current state (after correction round 2)" section states the real
  **291 passed** count and the CI/frozen-file status at this head.

## Acceptance criteria coverage

Every item in the architect decision (MJ1, MJ2, m1, m2, m3, m4, m7, m5/m6)
is mapped to a test case or a direct probe above and independently
verified. No criterion is uncovered.

## Handoff clarity

`TEST_HANDOFF.md` and `OWNER_GUIDE.md` were both accurate: every command ran
exactly as documented, every expected count matched, and the MJ2 mutant
probe reproduced the claimed ratios almost exactly. No corrections needed.

## This tester's commit

Added `tests/test_t2_round2_tester_verification.py` (9 independent cases)
and this report (`docs/tasks/t_a2405916/TEST_REPORT.md`). No application
code was touched.
