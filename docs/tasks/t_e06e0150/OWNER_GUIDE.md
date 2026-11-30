# OWNER_GUIDE — T13 correction round 1 (card t_e06e0150)

## What changed and why

This is a fix-up round, not new functionality: the architect reviewed PR
#13 (T13, algorithm discovery / `fxbt list-algos`) and returned
**CHANGES** with five required items (R1-R5). All five are now done on
top of the same branch (`feat/t13-discovery`); nothing about the user-
facing behavior described in the original OWNER_GUIDE
(`docs/tasks/t_e64c93d4/OWNER_GUIDE.md`) changed, except one bug fix:

- **R1 — a real bug fix.** Before this round, if you wrote a shared
  helper base class in your own `algos/` folder (e.g.
  `class Base(Algorithm): ...` with no `signals`/`on_candle` of its own,
  just common code other algorithms would inherit from), `fxbt list-algos`
  would wrongly list `base` as if it were a runnable algorithm. If you
  then tried to run it, it would blow up with `TypeError: base: algorithm
  has neither a callable signals() nor on_candle() method`. Worse, if two
  of your files each had their own helper `Base` class, discovery would
  report a **duplicate name error and refuse to list anything at all**,
  even your real algorithms. Now, discovery uses the exact same rule the
  backtest engine itself uses to decide "is this really an algorithm":
  only a class with its own `signals()` or its own `on_candle()` (not
  one it merely inherited unchanged from `Algorithm`) counts. Helper base
  classes are now correctly invisible to `list-algos`.
- **R2/R3 — test cleanup, no behavior change.** Two kinds of tests that
  were added last round turned out to be the wrong shape for a permanent
  test suite: one re-checked "did this PR touch a frozen file" on every
  future branch (which would break the day a later task is *supposed* to
  touch README.md), and two others ran a hand-edited *copy* of the source
  text instead of the real module, so they never actually tested the
  product code. Both are now removed; the checks they stood in for are
  recorded as manual steps in `docs/tasks/t_e64c93d4/TEST_REPORT.md`
  instead.
- **R4 — another real bug fix.** If a user's algorithm file called
  `sys.exit(3)` at the top level (accidentally or on purpose), `fxbt
  list-algos` used to exit with that same code `3` and print nothing —
  which breaks the tool's documented contract that it only ever exits 0,
  1, or 2. Now that case is caught and reported the same way any other
  broken file is: the other algorithms still list, and the exit code is
  1. Separately, if a user file raised an exception with no message (e.g.
  `raise RuntimeError()`), the error line used to say nothing after the
  file path; now it shows the exception's type name (`RuntimeError`) so
  there's always something useful on screen.
- **R5 — report refresh.** `docs/tasks/t_e64c93d4/TEST_REPORT.md` now has
  an explicit "no network access, no token, no account ID" confirmation
  line, and the head SHA / test counts are refreshed to this round's
  final commit.

## How to run it on the Mac

```
cd /path/to/fx-backtester   # branch: feat/t13-discovery, this round's head
git fetch origin
git checkout feat/t13-discovery
python3 -m venv .venv
.venv/bin/pip install --editable ".[dev]"
.venv/bin/fxbt list-algos
```

Everything in the original OWNER_GUIDE's "How to run it" / steps 1-6
still works exactly as before (that file is unchanged). The one new
thing worth trying is the R1 fix itself:

## Step-by-step manual checks (new in this round)

1. **A shared helper base class in your own `algos/` folder is no longer
   listed as a fake algorithm.**
   ```
   mkdir -p /tmp/myalgos2
   cat > /tmp/myalgos2/base_and_real.py <<'PY'
   from fxbt import Algorithm

   class Base(Algorithm):
       """Shared helper, not an algorithm by itself."""

   class Real(Base):
       def signals(self, candles):
           import numpy as np
           from fxbt import Signals
           return Signals(np.zeros(len(candles), dtype=np.int8))
   PY
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos2
   ```
   Expected: the table has `real` (and `sma_cross`), but **no `base`
   row at all**. Before this round, `base` would have appeared as a
   third row (and would have crashed if you tried to run it).

2. **Two files that each define their own helper `Base` no longer
   collide.**
   ```
   mkdir -p /tmp/myalgos3
   cat > /tmp/myalgos3/one.py <<'PY'
   from fxbt import Algorithm
   class Base(Algorithm):
       pass
   class RealOne(Base):
       def signals(self, candles): pass
   PY
   cat > /tmp/myalgos3/two.py <<'PY'
   from fxbt import Algorithm
   class Base(Algorithm):
       pass
   class RealTwo(Base):
       def signals(self, candles): pass
   PY
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos3
   echo "exit code: $?"
   ```
   Expected: exit code `0`, and the table lists `real_one`, `real_two`
   and `sma_cross` — no duplicate-name error. Before this round, this
   would have exited `2` with a `duplicate algorithm name 'base'` error
   and listed nothing.

3. **A user file that calls `sys.exit()` no longer breaks the exit-code
   contract.**
   ```
   mkdir -p /tmp/myalgos4
   printf 'import sys\nsys.exit(3)\n' > /tmp/myalgos4/exits.py
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos4
   echo "exit code: $?"
   ```
   Expected: `sma_cross` still prints on stdout, a line on stderr naming
   `/tmp/myalgos4/exits.py` and mentioning `sys.exit(3)`, and exit code
   `1` (not `3`). Clean up: `rm -rf /tmp/myalgos2 /tmp/myalgos3 /tmp/myalgos4`.

## Files worth reading, in order

1. `src/fxbt/discovery.py` — `_is_algo_class` (R1: now imports
   `Algorithm` and compares `on_candle` by identity against
   `Algorithm.on_candle`) and the `discover()` loop's `try/except` block
   (R4: the new `except SystemExit` branch and the `str(exc) or
   type(exc).__name__` fallback).
2. `tests/test_discovery.py` — the two new sections near the top,
   labeled "R1" and "R4" in their comment banners, each with the exact
   test names from the architect's decision.
3. `tests/test_t13_tester_handoff.py` — compare against the previous
   round: the frozen-file parametrized test and the two mutation tests
   are simply gone (R2/R3); the module docstring explains why.
4. `docs/tasks/t_e64c93d4/TEST_REPORT.md` — new "Correction round 1
   update" section at the bottom (R5).

## Known limits / not tested

- Same limits as the original OWNER_GUIDE (one built-in algorithm so
  far, `list-algos` doesn't wire into `run` yet, relative source paths,
  no sibling imports in `algos/`) — none of that changed this round.
- The non-blocking follow-ups the architect listed (a `<required>`
  marker for params with no default, hidden dotfiles, empty
  `--algos-dir`, non-ASCII class names, several minor test gaps) were
  explicitly **not** required for this round and are not implemented;
  they are recorded in the architect's decision comment on PR #13 for a
  future round if the owner wants them.
