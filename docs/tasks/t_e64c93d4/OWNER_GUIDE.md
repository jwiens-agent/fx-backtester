# OWNER_GUIDE — T13: algorithm discovery and `fxbt list-algos`

## What changed and why

Before this change, `fxbt list-algos` just printed "not implemented yet"
and exited. Now it actually finds every available trading algorithm —
the three built-in examples (`sma_cross` so far; `rsi_reversion` and
`donchian_atr` arrive in later tasks) plus anything you drop into your
own `algos/` folder — and prints a table of their names, where they came
from, their parameters and defaults, and the first line of their
docstring. This is the feature that makes "write your own ~20-line
algorithm and run it" (SPEC requirement 4) actually discoverable: the
tool has to find your file before it can run it.

Two new files do the work:

- `src/fxbt/discovery.py` — the library logic (no CLI concerns): scan
  built-ins, scan a user folder, validate names, catch a broken file
  without losing the rest, and re-load one algorithm by name for the
  worker processes that will run it in parallel later (T14/T15).
- `src/fxbt/commands/list_algos.py` — the thin CLI wrapper around it.

## How to run it on the Mac

```
cd /path/to/fx-backtester   # on this branch: feat/t13-discovery
python3 -m venv .venv
.venv/bin/pip install --editable ".[dev]"
.venv/bin/fxbt list-algos
```

Expected output:

```
NAME       SOURCE   PARAMS            DOC
sma_cross  builtin  fast=10, slow=30  Long on a fast/slow SMA golden cross, short on a death cross.
```

## Step-by-step manual checks

1. **Built-in only, no `algos/` folder.**
   ```
   .venv/bin/fxbt list-algos
   ```
   Expected: the one-line table above, exit code `0` (`echo $?`).

2. **A folder that does not exist is fine.**
   ```
   .venv/bin/fxbt list-algos --algos-dir does_not_exist
   ```
   Expected: identical output to step 1 — a missing user folder is not
   an error.

3. **Your own algorithm appears.** Make a tiny file:
   ```
   mkdir -p /tmp/myalgos
   cat > /tmp/myalgos/buy_and_hold.py <<'PY'
   from fxbt.signals import Signals

   class BuyAndHold:
       """Always long, never exits."""

       def signals(self, candles):
           import numpy as np
           action = np.zeros(len(candles), dtype=np.int8)
           action[0] = Signals.LONG
           return Signals(action)
   PY
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos
   ```
   Expected: a second row, `buy_and_hold`, source
   `/tmp/myalgos/buy_and_hold.py`, params `-` (none), doc "Always long,
   never exits.". Exit code `0`.

4. **A broken file does not hide everything else.**
   ```
   echo "def not valid python(" > /tmp/myalgos/broken.py
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos
   echo "exit code: $?"
   ```
   Expected: `sma_cross` and `buy_and_hold` both still print to stdout; a
   line on stderr naming `/tmp/myalgos/broken.py` and the syntax error;
   exit code `1`.
   ```
   rm /tmp/myalgos/broken.py
   ```

5. **Reusing a built-in's name is rejected.**
   ```
   cat > /tmp/myalgos/dup.py <<'PY'
   class Dup:
       name = "sma_cross"
       def signals(self, candles): pass
   PY
   .venv/bin/fxbt list-algos --algos-dir /tmp/myalgos
   echo "exit code: $?"
   rm /tmp/myalgos/dup.py
   ```
   Expected: nothing on stdout, a message on stderr naming `sma_cross`,
   `builtin`, and `/tmp/myalgos/dup.py`, exit code `2`.

6. **`--help` works on the subcommand itself.**
   ```
   .venv/bin/fxbt list-algos --help
   ```
   Expected: usage text mentioning `--algos-dir`, exit code `0`.

## Files worth reading, in order

1. `src/fxbt/discovery.py` — start with the module docstring, then
   `discover()` at the bottom third of the file (it is the entry point;
   everything above it is a helper). `_register_classes` is where the
   duplicate-name rule lives; `_import_user_file` is where a user's file
   actually gets executed (deliberately, by path, under a random private
   module name — see its docstring for why).
2. `src/fxbt/commands/list_algos.py` — short; `main()` at the bottom ties
   argument parsing to `discover()` and formats the table.
3. `tests/test_discovery.py` — each test's docstring/name says exactly
   which PLAN.md acceptance line it covers.
4. `tests/cli/test_list_algos_cli.py` — the same, one level up (through
   the CLI's `main()` instead of calling `discover()` directly).
5. `tests/test_smoke.py` and `tests/test_t1_tester_handoff.py` — tiny
   edits: the two assertions from T1 that said "`list-algos` is still a
   stub" were updated to match reality, the same way T12 updated the
   equivalent `fetch` assertions.

## Known limits / not tested

- Only one built-in (`sma_cross`) exists today; `rsi_reversion` (T16) and
  `donchian_atr` (T17) are not implemented yet, so the table has one row
  until those land. The discovery logic itself does not care how many
  built-ins there are — it already works the same way it will once they
  exist (verified by the "classes imported but not defined" test, which
  proves the module-identity check works correctly, the same mechanism
  that will separate three built-ins from each other).
- `fxbt list-algos` does not yet wire into `fxbt run`/`config.py` — that
  is T14/T15. This task only makes the algorithms *findable*;
  `load_by_source` is written for those later tasks' `spawn` worker
  processes to call, and is tested standalone (including inside a real
  `multiprocessing.get_context("spawn")` child and a bare `python -c`
  subprocess), but nothing in the codebase calls it yet except the tests.
- Table formatting is a plain fixed-width text table (no color, no
  wrapping for very long docstrings/paths). This matches the PLAN's
  "prints a table" wording; it does not specify a particular format
  beyond the four columns it names.
- `--algos-dir` pointing at an existing *file* (not a directory) is
  treated as a usage error (exit 2) by the CLI. `discover()` itself (the
  library function) is more lenient and silently treats any non-directory
  path the same as a missing one — this difference is intentional (see
  the TEST_HANDOFF for the reasoning) but worth knowing if you call
  `discover()` directly from other code later.
