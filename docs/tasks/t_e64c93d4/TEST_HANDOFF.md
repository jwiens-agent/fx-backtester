# TEST_HANDOFF — T13: algorithm discovery and list-algos (t_e64c93d4)

Branch: `feat/t13-discovery`, commit `a452f75` (head; verify with `git log -1`).
PR: see the card/PR link in the kanban handoff.

## Setup (exactly as typed)

From the repo root (or any worktree checked out to `feat/t13-discovery`):

```
python3 -m venv .venv
.venv/bin/pip install --editable ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` → all
files already formatted; `pytest -q` → **898 passed**, 0 failed, 0 skipped
(849 tests existed on `main` at `c27755c` before this change: T13 adds 37
tests in `tests/test_discovery.py` and 12 in `tests/cli/test_list_algos_cli.py`
= 898 total; two pre-existing T1-era tests in `tests/test_smoke.py` and
`tests/test_t1_tester_handoff.py` were updated in place, not added, because
they asserted `list-algos` was still a stub).

Just the new modules:

```
.venv/bin/pytest -q tests/test_discovery.py tests/cli/test_list_algos_cli.py
```

Expected: `49 passed`.

## What T13 adds / changes

- `src/fxbt/discovery.py` — new. `discover(algos_dir=None) -> AlgoRegistry`
  (a `dict[name, AlgoInfo]` subclass with an extra `.errors` list) and
  `load_by_source(name, source) -> type`.
- `src/fxbt/commands/list_algos.py` — replaces the T1 stub with the real
  `fxbt list-algos [--algos-dir DIR]` command.
- `tests/test_discovery.py`, `tests/cli/test_list_algos_cli.py` — new.
- `tests/test_smoke.py::test_cli_list_algos_runs_and_lists_sma_cross` (was
  `test_cli_list_algos_not_implemented`) and
  `tests/test_t1_tester_handoff.py::test_stub_commands_write_only_to_stderr_with_empty_stdout`
  — updated because `list-algos` is no longer a stub (the same treatment
  T12 gave `fetch`'s equivalent assertions).

No other file was touched. `docs/PLAN.md` and every frozen file
(`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `tests/conftest.py`,
`pyproject.toml`, `.github`, `README.md`) are byte-identical to `main` —
confirm with:

```
git diff origin/main...HEAD -- docs/PLAN.md src/fxbt/__init__.py src/fxbt/cli.py \
  src/fxbt/__main__.py tests/conftest.py pyproject.toml .github README.md
```

Expected: empty output. (README.md still says "not implemented yet... see
T13" for `list-algos` — that is expected and correct per docs/PLAN.md §2.2:
"README.md is edited only by T1 and T20", so T13 must not touch it.)

## Test cases (what / input / exact expected / AC covered)

All cases are in `tests/test_discovery.py` unless noted "(CLI)" for
`tests/cli/test_list_algos_cli.py`.

1. **`test_sma_cross_is_listed_as_builtin_with_defaults`** — Input:
   `discover()`. Expected: `"sma_cross" in registry`, `source ==
   "builtin"`, `params == {"fast": 10, "slow": 30}`, non-empty `doc`.
   Covers PLAN §8 T13 AC "`sma_cross` is listed as builtin with
   `fast=10, slow=30`."

2. **`test_missing_algos_dir_is_fine`** — Input: `discover(tmp_path /
   "does_not_exist")`. Expected: `set(registry) == {"sma_cross"}`, no
   errors. Covers AC "A missing `algos/` directory is fine (built-ins
   only)."

3. **`test_duck_typed_user_class_appears_with_its_file_path`** — Input: a
   temp `algos/my_algo.py` with a duck-typed `MyAlgo` class (no
   `fxbt.Algorithm` base). Expected: `"my_algo" in registry`,
   `info.source == str(path)`, `info.params == {"period": 5}`. Covers AC
   "A temp `algos/my_algo.py` with a duck-typed class appears with its
   file path."

4. **`test_user_class_name_attribute_is_used_as_registry_key`** — Input: a
   class named `Weird` with `name = 'totally_custom'`. Expected:
   `"totally_custom" in registry` and `"weird" not in registry`.

5. **`test_on_candle_only_class_is_discovered`** — a class with only
   `on_candle`, no `signals`, is still discovered (duck typing per §3.4).

6. **`test_classes_imported_not_defined_in_a_user_file_are_not_listed`** —
   Input: a user file that only does `from fxbt.examples.sma_cross import
   SmaCross`. Expected: `set(registry) == {"sma_cross"}` with
   `source == "builtin"` (not the user file's path). Covers AC "Classes
   that are imported (not defined) in a user file are not listed." This
   fails under the obvious mutant that drops the `cls.__module__ ==
   module.__name__` check in `_is_algo_class`.

7. **`test_private_file_is_skipped`** — `algos/_private.py` is never
   opened/imported; the registry is unaffected. Covers AC "`_private.py`
   is skipped."

8. **`test_private_class_name_is_skipped`** — a class named `_Hidden` in
   an otherwise normal file is excluded, a sibling `Visible` class is not.

9. **`test_user_algorithm_reusing_a_builtin_name_errors_naming_both_sources`**
   — Input: a user class with `name = 'sma_cross'`. Expected:
   `DiscoveryError` whose message contains `"sma_cross"`, `"builtin"`, and
   the user file's path. Covers AC "A user class named `sma_cross` gives
   an error naming both sources." Fails under a mutant that drops the
   duplicate check or that only names one side.

10. **`test_duplicate_name_across_two_user_files_errors`** — two separate
    user files each define a class named `"shared"`. Expected:
    `DiscoveryError` mentioning `"shared"`.

11. **`test_syntax_error_file_is_reported_with_path_others_still_list`** —
    Input: `algos/broken.py` containing `"def broken(\n"` (unclosed
    paren) plus a valid `algos/good.py`. Expected: `discover()` does
    **not** raise; `"good"` and `"sma_cross"` are both in the registry;
    `registry.errors` has exactly one entry whose `.path == str(bad_path)`
    and whose `.message` is non-empty. Covers AC "A file with a syntax
    error is reported with its path, and the other algorithms still
    list." This is the test that would fail under a mutant that lets a
    per-file exception propagate and abort discovery entirely, or one
    that silently swallows the error without recording it.

12. **`test_import_error_file_is_reported_with_path_others_still_list`** —
    same shape, but the file does `import this_module_does_not_exist`
    (an `ImportError`, not a `SyntaxError`) — proves the catch is not
    narrowed to `SyntaxError` only.

13. **`test_two_broken_files_are_both_reported`** — two broken files in
    the same `algos_dir`; both paths appear in `registry.errors`.

14. **`test_invalid_name_attribute_raises_discovery_error`** (parametrized
    over `""`, `"has space"`, `"has-dash"`, `"123start"`, `"a/b"`, `5`) —
    each invalid `cls.name` makes `discover()` raise `DiscoveryError`.
    Covers carry-over note (e), "validate algorithm names strictly."

15. **`test_validate_algo_name_accepts_identifiers`** /
    **`test_validate_algo_name_rejects_bad_values`** — direct unit tests
    of the name validator in isolation.

16. **`test_load_by_source_builtin_returns_the_class`** — Input:
    `load_by_source("sma_cross", BUILTIN_SOURCE)`. Expected:
    `cls is SmaCross` (the exact class object from
    `fxbt.examples.sma_cross`).

17. **`test_load_by_source_user_file_returns_the_class`** — same, for a
    user file path as `source`.

18. **`test_load_by_source_unknown_name_in_builtin_raises`** /
    **`test_load_by_source_missing_file_raises`** /
    **`test_load_by_source_invalid_name_raises`** — the three failure
    paths each raise `DiscoveryError`.

19. **`test_load_by_source_works_in_a_fresh_spawn_process`** — spins up a
    real `multiprocessing.get_context("spawn")` process that calls
    `load_by_source("sma_cross", BUILTIN_SOURCE)` with no mocked
    transport available at all (a brand-new interpreter, so
    `tests/conftest.py`'s offline-guard fixture — which is in-process
    only — does not even apply). Expected: the child process returns
    `"SmaCross"` within 30s. Covers AC "`load_by_source` works in a fresh
    `spawn` process" and carry-over note (b) ("the offline guard does not
    cover subprocess tests").

20. **`test_load_by_source_user_file_works_in_a_fresh_spawn_process`** —
    same, for a user-file source, picklability of the worker function
    confirmed (module-level function, not a closure).

21. **`test_load_by_source_subprocess_makes_no_network_call`** — drives
    the same code path through a real `python -c "..."` subprocess (not
    `multiprocessing`) and asserts `returncode == 0` within a 30s timeout
    — if `load_by_source` ever tried a real network call with no server
    listening, this would hang or fail loudly instead of completing
    quickly with `"ok"` on stdout.

22. **`test_algo_registry_is_a_plain_dict_subclass`** — `isinstance(...,
    dict)` holds and `.errors` exists, confirming the
    `discover(algos_dir) -> dict[name, AlgoInfo(...)]` contract (PLAN §8
    T13 Build line) is still satisfied by the richer `AlgoRegistry` type.

### CLI tests (`tests/cli/test_list_algos_cli.py`)

23. **`test_lists_sma_cross_with_defaults_and_doc`** — `list_algos.main([])`
    from an empty `tmp_path` cwd. Expected: `rc == 0`; stdout contains
    `"sma_cross"`, `"builtin"`, `"fast=10"`, `"slow=30"`.

24. **`test_header_row_is_present`** — the first output line contains
    `NAME`, `SOURCE`, `PARAMS`, `DOC`.

25. **`test_user_algo_appears_with_custom_algos_dir`** — `--algos-dir
    <tmp>` with one user file; the file's path string appears verbatim in
    stdout (per PLAN §3.11 "source (`builtin` or file path)").

26. **`test_syntax_error_in_user_file_exits_1_and_reports_path_others_still_list`**
    — Expected: `rc == 1`; `"sma_cross"` still in stdout; the broken
    file's path in stderr.

27. **`test_duplicate_name_exits_2_and_names_both_sources`** — Expected:
    `rc == 2`; stderr names `"sma_cross"`, `"builtin"`, and the user
    file's path.

28. **`test_algos_dir_pointing_at_a_file_is_a_usage_error`** — `--algos-dir
    <a regular file, not a directory>`. Expected: `rc == 2`, the path in
    stderr. (This is a CLI-level usage check beyond the discovery-library
    contract: `discover()` itself treats any non-directory leniently, the
    same as a missing one; the CLI adds the stricter "exists but is the
    wrong type" rejection because that is unambiguously a user mistake.)

29. **`test_private_file_is_skipped_in_output`** — `_hidden.py`'s class
    never appears in stdout under either its class name or snake_case
    form.

30. **`test_help_flag_exits_0_and_mentions_algos_dir`** /
    **`test_unknown_flag_is_a_usage_error`** — standard argparse
    behavior checks.

31. **`test_list_algos_via_the_real_cli_entry_point`** /
    **`test_list_algos_help_via_the_real_cli_entry_point_reaches_subcommand`**
    — real `python -m fxbt list-algos [--help]` subprocess checks,
    confirming `cli.py`'s dispatch (frozen, untouched by T13) still
    forwards argv and reaches this module's own `--help`.

## Edge cases and failure paths explicitly checked

- Missing `algos_dir`, `algos_dir=None`, and an `algos_dir` that exists
  but is a file (not a directory) — cases 2, 28.
- `_private.py` file-level and `_Private` class-level exclusion — cases 7, 8.
- Imported-but-not-defined class exclusion — case 6.
- Duplicate names: user-vs-builtin and user-vs-user — cases 9, 10, 27.
- Broken user file: `SyntaxError` and `ImportError`, single and multiple
  files, library-level and CLI-level — cases 11–13, 26.
- Invalid `cls.name` values (empty, spaces, dash, leading digit, slash,
  non-string) — case 14.
- `load_by_source`: builtin success, user-file success, unknown name,
  missing file, invalid name, and genuine `spawn`-process execution (both
  `multiprocessing` and a bare `python -c` subprocess) — cases 16–21.

## Independent verification the tester should do

1. Run the full suite as above and confirm **898 passed**.
2. Reproduce a mutation check by hand: in `src/fxbt/discovery.py`, change
   `obj.__module__ == module_name` to `True` inside `_is_algo_class` (so
   imported classes count too), rerun
   `tests/test_discovery.py::test_classes_imported_not_defined_in_a_user_file_are_not_listed`,
   confirm it fails. Revert (`git checkout -- src/fxbt/discovery.py`).
3. Reproduce a second mutation check: comment out the `if name in
   registry:` duplicate check in `_register_classes`, rerun
   `tests/test_discovery.py::test_user_algorithm_reusing_a_builtin_name_errors_naming_both_sources`,
   confirm it fails. Revert.
4. Manually exercise the CLI end to end (see OWNER_GUIDE.md for the exact
   commands) with a temp `algos/` directory containing a good file, a
   syntax-broken file, and a duplicate-name file, confirming the exit
   codes (0, 1, 2 respectively) and messages match what is documented
   above.
5. Confirm CI is green on the exact head SHA for jobs `lint`,
   `test (3.11)`, `test (3.13)`, `ci`:
   ```
   gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
   ```
6. Confirm no file outside the T13 file list (plus the two updated T1-era
   stub-assertion tests) was touched:
   ```
   git diff origin/main...HEAD --stat
   ```
