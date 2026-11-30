# TEST_REPORT: T1 — Project scaffolding and CI

Card: t_9f3114e9 · Branch: `plan/mvp` · PR: https://github.com/jwiens-agent/fx-backtester/pull/3
Reviewer lens: round 1 (zero prior `changes_requested` attempts) → artifact lens (cold read of
the diff and files first, then execution to confirm).

Developer's commit reviewed: `aae1e461ced56bad2c307fdaba42e745435bbd17` ("T1: project scaffolding
and CI"). This report's own commit adds only this file and the test module below on top.

## Setup performed

```bash
cd .worktrees/t_9f3114e9
git fetch origin && git log --oneline -3 origin/plan/mvp   # confirmed head = aae1e46, worktree already on it
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python used: 3.13.18 (interpreter available in this sandbox; 3.11 is covered by CI's matrix, not
locally, same caveat the developer noted).

## Cold artifact read (round-1 lens)

Read `docs/PLAN.md` §8 T1 (Build/Acceptance), §2.2, §2.3, §3.9, §4, §7.1 and diffed
`57f3bdd..aae1e46` (17 files, 756 insertions). Findings against the plan, before running anything:

- `pyproject.toml`: src layout, `requires-python>=3.11`, exact runtime deps
  (`numpy>=1.26`, `httpx>=0.27,<1`, `PyYAML>=6`), `dev` extra pinned exactly
  (`pytest==8.3.3`, `ruff==0.6.9`), console script `fxbt = "fxbt.cli:main"`, ruff config
  (line-length 100, `E,F,I,B,UP`), pytest config (`testpaths`, `perf` marker,
  `--import-mode=importlib`) — matches §2.3/§8 T1 exactly.
- `.gitignore`: all 8 required entries present.
- `src/fxbt/__init__.py`: lazy `__getattr__`-based public API matches the §3.9 table name-for-name
  (including the `pip_size` → `resolve_pip_size` alias and the `indicators` module exposure), with
  `__version__ = "0.1.0"`.
- `src/fxbt/cli.py` + `__main__.py` + `commands/{fetch,run,list_algos}.py`: argparse root with
  `--version`, three subcommands dispatched to `fxbt.commands.<name>.main`, each stub prints
  "not implemented yet" to **stderr** and returns 2 — matches §8 T1 Build.
- `.github/workflows/ci.yml`: `pull_request` + `push: main` triggers, `permissions: contents: read`,
  `persist-credentials: false`, jobs `lint` (ruff check + format --check on 3.11),
  `test` (matrix 3.11/3.13, job name `test (${{ matrix.python-version }})`), `ci` aggregator with
  `needs: [lint, test]`, `if: always()`, failing unless both succeeded — matches §8 T1 Build
  exactly, including the stable `ci` check name for branch protection.
- `tests/conftest.py`: autouse fixture blocking real `socket.connect`/`create_connection`/
  `getaddrinfo` except loopback — matches §4.
- `tests/test_offline_guard.py`, `tests/test_repo_hygiene.py`, `tests/test_smoke.py`: present and
  implement the meta-test and hygiene checks described in §4 and §8 T1.
- `docs/PLAN.md`: untouched (`git diff 57f3bdd..aae1e46 -- docs/PLAN.md` is empty) — required by
  the card body and §7.1 point 2.
- No new PR was opened; PR #3 is reused (confirmed via `gh pr list` / the card's own `pr_url`).

No mismatch found between the handoff narrative and the artifact on this cold read.

## Test cases written (tests/test_t1_tester_handoff.py, tester-authored, test-only)

All cases trace to `docs/tasks/t_9f3114e9/TEST_HANDOFF.md`:

| # | Case | Result |
|---|---|---|
| 1 | `test_module_version_matches_dunder` — `python -m fxbt --version` == `fxbt.__version__` == `0.1.0` (handoff case 3) | PASS |
| 2 | `test_stub_commands_write_only_to_stderr_with_empty_stdout` — `fetch`/`run`/`list-algos` exit 2, empty stdout, "not implemented yet" on stderr (handoff case 4 + edge case "must print to stderr, not stdout") | PASS |
| 3 | `test_no_subcommand_prints_usage_and_exits_2` — bare `fxbt` prints usage to stderr, exit 2 (handoff case 5) | PASS |
| 4 | `test_gitignore_covers_required_entries` — all 8 required `.gitignore` entries present (handoff edge case) | PASS |
| 5 | `test_console_script_entry_point_matches_module_invocation` — the installed `fxbt` console script (next to the active interpreter) behaves like `python -m fxbt` for `--version` and `fetch` (acceptance: "`pip install -e \".[dev]\"` works", console script exists and is runnable) | PASS |

Commands run:

```bash
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 12 files already formatted
.venv/bin/pytest -q               # 17 passed (12 developer tests + 5 new)
```

Full output: `17 passed in 0.13s`, 0 failed, 0 errors.

## Acceptance-criteria coverage (card body "Follow its Build and Acceptance lists exactly", PLAN.md §8 T1)

| Acceptance (PLAN.md §8 T1) | Covered by | Evidence |
|---|---|---|
| `pip install -e ".[dev]"` works on 3.11 and 3.13 | Local install (3.13) + CI matrix (3.11, 3.13) | Local: exit 0, `fxbt`/`numpy`/`httpx`/`PyYAML`/`pytest`/`ruff` installed. CI job `test (3.11)` and `test (3.13)`: success on commit `aae1e46` (see CI section below). |
| `fxbt --version` prints `0.1.0` | `tests/test_smoke.py::test_cli_version_flag`, tester's `test_module_version_matches_dunder`, `test_console_script_entry_point_matches_module_invocation` | 17/17 pass |
| `fxbt fetch` exits 2 with "not implemented yet" | `tests/test_smoke.py::test_cli_fetch_not_implemented` (+ `run`, `list-algos` siblings), tester's `test_stub_commands_write_only_to_stderr_with_empty_stdout` | 17/17 pass; also manually confirmed stdout is empty and message is on stderr |
| `ruff check`, `ruff format --check` and `pytest` pass | Local run (`.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, `.venv/bin/pytest -q`) | `All checks passed!`, `12 files already formatted`, `17 passed` |
| The guard meta-test passes | `tests/test_offline_guard.py` (4 tests) | included in the 17 passing |
| CI runs on the PR and the checks `lint`, `test (3.11)`, `test (3.13)` and `ci` are green on the head commit | `gh api repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>` and `.../jobs` | See CI section |

No acceptance criterion from PLAN.md §8 T1 is uncovered.

## CI verification

Per the card's instruction, `gh pr checks` is not used (403s on this token); `gh api` is used
instead.

Developer's commit `aae1e461ced56bad2c307fdaba42e745435bbd17` (workflow run `46381773613`):

```
lint            success
test (3.11)     success
test (3.13)     success
ci              success
```

This report adds a commit on top (test-only + this report; no application code changed). Per
protocol that new exact head SHA is re-checked after push — see the task's completion metadata
for the exact SHA and its CI result.

## Handoff quality notes

- `docs/tasks/t_9f3114e9/TEST_HANDOFF.md` and `OWNER_GUIDE.md` are accurate; every command and
  expected output reproduced exactly (version string, exit codes, test count before the tester's
  additions, `ruff` output).
- One omission, not a defect: the handoff's case 10 (CI check) correctly says to use `gh api`
  instead of `gh pr checks`, consistent with the card body.
- Nothing in the handoff was unclear or wrong.

## Scope discipline

No application code (`src/fxbt/**`, `pyproject.toml`, `.github/workflows/ci.yml`, `.gitignore`,
`README.md`) was modified by the tester. Only `tests/test_t1_tester_handoff.py` and this report
were added.

## Verdict

PASS. All acceptance criteria are covered by evidence, the full suite (17 tests, including 5 new
tester cases) passes, lint is clean, and CI was green on the developer's exact head commit. See
the kanban completion metadata for the tester's own pushed commit SHA and its CI result.
