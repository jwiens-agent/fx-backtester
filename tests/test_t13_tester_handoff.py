"""Independent tester verification for T13 (algorithm discovery and
`fxbt list-algos`), card t_e64c93d4.

These tests are written by the tester, independently of
`tests/test_discovery.py` and `tests/cli/test_list_algos_cli.py` (which the
developer wrote), to add coverage the tester specifically wanted to see
exercised: edge cases not covered by the developer's suite. The frozen-file
repo-hygiene check and the two source-mutation tests that used to live here
were removed in architect correction round 1 (PR #13): the frozen-file
check is a one-off per-PR check (now a manual `git diff` step recorded in
TEST_REPORT.md, not a permanent test that would break on later tasks'
planned edits to README.md/pyproject.toml/etc.), and the mutation tests
only ever exercised an `exec`'d string copy of `discovery.py`, never the
real module (see `docs/tasks/t_e64c93d4/TEST_REPORT.md` for the manual
mutation-sweep record instead).
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from fxbt.discovery import (
    BUILTIN_SOURCE,
    DiscoveryError,
    discover,
)


def _write(tmp_path, name: str, content: str):
    path = tmp_path / "algos" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


# ---------------------------------------------------------------------------
# Gap: duplicate class names *within a single file* (developer only tested
# "across two files" and "user vs builtin").
# ---------------------------------------------------------------------------


def test_duplicate_name_within_a_single_file_errors(tmp_path) -> None:
    _write(
        tmp_path,
        "two_classes.py",
        "class A:\n"
        "    name = 'dup_same_file'\n"
        "    def signals(self, c): pass\n"
        "class B:\n"
        "    name = 'dup_same_file'\n"
        "    def signals(self, c): pass\n",
    )
    with pytest.raises(DiscoveryError, match="dup_same_file"):
        discover(tmp_path / "algos")


# ---------------------------------------------------------------------------
# Gap: *args/**kwargs constructor parameters must not appear as named
# params with a bogus default (PLAN.md §3.4: "Constructor arguments are the
# parameters" -- *args/**kwargs are not named parameters with a single
# default and should be skipped, not reported as e.g. "kwargs=None").
# ---------------------------------------------------------------------------


def test_var_args_and_var_kwargs_are_not_reported_as_params(tmp_path) -> None:
    _write(
        tmp_path,
        "varargs_algo.py",
        "class VarArgsAlgo:\n"
        "    def __init__(self, period=5, *extra, **opts):\n"
        "        self.period = period\n"
        "    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    info = registry["var_args_algo"]
    assert info.params == {"period": 5}
    assert "extra" not in info.params
    assert "opts" not in info.params


# ---------------------------------------------------------------------------
# Gap: a non-.py file and a dotfile in algos_dir must be ignored outright
# (only "*.py" files not starting with "_" are scanned).
# ---------------------------------------------------------------------------


def test_non_python_files_in_algos_dir_are_ignored(tmp_path) -> None:
    algos = tmp_path / "algos"
    algos.mkdir()
    (algos / "notes.txt").write_text("not python at all {{{")
    (algos / "README.md").write_text("# not python either")
    registry = discover(algos)
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert registry.errors == []


# ---------------------------------------------------------------------------
# Architect carry-over note (a): a root-level option the root parser does
# not recognize, given before the subcommand, must still reach
# list_algos's own parser (as "extra" argv), not get swallowed by cli.py.
# ---------------------------------------------------------------------------


def test_unrecognized_root_option_before_subcommand_reaches_list_algos(tmp_path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos", "--totally-bogus-flag"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        timeout=30,
    )
    assert result.returncode == 2
    assert "fxbt list-algos" in result.stderr
    assert "--totally-bogus-flag" in result.stderr


def test_real_cli_version_flag_unaffected_by_list_algos_changes() -> None:
    """Sanity check that T13 did not disturb the frozen root `--version`
    behavior (cli.py is untouched, but confirm end to end)."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0
    assert result.stdout.strip()


# ---------------------------------------------------------------------------
# load_by_source: confirm the exact class object returned for a builtin
# really is importable under its real dotted module (not just "a class
# with the right __name__", which a looser implementation could fake).
# ---------------------------------------------------------------------------


def test_load_by_source_builtin_class_is_the_real_module_object() -> None:
    from fxbt.discovery import load_by_source
    from fxbt.examples import sma_cross as sma_cross_module

    cls = load_by_source("sma_cross", BUILTIN_SOURCE)
    assert cls is sma_cross_module.SmaCross
    assert cls.__module__ == sma_cross_module.__name__


# ---------------------------------------------------------------------------
# Correction round 1 (card t_e06e0150), tester's own independent coverage
# of R1 and R4, written separately from the developer's R1/R4 tests in
# tests/test_discovery.py (different fixtures/shapes, same two bug fixes).
# ---------------------------------------------------------------------------


def test_three_level_helper_chain_with_no_override_is_not_listed(tmp_path) -> None:
    """R1: a multi-level helper chain (Algorithm -> Mixin -> Base, neither
    overriding signals/on_candle) must not be listed, same as a single-level
    helper base -- the fix must not be accidentally one-level-deep only."""
    _write(
        tmp_path,
        "chain.py",
        "from fxbt import Algorithm\n"
        "class Mixin(Algorithm):\n"
        "    def helper(self):\n"
        "        return 1\n"
        "class Base(Mixin):\n"
        "    pass\n"
        "class Real(Base):\n"
        "    def signals(self, candles):\n"
        "        pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr", "real"}
    assert "mixin" not in registry
    assert "base" not in registry
    assert registry.errors == []


def test_on_candle_override_that_calls_super_is_still_listed(tmp_path) -> None:
    """R1: a class with its own `on_candle` that simply delegates to
    `super().on_candle(...)` still *has its own* on_candle attribute (the
    identity check is against the inherited *stub*, not against "does it
    call the parent"), so it must be listed."""
    _write(
        tmp_path,
        "delegating.py",
        "from fxbt import Algorithm\n"
        "class Delegating(Algorithm):\n"
        "    def on_candle(self, i, candles):\n"
        "        return super().on_candle(i, candles)\n",
    )
    registry = discover(tmp_path / "algos")
    assert "delegating" in registry


def test_sys_exit_with_string_code_is_reported_with_the_message(tmp_path) -> None:
    """R4: `sys.exit("some message")` (code is a str, not an int) must also
    be caught and reported, not just the int-code case the developer's own
    test exercises."""
    _write(tmp_path, "exits_with_text.py", "import sys\nsys.exit('boom: cannot start')\n")
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert len(registry.errors) == 1
    assert "boom: cannot start" in registry.errors[0].message


def test_custom_exception_with_no_message_reports_type_name(tmp_path) -> None:
    """R4: the empty-str() fallback must work for *any* exception type
    raised by user code, not just the stdlib RuntimeError the developer's
    own test uses."""
    _write(
        tmp_path,
        "custom_exc.py",
        "class MyWeirdImportError(Exception):\n    pass\nraise MyWeirdImportError()\n",
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert len(registry.errors) == 1
    assert registry.errors[0].message == "MyWeirdImportError"
