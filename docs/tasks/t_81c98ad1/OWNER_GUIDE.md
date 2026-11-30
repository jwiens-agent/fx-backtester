# OWNER_GUIDE — T14 correction round 2 (card t_81c98ad1)

## What changed and why

The architect reviewed correction round 1 (card t_f330b5e5 / commit
`4e42c59`) and sent it back for two blocking gaps (F1, F2), both inside
`src/fxbt/config.py`:

- **F2 (the real bug):** round 1 wrapped most config-parsing failures
  as a clean `ConfigError`, but it missed `ValueError`/`TypeError`/
  `RecursionError` raised *while* PyYAML or the `json` module are still
  parsing a value — before this module's own validation ever runs.
  Concretely: a YAML tag like `!!int abc`, an explicit `!!timestamp
  2024-02-30`, a 5000-digit number in YAML or JSON, deeply nested JSON,
  and (worst of all) `--param fast=2024-02-30` from the command line
  all used to crash with a raw Python traceback instead of a
  `ConfigError`. `load_config`'s YAML and JSON branches, and
  `_parse_cli_param`, now catch `(ValueError, TypeError,
  RecursionError)` right after the existing `yaml.YAMLError`/
  `json.JSONDecodeError` clauses and turn them into `ConfigError`.
- **F1 (a test was testing nothing):** the test for "an unquoted YAML
  date like `2024-02-30` becomes a clean `ConfigError`" wrote its file
  with `yaml.safe_dump(...)`, which *quotes* any string shaped like a
  date. A quoted string never reaches PyYAML's timestamp resolver, so
  the test passed even if the `_ConfigLoader` fix from round 1 was
  reverted back to plain `yaml.SafeLoader`. The test now writes the
  YAML text by hand, with the date genuinely unquoted, so it actually
  exercises the fix.
- **`_parse_cli_param` now uses the same loader as files.** Round 1 left
  `_parse_cli_param` on plain `yaml.safe_load`, so a `--param` date
  value (e.g. `--param start=2024-01-05`) came back as a
  `datetime.date` object while the same value in a config file came
  back as the plain string `"2024-01-05"` — a silent mismatch between
  the two equivalent ways of running fxbt (§3.10 says they should be
  the same). `_parse_cli_param` now parses with `yaml.load(raw,
  Loader=_ConfigLoader)`, the exact loader the file form uses, so dates
  stay strings in both forms.
- **`--param` only accepts real YAML scalars.** `--param fast=!!set
  {a}` used to be silently accepted as a Python `set` (and
  `--param fast=!!binary ...` as `bytes`) because the old check only
  rejected `list`/`dict`. The check is now "is it `None`, `bool`,
  `int`, `float` or `str`? if not, reject it" — the exact §3.10 scalar
  list.
- **Decision D1 (architect):** only ISO-8601 dates are supported. A
  couple of old YAML 1.1 date spellings PyYAML used to accept
  (`2024-1-5`, a short UTC offset like `-5`) now fail loudly with a
  field-path `ConfigError` instead of silently parsing. This is
  intentional, not a regression — see `docs/PLAN.md` once T18 documents
  it.

**Correcting an overclaim from round 1's OWNER_GUIDE:** that guide said
every bad `--param` value "now gets rejected with a clear error" or
produces "the clean, friendly 'bad config' error ... everywhere" — that
was not quite true until this round. Before this round's fix,
`--param fast=2024-02-30` still crashed with a raw `ValueError` (F2,
confirmed by the architect's own probe). It is fixed now. Also worth
being precise about: `--param fast=2024-02-30` itself does **not**
raise `ConfigError` even after this fix — `config.py` doesn't validate
the *value* of an arbitrary algorithm parameter (that's deferred to the
algorithm's own validation, a T15 concern); it only validates that the
raw `--param` string parses as a YAML scalar of an accepted type. So
`--param fast=2024-02-30` now succeeds and gives the param value the
plain string `"2024-02-30"`, matching what the same value in a config
file (`params: {fast: 2024-02-30}`) already gave.

Nothing about `plan()`, run IDs, spread resolution, or the `name`
regex changed in this round — those were already correct from round 1
and stay as they are.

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
You should see `1093 passed` at the end (up from `1083 passed` after
round 1 — 10 new tests this round).

## Step-by-step manual checks

1. **A YAML `!!int` tag with a non-numeric value gives a clean error.**
   ```
   python -c "
   from fxbt.config import load_config
   import tempfile, os
   with tempfile.TemporaryDirectory() as d:
       p = os.path.join(d, 'bad.yaml')
       open(p, 'w').write('workers: !!int abc\n')
       load_config(p)
   "
   ```
   Expected: `fxbt.config.ConfigError: <path>: invalid YAML: invalid
   literal for int() with base 10: 'abc'` — not a raw `ValueError`
   traceback.

2. **A 5000-digit number in a config file gives a clean error.**
   ```
   python -c "
   from fxbt.config import load_config
   import tempfile, os
   with tempfile.TemporaryDirectory() as d:
       p = os.path.join(d, 'bad.json')
       open(p, 'w').write('{\"spread_pips\": ' + '9'*5000 + '}')
       load_config(p)
   "
   ```
   Expected: `fxbt.config.ConfigError: <path>: invalid JSON: Exceeds
   the limit (4300 digits) for integer string conversion ...` — not a
   raw `ValueError` traceback.

3. **`--param` rejects a `!!set` value.**
   ```
   python -c "
   from fxbt.config import config_from_args
   from types import SimpleNamespace
   config_from_args(SimpleNamespace(algo='sma_cross', instrument=['EUR_USD'],
       granularity=['H1'], from_='2024-01-01', to='2024-02-01', param=['fast=!!set {a}']))
   "
   ```
   Expected: `fxbt.config.ConfigError: --param 'fast=!!set {a}': value
   must be a scalar, got set` — not a silently-accepted Python `set`.

4. **`--param` keeps a date value as a string, same as the file form.**
   ```
   python -c "
   from fxbt.config import config_from_args
   from types import SimpleNamespace
   cfg = config_from_args(SimpleNamespace(algo='sma_cross', instrument=['EUR_USD'],
       granularity=['H1'], from_='2024-01-01', to='2024-02-01', param=['start=2024-01-05']))
   print(repr(cfg.algorithms[0].params['start']))
   "
   ```
   Expected: `'2024-01-05'` (a plain string), not
   `datetime.date(2024, 1, 5)`.

5. **The literal-unquoted-date test actually exercises the loader (F1
   fix).** Open `tests/test_config.py` and find
   `test_yaml_invalid_calendar_date_is_config_error_with_field_path`.
   It now writes the YAML text as a Python string literal with
   `to: 2024-02-30` left bare (no `yaml.safe_dump`). You can confirm
   this matters by temporarily changing `_ConfigLoader` back to
   `yaml.SafeLoader` in `_parse_cli_param`/`load_config` and re-running
   just this test — it fails instead of passing.

6. **Full suite is green.**
   ```
   pytest -q
   ```
   Expected: `1093 passed`.

## Files worth reading in the diff, in order

1. `src/fxbt/config.py` — the real fix: two new `except (ValueError,
   TypeError, RecursionError)` clauses in `load_config`'s YAML and JSON
   branches (right after the existing `yaml.YAMLError`/
   `json.JSONDecodeError` clauses), and `_parse_cli_param` rewritten to
   parse with `yaml.load(raw, Loader=_ConfigLoader)`, catch the same
   exception tuple (plus `yaml.YAMLError`), and accept only
   `None | bool | int | float | str`.
2. `tests/test_config.py` — the rewritten (no longer vacuous)
   `test_yaml_invalid_calendar_date_is_config_error_with_field_path`,
   plus nine new tests: one per architect probe (YAML `!!int abc`, YAML
   `!!timestamp 2024-02-30`, a YAML 5000-digit int, a JSON 5000-digit
   int, deeply nested JSON, `--param fast=!!int abc`, a `--param`
   5000-digit int, `--param fast=!!set {a}` rejected) plus two tests
   documenting that date-shaped `--param` values stay plain strings
   (`--param start=2024-01-05` and the not-a-real-date
   `--param fast=2024-02-30`, which succeeds rather than erroring — see
   the overclaim note above).

## Known limits / not tested here

- `config.py` still does not validate the *value* of an arbitrary
  algorithm parameter (only that the raw `--param` scalar type is
  accepted) — e.g. `--param fast=2024-02-30` succeeds and gives the
  string `"2024-02-30"`, exactly like the same value in a config file
  would. Whether `"2024-02-30"` is a sane value for `sma_cross`'s
  `fast` parameter is the algorithm's own concern (T15/T7).
- Decision D1 means two old YAML 1.1 date spellings
  (`2024-1-5 12:00:00`, `2024-01-01 12:00:00 -5`) now fail loudly
  instead of silently parsing. Only ISO-8601 forms are documented as
  supported; this is not covered by a dedicated test in this round
  (it was out of scope — not one of the required R1-R4 items) but is
  a direct, intended consequence of removing the implicit timestamp
  resolver.
- m1 (pinning line/col in the plain `YAMLError` message) and the other
  architect "non-blocking, do not hold up the next round" items (m1,
  m2, n1) are intentionally left out of this round.
- Tested with the project's existing offline test suite only; no
  network calls were made (OANDA is never contacted by these tests).
