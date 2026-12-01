"""T20 acceptance: every name in docs/PLAN.md §3.9 really resolves.

Unlike `tests/test_public_api_lazy.py` (which fakes each backing submodule
to test the `fxbt.__getattr__` *mechanism* in isolation), this module
imports the real `fxbt` package and checks that every public name
actually resolves to a real, usable object -- the end-to-end version of
the same claim. It never injects a fake submodule into `sys.modules`.

A caching caveat that *does* matter here: `fxbt.__getattr__` caches
whatever it resolves directly into `fxbt.__dict__` (`globals()[name] =
value`), and that cache is process-global and persists for the rest of
the pytest session (test files in one `pytest` run share one `fxbt`
module object). `test_public_api_lazy.py` relies on each lazy name being
*uncached* so it can inject a fake module into `sys.modules` and observe
`fxbt.__getattr__` pick it up; if this module runs first (alphabetically,
`test_public_api.py` sorts before `test_public_api_lazy.py`) and resolves
every real name via plain attribute access, every one of those names
would already be cached to its *real* value by the time
`test_public_api_lazy.py` runs, and its monkeypatched fakes would never
be consulted -- silently breaking that file's own tests case. The
`_restore_fxbt_namespace` autouse fixture below undoes exactly that: it
snapshots `fxbt.__dict__` before each test here and restores it
afterwards, so this module's own real-resolution caching never survives
past the test that triggered it.
"""

from __future__ import annotations

import inspect
from collections.abc import Iterator

import pytest

import fxbt


@pytest.fixture(autouse=True)
def _restore_fxbt_namespace() -> Iterator[None]:
    """Undo any `fxbt.__getattr__` caching this module's own tests trigger.

    See the module docstring: resolving a lazy name via `getattr`/plain
    attribute access caches it into `fxbt.__dict__` for the rest of the
    process, which would otherwise leak into (and break)
    `tests/test_public_api_lazy.py`'s monkeypatch-based tests.
    """
    before = dict(fxbt.__dict__)
    try:
        yield
    finally:
        for key in list(fxbt.__dict__.keys()):
            if key not in before:
                del fxbt.__dict__[key]
        fxbt.__dict__.update(before)


# docs/PLAN.md §3.9: the full lazy public API, one row per name. Each
# entry also says what *kind* of object it resolves to, so a mutation
# that makes a name resolve to e.g. a submodule by accident instead of
# the class/function it should be is caught too.
_EXPECTED_CALLABLE_OR_CLASS_NAMES = [
    "Candles",
    "Signals",
    "Algorithm",
    "compute_signals",
    "backtest",
    "backtest_signals",
    "BacktestResult",
    "compute_stats",
    "equity_curve",
    "synthetic_candles",
    "pip_size",
    "load_candles",
    "fetch",
    "load_config",
    "RunConfig",
    "run_batch",
    "assert_no_lookahead",
]

assert len(_EXPECTED_CALLABLE_OR_CLASS_NAMES) == 17


def test_every_plan_3_9_name_is_present_on_fxbt() -> None:
    missing = [name for name in _EXPECTED_CALLABLE_OR_CLASS_NAMES if not hasattr(fxbt, name)]
    assert not missing, f"fxbt is missing public API names: {missing}"


def test_every_plan_3_9_name_resolves_without_raising() -> None:
    """getattr must not raise for any documented name (mutant: a typo'd module path)."""
    for name in _EXPECTED_CALLABLE_OR_CLASS_NAMES:
        value = getattr(fxbt, name)
        assert value is not None, f"fxbt.{name} resolved to None"


def test_every_plan_3_9_name_is_callable_or_a_class() -> None:
    """Every one of these 17 names is a class or a function -- never a bare module/constant."""
    for name in _EXPECTED_CALLABLE_OR_CLASS_NAMES:
        value = getattr(fxbt, name)
        assert (
            inspect.isclass(value) or inspect.isfunction(value) or callable(value)
        ), f"fxbt.{name} resolved to {value!r}, which is neither a class nor callable"


def test_indicators_is_a_public_module() -> None:
    assert hasattr(fxbt, "indicators")
    assert inspect.ismodule(fxbt.indicators)
    # Spot-check a couple of the documented indicator functions exist on it
    # (docs/PLAN.md §3.9/§6 T6), so a mutant that makes fxbt.indicators
    # resolve to some *other*, empty module does not pass vacuously.
    for fn_name in ("sma", "rsi", "atr", "cross_above", "cross_below"):
        assert hasattr(fxbt.indicators, fn_name), f"fxbt.indicators.{fn_name} is missing"


def test_pip_size_is_aliased_to_resolve_pip_size() -> None:
    """docs/PLAN.md §3.9: `pip_size` aliases `fxbt.instruments.resolve_pip_size`."""
    from fxbt.instruments import resolve_pip_size

    assert fxbt.pip_size is resolve_pip_size


def test_candles_signals_backtest_engine_round_trip() -> None:
    """A real, tiny round trip through several of the names at once.

    Not exhaustive (the real unit tests for each module already cover
    their behavior in depth) -- this just proves the names resolve to
    objects that actually interoperate, not just objects of the right
    *type* that happen to be unusable together.
    """
    candles = fxbt.synthetic_candles(200, start="2024-01-01", granularity="H1", seed=0)
    assert isinstance(candles, fxbt.Candles)

    class _AlwaysFlat:
        name = "always_flat"

        def signals(self, candles: fxbt.Candles) -> fxbt.Signals:
            import numpy as np

            return fxbt.Signals(action=np.zeros(len(candles), dtype=np.int8))

    algo = _AlwaysFlat()
    signals = fxbt.compute_signals(algo, candles)
    assert isinstance(signals, fxbt.Signals)

    result = fxbt.backtest_signals(signals, candles)
    assert isinstance(result, fxbt.BacktestResult)

    stats = fxbt.compute_stats(result)
    assert stats["trades"] == 0

    times, cum_pips = fxbt.equity_curve(result)
    assert len(times) == len(cum_pips) >= 1

    fxbt.assert_no_lookahead(algo, candles)


def test_pip_size_resolves_known_instruments() -> None:
    size, source = fxbt.pip_size("EUR_USD")
    assert size == 0.0001
    assert source == "fallback"

    size, source = fxbt.pip_size("USD_JPY")
    assert size == 0.01
    assert source == "fallback"


def test_run_config_and_load_config_names_are_the_config_module() -> None:
    import fxbt.config

    assert fxbt.RunConfig is fxbt.config.RunConfig
    assert fxbt.load_config is fxbt.config.load_config


def test_fetch_is_the_oanda_fetcher_function() -> None:
    import fxbt.oanda.fetcher

    assert fxbt.fetch is fxbt.oanda.fetcher.fetch


def test_run_batch_is_the_batch_module_function() -> None:
    import fxbt.batch

    assert fxbt.run_batch is fxbt.batch.run_batch


def test_load_candles_is_the_cache_module_function() -> None:
    import fxbt.cache

    assert fxbt.load_candles is fxbt.cache.load_candles


def test_unknown_name_still_raises_attribute_error() -> None:
    """Sanity check that the lazy mechanism still rejects names not in §3.9."""
    with pytest.raises(AttributeError):
        fxbt.this_is_not_a_real_public_name  # noqa: B018 - deliberately triggers __getattr__
