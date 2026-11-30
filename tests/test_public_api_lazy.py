"""Behavior tests for the lazy public API in src/fxbt/__init__.py.

Uses fake modules injected into sys.modules (monkeypatch) so these tests
do not depend on any of the real submodules existing yet.

fxbt.__getattr__ is frozen (docs/PLAN.md: no edits to src/fxbt/__init__.py
after T1) and caches whatever it resolves into fxbt.__dict__ via
globals()[name] = value. Any test that triggers that caching for a name
backed by a fake module must undo it, or the fake sentinel leaks into
every later test in the same pytest session (including T20's
test_public_api.py, which checks that every name resolves for real).
`_isolated_fxbt_namespace` is the one helper used by every test in this
file: it snapshots fxbt.__dict__ before the test body runs and, on exit,
deletes any key that was added and restores any key whose value changed.
An autouse fixture wraps every test in this module with it, so no test
has to opt in, and `test_isolation_helper_does_not_leak_faked_names`
(below) is a regression test that the helper itself actually cleans up.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

import fxbt


@contextmanager
def _isolated_fxbt_namespace() -> Iterator[None]:
    """Snapshot fxbt.__dict__, yield, then undo anything the body cached.

    Keys present in `fxbt.__dict__` before the block runs are restored to
    their original value; keys that did not exist before are deleted.
    This is what makes it safe for a test to trigger
    `fxbt.__getattr__`'s caching behavior on a fake module without
    leaking that fake into later tests.
    """
    before = dict(fxbt.__dict__)
    try:
        yield
    finally:
        for key in list(fxbt.__dict__.keys()):
            if key not in before:
                del fxbt.__dict__[key]
        fxbt.__dict__.update(before)


@pytest.fixture(autouse=True)
def _restore_fxbt_namespace() -> Iterator[None]:
    """Apply `_isolated_fxbt_namespace` around every test in this file."""
    with _isolated_fxbt_namespace():
        yield


def test_isolation_helper_does_not_leak_faked_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression test for the leak the architect flagged (PR #3, M1).

    Inside the helper, inject a fake module and access the lazy name so
    fxbt.__getattr__ caches it into fxbt.__dict__. After the helper exits,
    the name must be gone again (or restored to whatever it was before).
    """
    name = "assert_no_lookahead"
    assert name not in fxbt.__dict__, "test setup assumption violated"

    with _isolated_fxbt_namespace():
        sentinel = object()
        fake_module = types.SimpleNamespace(**{name: sentinel})
        monkeypatch.setitem(sys.modules, "fxbt.testing", fake_module)

        assert getattr(fxbt, name) is sentinel
        assert name in fxbt.__dict__  # confirms __getattr__ really cached it

    assert name not in fxbt.__dict__


# All 17 _LAZY_API entries from src/fxbt/__init__.py (docs/PLAN.md §3.9),
# as (public_name, fake_module_path, attribute_name_on_that_module).
# pip_size is the one aliased name: it resolves through
# fxbt.instruments.resolve_pip_size, not fxbt.instruments.pip_size.
# This list is hardcoded rather than read from fxbt._LAZY_API/_ALIASES so
# that a mutation to the real mapping is actually caught instead of the
# test silently tracking the mutant.
_ALL_LAZY_API_ENTRIES = [
    ("Candles", "fxbt.candles", "Candles"),
    ("Signals", "fxbt.signals", "Signals"),
    ("Algorithm", "fxbt.algorithm", "Algorithm"),
    ("compute_signals", "fxbt.algorithm", "compute_signals"),
    ("backtest", "fxbt.engine", "backtest"),
    ("backtest_signals", "fxbt.engine", "backtest_signals"),
    ("BacktestResult", "fxbt.engine", "BacktestResult"),
    ("compute_stats", "fxbt.stats", "compute_stats"),
    ("equity_curve", "fxbt.stats", "equity_curve"),
    ("synthetic_candles", "fxbt.synthetic", "synthetic_candles"),
    ("pip_size", "fxbt.instruments", "resolve_pip_size"),
    ("load_candles", "fxbt.cache", "load_candles"),
    ("fetch", "fxbt.oanda.fetcher", "fetch"),
    ("load_config", "fxbt.config", "load_config"),
    ("RunConfig", "fxbt.config", "RunConfig"),
    ("run_batch", "fxbt.batch", "run_batch"),
    ("assert_no_lookahead", "fxbt.testing", "assert_no_lookahead"),
]

assert len(_ALL_LAZY_API_ENTRIES) == 17


@pytest.mark.parametrize("name,module_path,attr_name", _ALL_LAZY_API_ENTRIES)
def test_lazy_name_resolves_to_its_source_module_attribute(
    monkeypatch: pytest.MonkeyPatch, name: str, module_path: str, attr_name: str
) -> None:
    sentinel = object()
    fake_module = types.SimpleNamespace(**{attr_name: sentinel})
    monkeypatch.setitem(sys.modules, module_path, fake_module)
    if "." in module_path:
        # Also register the parent package (e.g. fxbt.oanda) so that
        # importlib.import_module("fxbt.oanda.fetcher") does not try to
        # really import the (not yet existing) parent package first.
        parent = module_path.rsplit(".", 1)[0]
        monkeypatch.setitem(sys.modules, parent, types.SimpleNamespace())

    assert getattr(fxbt, name) is sentinel


def test_indicators_resolves_to_the_module_object() -> None:
    """fxbt.indicators is the real module now that T6 has written it.

    Before T6, src/fxbt/indicators.py did not exist, so the only way to
    observe fxbt.indicators was through fxbt.__getattr__ picking up a
    fake entry injected into sys.modules. Now that the real submodule
    exists, Python's own import machinery binds "indicators" onto the
    fxbt package as soon as anything imports it (exactly like any other
    package submodule), which happens before __getattr__ is ever
    consulted and sys.modules monkeypatching has no further effect on
    it. So this now checks the real module and its public names
    directly instead of re-running the (now meaningless) fake-module
    substitution. `test_indicators_getattr_branch_resolves_through_lazy_import`
    below separately exercises the `__getattr__` branch itself.
    """
    import fxbt.indicators as real_indicators

    assert fxbt.indicators is real_indicators
    for name in (
        "sma",
        "rolling_mean_prev",
        "rsi",
        "atr",
        "rolling_max_prev",
        "rolling_min_prev",
        "cross_above",
        "cross_below",
    ):
        assert hasattr(fxbt.indicators, name), f"fxbt.indicators.{name} is missing"


def test_indicators_getattr_branch_resolves_through_lazy_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the `fxbt.__getattr__` "indicators" branch itself (F4).

    `test_indicators_resolves_to_the_module_object` above imports
    `fxbt.indicators` first, which means Python's own import machinery
    binds the attribute before `__getattr__` is ever consulted -- a
    mutant that deletes the `if name == "indicators":` branch from the
    frozen `fxbt/__init__.py` survives that test untouched. This test
    removes the cached attribute and substitutes a fake module in
    `sys.modules`, so the only way `fxbt.indicators` can resolve to the
    fake is through `__getattr__`'s own "indicators" branch running
    `importlib.import_module("fxbt.indicators")`.
    """
    monkeypatch.delattr(fxbt, "indicators", raising=False)
    fake_module = types.SimpleNamespace(sma=object())
    monkeypatch.setitem(sys.modules, "fxbt.indicators", fake_module)

    assert fxbt.indicators is fake_module


def test_unknown_name_raises_attribute_error() -> None:
    name = "this_name_does_not_exist_anywhere"
    with pytest.raises(AttributeError):
        getattr(fxbt, name)
