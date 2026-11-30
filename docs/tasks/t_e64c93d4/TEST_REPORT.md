# TEST_REPORT — T13: algorithm discovery and `fxbt list-algos` (t_e64c93d4)

Reviewer: tester. PR: https://github.com/jwiens-agent/fx-backtester/pull/13
(draft, base `main`). Commit tested initially (exact head at review start):
`7cd5d3323f22faa802b1f288416e0e63ad8f8114`. Final head after the tester's
own commits (new test file + report, plus one CI-portability fix to that
new test file): `56580d10eb75a581e559ff784641c204b2bc1b28`.

## Setup

```
python3 -m venv .venv
.venv/bin/pip install --editable ".[dev]"
```

## Commands run and results

```
.venv/bin/ruff check .            -> All checks passed!
.venv/bin/ruff format --check .   -> all files already formatted (after
                                      formatting the new tester test file
                                      itself, see below)
.venv/bin/pytest -q               -> 898 passed  (developer's baseline,
                                      reproduced exactly as claimed)
```

Frozen-file check (independent-verification step 6):

```
git diff origin/main...HEAD --stat
git diff origin/main...HEAD -- docs/PLAN.md src/fxbt/__init__.py \
  src/fxbt/cli.py src/fxbt/__main__.py tests/conftest.py pyproject.toml \
  .github README.md
```

Both empty/as-expected: only the 8 files the handoff lists were touched
(`src/fxbt/discovery.py`, `src/fxbt/commands/list_algos.py`,
`tests/test_discovery.py`, `tests/cli/test_list_algos_cli.py`, the two
docs files, and the two pre-existing T1-era stub-assertion updates in
`tests/test_smoke.py` / `tests/test_t1_tester_handoff.py`); every frozen
file diffs empty against `origin/main`.

## Manual mutation checks (handoff's independent-verification steps 2–3)

Done by hand first with `patch`/revert (confirmed both mutants break the
targeted test, then reverted and confirmed `git diff` on `discovery.py`
was empty again — never committed):

1. `obj.__module__ == module_name` → `True` in `_is_algo_class`:
   `test_classes_imported_not_defined_in_a_user_file_are_not_listed`
   **failed** as expected (`DiscoveryError: duplicate algorithm name
   'sma_cross'...`). Reverted; `git diff --stat src/fxbt/discovery.py`
   empty afterward.
2. `if name in registry:` → `if False:` in `_register_classes`:
   `test_user_algorithm_reusing_a_builtin_name_errors_naming_both_sources`
   **failed** as expected (`DID NOT RAISE DiscoveryError`). Reverted;
   `git diff` empty afterward.

Then automated as permanent regression tests (see new test file below),
so these are no longer one-off manual checks: `test_mutant_dropping_module_identity_check_is_caught`
and `test_mutant_dropping_duplicate_check_is_caught` reproduce each
mutation against an isolated in-memory copy of `discovery.py`'s source
(never touching the real module on disk) and assert the expected bug
actually manifests.

## Manual CLI exercise (handoff's independent-verification step 4)

All run against the real built venv, `.venv/bin/python -m fxbt list-algos`:

| Scenario | Expected | Observed |
|---|---|---|
| `--algos-dir <dir with good.py + broken.py>` | exit 1, `good`+`sma_cross` on stdout, broken path on stderr | `fxbt list-algos: /tmp/.../broken.py: '(' was never closed...`; stdout table has `good` and `sma_cross`; **EXIT=1** ✅ |
| `--algos-dir <dir with dup.py: name='sma_cross'>` | exit 2, stderr names `sma_cross`, `builtin`, user path | `fxbt list-algos: duplicate algorithm name 'sma_cross': already registered from 'builtin' and also found in '/tmp/.../dup.py'`; **EXIT=2** ✅ |
| `list-algos --help` (real `python -m fxbt` entry point) | exit 0, mentions `--algos-dir` | usage text with `--algos-dir DIR`; **EXIT=0** ✅ |
| `--version` (root, unaffected) | exit 0 | `0.1.0`; **EXIT=0** ✅ |

## CI (handoff's independent-verification step 5)

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=7cd5d3323f22faa802b1f288416e0e63ad8f8114"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46450729592/jobs"
```

All 4 jobs on the developer's original head SHA: `lint` success, `test
(3.11)` success, `test (3.13)` success, `ci` success. `gh pr checks 13`
itself returned a GraphQL permissions error for this token on
`statusCheckRollup`, so the `actions/runs` API (as the card instructs)
was used instead — this is a token-scope quirk, not a CI problem.

After the tester's two follow-up commits (new test file, then a fix to
that file for CI portability — see "Issues found" below), CI was
re-verified on the exact final head:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=56580d10eb75a581e559ff784641c204b2bc1b28"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46452860617/jobs"
```

All 4 jobs green on `56580d10eb75a581e559ff784641c204b2bc1b28`: `lint`
success, `test (3.11)` success, `test (3.13)` success, `ci` success.
(The intermediate commit `b6cc2b5` briefly failed `test (3.11)`/`ci` due
to the tester's own test bug described below; that commit is superseded
by the final head and is not the PR's current state.)

## New tester test file: `tests/test_t13_tester_handoff.py` (15 tests, all pass)

Written independently of the developer's `tests/test_discovery.py` /
`tests/cli/test_list_algos_cli.py`, to add coverage gaps found while
reading the diff cold plus automate the handoff's manual
independent-verification steps:

1. `test_duplicate_name_within_a_single_file_errors` — gap: developer only
   tested duplicates *across* two files / user-vs-builtin, not two classes
   with the same `name` in *one* file.
2. `test_var_args_and_var_kwargs_are_not_reported_as_params` — gap:
   `*args`/`**kwargs` constructor params were untested; confirms
   `_param_defaults` skips them per PLAN §3.4 ("Constructor arguments are
   the parameters" — var-args are not named parameters with one default).
3. `test_non_python_files_in_algos_dir_are_ignored` — gap: a `.txt`/`.md`
   file sitting in `algos/` (not matching `*.py`) was untested.
4. `test_frozen_file_matches_origin_main` (×7, parametrized) — automates
   independent-verification step 6 as a real test instead of a one-off
   `git diff` command, for every frozen path the card lists.
5. `test_mutant_dropping_module_identity_check_is_caught` /
   `test_mutant_dropping_duplicate_check_is_caught` — automate
   independent-verification steps 2–3: mutate an in-memory copy of
   `discovery.py`'s source text (never the file on disk), exec it as an
   isolated module in a subprocess, and assert the mutation's bug (either
   a wrongly-raised `DiscoveryError` or a silently-changed registry)
   actually reproduces, proving the real guards are load-bearing and will
   fail CI if ever regressed.
6. `test_unrecognized_root_option_before_subcommand_reaches_list_algos` —
   exercises architect carry-over note (a) through the real
   `python -m fxbt` entry point: an option the root parser doesn't
   recognize, given before `list-algos`, must reach `list_algos`'s own
   parser as a usage error (exit 2), not be swallowed by `cli.py`.
7. `test_real_cli_version_flag_unaffected_by_list_algos_changes` — sanity
   check that the frozen root `--version` path still works end to end.
8. `test_load_by_source_builtin_class_is_the_real_module_object` —
   stricter than the developer's `cls is SmaCross` check: also asserts
   `cls.__module__` is the real dotted `fxbt.examples.sma_cross` module
   name, ruling out a looser implementation that fakes `__name__` alone.

Ran standalone and with the full suite:

```
.venv/bin/pytest -q tests/test_t13_tester_handoff.py   -> 15 passed
.venv/bin/pytest -q                                     -> 913 passed (898 + 15 new)
.venv/bin/ruff check . && .venv/bin/ruff format --check .  -> clean (after
    formatting the new file itself with `ruff format`)
```

## Acceptance criteria → evidence (docs/PLAN.md §8 T13)

| Acceptance criterion | Covered by |
|---|---|
| `sma_cross` is listed as builtin with `fast=10, slow=30`. | `tests/test_discovery.py::test_sma_cross_is_listed_as_builtin_with_defaults`; manually confirmed via `fxbt list-algos` output. |
| A temp `algos/my_algo.py` with a duck-typed class appears with its file path. | `tests/test_discovery.py::test_duck_typed_user_class_appears_with_its_file_path`; `tests/cli/test_list_algos_cli.py::test_user_algo_appears_with_custom_algos_dir`. |
| Classes that are imported (not defined) in a user file are not listed. | `tests/test_discovery.py::test_classes_imported_not_defined_in_a_user_file_are_not_listed`; tester's `test_mutant_dropping_module_identity_check_is_caught` confirms the guard is load-bearing. |
| `_private.py` is skipped. | `tests/test_discovery.py::test_private_file_is_skipped`; `tests/cli/test_list_algos_cli.py::test_private_file_is_skipped_in_output`. |
| A user class named `sma_cross` gives an error naming both sources. | `tests/test_discovery.py::test_user_algorithm_reusing_a_builtin_name_errors_naming_both_sources`; `tests/cli/test_list_algos_cli.py::test_duplicate_name_exits_2_and_names_both_sources`; manually exercised via CLI; tester's `test_mutant_dropping_duplicate_check_is_caught` confirms the guard is load-bearing; tester's `test_duplicate_name_within_a_single_file_errors` covers the same-file variant. |
| A file with a syntax error is reported with its path, and the other algorithms still list. | `tests/test_discovery.py::test_syntax_error_file_is_reported_with_path_others_still_list`; `tests/cli/test_list_algos_cli.py::test_syntax_error_in_user_file_exits_1_and_reports_path_others_still_list`; manually exercised via CLI. |
| A missing `algos/` directory is fine (built-ins only). | `tests/test_discovery.py::test_missing_algos_dir_is_fine`; `tests/cli/test_list_algos_cli.py::test_missing_algos_dir_is_fine_default_builtins_only`. |
| `load_by_source` works in a fresh `spawn` process. | `tests/test_discovery.py::test_load_by_source_works_in_a_fresh_spawn_process` / `..._user_file_works_in_a_fresh_spawn_process`; tester's `test_load_by_source_builtin_class_is_the_real_module_object` adds a stricter module-identity check. |

Every acceptance criterion in PLAN.md §8 T13 is covered by at least one
test case; several are covered by both the developer's and the tester's
independent suites.

## Issues found

One issue found and fixed during this review (in the tester's own new test
file, not in application code): `test_frozen_file_matches_origin_main`
initially assumed `origin/main` is always resolvable via `git diff
origin/main...HEAD`, which holds in this local worktree (full clone) but
not in the project's CI runner (`actions/checkout@v4` with the default
`fetch-depth: 1`, which fetches only the PR head commit and creates no
`origin/main` ref at all) — this caused `test (3.11)` to fail on push with
`fatal: bad revision 'origin/main...HEAD'`. Fixed by skipping that
parametrized check (with an explicit, non-silent skip reason) when
`origin/main` is not resolvable, while still running it for real locally
(verified by deleting the local `origin/main` ref, confirming the 7 cases
skip cleanly instead of erroring, then restoring the ref with `git fetch
origin main` and re-running the full suite). No handoff step itself was
unclear or produced an unexpected result; every command in
TEST_HANDOFF.md and OWNER_GUIDE.md reproduced exactly as documented. The
only wrinkle in the handoff's own wording: the mutation in step 2 manifests
as a wrongly-*raised* `DiscoveryError` (a name collision) rather than a
silently-changed registry, which is still the correctness bug the mutant
introduces but worth noting for whoever reads the handoff's wording
literally — the automated test now accepts either manifestation.

## Verdict

Everything passes, every acceptance criterion is covered, CI is green on
the exact final head SHA (`56580d10eb75a581e559ff784641c204b2bc1b28`):
`lint`, `test (3.11)`, `test (3.13)`, `ci` all success. Approving.
