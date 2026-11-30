# TEST_HANDOFF — T3: signals and algorithm contract (card t_ca97aa12)

Branch: `feat/t3-signals-algorithm`. Base: `main` at `96ca860` (includes T1, T2).

## Setup (exact commands)

```
cd <worktree for feat/t3-signals-algorithm>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` and `ruff format --check` print nothing but
"All checks passed!" / no reformat diff, and `pytest -q` prints
**393 passed** as of the current head (300 pre-existing from T1/T2, 52
from T3's original implementation round, 11 from the tester's
verification round, and 30 added in correction round 1 — see
`docs/tasks/t_5594edf4/TEST_HANDOFF.md` for round 1's additions). At the
time this file was first written (before the tester's and round-1's
commits), the count was 352; it is kept current here rather than frozen
at that number.

This task adds no new runtime dependency and makes no network call.
Nothing here needs a real OANDA token; the whole suite is offline and
deterministic (the T1 `tests/conftest.py` network guard still applies
unchanged).

## What T3 built

- `src/fxbt/signals.py` — `Signals` (action/size arrays, §3.4) and
  `Signals.from_masks(...)`.
- `src/fxbt/algorithm.py` — `Algorithm` (optional base class) and
  `compute_signals(algo, candles)`, which calls `algo.signals(candles)`
  when present, otherwise loops `algo.on_candle(i, candles[: i + 1])`.
- `src/fxbt/testing.py` — `assert_no_lookahead(algo, candles, cuts=None)`.
- No frozen file was touched (`src/fxbt/__init__.py`, `cli.py`,
  `__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`,
  `.github`, `README.md`, `docs/PLAN.md` are all unchanged — confirm
  with `git diff main --stat` and that none of those paths appear).

## Test cases and what they cover

Each item below is `file::test_name` → input → expected result → the
PLAN.md §3.4 / T3 acceptance-list item it proves.

### `tests/test_signals.py`

1. `test_init_with_action_only_defaults_size_to_ones` — `Signals([0,1,2,-1,0])`
   → `size` is all `1.0`, `action.dtype == int8` → "size None -> ones".
2. `test_init_rejects_invalid_action_value` — action `[0,1,3,2]` → `ValueError`
   mentioning `action` and index `2` → action values restricted to
   `{0,1,-1,2}`, error names the index.
3. `test_init_rejects_boolean_action_array` — bool array → `ValueError`
   → strict dtype validation (lesson from T2 reviews: no unchecked casts).
4. `test_init_accepts_integral_float_action` / `test_init_rejects_fractional_float_action`
   — `[0.0,1.0,-1.0,2.0]` accepted, `[0.0,1.5,2.0]` rejected → integral-float
   tolerance without silently truncating a real mistake.
5. `test_init_rejects_zero_size_at_long_entry`, `..._negative_size_at_short_entry`,
   `..._nan_size_at_entry`, `..._inf_size_at_entry` — size must be finite and
   `> 0` **only where an entry fires** → §3.4 "size... must be finite and > 0,
   otherwise ValueError", including the counter-case
   `test_init_rejects_nonzero_size_where_no_entry_is_fine` (size unconstrained
   off-entry, e.g. at CLOSE/NONE).
6. `test_from_masks_entry_beats_exit_on_same_index` /
   `..._short_entry_beats_exit_on_same_index` — long or short entry mask AND
   exit mask both set at the same index → action is the entry, not CLOSE →
   "an entry beats exit on the same index".
7. `test_from_masks_long_and_short_same_index_raises` — both masks set at
   index 1 → `ValueError` naming index 1 → "long_entry & short_entry on the
   same index raises ValueError".
8. `test_from_masks_rejects_bad_n` / `..._rejects_bool_n` /
   `..._accepts_numpy_integer_n` — `n=0` raises, `n=True` raises `TypeError`,
   `n=np.int64(4)` works → defensive `n` validation (mirrors the T2
   `synthetic_candles(n=...)` pattern).

### `tests/test_algorithm.py`

1. `test_duck_typed_vectorized_class_works_without_base_class` — a plain
   class with only `signals()`, no `fxbt.Algorithm` subclassing → works →
   "A duck-typed class without a base class works."
2. `test_on_candle_gives_same_signals_as_equivalent_vectorized_class` — a
   per-candle class that reproduces `_VectorAlgo`'s logic index-by-index →
   identical `action`/`size` arrays → "on_candle form gives the same
   signals as an equivalent vectorized class."
3. `test_on_candle_only_ever_sees_prefix_of_length_i_plus_1` — a probe
   algorithm recording `len(candles)` passed to `on_candle` at every `i` →
   `len == i + 1` for every `i` → "on_candle only ever sees
   `len(candles) == i+1`."
4. `test_wrong_length_signals_raises_naming_the_algorithm` /
   `test_signals_result_must_be_a_signals_instance` /
   `test_algo_without_signals_or_on_candle_raises_type_error` — bad length,
   bad return type, and neither method present → each raises and the
   message names the algorithm (`short_algo`, `bad_algo`, `no_contract`).
5. `test_on_candle_reset_is_called_once_before_each_run` — a stateful algo
   whose `reset()` zeros a counter; run twice → `reset` called exactly
   twice and the counter reflects only the second run → `reset()` hook
   semantics.
6. `test_on_candle_bad_tuple_length_raises` — `on_candle` returns a
   3-tuple → `ValueError` naming the algorithm → defensive input
   validation on the per-candle adapter.

### `tests/test_testing.py`

1. `test_assert_no_lookahead_passes_for_an_honest_algorithm` — a real
   SMA-crossover implementation that only reads `candles[: i+1]` at each
   `i` → passes.
2. `test_assert_no_lookahead_fails_for_a_cheating_algorithm` — an algorithm
   using `np.roll(close, -1)` → `assert_no_lookahead` raises
   `AssertionError` naming `cheater` → the mutant this task must catch per
   plan ("fails for one using `np.roll(close, -1)`").
3. `test_assert_no_lookahead_detects_size_lookahead` — same idea but the
   lookahead is only in the `size` array, not `action` → still caught (this
   is a real failure path a weaker implementation that only compares
   `action` would miss).
4. `test_default_cuts_are_at_25_50_75_percent_and_n_minus_2` — `n=100` →
   cuts `{25, 50, 75, 98}` → matches the plan's stated defaults exactly.
5. `test_on_candle_form_cannot_lookahead_by_construction` — an honest
   `on_candle` algorithm passes `assert_no_lookahead` too (the adapter's
   prefix-view mechanism itself prevents lookahead).

## Full suite

```
.venv/bin/pytest -q
```
Expected: `393 passed` as of the current head (no skips, no xfails, no
warnings as errors); see `docs/tasks/t_5594edf4/TEST_HANDOFF.md` for the
30 tests correction round 1 added on top of the 363 this file originally
described.

## Edge cases / failure paths already covered above

- Invalid action value, wrong dtype (bool/string/non-finite/fractional
  float), wrong shape (2-D) for `action` and for `from_masks` masks.
- Size: scalar broadcast, mismatched length, boolean size, non-finite or
  `<=0` size *only when it matters* (at an entry).
- `from_masks`: both masks set (error), entry-beats-exit precedence, no
  masks given (all NONE), `n` as `bool`/`0`/`np.int64`.
- `compute_signals`: non-`Signals` return, wrong length, neither-method
  class, non-callable `signals`/`on_candle` attributes (e.g. accidentally
  set to `None`), `signals` preferred over `on_candle` when both exist.
- `assert_no_lookahead`: out-of-range cut raises `ValueError`; explicit
  `cuts=` list; lookahead via `action` and via `size` separately.

## What to re-verify independently (don't just trust the numbers above)

- Re-run `pytest -q` yourself and confirm **393 passed**, 0 failed, 0
  errors, 0 skipped (as of correction round 1; see
  `docs/tasks/t_5594edf4/TEST_HANDOFF.md`).
- Mutate `src/fxbt/testing.py`'s `_default_cuts` to drop the `n - 2`
  cut, or comment out the size comparison in `assert_no_lookahead`, and
  confirm `test_assert_no_lookahead_detects_size_lookahead` then fails
  (proves the test is not vacuous).
- Confirm `git diff main --stat` touches only: `src/fxbt/signals.py`,
  `src/fxbt/algorithm.py`, `src/fxbt/testing.py`,
  `tests/test_signals.py`, `tests/test_algorithm.py`,
  `tests/test_testing.py`, and `docs/tasks/t_ca97aa12/*` — nothing under
  `docs/PLAN.md`, `src/fxbt/__init__.py`, `src/fxbt/cli.py`,
  `src/fxbt/commands/`, `tests/conftest.py`, `pyproject.toml`, `.github/`
  or `README.md`.
- Confirm CI is green on the exact PR head commit:
  `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`
  should show `lint`, `test (3.11)`, `test (3.13)` and `ci` all
  `success`.
