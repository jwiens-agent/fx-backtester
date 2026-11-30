# TEST_HANDOFF: T1 — Project scaffolding and CI

Card: t_9f3114e9
Branch: `plan/mvp` (PR #3: https://github.com/jwiens-agent/fx-backtester/pull/3)
Repo: `/Users/jwiens/hermes-workspace/repos/fx-backtester`

## Setup

Run these exactly, from a fresh clone or worktree of `plan/mvp` at the head
commit:

```bash
cd <repo-or-worktree-root>
git fetch origin
git checkout plan/mvp   # or: git switch -C <any-branch-name> origin/plan/mvp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python 3.11+ is required (the dev machine used Python 3.13 to build this;
CI additionally proves 3.11 works).

## Test cases

1. **Package installs.**
   - Input: `.venv/bin/pip install -e ".[dev]"` (already run in setup).
   - Expected: exits 0, installs `fxbt`, `numpy`, `httpx`, `PyYAML`,
     `pytest==8.3.3`, `ruff==0.6.9`.
   - Covers: Acceptance "`pip install -e \".[dev]\"` works on 3.11 and 3.13."

2. **Version string.**
   - Input: `.venv/bin/fxbt --version`
   - Expected output: exactly `0.1.0`, exit code 0.
   - Covers: Acceptance "`fxbt --version` prints `0.1.0`."

3. **`python -m fxbt` also works.**
   - Input: `.venv/bin/python -m fxbt --version`
   - Expected: same as case 2 (`0.1.0`, exit 0).
   - Covers: `__main__.py` requirement.

4. **Unimplemented subcommands.**
   - Input: `.venv/bin/fxbt fetch`
   - Expected: stderr contains `not implemented yet`, exit code 2.
   - Repeat for `.venv/bin/fxbt run` and `.venv/bin/fxbt list-algos` — same
     expected behavior for each.
   - Covers: Acceptance "`fxbt fetch` exits 2 with \"not implemented yet\"."

5. **No subcommand given.**
   - Input: `.venv/bin/fxbt`
   - Expected: usage/help text printed, exit code 2 (this is a usage error,
     not covered verbatim by the plan text but consistent with "usage error"
     exit-code convention; not a blocking criterion).

6. **Lint passes.**
   - Input: `.venv/bin/ruff check .`
   - Expected: `All checks passed!`, exit 0.
   - Input: `.venv/bin/ruff format --check .`
   - Expected: `<N> files already formatted`, exit 0 (no diff needed).
   - Covers: Acceptance "`ruff check`, `ruff format --check` ... pass."

7. **Full test suite passes.**
   - Input: `.venv/bin/pytest -q`
   - Expected: `12 passed` (no failures, no errors), exit 0.
   - Covers: Acceptance "... and `pytest` pass."

8. **Offline network guard (meta-test).**
   - Already covered by `pytest -q` (part of the 12): `tests/test_offline_guard.py`
     has 4 tests proving a real `socket.connect`/`getaddrinfo`/
     `create_connection` to a non-loopback host raises `OSError`, while
     loopback connect attempts are not blocked by the guard's synthetic
     error (they may still fail with a normal `ConnectionRefusedError`,
     which is fine — the point is the guard's own message text is absent).
   - Covers: Acceptance "The guard meta-test passes."

9. **Repo hygiene (no real token, `.env` ignored).**
   - Already covered by `pytest -q`: `tests/test_repo_hygiene.py` checks
     (a) `.env` is git-ignored via `git check-ignore .env`, (b) no tracked
     file is literally named `.env`, (c) no tracked file's text matches the
     canary-token shape `[0-9a-f]{32}-[0-9a-f]{32}`.
   - To verify by hand: `git check-ignore .env` should print `.env` and
     exit 0 when run from the repo root.

10. **CI green on the PR head commit.**
    - Get the exact head SHA: `git rev-parse HEAD` on `plan/mvp` after this
      commit is pushed.
    - Run: `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`
      (do **not** use `gh pr checks` — it 403s on this token).
    - Expected: workflow runs exist for that SHA, and the three jobs
      `lint`, `test (3.11)`, `test (3.13)`, plus the aggregator job `ci`, all
      show `status: completed` and `conclusion: success`.
    - Covers: Acceptance "CI runs on the PR and the checks `lint`,
      `test (3.11)`, `test (3.13)` and `ci` are green on the head commit."

## Edge cases / failure paths to check

- Running `pytest -q` from a directory that is NOT inside a git repo would
  break `test_repo_hygiene.py` (it shells out to `git rev-parse
  --show-toplevel`); this should not happen in normal CI/dev use, but note
  it if you see a failure there.
- `fxbt fetch`/`run`/`list-algos` must print to **stderr**, not stdout —
  check with `2>/dev/null` to confirm nothing meaningful leaks to stdout
  (stdout should be empty for the stub commands).
- Confirm `.venv/`, `.fxbt/`, `reports/`, `__pycache__/`, `*.egg-info/`,
  `.pytest_cache/`, `.ruff_cache/`, and `.env` are all covered by
  `.gitignore` (open `.gitignore` and check the list; `git status` after a
  `pytest` run should show no new untracked junk other than the cache dirs
  already ignored).

## Full suite command and expected count

```bash
.venv/bin/pytest -q
```

Expected: **12 passed**, 0 failed, 0 errors.

(`test_smoke.py`: 5, `test_offline_guard.py`: 4, `test_repo_hygiene.py`: 3 →
12 total.)
