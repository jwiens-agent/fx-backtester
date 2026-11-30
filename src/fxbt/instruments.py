"""Pip size resolution (docs/PLAN.md §3.3)."""

from __future__ import annotations

import json
import re
from pathlib import Path

_INSTRUMENT_RE = re.compile(r"^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$")


def pip_size_from_location(pip_location: int) -> float:
    """Return the pip size implied by OANDA's `pipLocation` field.

    `10.0 ** pip_location`, so -4 gives 0.0001 and -2 gives 0.01.
    """
    return 10.0**pip_location


def fallback_pip_size(instrument: str) -> float:
    """Return the fallback pip size for `instrument` (e.g. "EUR_USD").

    0.01 if the quote currency (after the underscore) is JPY, 0.0001
    otherwise. Raises ValueError if the instrument name is not of the
    form `^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$`.
    """
    if not _INSTRUMENT_RE.match(instrument):
        raise ValueError(
            f"invalid instrument name {instrument!r}; expected the form 'BASE_QUOTE', "
            "e.g. 'EUR_USD'"
        )
    quote = instrument.rsplit("_", 1)[1]
    return 0.01 if quote == "JPY" else 0.0001


def resolve_pip_size(instrument: str, cache_dir: str | Path | None = None) -> tuple[float, str]:
    """Return (pip_size, source) where source is "oanda" or "fallback".

    Uses `pipLocation` from `<cache_dir>/oanda/instruments.json` when that
    file exists and has an entry for `instrument`; otherwise falls back to
    `fallback_pip_size`.
    """
    if cache_dir is not None:
        instruments_path = Path(cache_dir) / "oanda" / "instruments.json"
        if instruments_path.exists():
            try:
                data = json.loads(instruments_path.read_text())
            except (json.JSONDecodeError, OSError):
                data = None
            if data is not None:
                entry = data.get("instruments", {}).get(instrument)
                if entry is not None and "pipLocation" in entry:
                    return pip_size_from_location(entry["pipLocation"]), "oanda"

    return fallback_pip_size(instrument), "fallback"
