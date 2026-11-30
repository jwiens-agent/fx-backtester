"""Candle cache store (docs/PLAN.md §3.7): a local, coverage-tracked cache.

Layout::

    <cache_dir>/
      oanda/
        instruments.json
        <INSTRUMENT>/<GRANULARITY>/
          coverage.json
          <YYYY>.npz

`instrument` and `granularity` are **validated before any filesystem path is
built** (`_dataset_dir` is the single choke point every public function
routes through). `validate_instrument_name` uses `fullmatch` against
`^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$`, and `granularity_seconds` only accepts the
exact OANDA enum keys, so neither value can ever contain a path separator,
`..`, a NUL byte, a leading slash or a trailing newline: anything outside
that character set is rejected with `ValueError` before a single `Path` is
constructed, let alone touched on disk. This is what keeps path traversal
impossible, not an allowlist check bolted on afterwards.

The cache never stores or reads a token or account ID: `store`/`load_candles`
only ever see `Candles` (numeric arrays) and plain instrument/granularity
strings, and `coverage.json`/`instruments.json` hold only coverage metadata
and `pipLocation`-style instrument info.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime
from pathlib import Path

import numpy as np

from fxbt.candles import Candles
from fxbt.instruments import validate_instrument_name
from fxbt.timeutil import granularity_seconds, parse_utc

logger = logging.getLogger("fxbt.cache")

__all__ = [
    "ALIGNMENT",
    "CacheMiss",
    "PRICE",
    "load_candles",
    "missing_intervals",
    "read_instruments",
    "store",
    "write_instruments",
]

_SCHEMA = 1
_SHARD_COLUMNS = ("time", "open", "high", "low", "close", "volume")
_EPOCH_YEAR = 1970

#: Fixed §3.8 OANDA candle request parameters (PLAN.md §3.7/§3.8, R7): v1
#: always uses these exact values, so they are constants here rather than
#: caller input. `store()` writes them into every `coverage.json`; T12's
#: fetcher may import them for the request parameters it sends OANDA.
PRICE = "M"
ALIGNMENT = {
    "dailyAlignment": 17,
    "alignmentTimezone": "America/New_York",
    "weeklyAlignment": "Friday",
}


class CacheMiss(LookupError):
    """Raised by `load_candles` when part of `[start, end)` is not covered."""

    def __init__(
        self,
        instrument: str,
        granularity: str,
        missing: list[tuple[np.datetime64, np.datetime64]],
    ) -> None:
        self.instrument = instrument
        self.granularity = granularity
        self.missing = missing
        ranges = ", ".join(f"[{s}, {e})" for s, e in missing)
        super().__init__(f"cache miss for {instrument} {granularity}: missing range(s) {ranges}")


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def _epoch_s(value: str | date | datetime | np.datetime64 | int) -> int:
    """Parse any of the time types this module accepts into an int epoch second."""
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            raise ValueError("cache: time value must not be NaT")
        return int(value.astype("datetime64[s]").astype("int64"))
    if isinstance(value, int | np.integer) and not isinstance(value, bool):
        return int(value)
    return int(parse_utc(value).astype("int64"))


def _year_of_epoch_s(epoch_s: int) -> int:
    return int(np.datetime64(epoch_s, "s").astype("datetime64[Y]").astype("int64")) + _EPOCH_YEAR


# ---------------------------------------------------------------------------
# Interval arithmetic: sorted, merged, half-open [start, end) pairs of ints
# ---------------------------------------------------------------------------


def _normalize_intervals(intervals: list) -> list[tuple[int, int]]:
    """Sort by start, drop empty/malformed entries, and merge overlapping or
    touching (adjacent) intervals. Always returns a disjoint, sorted list."""
    cleaned = []
    for pair in intervals:
        s, e = int(pair[0]), int(pair[1])
        if e > s:
            cleaned.append((s, e))
    cleaned.sort()

    merged: list[tuple[int, int]] = []
    for s, e in cleaned:
        if merged and s <= merged[-1][1]:
            if e > merged[-1][1]:
                merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def _subtract(intervals: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    """Return the parts of `[start, end)` not covered by sorted, merged `intervals`."""
    if end <= start:
        return []
    gaps = []
    cursor = start
    for s, e in intervals:
        if e <= cursor:
            continue
        if s >= end:
            break
        if s > cursor:
            gaps.append((cursor, min(s, end)))
        cursor = max(cursor, e)
        if cursor >= end:
            break
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


# ---------------------------------------------------------------------------
# Paths (the single choke point that validates before building any path)
# ---------------------------------------------------------------------------


def _dataset_dir(cache_dir: str | Path, instrument: str, granularity: str) -> Path:
    """Validate instrument + granularity, *then* return their cache directory.

    Validation happens strictly before any `Path` object naming `instrument`
    or `granularity` is constructed, so an invalid value (path traversal,
    an absolute path, a separator, NUL, a trailing newline, ...) is rejected
    by `ValueError` with no filesystem access of any kind.
    """
    validate_instrument_name(instrument)
    granularity_seconds(granularity)  # raises ValueError if not a valid granularity
    return Path(cache_dir) / "oanda" / instrument / granularity


def _coverage_path(dataset_dir: Path) -> Path:
    return dataset_dir / "coverage.json"


def _shard_path(dataset_dir: Path, year: int) -> Path:
    return dataset_dir / f"{year}.npz"


def _instruments_path(cache_dir: str | Path) -> Path:
    return Path(cache_dir) / "oanda" / "instruments.json"


def _atomic_write_text(path: Path, text: str) -> None:
    """Write `text` to `path` via a temp file + `os.replace` (crash-safe)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# coverage.json
# ---------------------------------------------------------------------------


def _read_coverage(dataset_dir: Path, instrument: str, granularity: str) -> dict:
    path = _coverage_path(dataset_dir)
    if not path.exists():
        return {
            "schema": _SCHEMA,
            "instrument": instrument,
            "granularity": granularity,
            "price": "M",
            "alignment": None,
            "intervals": [],
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: coverage.json must contain a JSON object")
    data.setdefault("schema", _SCHEMA)
    data.setdefault("instrument", instrument)
    data.setdefault("granularity", granularity)
    data.setdefault("price", "M")
    data.setdefault("alignment", None)
    data.setdefault("intervals", [])
    return data


def _write_coverage(dataset_dir: Path, coverage: dict) -> None:
    _atomic_write_text(_coverage_path(dataset_dir), json.dumps(coverage, indent=2) + "\n")


def _checked_coverage_for_store(dataset_dir: Path, instrument: str, granularity: str) -> dict:
    """Read `coverage.json` and enforce the fixed §3.8 price/alignment.

    Missing or `null` `price`/`alignment` (an older or brand-new file) is
    upgraded to the fixed constants. A `price`/`alignment` that is present
    but *different* from the constants raises `ValueError` naming the file,
    before `store()` writes a single shard: data recorded under a different
    alignment must never be merged with data recorded under this one.
    """
    coverage = _read_coverage(dataset_dir, instrument, granularity)
    path = _coverage_path(dataset_dir)

    existing_price = coverage.get("price")
    if existing_price is not None and existing_price != PRICE:
        raise ValueError(
            f"{path}: coverage.json price {existing_price!r} does not match "
            f"the fixed price {PRICE!r}; refusing to merge mismatched data"
        )
    existing_alignment = coverage.get("alignment")
    if existing_alignment is not None and existing_alignment != ALIGNMENT:
        raise ValueError(
            f"{path}: coverage.json alignment {existing_alignment!r} does not "
            f"match the fixed alignment {ALIGNMENT!r}; refusing to merge "
            "mismatched data"
        )

    coverage["price"] = PRICE
    coverage["alignment"] = ALIGNMENT
    return coverage


# ---------------------------------------------------------------------------
# .npz year shards
# ---------------------------------------------------------------------------


def _load_shard_raw(path: Path) -> dict[str, np.ndarray] | None:
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as data:
        return {name: np.array(data[name]) for name in _SHARD_COLUMNS}


def _write_shard_raw(path: Path, columns: dict[str, np.ndarray]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # Write through an open file handle (not a bare path string) so
    # np.savez does not append its own ".npz" suffix to the ".tmp" name.
    with open(tmp, "wb") as fh:
        np.savez(fh, **columns)
    os.replace(tmp, path)


def _merge_shard_columns(
    existing: dict[str, np.ndarray], new_columns: dict[str, np.ndarray]
) -> tuple[dict[str, np.ndarray], int]:
    """Merge `new_columns` into `existing`, by time, keeping existing values.

    Returns `(merged, conflict_count)`. A time present in both is kept from
    `existing`; `conflict_count` only counts cases where the other fields
    actually differ (an exact duplicate re-fetch is not a conflict).
    """
    existing_time = existing["time"]
    new_time = new_columns["time"]

    if len(new_time) == 0:
        filtered_new = new_columns
        conflicts = 0
    else:
        index_by_time = {int(t): i for i, t in enumerate(existing_time.tolist())}
        keep_new = np.ones(len(new_time), dtype=bool)
        conflicts = 0
        for j, t in enumerate(new_time.tolist()):
            i = index_by_time.get(int(t))
            if i is None:
                continue
            keep_new[j] = False
            differs = any(existing[name][i] != new_columns[name][j] for name in _SHARD_COLUMNS[1:])
            if differs:
                conflicts += 1
        filtered_new = {name: new_columns[name][keep_new] for name in _SHARD_COLUMNS}

    merged = {name: np.concatenate([existing[name], filtered_new[name]]) for name in _SHARD_COLUMNS}
    order = np.argsort(merged["time"], kind="stable")
    merged = {name: merged[name][order] for name in _SHARD_COLUMNS}
    return merged, conflicts


def _merge_into_shard(dataset_dir: Path, year: int, new_columns: dict[str, np.ndarray]) -> None:
    path = _shard_path(dataset_dir, year)
    existing = _load_shard_raw(path)

    if existing is None:
        order = np.argsort(new_columns["time"], kind="stable")
        merged = {name: new_columns[name][order] for name in _SHARD_COLUMNS}
        conflicts = 0
    else:
        merged, conflicts = _merge_shard_columns(existing, new_columns)

    if conflicts:
        logger.warning(
            "cache: kept %d existing candle(s) that conflicted with newly stored " "values in %s",
            conflicts,
            path,
        )

    _write_shard_raw(path, merged)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def missing_intervals(
    cache_dir: str | Path,
    instrument: str,
    granularity: str,
    start: str | date | datetime | np.datetime64 | int,
    end: str | date | datetime | np.datetime64 | int,
) -> list[tuple[np.datetime64, np.datetime64]]:
    """Return the parts of `[start, end)` not covered in the cache.

    An empty or inverted range (`end <= start`) has nothing missing, by
    definition, and returns `[]`.
    """
    dataset_dir = _dataset_dir(cache_dir, instrument, granularity)
    start_s = _epoch_s(start)
    end_s = _epoch_s(end)
    if end_s <= start_s:
        return []

    coverage = _read_coverage(dataset_dir, instrument, granularity)
    intervals = _normalize_intervals(coverage["intervals"])
    gaps = _subtract(intervals, start_s, end_s)
    return [(np.datetime64(s, "s"), np.datetime64(e, "s")) for s, e in gaps]


def store(
    cache_dir: str | Path,
    instrument: str,
    granularity: str,
    candles: Candles,
    *,
    covered: tuple[
        str | date | datetime | np.datetime64 | int, str | date | datetime | np.datetime64 | int
    ],
) -> None:
    """Merge `candles` into the cache and record `covered` as now covered.

    - Candles merge into their affected year shards: union by time, then
      sort. A time that already exists keeps the existing value (a warning
      naming the conflict count is logged if the other fields actually
      differ); re-storing exactly the same values is not a conflict.
    - Each shard is written with a temp file + `os.replace`, then
      `coverage.json` is written the same way, *last*, so a crash between
      the two never claims coverage that is not actually on disk.
    """
    dataset_dir = _dataset_dir(cache_dir, instrument, granularity)

    if candles.instrument != instrument or candles.granularity != granularity:
        raise ValueError(
            "store: candles dataset "
            f"({candles.instrument!r}/{candles.granularity!r}) does not match "
            f"the requested ({instrument!r}/{granularity!r})"
        )

    cov_start_s = _epoch_s(covered[0])
    cov_end_s = _epoch_s(covered[1])
    if cov_end_s < cov_start_s:
        raise ValueError("store: covered end must not be before covered start")

    # Read and validate coverage.json's price/alignment *before* writing any
    # shard: a mismatch must abort the whole store with nothing written.
    coverage = _checked_coverage_for_store(dataset_dir, instrument, granularity)

    times = candles.time.astype("int64")
    if len(times):
        if int(times.min()) < cov_start_s or int(times.max()) >= cov_end_s:
            raise ValueError(
                "store: every candle time must lie within the covered half-open "
                f"interval [{cov_start_s}, {cov_end_s})"
            )

        years = (candles.time.astype("datetime64[Y]").astype(np.int64) + _EPOCH_YEAR).astype(
            np.int64
        )
        for year in np.unique(years):
            mask = years == year
            new_columns = {
                "time": times[mask],
                "open": candles.open[mask],
                "high": candles.high[mask],
                "low": candles.low[mask],
                "close": candles.close[mask],
                "volume": candles.volume[mask],
            }
            _merge_into_shard(dataset_dir, int(year), new_columns)

    coverage["intervals"] = [
        [s, e] for s, e in _normalize_intervals([*coverage["intervals"], [cov_start_s, cov_end_s]])
    ]
    _write_coverage(dataset_dir, coverage)


def load_candles(
    cache_dir: str | Path,
    instrument: str,
    granularity: str,
    start: str | date | datetime | np.datetime64 | int,
    end: str | date | datetime | np.datetime64 | int,
) -> Candles:
    """Load the cached candles covering `[start, end)`.

    Raises `CacheMiss` (listing the missing ranges) if any part of
    `[start, end)` is not covered. Raises `ValueError` if `end <= start`.
    """
    dataset_dir = _dataset_dir(cache_dir, instrument, granularity)
    start_s = _epoch_s(start)
    end_s = _epoch_s(end)
    if end_s <= start_s:
        raise ValueError("load_candles: end must be after start")

    coverage = _read_coverage(dataset_dir, instrument, granularity)
    intervals = _normalize_intervals(coverage["intervals"])
    gaps = _subtract(intervals, start_s, end_s)
    if gaps:
        missing = [(np.datetime64(s, "s"), np.datetime64(e, "s")) for s, e in gaps]
        raise CacheMiss(instrument, granularity, missing)

    start_year = _year_of_epoch_s(start_s)
    end_year = _year_of_epoch_s(end_s - 1)

    time_parts: list[np.ndarray] = []
    other_parts: dict[str, list[np.ndarray]] = {name: [] for name in _SHARD_COLUMNS[1:]}
    for year in range(start_year, end_year + 1):
        raw = _load_shard_raw(_shard_path(dataset_dir, year))
        if raw is None:
            continue
        shard_time = raw["time"]
        lo = int(np.searchsorted(shard_time, start_s, side="left"))
        hi = int(np.searchsorted(shard_time, end_s, side="left"))
        if hi <= lo:
            continue
        time_parts.append(shard_time[lo:hi])
        for name in other_parts:
            other_parts[name].append(raw[name][lo:hi])

    if time_parts:
        time_arr = np.concatenate(time_parts)
        other_arrs = {name: np.concatenate(parts) for name, parts in other_parts.items()}
    else:
        time_arr = np.array([], dtype=np.int64)
        other_arrs = {
            name: np.array([], dtype=np.int64 if name == "volume" else np.float64)
            for name in other_parts
        }

    return Candles(
        time=time_arr,
        open=other_arrs["open"],
        high=other_arrs["high"],
        low=other_arrs["low"],
        close=other_arrs["close"],
        volume=other_arrs["volume"],
        instrument=instrument,
        granularity=granularity,
    )


def read_instruments(cache_dir: str | Path) -> dict:
    """Return `<cache_dir>/oanda/instruments.json`, or an empty registry."""
    path = _instruments_path(cache_dir)
    if not path.exists():
        return {"schema": _SCHEMA, "instruments": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: instruments.json must contain a JSON object")
    data.setdefault("schema", _SCHEMA)
    data.setdefault("instruments", {})
    return data


def write_instruments(cache_dir: str | Path, instruments: dict) -> None:
    """Write `<cache_dir>/oanda/instruments.json` (temp file + `os.replace`)."""
    data = {"schema": _SCHEMA, "instruments": dict(instruments)}
    _atomic_write_text(_instruments_path(cache_dir), json.dumps(data, indent=2) + "\n")
