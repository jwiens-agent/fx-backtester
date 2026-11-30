"""Pip size resolution (docs/PLAN.md §3.3)."""

from __future__ import annotations

import json
import re
from pathlib import Path

_INSTRUMENT_RE = re.compile(r"^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$")

# Plausible OANDA pipLocation range: -4 (e.g. EUR_USD) through -2 (JPY
# pairs) are the common cases, but allow some headroom either side
# rather than hard-coding the exact two values. Outside this range the
# derived pip size would be implausible (far too large or, via float
# underflow, zero), so treat it like any other malformed entry.
_PIP_LOCATION_MIN = -10
_PIP_LOCATION_MAX = 0


def validate_instrument_name(instrument: str) -> None:
    """Raise ValueError unless `instrument` matches the §3.3 name form.

    Uses `fullmatch` (not `match`), so a trailing newline or any other
    trailing character is rejected, not just an invalid prefix.
    """
    if not isinstance(instrument, str) or not _INSTRUMENT_RE.fullmatch(instrument):
        raise ValueError(
            f"invalid instrument name {instrument!r}; expected the form 'BASE_QUOTE', "
            "e.g. 'EUR_USD'"
        )


def pip_size_from_location(pip_location: int) -> float:
    """Return the pip size implied by OANDA's `pipLocation` field.

    `10.0 ** pip_location`, so -4 gives 0.0001 and -2 gives 0.01.
    """
    return 10.0**pip_location


def fallback_pip_size(instrument: str) -> float:
    """Return the fallback pip size for `instrument` (e.g. "EUR_USD").

    0.01 if the quote currency (after the underscore) is JPY, 0.0001
    otherwise. Raises ValueError if the instrument name is not of the
    form `^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$` (checked with `fullmatch`, so
    trailing characters such as a newline are rejected too).
    """
    validate_instrument_name(instrument)
    quote = instrument.rsplit("_", 1)[1]
    return 0.01 if quote == "JPY" else 0.0001


def _oanda_pip_size(instruments_path: Path, instrument: str) -> float | None:
    """Return the pip size for `instrument` from `instruments_path`, or None.

    Treats any structurally malformed file (wrong JSON shape, wrong
    field types, non-UTF-8 bytes, an overflowing pipLocation) the same
    as a missing or corrupt file: return None so the caller falls back.
    No AttributeError/TypeError/OverflowError/UnicodeDecodeError escapes.
    """
    try:
        data = json.loads(instruments_path.read_text(encoding="utf-8"))
    except (ValueError, OSError, RecursionError):
        # ValueError covers json.JSONDecodeError and UnicodeDecodeError
        # (both subclass ValueError). RecursionError is what the stdlib
        # json decoder raises on a pathologically deep structure (e.g.
        # a file of a hundred thousand "[").
        return None

    if not isinstance(data, dict):
        return None
    instruments = data.get("instruments")
    if not isinstance(instruments, dict):
        return None
    entry = instruments.get(instrument)
    if not isinstance(entry, dict):
        return None

    pip_location = entry.get("pipLocation")
    # `type(...) is int`, not isinstance: bool is a subclass of int and
    # must be rejected; float must be rejected too.
    if type(pip_location) is not int:
        return None
    if not (_PIP_LOCATION_MIN <= pip_location <= _PIP_LOCATION_MAX):
        return None

    try:
        size = pip_size_from_location(pip_location)
    except OverflowError:
        return None
    if not (0 < size < float("inf")):
        return None
    return size


def resolve_pip_size(instrument: str, cache_dir: str | Path | None = None) -> tuple[float, str]:
    """Return (pip_size, source) where source is "oanda" or "fallback".

    Uses `pipLocation` from `<cache_dir>/oanda/instruments.json` when that
    file exists and has a well-formed entry for `instrument`; otherwise
    falls back to `fallback_pip_size`. The instrument name is validated
    on every path, including when the "oanda" source is used.
    """
    validate_instrument_name(instrument)

    if cache_dir is not None:
        instruments_path = Path(cache_dir) / "oanda" / "instruments.json"
        if instruments_path.exists():
            size = _oanda_pip_size(instruments_path, instrument)
            if size is not None:
                return size, "oanda"

    return fallback_pip_size(instrument), "fallback"
