"""Tests for fxbt.discovery (docs/PLAN.md §8 T13, contract §3.11).

Each test writes a tiny, throwaway `algos/*.py` file into a tmp_path
fixture rather than depending on any fixed fixture directory, so the
suite stays hermetic and each test's algos dir never leaks into
another test.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from fxbt.discovery import (
    BUILTIN_SOURCE,
    AlgoRegistry,
    DiscoveryError,
    discover,
    load_by_source,
    validate_algo_name,
)


def _write(tmp_path, name: str, content: str):
    path = tmp_path / "algos" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


# ---------------------------------------------------------------------------
# Built-ins
# ---------------------------------------------------------------------------


def test_sma_cross_is_listed_as_builtin_with_defaults() -> None:
    registry = discover()
    assert "sma_cross" in registry
    info = registry["sma_cross"]
    assert info.source == BUILTIN_SOURCE
    assert info.params == {"fast": 10, "slow": 30}
    assert info.doc  # non-empty first docstring line


def test_discover_with_no_algos_dir_returns_only_builtins() -> None:
    registry = discover()
    assert isinstance(registry, AlgoRegistry)
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert registry.errors == []


def test_missing_algos_dir_is_fine(tmp_path) -> None:
    registry = discover(tmp_path / "does_not_exist")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert registry.errors == []


# ---------------------------------------------------------------------------
# User algorithms
# ---------------------------------------------------------------------------


def test_duck_typed_user_class_appears_with_its_file_path(tmp_path) -> None:
    path = _write(
        tmp_path,
        "my_algo.py",
        '"""A tiny test algorithm."""\n'
        "class MyAlgo:\n"
        "    def __init__(self, period=5):\n"
        "        self.period = period\n"
        "    def signals(self, candles):\n"
        "        raise NotImplementedError\n",
    )
    registry = discover(tmp_path / "algos")
    assert "my_algo" in registry
    info = registry["my_algo"]
    assert info.source == str(path)
    assert info.params == {"period": 5}


def test_user_class_name_attribute_is_used_as_registry_key(tmp_path) -> None:
    _write(
        tmp_path,
        "custom.py",
        "class Weird:\n" "    name = 'totally_custom'\n" "    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert "totally_custom" in registry
    assert "weird" not in registry


def test_on_candle_only_class_is_discovered(tmp_path) -> None:
    _write(
        tmp_path,
        "per_candle.py",
        "class PerCandle:\n" "    def on_candle(self, i, candles): return None\n",
    )
    registry = discover(tmp_path / "algos")
    assert "per_candle" in registry


# ---------------------------------------------------------------------------
# R1 (architect decision, PR #13 correction round 1): discovery must use
# the same "has on_candle" rule as the runtime (`compute_signals` via
# `_has_own_on_candle`): an `on_candle` inherited unchanged from
# `fxbt.Algorithm` counts as absent, not present.
# ---------------------------------------------------------------------------


def test_bare_algorithm_subclass_with_no_override_is_not_listed(tmp_path) -> None:
    """(a) A bare helper `class Base(Algorithm)` with no own `signals`/
    `on_candle` is not listed."""
    _write(
        tmp_path,
        "helper_base.py",
        "from fxbt.algorithm import Algorithm\n"
        "class Base(Algorithm):\n"
        '    """A shared helper base class, not an algorithm itself."""\n',
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert "base" not in registry


def test_two_files_each_with_a_helper_base_do_not_collide(tmp_path) -> None:
    """(b) Two user files that each define such a `Base` give exit 0
    (i.e. no DiscoveryError) with both real algorithms listed."""
    _write(
        tmp_path,
        "one.py",
        "from fxbt.algorithm import Algorithm\n"
        "class Base(Algorithm):\n"
        "    pass\n"
        "class RealOne(Base):\n"
        "    def signals(self, candles): pass\n",
    )
    _write(
        tmp_path,
        "two.py",
        "from fxbt.algorithm import Algorithm\n"
        "class Base(Algorithm):\n"
        "    pass\n"
        "class RealTwo(Base):\n"
        "    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr", "real_one", "real_two"}
    assert "base" not in registry


def test_subclass_inheriting_a_real_on_candle_from_user_base_is_listed(tmp_path) -> None:
    """(c) A subclass that inherits a real `on_candle` from a user base
    class IS listed."""
    _write(
        tmp_path,
        "base_with_real_on_candle.py",
        "from fxbt.algorithm import Algorithm\n"
        "class BaseWithLogic(Algorithm):\n"
        "    def on_candle(self, i, candles): return None\n"
        "class ChildNoOverride(BaseWithLogic):\n"
        "    pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert "child_no_override" in registry
    # The base class itself has its own on_candle, so it is also listed.
    assert "base_with_logic" in registry


def test_duck_typed_class_with_only_on_candle_is_still_listed(tmp_path) -> None:
    """(d) A duck-typed class (no `Algorithm` base) that has only
    `on_candle` is still listed."""
    _write(
        tmp_path,
        "duck_on_candle.py",
        "class DuckOnCandle:\n    def on_candle(self, i, candles): return None\n",
    )
    registry = discover(tmp_path / "algos")
    assert "duck_on_candle" in registry


def test_every_discovered_class_is_runnable_via_compute_signals(tmp_path) -> None:
    """(e) A parity check: every class that `discover()` returns from a
    test `algos/` dir (built-ins included) can be passed to
    `compute_signals(cls(), synthetic_candles(...))` without a
    `TypeError` about a missing method."""
    from fxbt.algorithm import compute_signals
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles

    _write(
        tmp_path,
        "helper_base.py",
        "from fxbt.algorithm import Algorithm\n"
        "class Base(Algorithm):\n"
        "    pass\n"
        "class Real(Base):\n"
        "    def signals(self, candles):\n"
        "        import numpy as np\n"
        "        from fxbt.signals import Signals\n"
        "        return Signals(\n"
        "            np.zeros(len(candles), dtype=np.int8)\n"
        "        )\n",
    )
    _write(
        tmp_path,
        "duck_on_candle.py",
        "class DuckOnCandle:\n    def on_candle(self, i, candles): return None\n",
    )
    registry = discover(tmp_path / "algos")

    candles = synthetic_candles(5, start="2024-01-01")
    for info in registry.values():
        try:
            result = compute_signals(info.cls(), candles)
        except TypeError as exc:
            if "neither a callable signals()" in str(exc):
                raise AssertionError(
                    f"{info.name} ({info.cls!r}) was discovered but "
                    "compute_signals() says it has neither signals() nor "
                    "on_candle()"
                ) from exc
            raise
        assert isinstance(result, Signals)


# ---------------------------------------------------------------------------
# R4 (architect decision, PR #13 correction round 1): a user file that
# raises SystemExit or an exception with an empty str() at import time
# must not break the §3.11 exit-code contract.
# ---------------------------------------------------------------------------


def test_user_file_calling_sys_exit_is_reported_not_propagated(tmp_path) -> None:
    bad_path = _write(tmp_path, "exits.py", "import sys\nsys.exit(3)\n")
    _write(tmp_path, "good.py", "class Good:\n    def signals(self, candles): pass\n")
    registry = discover(tmp_path / "algos")
    assert "good" in registry
    assert "sma_cross" in registry
    assert len(registry.errors) == 1
    error = registry.errors[0]
    assert error.path == str(bad_path)
    assert "3" in error.message


def test_user_file_calling_bare_sys_exit_is_reported(tmp_path) -> None:
    bad_path = _write(tmp_path, "bare_exit.py", "import sys\nsys.exit()\n")
    registry = discover(tmp_path / "algos")
    assert "sma_cross" in registry
    assert [e.path for e in registry.errors] == [str(bad_path)]


def test_keyboard_interrupt_during_import_propagates(tmp_path) -> None:
    _write(
        tmp_path,
        "interrupts.py",
        "raise KeyboardInterrupt()\n",
    )
    with pytest.raises(KeyboardInterrupt):
        discover(tmp_path / "algos")


def test_exception_with_empty_str_is_reported_as_type_name(tmp_path) -> None:
    bad_path = _write(
        tmp_path,
        "blank_error.py",
        "raise RuntimeError()\n",
    )
    registry = discover(tmp_path / "algos")
    assert [e.path for e in registry.errors] == [str(bad_path)]
    assert registry.errors[0].message == "RuntimeError"


def test_classes_imported_not_defined_in_a_user_file_are_not_listed(tmp_path) -> None:
    """A user file that merely imports a class (e.g. a built-in) must not
    register it a second time under that file's source path."""
    _write(
        tmp_path,
        "reexport.py",
        "from fxbt.examples.sma_cross import SmaCross\n",
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}
    assert registry["sma_cross"].source == BUILTIN_SOURCE


def test_private_file_is_skipped(tmp_path) -> None:
    _write(
        tmp_path,
        "_private.py",
        "class ShouldNotAppear:\n    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert set(registry) == {"sma_cross", "rsi_reversion", "donchian_atr"}


def test_private_class_name_is_skipped(tmp_path) -> None:
    _write(
        tmp_path,
        "has_private_class.py",
        "class _Hidden:\n    def signals(self, candles): pass\n"
        "class Visible:\n    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert "visible" in registry
    assert "_hidden" not in registry
    assert "hidden" not in registry


# ---------------------------------------------------------------------------
# Duplicate names
# ---------------------------------------------------------------------------


def test_user_algorithm_reusing_a_builtin_name_errors_naming_both_sources(tmp_path) -> None:
    path = _write(
        tmp_path,
        "dup.py",
        "class Dup:\n    name = 'sma_cross'\n    def signals(self, candles): pass\n",
    )
    with pytest.raises(DiscoveryError) as excinfo:
        discover(tmp_path / "algos")
    message = str(excinfo.value)
    assert "sma_cross" in message
    assert BUILTIN_SOURCE in message
    assert str(path) in message


def test_duplicate_name_across_two_user_files_errors(tmp_path) -> None:
    _write(tmp_path, "a.py", "class A:\n    name = 'shared'\n    def signals(self, c): pass\n")
    _write(tmp_path, "b.py", "class B:\n    name = 'shared'\n    def signals(self, c): pass\n")
    with pytest.raises(DiscoveryError, match="shared"):
        discover(tmp_path / "algos")


# ---------------------------------------------------------------------------
# Broken user files: non-fatal, reported with path, others still list
# ---------------------------------------------------------------------------


def test_syntax_error_file_is_reported_with_path_others_still_list(tmp_path) -> None:
    bad_path = _write(tmp_path, "broken.py", "def broken(\n")
    _write(
        tmp_path,
        "good.py",
        "class Good:\n    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    assert "good" in registry
    assert "sma_cross" in registry
    assert len(registry.errors) == 1
    error = registry.errors[0]
    assert error.path == str(bad_path)
    assert error.message  # non-empty: carries the underlying exception text


def test_import_error_file_is_reported_with_path_others_still_list(tmp_path) -> None:
    bad_path = _write(tmp_path, "broken_import.py", "import this_module_does_not_exist\n")
    registry = discover(tmp_path / "algos")
    assert "sma_cross" in registry
    assert [e.path for e in registry.errors] == [str(bad_path)]


def test_two_broken_files_are_both_reported(tmp_path) -> None:
    bad1 = _write(tmp_path, "broken1.py", "def broken(\n")
    bad2 = _write(tmp_path, "broken2.py", "import nope_does_not_exist\n")
    registry = discover(tmp_path / "algos")
    assert {e.path for e in registry.errors} == {str(bad1), str(bad2)}


# ---------------------------------------------------------------------------
# Invalid algorithm names
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_name", ["", "has space", "has-dash", "123start", "a/b", 5])
def test_invalid_name_attribute_raises_discovery_error(tmp_path, bad_name) -> None:
    if bad_name == "":
        # cls.name = "" is falsy, so it falls through to the auto
        # (always-valid) snake_case name instead of being validated as
        # an explicit override; covered by validate_algo_name directly.
        with pytest.raises(DiscoveryError):
            validate_algo_name(bad_name)
        return
    _write(
        tmp_path,
        "bad_name.py",
        f"class Weird:\n    name = {bad_name!r}\n    def signals(self, c): pass\n",
    )
    with pytest.raises(DiscoveryError):
        discover(tmp_path / "algos")


def test_validate_algo_name_accepts_identifiers() -> None:
    assert validate_algo_name("sma_cross") == "sma_cross"
    assert validate_algo_name("_private_ok") == "_private_ok"


@pytest.mark.parametrize("bad", ["", "bad name", "bad-name", "1bad", None, 3.0, "a/b"])
def test_validate_algo_name_rejects_bad_values(bad) -> None:
    with pytest.raises(DiscoveryError):
        validate_algo_name(bad)


# ---------------------------------------------------------------------------
# load_by_source
# ---------------------------------------------------------------------------


def test_load_by_source_builtin_returns_the_class() -> None:
    from fxbt.examples.sma_cross import SmaCross

    cls = load_by_source("sma_cross", BUILTIN_SOURCE)
    assert cls is SmaCross


def test_load_by_source_user_file_returns_the_class(tmp_path) -> None:
    path = _write(
        tmp_path,
        "my_algo.py",
        "class MyAlgo:\n    def signals(self, candles): pass\n",
    )
    cls = load_by_source("my_algo", str(path))
    assert cls.__name__ == "MyAlgo"


def test_load_by_source_unknown_name_in_builtin_raises() -> None:
    with pytest.raises(DiscoveryError, match="no_such_algo"):
        load_by_source("no_such_algo", BUILTIN_SOURCE)


def test_load_by_source_missing_file_raises() -> None:
    with pytest.raises(DiscoveryError):
        load_by_source("sma_cross", "/no/such/file/at/all.py")


def test_load_by_source_invalid_name_raises() -> None:
    with pytest.raises(DiscoveryError):
        load_by_source("not a valid name", BUILTIN_SOURCE)


def test_load_by_source_works_in_a_fresh_spawn_process(tmp_path) -> None:
    """Architect carry-over note (b): the offline guard only patches the
    in-process socket module (tests/conftest.py's autouse fixture), so a
    real `spawn` subprocess is not covered by it. This drives
    `load_by_source` through an actual `multiprocessing.get_context
    ("spawn")` worker process, inside a standalone script file run as
    `python <script>.py` (not a function defined in this test module:
    pickling a `spawn` target by reference requires the *originating*
    module to be re-importable in the child exactly as named, which
    depends on pytest's import-mode/rootdir and is not reliable across
    environments; a self-contained `__main__` script sidesteps that
    entirely, which is also why the production, not-yet-written T14/T15
    worker pool will likewise define its target in an importable
    `fxbt.*` module rather than inline). Proves `load_by_source` makes
    no network call on its own merits: it runs in a brand-new
    interpreter, with no mocked transport available at all, and still
    succeeds without hanging or erroring on a network call.
    """
    script = tmp_path / "spawn_builtin.py"
    script.write_text(
        "import multiprocessing as mp\n"
        "from fxbt.discovery import load_by_source, BUILTIN_SOURCE\n"
        "\n"
        "def _worker(q):\n"
        "    cls = load_by_source('sma_cross', BUILTIN_SOURCE)\n"
        "    q.put(cls.__name__)\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    ctx = mp.get_context('spawn')\n"
        "    q = ctx.Queue()\n"
        "    p = ctx.Process(target=_worker, args=(q,))\n"
        "    p.start()\n"
        "    print(q.get(timeout=30))\n"
        "    p.join(timeout=10)\n"
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SmaCross"


def test_load_by_source_user_file_works_in_a_fresh_spawn_process(tmp_path) -> None:
    algo_path = _write(
        tmp_path,
        "spawn_algo.py",
        "class SpawnAlgo:\n    def signals(self, candles): pass\n",
    )
    script = tmp_path / "spawn_user_file.py"
    script.write_text(
        "import multiprocessing as mp\n"
        "from fxbt.discovery import load_by_source\n"
        "\n"
        "def _worker(q, source):\n"
        "    cls = load_by_source('spawn_algo', source)\n"
        "    q.put(cls.__name__)\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    ctx = mp.get_context('spawn')\n"
        "    q = ctx.Queue()\n"
        f"    p = ctx.Process(target=_worker, args=(q, {str(algo_path)!r}))\n"
        "    p.start()\n"
        "    print(q.get(timeout=30))\n"
        "    p.join(timeout=10)\n"
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SpawnAlgo"


def test_load_by_source_subprocess_makes_no_network_call(tmp_path) -> None:
    """Belt-and-suspenders: drive the exact code path through a plain
    `python -c` subprocess (simpler than the script-file spawn tests
    above) and assert it exits 0 quickly, with no attempt to reach the
    network (which would hang or fail loudly against a live socket
    with no server listening)."""
    script = (
        "from fxbt.discovery import load_by_source, BUILTIN_SOURCE\n"
        "cls = load_by_source('sma_cross', BUILTIN_SOURCE)\n"
        "assert cls.__name__ == 'SmaCross'\n"
        "print('ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


# ---------------------------------------------------------------------------
# AlgoRegistry
# ---------------------------------------------------------------------------


def test_algo_registry_is_a_plain_dict_subclass() -> None:
    registry = discover()
    assert isinstance(registry, dict)
    assert list(registry.items())  # at least sma_cross
    assert hasattr(registry, "errors")
