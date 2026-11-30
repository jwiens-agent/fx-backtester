"""Rounding, null and display formatting for reports (docs/PLAN.md §3.13).

Two different things are called "formatting" here, and they must not be
confused:

- `round6` is the *serialization* rounding ("Pip values and prices are
  rounded once with `round(x, 6)` before serialization, so float noise
  such as 19.999999998 does not appear"). It is applied once to the
  values that go into `trades.csv`/`run.json`, and CSV/JSON are written
  from that same rounded value (never two independently-rounded copies
  that could disagree).
- The `fmt_*` functions are *display* formatting for `report.html` only:
  pips to 1 decimal, prices to the instrument's display precision, and
  `win_rate` as a percentage. They never touch the underlying value used
  for CSV/JSON.
"""

from __future__ import annotations

import html
import math

__all__ = [
    "round6",
    "display_precision",
    "fmt_pips",
    "fmt_price",
    "fmt_percent",
    "fmt_profit_factor",
    "fmt_int",
    "fmt_bool",
    "fmt_plain",
    "escape",
    "require_finite",
]


def require_finite(value: object, what: str) -> None:
    """Raise ValueError if `value` is a non-finite float (NaN/Inf).

    `bool`/`int`/`str`/`None` all pass through untouched; only an actual
    float (or something that looks like one) is checked. This is the
    guard that keeps NaN/Infinity out of both JSON (`json.dump(...,
    allow_nan=False)` on its own only raises when *actually* asked to
    serialize the value; CSV has no such built-in guard at all, so every
    numeric field written to `trades.csv`/`equity.csv` must pass through
    here first) and CSV (which would otherwise happily write the literal
    string "nan"/"inf").
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{what}: non-finite value {value!r} is not allowed in a report")


def round6(value: float | None) -> float | None:
    """Round `value` to 6 decimal places, once, for serialization.

    `None` passes through unchanged (the §3.6 "no trades"/"no wins" null
    case). Raises ValueError if `value` is NaN or infinite: a non-finite
    pip value or price should never reach a report in the first place,
    and rounding a NaN/Inf silently would just push the problem one step
    further down into the CSV/JSON writers.
    """
    if value is None:
        return None
    require_finite(float(value), "round6")
    return round(float(value), 6)


def display_precision(instrument: str) -> int:
    """Return the display precision for `instrument` (§3.13): 3 for a
    JPY quote currency, 5 otherwise (the same split `fallback_pip_size`
    uses, but for display digits rather than the pip size itself).
    """
    if not isinstance(instrument, str) or "_" not in instrument:
        raise ValueError(f"invalid instrument name {instrument!r}; expected the form 'BASE_QUOTE'")
    quote = instrument.rsplit("_", 1)[1]
    return 3 if quote == "JPY" else 5


def fmt_pips(value: float | None) -> str:
    """Format a pip value to 1 decimal, or "n/a" for None."""
    if value is None:
        return "n/a"
    require_finite(float(value), "fmt_pips")
    return f"{float(value):.1f}"


def fmt_price(value: float | None, instrument: str) -> str:
    """Format a price to the instrument's display precision, or "n/a"."""
    if value is None:
        return "n/a"
    require_finite(float(value), "fmt_price")
    precision = display_precision(instrument)
    return f"{float(value):.{precision}f}"


def fmt_percent(value: float | None) -> str:
    """Format a 0..1 ratio as a percentage to 1 decimal, or "n/a"."""
    if value is None:
        return "n/a"
    require_finite(float(value), "fmt_percent")
    return f"{float(value) * 100:.1f}%"


def fmt_profit_factor(value: float | None, wins: int) -> str:
    """Format `profit_factor`: "∞" when null with wins, "n/a" when null
    without wins (§3.13), else the ratio to 2 decimals.
    """
    if value is None:
        return "\u221e" if wins else "n/a"
    require_finite(float(value), "fmt_profit_factor")
    return f"{float(value):.2f}"


def fmt_int(value: int) -> str:
    """Format a plain integer stat value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"fmt_int expects an int, got {type(value).__name__}")
    return str(value)


def fmt_bool(value: bool) -> str:
    """Format a plain boolean stat value as "true"/"false"."""
    if not isinstance(value, bool):
        raise TypeError(f"fmt_bool expects a bool, got {type(value).__name__}")
    return "true" if value else "false"


def fmt_plain(value: object) -> str:
    """Format any other plain scalar (e.g. an ISO timestamp string)."""
    return str(value)


def escape(value: object) -> str:
    """HTML-escape `value` after stringifying it (quotes included, so
    the result is also safe inside an attribute, not just text)."""
    return html.escape(str(value), quote=True)
