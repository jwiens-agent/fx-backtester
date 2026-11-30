"""Time and granularity helpers (docs/PLAN.md §3.1).

Times are UTC `datetime64[s]`. Every range is half-open: `[from, to)`.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import numpy as np

GRANULARITY_SECONDS: dict[str, int] = {
    "S5": 5,
    "S10": 10,
    "S15": 15,
    "S30": 30,
    "M1": 60,
    "M2": 2 * 60,
    "M4": 4 * 60,
    "M5": 5 * 60,
    "M10": 10 * 60,
    "M15": 15 * 60,
    "M30": 30 * 60,
    "H1": 60 * 60,
    "H2": 2 * 60 * 60,
    "H3": 3 * 60 * 60,
    "H4": 4 * 60 * 60,
    "H6": 6 * 60 * 60,
    "H8": 8 * 60 * 60,
    "H12": 12 * 60 * 60,
    "D": 24 * 60 * 60,
    "W": 7 * 24 * 60 * 60,
    "M": 31 * 24 * 60 * 60,
}


def granularity_seconds(granularity: str) -> int:
    """Return the number of seconds in one candle of `granularity`.

    Raises ValueError listing the valid granularities if `granularity` is
    not one of the OANDA enum values in GRANULARITY_SECONDS.
    """
    try:
        return GRANULARITY_SECONDS[granularity]
    except KeyError:
        valid = ", ".join(sorted(GRANULARITY_SECONDS, key=GRANULARITY_SECONDS.__getitem__))
        raise ValueError(
            f"invalid granularity {granularity!r}; valid granularities: {valid}"
        ) from None


def parse_utc(value: str | date | datetime) -> np.datetime64:
    """Parse a date/datetime value into a UTC np.datetime64[s].

    Accepts:
    - a `date` (treated as midnight UTC)
    - a naive `datetime` (treated as UTC)
    - an aware `datetime` (converted to UTC)
    - a string: "YYYY-MM-DD", an ISO datetime, or an ISO datetime with an
      offset (e.g. "2024-01-01T00:00:00+02:00" or with a "Z"/"z" suffix).

    Naive values are treated as UTC; this is documented behavior, not an
    assumption the caller has to guess at.

    Fractional seconds are floored (not rounded or truncated toward
    zero), including for instants before 1970-01-01, consistently with
    `to_iso`.
    """
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day, tzinfo=UTC)
    elif isinstance(value, str):
        text = value.strip()
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"cannot parse {value!r} as a UTC date/datetime") from exc
    else:
        raise TypeError(f"cannot parse value of type {type(value).__name__} as a date/datetime")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    else:
        dt = dt.astimezone(UTC)

    # Floor (not `int(...)`, which truncates toward zero and would round
    # pre-epoch fractional seconds the wrong way).
    epoch_s = math.floor(dt.timestamp())
    return np.datetime64(epoch_s, "s")


def to_iso(t: np.datetime64 | int | np.integer) -> str:
    """Format a UTC time as "YYYY-MM-DDTHH:MM:SSZ".

    Raises TypeError for a bool (bool is not an accepted time type, even
    though it is technically an int subclass) or any other unsupported
    type, and ValueError for `NaT`.
    """
    if isinstance(t, bool):
        raise TypeError("to_iso does not accept bool")
    if isinstance(t, int | np.integer):
        dt64 = np.datetime64(int(t), "s")
    elif isinstance(t, np.datetime64):
        if np.isnat(t):
            raise ValueError("to_iso does not accept NaT")
        dt64 = t.astype("datetime64[s]")
    else:
        raise TypeError(f"cannot format value of type {type(t).__name__} as ISO 8601")
    dt = datetime.fromtimestamp(int(dt64.astype("int64")), tz=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
