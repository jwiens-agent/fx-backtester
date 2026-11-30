"""Behavior tests for the lazy public API in src/fxbt/__init__.py.

Uses fake modules injected into sys.modules (monkeypatch) so these tests
do not depend on any of the real submodules existing yet. Mapping-cache
entries that fxbt.__getattr__ writes into fxbt.__dict__ are removed again
with monkeypatch.delitem so each test gets a fresh lookup.
"""

from __future__ import annotations

import sys
import types

import pytest

import fxbt


def _fresh_lookup(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Ensure `name` is not already cached on the fxbt module from a
    previous access, so this test's monkeypatched module is actually used."""
    monkeypatch.delitem(fxbt.__dict__, name, raising=False)


def test_pip_size_resolves_through_the_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_resolve_pip_size = object()
    fake_instruments = types.SimpleNamespace(resolve_pip_size=fake_resolve_pip_size)
    monkeypatch.setitem(sys.modules, "fxbt.instruments", fake_instruments)
    _fresh_lookup(monkeypatch, "pip_size")

    assert fxbt.pip_size is fake_resolve_pip_size


# One representative name per §3.9 source module, including fetch (which
# lives in a nested module, fxbt.oanda.fetcher).
_ONE_NAME_PER_MODULE = [
    ("Candles", "fxbt.candles"),
    ("Signals", "fxbt.signals"),
    ("Algorithm", "fxbt.algorithm"),
    ("backtest", "fxbt.engine"),
    ("compute_stats", "fxbt.stats"),
    ("synthetic_candles", "fxbt.synthetic"),
    ("load_candles", "fxbt.cache"),
    ("fetch", "fxbt.oanda.fetcher"),
    ("load_config", "fxbt.config"),
    ("run_batch", "fxbt.batch"),
    ("assert_no_lookahead", "fxbt.testing"),
]


@pytest.mark.parametrize("name,module_path", _ONE_NAME_PER_MODULE)
def test_lazy_name_resolves_to_its_source_module_attribute(
    monkeypatch: pytest.MonkeyPatch, name: str, module_path: str
) -> None:
    sentinel = object()
    fake_module = types.SimpleNamespace(**{name: sentinel})
    monkeypatch.setitem(sys.modules, module_path, fake_module)
    if "." in module_path:
        # Also register the parent package (e.g. fxbt.oanda) so that
        # importlib.import_module("fxbt.oanda.fetcher") does not try to
        # really import the (not yet existing) parent package first.
        parent = module_path.rsplit(".", 1)[0]
        monkeypatch.setitem(sys.modules, parent, types.SimpleNamespace())
    _fresh_lookup(monkeypatch, name)

    assert getattr(fxbt, name) is sentinel


def test_indicators_resolves_to_the_module_object(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_indicators_module = types.SimpleNamespace(some_indicator=object())
    monkeypatch.setitem(sys.modules, "fxbt.indicators", fake_indicators_module)
    _fresh_lookup(monkeypatch, "indicators")

    assert fxbt.indicators is fake_indicators_module


def test_unknown_name_raises_attribute_error() -> None:
    name = "this_name_does_not_exist_anywhere"
    with pytest.raises(AttributeError):
        getattr(fxbt, name)
