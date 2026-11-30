# OWNER_GUIDE: T1 correction round 2 — lazy-API test isolation (card t_9745288b)

Branch: `plan/mvp` · PR: https://github.com/jwiens-agent/fx-backtester/pull/3
Architect decision for this round: https://github.com/jwiens-agent/fx-backtester/pull/3#issuecomment-7273544124
Review report this round responds to: https://github.com/jwiens-agent/fx-backtester/pull/3#issuecomment-7273499336

## What changed and why

The reviewer found a major defect (M1) in round 1's new lazy-API tests
(`tests/test_public_api_lazy.py`): they faked a submodule, read a public
`fxbt.<name>` attribute through it, and left the fake sentinel permanently
cached on the real `fxbt` module. The helper that was supposed to clean up
(`_fresh_lookup`) called `monkeypatch.delitem(fxbt.__dict__, name,
raising=False)` *before* the access — but the name usually wasn't cached
yet at that point, so `monkeypatch` had nothing recorded to restore
afterwards. Every later test file in the same pytest run (and eventually
T20's `test_public_api.py`, which checks every name resolves for real)
would then see a fake `object()` or `SimpleNamespace` instead of the real
behavior. The architect required this fixed before accepting T1's
correction round 1 (this is "correction round 2" of up to 5).

This round, on top of round 1:

1. **Fixed the leak (M1).** `tests/test_public_api_lazy.py` now defines
   `_isolated_fxbt_namespace()`, a context manager that snapshots
   `fxbt.__dict__` before a block runs and, on exit, deletes any key the
   block added and restores any key whose value changed. An autouse
   fixture (`_restore_fxbt_namespace`) wraps every test in the file with
   it automatically, so no individual test can forget. `_fresh_lookup` is
   gone. A new regression test,
   `test_isolation_helper_does_not_leak_faked_names`, uses the helper
   directly and asserts the faked name is not left in `fxbt.__dict__`
   once the `with` block exits.
2. **Full mapping coverage (m3).** The lazy-name test is now parametrized
   over all **17** `_LAZY_API` entries from `src/fxbt/__init__.py` §3.9
   (up from 11, one per module) — including `pip_size` resolving through
   its `resolve_pip_size` alias. This kills 3 mapping mutants
   (`compute_signals`→engine, `RunConfig`→batch, dropping `equity_curve`)
   that survived round 1's narrower coverage. The `indicators`-is-the-
   module and unknown-name → `AttributeError` tests are unchanged.
3. **Comment fix (m1).** `src/fxbt/cli.py:23-24`'s comment used to point
   at "docs/PLAN.md design note D1", which is the wrong D1 (PLAN's own D1
   is about package layout, unrelated). It now cites the architect
   decision D1 on PR #3 (comment 7273187732), which is the one that
   actually explains why the subparsers use `add_help=False`.
4. **Removed a tautological test (m2).** `tests/test_cli.py`'s
   `test_mutant_forwarding_empty_argv_is_caught` never called `cli` at
   all — it built its own spy and asserted `[[]] != [[...]]`, which can
   never fail against any real mutant. The real forwarding test already
   kills the `module.main([])` mutant on its own.
5. **Docs.** Both OWNER_GUIDEs and TEST_HANDOFF.md now say `53 passed`
   (the real new total: 48 − 1 removed tautology − 1 removed one-per-
   module pip_size test + 6 added parametrize cases + 1 new regression
   test = 53). `docs/tasks/t_608fe188/OWNER_GUIDE.md` states the exact
   lazy-API coverage (17 names + `indicators` + unknown, each isolated)
   instead of the round-1 overclaim. `docs/tasks/t_9f3114e9/OWNER_GUIDE.md`
   no longer says "no real API token can ever sneak into the repo"; it
   says "the tests check tracked files for token-shaped strings".
   `docs/tasks/t_608fe188/TEST_HANDOFF.md` has a new §7a describing the
   cache-restore fixture, the leak probe, and how to reproduce the leak
   with the fixture removed.

`docs/PLAN.md` and `src/fxbt/__init__.py` are untouched in this round, as
required (both are frozen hotspots after T1).

## How to run it on the Mac

```bash
cd /path/to/fx-backtester    # on plan/mvp, at this round's commit
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Then:

```bash
.venv/bin/pytest -q             # expect "53 passed"
.venv/bin/ruff check .          # expect "All checks passed!"
.venv/bin/ruff format --check . # expect no diffs
```

## Step-by-step manual checks

1. **Lazy-API tests pass in isolation.**
   `.venv/bin/pytest tests/test_public_api_lazy.py -v | tail -25` →
   20 tests (17 parametrized name cases + indicators + unknown-name +
   the new leak-regression test), all `PASSED`.
2. **The leak is actually fixed — run the probe.**
   `.venv/bin/pytest tests/test_public_api_lazy.py::test_isolation_helper_does_not_leak_faked_names -q`
   → `1 passed`. This test injects a fake module, reads the attribute
   through the helper, and checks the fake is gone from `fxbt.__dict__`
   once the helper's `with` block exits.
3. **See the mapping mutants that now get caught.** Temporarily edit
   `src/fxbt/__init__.py`'s `_LAZY_API` dict, changing
   `"RunConfig": "config"` to `"RunConfig": "batch"`, then run
   `.venv/bin/pytest tests/test_public_api_lazy.py -q`. Expect the
   `RunConfig` parametrized case to **fail**. Revert the edit (this file
   is frozen; `git checkout -- src/fxbt/__init__.py` afterwards).
4. **cli.py comment points at the right place.**
   `grep -n "architect decision D1" src/fxbt/cli.py` → should print the
   comment at line 24, naming PR #3 comment 7273187732 instead of
   "docs/PLAN.md design note D1".
5. **The tautology test is gone.**
   `grep -n "test_mutant_forwarding_empty_argv_is_caught" tests/test_cli.py`
   → no matches.
6. **Full suite.** `.venv/bin/pytest -q` → `53 passed`.
7. **CI.** On GitHub, open PR #3's "Checks" tab at this round's head
   commit → expect `lint`, `test (3.11)`, `test (3.13)`, `ci` all green.

## Files worth reading, in order

1. `tests/test_public_api_lazy.py` — the whole fix: `_isolated_fxbt_namespace`,
   the autouse fixture, the leak-regression test, and the 17-entry
   parametrize list (`_ALL_LAZY_API_ENTRIES`).
2. `src/fxbt/cli.py` — one comment change (lines 23-26), citing the right
   D1.
3. `tests/test_cli.py` — one deletion (the tautological test).
4. `docs/tasks/t_608fe188/OWNER_GUIDE.md` — round-2 section added, test
   count updated.
5. `docs/tasks/t_608fe188/TEST_HANDOFF.md` — §7 revised (17 cases
   instead of 11), new §7a (the fixture, the leak probe, how to
   reproduce the leak), count updated throughout.
6. `docs/tasks/t_9f3114e9/OWNER_GUIDE.md` — the "no real API token"
   overclaim reworded, count updated.
7. `docs/tasks/t_9745288b/TEST_HANDOFF.md` (this round's own handoff) —
   the tester's checklist for this round specifically.

## Known limits / not tested here

- This round does not touch `src/fxbt/__init__.py`, `docs/PLAN.md`,
  `tests/conftest.py`, or the offline-guard/token-scan tests — those were
  already addressed in round 1 and are unchanged here.
- Built and tested locally with Python 3.13 only (the only interpreter in
  this sandbox); Python 3.11 coverage comes from CI's matrix.
- The tester is expected to write
  `docs/tasks/t_608fe188/TEST_REPORT.md` for this round, per the
  architect's process note (m4): the leak probe (passes after the fix,
  fails if the autouse fixture is removed) plus mapping-mutant evidence.
  That report is not part of this handoff; it's the next step in the
  pipeline (review card t_e25a3827).
