"""fxbt: fast backtesting of user-written Python trading algorithms.

The public API is resolved lazily through module __getattr__ so that later
tasks can add names without editing this file again (see docs/PLAN.md §3.9).
"""

from __future__ import annotations

__version__ = "0.1.0"

# name -> submodule that defines it
_LAZY_API: dict[str, str] = {
    "Candles": "candles",
    "Signals": "signals",
    "Algorithm": "algorithm",
    "compute_signals": "algorithm",
    "backtest": "engine",
    "backtest_signals": "engine",
    "BacktestResult": "engine",
    "compute_stats": "stats",
    "equity_curve": "stats",
    "synthetic_candles": "synthetic",
    "pip_size": "instruments",
    "load_candles": "cache",
    "fetch": "oanda.fetcher",
    "load_config": "config",
    "RunConfig": "config",
    "run_batch": "batch",
    "assert_no_lookahead": "testing",
}

# names that are aliased to a different attribute name in their module
_ALIASES: dict[str, str] = {
    "pip_size": "resolve_pip_size",
}

__all__ = sorted([*_LAZY_API.keys(), "indicators"])


def __getattr__(name: str) -> object:
    if name == "indicators":
        import importlib

        module = importlib.import_module("fxbt.indicators")
        globals()[name] = module
        return module

    module_name = _LAZY_API.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    import importlib

    module = importlib.import_module(f"fxbt.{module_name}")
    attr_name = _ALIASES.get(name, name)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
