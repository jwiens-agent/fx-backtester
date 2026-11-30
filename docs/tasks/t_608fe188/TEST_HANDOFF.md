# TEST_HANDOFF: T1 correction round 1 (card t_608fe188)

Branch: `plan/mvp` (pushed from `wt/t_608fe188`). PR: https://github.com/jwiens-agent/fx-backtester/pull/3

This round fixes the 8 required changes from the architect decision
(https://github.com/jwiens-agent/fx-backtester/pull/3#issuecomment-7273187732)
on top of T1. It does not touch `docs/PLAN.md`.

## Setup

```bash
cd /path/to/fx-backtester    # on plan/mvp, at this round's commit
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

All commands below assume that venv and that working directory.

## Full suite

```bash
.venv/bin/pytest -q
```
Expected: `53 passed`, no failures, no warnings about unraisable exceptions.

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Expected: `All checks passed!` and `14 files already formatted` (or similar,
all green, no diffs).

## Test cases (acceptance criteria from the architect decision)

### 1 + 2. `cli.py` `--help` interception and argv forwarding (items 1, 2)

File: `tests/test_cli.py`.

- **Input:** `cli.main(["fetch", "--help"])` with `fxbt.commands.fetch`
  replaced in `sys.modules` by a spy module whose `main` records its argv
  and returns 7.
  **Expected:** the spy's `main` is called with exactly `["--help"]`, and
  `cli.main` returns `7` (the spy's return value), not `0` or `2`.
  **Covers:** `fetch`, `run`, `list-algos`, both `--help` and `-h`
  (`test_help_is_forwarded_to_command_module`, parametrized over all three
  commands and both flags — 6 cases total).
- **Input:** `cli.main(["fetch", "-i", "EUR_USD", "-g", "H1"])` with the
  same kind of spy, rc fixed at 7.
  **Expected:** spy called with exactly `["-i", "EUR_USD", "-g", "H1"]`
  (order preserved, no extra/missing items), return value `7`.
  **Covers:** `test_exact_argv_is_forwarded_and_nonzero_rc_passes_through`.
  Manually verify the mutant it catches: edit `cli.py`'s final line to
  `return module.main([])` (forward empty argv instead of `extra`) and
  re-run `test_exact_argv_is_forwarded_and_nonzero_rc_passes_through` —
  expect it to **fail** (assertion on `spy.calls`). Revert the edit
  afterwards.
- **Input:** `cli.main(["--help"])` / `cli.main(["--version"])`.
  **Expected:** both raise `SystemExit(0)`; `--help`'s stdout lists
  `fetch`, `run`, `list-algos`; `--version`'s stdout is exactly `0.1.0`.
  **Covers:** `test_root_help_still_works`, `test_root_version_still_works`.

### 3. Unknown root option (item 3)

- **Input:** `cli.main(["--bogus"])`.
  **Expected:** raises `SystemExit(2)`; stderr contains `--bogus`.
  **Covers:** `test_unknown_root_option_exits_2_and_names_it` (in-process)
  and `test_unknown_root_option_via_subprocess_names_bogus` (through the
  real `python -m fxbt --bogus` subprocess).
- **Input:** `cli.main([])` (bare, no args).
  **Expected:** returns `2` (no `SystemExit`); stderr contains `usage`
  (lowercased). Unchanged from before this round.
  **Covers:** `test_bare_invocation_unchanged_usage_and_exit_2`.
- **Manual check:** `.venv/bin/fxbt --bogus; echo $?` → prints
  `fxbt: error: unrecognized arguments: --bogus` to stderr, exit code `2`.
  `.venv/bin/fxbt; echo $?` → prints the usage/help block to stderr, exit
  code `2` (unchanged).

### 4. Offline guard tests are non-vacuous (item 4)

File: `tests/test_offline_guard.py`. All three (now four, with
`connect_ex`) blocking tests use
`pytest.raises(OSError, match="network access blocked in tests")`
instead of a bare `pytest.raises(OSError)`. **Verify:** temporarily comment
out the `monkeypatch.setattr(socket.socket, "connect", guarded_connect)`
line (and the matching ones) in `tests/conftest.py`, run
`.venv/bin/pytest tests/test_offline_guard.py -q` on a machine with no
network — expect failures (not vacuous passes via a bare `gaierror`).
Revert afterwards.

### 5. `connect_ex` guard + meta-test (item 5)

- **Input:** `socket.socket().connect_ex(("example.com", 80))` inside a
  test.
  **Expected:** raises `OSError` matching `network access blocked in
  tests`.
  **Covers:** `test_real_connect_ex_is_blocked` in
  `tests/test_offline_guard.py`. The guard itself lives in
  `tests/conftest.py` (`guarded_connect_ex`, patched over
  `socket.socket.connect_ex`).
- `sendto` remains unguarded (accepted as non-blocking by the architect).

### 6. Token-scan positive/negative controls (item 6)

File: `tests/test_repo_hygiene.py`. The scan logic is now
`_find_token_shaped_strings(paths: list[Path]) -> list[str]`, reused by
both the repo-wide test and the new control tests.

- **Positive control** (`test_token_scan_helper_flags_a_token_shaped_string`):
  writes `"a"*32 + "-" + "b"*32` (built at runtime, not a literal in the
  file) to a `tmp_path` file. **Expected:** the helper returns that file's
  path (i.e. it is flagged).
- **Negative control — canary**
  (`test_token_scan_helper_does_not_flag_the_canary`): writes
  `fxbt-test-CANARY-0123456789abcdef` to a `tmp_path` file. **Expected:**
  the helper returns `[]` (not flagged).
- **Negative control — near miss**
  (`test_token_scan_helper_does_not_flag_a_near_miss`): writes a
  31-hex-char + `-` + 32-hex-char string. **Expected:** `[]`.
- **Regression check:** `test_no_tracked_file_contains_token_shaped_string`
  still scans every tracked file in the real repo and expects `[]`.

### 7. Lazy public API tests (item 7, revised in round 2 — see §7a)

File: `tests/test_public_api_lazy.py`. All use `monkeypatch.setitem` on
`sys.modules` with fake modules. Every test in this file runs wrapped by
the autouse `_restore_fxbt_namespace` fixture (see §7a) instead of
`monkeypatch.delitem` — round 1's `_fresh_lookup` leaked fakes into later
tests and was removed in round 2.

- (a) **Input:** fake `fxbt.instruments` module with
  `resolve_pip_size = <sentinel>`, name `pip_size`.
  **Expected:** `getattr(fxbt, "pip_size") is <sentinel>` (resolved through
  the alias, not a `pip_size` attribute on the fake module).
  **Covers:** one case of
  `test_lazy_name_resolves_to_its_source_module_attribute` (see (b)).
- (b) **Input:** one fake module + sentinel attribute per `_LAZY_API`
  entry (all **17** names from `src/fxbt/__init__.py` §3.9), including
  `fxbt.oanda.fetcher` for `fetch` and the `resolve_pip_size` alias for
  `pip_size`.
  **Expected:** `getattr(fxbt, name) is sentinel` for each of the 17 names.
  **Covers:** `test_lazy_name_resolves_to_its_source_module_attribute`
  (parametrized, 17 cases — up from 11 in round 1). The §3.9 mapping in
  `src/fxbt/__init__.py` (`_LAZY_API`, `_ALIASES`) is unchanged; the test's
  own `_ALL_LAZY_API_ENTRIES` list is a hardcoded, independent copy so a
  mutation to the real mapping is actually caught.
  **Manual mutant check:** edit `src/fxbt/__init__.py`'s `_LAZY_API` so
  `"RunConfig": "batch"` (was `"config"`), re-run
  `.venv/bin/pytest tests/test_public_api_lazy.py -q` — expect the
  `RunConfig` parametrized case to **fail**. Revert the edit afterwards
  (this file is frozen; do not leave the edit in place).
- (c) **Input:** fake `fxbt.indicators` module.
  **Expected:** `fxbt.indicators is <that module object>` (not an
  attribute of it).
  **Covers:** `test_indicators_resolves_to_the_module_object`.
- (d) **Input:** `getattr(fxbt, "this_name_does_not_exist_anywhere")`.
  **Expected:** raises `AttributeError`.
  **Covers:** `test_unknown_name_raises_attribute_error`.

### 7a. Cache-restore fixture / leak probe (new in round 2)

**Problem fixed:** `fxbt.__getattr__` caches whatever it resolves into
`fxbt.__dict__` via `globals()[name] = value`. Round 1's
`_fresh_lookup(monkeypatch, name)` called
`monkeypatch.delitem(fxbt.__dict__, name, raising=False)` *before* the
test accessed the name — when the name wasn't cached yet (the normal
case), monkeypatch had nothing to record, so nothing restored it
afterwards, and 13 fake sentinels (one per name touched) stayed cached on
`fxbt` for the rest of the pytest session.

**Fix:** `tests/test_public_api_lazy.py` now defines
`_isolated_fxbt_namespace()`, a context manager that snapshots
`fxbt.__dict__` on entry and, on exit, deletes any key added during the
block and restores any key whose value changed. An autouse fixture,
`_restore_fxbt_namespace`, wraps every test in the file with it, so no
individual test has to opt in.

- **Leak probe (regression test):** `test_isolation_helper_does_not_leak_faked_names`
  asserts `"assert_no_lookahead" not in fxbt.__dict__` before using the
  helper directly, injects a fake `fxbt.testing` module and accesses
  `fxbt.assert_no_lookahead` *inside* the `with _isolated_fxbt_namespace():`
  block, asserts the name IS cached inside the block, then asserts it is
  gone again once the `with` block exits.
  **Covers:** `test_isolation_helper_does_not_leak_faked_names`.
- **Manual check — passes after the fix:** run the leak probe directly,
  it must pass:
  ```bash
  .venv/bin/pytest tests/test_public_api_lazy.py::test_isolation_helper_does_not_leak_faked_names -q
  ```
  Expected: `1 passed`.
- **Manual check — fails with the fixture removed:** temporarily delete
  (or comment out) the `@pytest.fixture(autouse=True)` decorator and the
  `_restore_fxbt_namespace` function in `tests/test_public_api_lazy.py`
  (the leak probe calls `_isolated_fxbt_namespace` directly, so it still
  exercises the helper itself — to see the *autouse* fixture's absence
  cause a real cross-test leak instead, append a temporary probe function
  at the end of the file:
  ```python
  def test_zz_probe_no_lazy_name_left_cached():
      import fxbt as _fxbt
      leaked = [n for n in [*(_e[0] for _e in _ALL_LAZY_API_ENTRIES), "indicators"]
                if n in _fxbt.__dict__]
      assert leaked == []
  ```
  then run:
  ```bash
  .venv/bin/pytest tests/test_public_api_lazy.py -q
  ```
  **Expected with the autouse fixture removed:** `test_zz_probe_...` fails,
  listing leaked names (e.g. `['Candles', 'Signals', ..., 'pip_size']`).
  **Expected with the autouse fixture restored:** the same probe passes
  (`leaked == []`). Remove the temporary probe function and restore the
  fixture afterwards — this file must not carry the probe or the removal
  in the committed version.

### 8. OWNER_GUIDE.md corrections (item 8, updated again in round 2)

File: `docs/tasks/t_9f3114e9/OWNER_GUIDE.md`.

- Lines 16, 40, 51: test count updated, most recently to `53` (the real
  total after this round).
- Lines 17-18: the "no real API token can ever sneak into the repo" claim
  is reworded to "the tests check tracked files for token-shaped strings".
- The "tests can never accidentally make a real network call" claim is
  reworded (near line 93) to state the guard's actual scope: in-process
  `socket.connect`, `connect_ex`, `create_connection` and `getaddrinfo` to
  non-loopback hosts are blocked; loopback is allowed; `sendto`/UDP is not
  guarded; subprocesses are not covered at all.
  **Verify:** `grep -n "53 passed\|network access\|subprocess\|token-shaped" docs/tasks/t_9f3114e9/OWNER_GUIDE.md`.
- `docs/tasks/t_608fe188/OWNER_GUIDE.md` lines 37-40 now state the exact
  lazy-API coverage (all 17 `_LAZY_API` names + `indicators` + the
  unknown-name case, each isolated by the round-2 fixture) instead of the
  round-1 overclaim ("locked in now" when only 11 of 17 were covered).
  **Verify:** `grep -n "53 passed\|17\b" docs/tasks/t_608fe188/OWNER_GUIDE.md`.

## Edge cases / failure paths already covered

- `fxbt fetch -h` and `fxbt fetch --he` (prefix of `--help`) were the
  original bug report; only `-h`/`--help` exact flags are asserted here
  (argparse prefix-matching for the *stub* subparsers no longer applies
  since those subparsers have `add_help=False` and no other options to
  prefix-match against — any unrecognized flag, including `--he`, is now
  forwarded as `extra` to the command module, which is the correct
  behavior per design note D1).
- `cli.main([])` (bare) must NOT raise `SystemExit` — it returns `2`
  directly, unlike `--bogus`, which does raise `SystemExit(2)` via
  `parser.error`. Both end up at exit code 2 at the process level (because
  `__main__.py`/`cli.py`'s `if __name__ == "__main__": raise
  SystemExit(main())` wraps the bare-case return value in `SystemExit`
  too), but they take different code paths inside `main()`, which the test
  suite now discriminates between.

## Full suite expectation

```bash
.venv/bin/pytest -q
```
Expected: **53 passed**.

CI: check `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<exact head SHA>"`
for `lint`, `test (3.11)`, `test (3.13)`, `ci` all green.
