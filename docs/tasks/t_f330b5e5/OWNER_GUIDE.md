# OWNER_GUIDE — T14 correction round 1 (card t_f330b5e5)

## What changed and why

The architect reviewed T14 (run config + run planning) and sent it back
for one blocking defect plus a few small, cheap-to-fix items:

- **The real bug:** if your config file is broken — bad YAML syntax, a
  bad date like `2024-02-30`, a non-UTF-8 file, a missing file, a
  directory given by mistake, a 400-digit number, or a bad `--param`
  value — the tool used to crash with a raw Python traceback
  (`FileNotFoundError`, `ValueError`, `OverflowError`, etc.) instead of
  the clean, friendly "bad config" error the rest of the tool promises
  everywhere else. Now every one of those cases produces a `ConfigError`
  that starts with the file path (or the field name) and says what's
  wrong, exactly like a typo in an algorithm name already did before
  this round.
- **`name` safety:** the run's `name` becomes part of a folder name
  later. It's now restricted to safe characters (letters, digits, `.`,
  `_`, `-`) so you can't accidentally create files outside the reports
  folder with something like `../../etc/x`.
- **`--param` values must be simple values:** `--param fast=10` works as
  before; `--param "fast=[1,2]"` (a list) or `--param "fast=a: b"` (a
  map) now gets rejected with a clear error instead of silently being
  accepted as something you probably didn't mean.
- **Synthetic test data gets a deterministic seed:** if you run with
  `--synthetic` and don't pass `--seed`, the tool now always uses `0`
  as the seed (so two runs of the same config always generate the same
  fake price data). Real OANDA data has no seed concept, so that stays
  untouched (`None`).
- **Two extra tests** close small test-coverage gaps the reviewer found:
  a negative spread *inside* a per-instrument mapping (not just a plain
  negative number) is rejected, and the "runs are built in the right
  order" test now checks granularities and date ranges together, not
  just algorithms and instruments.

Nothing about the plan() cartesian-product logic, run IDs, or spread
resolution changed — those were already correct and stay as they are.

## How to run it on the Mac

```
cd ~/hermes-workspace/repos/fx-backtester   # your checkout
git fetch origin
git switch feat/t14-config-plan
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```
You should see `1083 passed` at the end (up from 1053 before this
round).

## Step-by-step manual checks

1. **A missing config file gives a clean error, not a traceback.**
   ```
   python -c "from fxbt.config import load_config; load_config('nope.yaml')"
   ```
   Expected: a `ConfigError` whose message is `nope.yaml: config file not
   found` — not a raw `FileNotFoundError` traceback.

2. **A broken YAML date gives a clear message with the field name.**
   Create a file `bad.yaml`:
   ```
   algorithms: [{name: sma_cross}]
   instruments: [EUR_USD]
   granularities: [H1]
   ranges: [{from: 2024-01-01, to: 2024-02-30}]
   ```
   `2024-02-30` isn't a real date (February has 28/29 days).
   ```
   python -c "from fxbt.config import load_config; load_config('bad.yaml')"
   ```
   Expected: `ConfigError: ranges[0].to: cannot parse '2024-02-30' as a
   UTC date/datetime` — names the field, not a bare `ValueError`.

3. **A dangerous `name` is rejected.**
   ```
   python -c "
   from fxbt.config import config_from_args
   from types import SimpleNamespace
   config_from_args(SimpleNamespace(algo='sma_cross', instrument=['EUR_USD'],
       granularity=['H1'], from_='2024-01-01', to='2024-02-01', name='../../etc/x'))
   "
   ```
   Expected: `ConfigError` starting with `name: must match
   [A-Za-z0-9][A-Za-z0-9._-]{0,63} ...`.

4. **`--param` rejects a list value.**
   ```
   python -c "
   from fxbt.config import config_from_args
   from types import SimpleNamespace
   config_from_args(SimpleNamespace(algo='sma_cross', instrument=['EUR_USD'],
       granularity=['H1'], from_='2024-01-01', to='2024-02-01', param=['fast=[1,2]']))
   "
   ```
   Expected: `ConfigError: --param 'fast=[1,2]': value must be a scalar,
   got list`.

5. **Synthetic data defaults its seed to 0.**
   ```
   python -c "
   from fxbt.config import config_from_args
   from fxbt.batch import plan
   from fxbt.discovery import discover
   from types import SimpleNamespace
   cfg = config_from_args(SimpleNamespace(algo='sma_cross', instrument=['EUR_USD'],
       granularity=['H1'], from_='2024-01-01', to='2024-02-01', synthetic=True))
   specs = plan(cfg, discover())
   print(specs[0].seed)
   "
   ```
   Expected: `0`.

6. **Full suite is green.**
   ```
   pytest -q
   ```
   Expected: `1083 passed`.

## Files worth reading in the diff, in order

1. `src/fxbt/config.py` — the real fix: a `_ConfigLoader` (a
   `yaml.SafeLoader` subclass that leaves dates as plain strings),
   `load_config` now wraps every file-read/parse failure as
   `ConfigError`, `_validate_number` catches `OverflowError`, `name` gets
   a regex check, and `_parse_cli_param` rejects non-scalar `--param`
   values.
2. `src/fxbt/batch.py` — one small change in `plan()`: resolve
   `seed = 0` once per config when the source is `synthetic` and no seed
   was given.
3. `tests/test_config.py` — new tests for every row of the architect's
   malformed-input table, the `name` regex, and the `--param` scalar
   check; the old "safe_load only" test is replaced with one that checks
   the loader class itself since the loading mechanism changed.
4. `tests/test_plan.py` — new tests for the seed default and the
   granularity/range order.

## Known limits / not tested here

- R5 (the TEST_REPORT fix) is the tester's job in this same review
  round, not part of this code change — see `docs/tasks/t_f330b5e5/TEST_HANDOFF.md`.
- The non-blocking items from the reviewer (m3 better error message for
  a broken algorithm file, m4 duplicate-key detection, n1 unhashable
  frozen dataclasses, n2 YAML 1.1 `1e-3` parsed as a string) were left
  out of this round on purpose — the architect marked them optional.
- This was tested with the project's existing offline test suite only;
  no network calls were made (OANDA is never contacted by these tests).
