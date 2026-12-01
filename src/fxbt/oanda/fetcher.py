"""OANDA candle fetcher: paginated, incremental download into the cache.

docs/PLAN.md §3.7, §3.8, §3.11 (T12).

`fetch_candles` talks to one OANDA page at a time through an injected
`client` (duck-typed: anything with a `get_json(path, params) -> dict`
method, so tests can inject a fake that never touches a real
`OandaClient`). `fetch` is the higher-level entry point: it asks
`fxbt.cache.missing_intervals` what is not yet cached, fetches only
those gaps, stores the result, and resolves (and caches) the
instrument's `pipLocation` the first time it is needed.

Validation order matters (architect carry-over note (a)): the instrument
name and granularity are validated *before* any request parameters or
cache paths are built, by delegating to `fxbt.instruments.validate_instrument_name`
and `fxbt.timeutil.granularity_seconds`, both of which raise `ValueError`
first.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from fxbt import cache
from fxbt.candles import Candles
from fxbt.instruments import validate_instrument_name
from fxbt.timeutil import granularity_seconds, parse_utc, to_iso

logger = logging.getLogger("fxbt.oanda.fetcher")

__all__ = [
    "FetchCandlesResult",
    "FetchResult",
    "PAGE_SIZE",
    "PaginationError",
    "fetch",
    "fetch_candles",
]

#: OANDA's own page size cap (docs/PLAN.md §3.8).
PAGE_SIZE = 5000

TimeLike = str | date | datetime | np.datetime64 | int


class PaginationError(RuntimeError):
    """Raised when pagination exceeds its computed page bound.

    This is the "never loops forever" guard: a page bound is computed
    from the requested range and the granularity before the first
    request is sent, and pagination stops with this error rather than
    looping indefinitely against a server that never terminates the
    page sequence (docs/PLAN.md §3.8).
    """


class _Client(Protocol):
    def get_json(self, path: str, params: dict[str, Any] | None = None) -> dict: ...


@dataclass(frozen=True)
class FetchCandlesResult:
    """The result of one `fetch_candles` call: a page-fetch for one gap."""

    candles: Candles
    pages: int
    coverage_end: int  # epoch seconds


@dataclass(frozen=True)
class FetchResult:
    """The result of one `fetch` call for one instrument/granularity."""

    instrument: str
    granularity: str
    pages: int
    new_candles: int
    covered: list[tuple[np.datetime64, np.datetime64]]


def _to_epoch_s(value: TimeLike) -> int:
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            raise ValueError("fetcher: time value must not be NaT")
        return int(value.astype("datetime64[s]").astype("int64"))
    if isinstance(value, int | np.integer) and not isinstance(value, bool):
        return int(value)
    return int(parse_utc(value).astype("int64"))


def _parse_candle_time_s(raw: str) -> int:
    """Parse an OANDA RFC3339 candle time (with nanoseconds) to epoch seconds.

    Fractional seconds are floored (dropped), consistently with
    `fxbt.timeutil`. OANDA always sends a trailing "Z"; a value without
    one falls back to the general `parse_utc` parser.
    """
    text = raw.strip()
    if text.endswith("Z") or text.endswith("z"):
        base = text[:-1]
        if "." in base:
            base = base.split(".", 1)[0]
        dt = datetime.fromisoformat(base).replace(tzinfo=UTC)
        return int(dt.timestamp())
    return int(parse_utc(text).astype("int64"))


def _empty_candles(instrument: str, granularity: str) -> Candles:
    empty_f = np.array([], dtype=np.float64)
    return Candles(
        time=np.array([], dtype="datetime64[s]"),
        open=empty_f,
        high=empty_f,
        low=empty_f,
        close=empty_f,
        volume=np.array([], dtype=np.int64),
        instrument=instrument,
        granularity=granularity,
    )


#: Pagination (fix/fetch-short-page) no longer treats a short page as end
#: of data (see `fetch_candles` below), so a real OANDA page may return
#: far fewer *new* candles than `PAGE_SIZE` per request -- the owner's
#: report observed `PAGE_SIZE - 1` new candles per page once
#: `includeFirst` goes to `false` (the cursor candle counts toward
#: `count`), and a degraded/irregular server could do worse still.
#: `_page_bound` is sized assuming a page may contribute as few as
#: `PAGE_SIZE // 2` new candles (half of the naive estimate used to use),
#: while still raising `PaginationError` well before a server that never
#: advances the cursor at all (e.g. one that keeps re-serving the same
#: page) could loop indefinitely: each page that makes no progress still
#: consumes one unit of this bound.
_MIN_NEW_CANDLES_PER_PAGE = max(PAGE_SIZE // 2, 1)

#: Above this gap between two consecutive stored candles (or between the
#: requested `start` and the first stored candle), `fetch_candles` logs a
#: WARNING -- never an error. Ordinary forex weekend/holiday closures are
#: well under this (a plain weekend is ~2 days; an extended holiday week
#: rarely exceeds 7 days), so 10 days is a generous floor that only fires
#: on genuinely unusual gaps.
_MAX_NORMAL_GAP_S = 10 * 24 * 3600


def _page_bound(start_s: int, to_s: int, granularity_s: int) -> int:
    """`ceil(estimated_candles / (PAGE_SIZE // 2)) + 2`.

    docs/PLAN.md §3.8 describes `ceil(estimated_candles / PAGE_SIZE) + 2`;
    this doubles the allowance (see `_MIN_NEW_CANDLES_PER_PAGE` above) so a
    legitimately short-paging server is never mistaken for one that never
    terminates.
    """
    span_s = max(to_s - start_s, 0)
    estimated_candles = span_s // granularity_s + 1
    return math.ceil(estimated_candles / _MIN_NEW_CANDLES_PER_PAGE) + 2


def _check_candle_integrity(
    times: np.ndarray,
    start_s: int,
    granularity_s: int,
    instrument: str,
    granularity: str,
) -> None:
    """Defensive, log-only sanity check on the final (sorted) candle series.

    This never raises: every anomaly here is logged as a WARNING, and the
    fetch still returns normally (docs for this fix: "a warning, not an
    error"). `times` is always already sorted non-decreasing by the
    caller (it is `np.argsort`'d right before this is called), so this
    only checks:

    1. The first stored candle, and the gap between any two consecutive
       stored candles, must not exceed
       `max(2 * granularity, 10 days)`. The 10-day floor absorbs
       ordinary forex weekend/holiday closures; the `2 * granularity`
       term matters for granularities already wider than 10 days (e.g.
       "W" or "M" -- a 31-day "M" candle is routinely ~28-31 days from
       its neighbour, which must never warn).
    """
    if len(times) == 0:
        return

    start_threshold_s = max(2 * granularity_s, _MAX_NORMAL_GAP_S)

    diffs = np.diff(times)
    for idx in np.where(diffs > start_threshold_s)[0]:
        logger.warning(
            "fetch_candles: %s %s has a %.1f-day gap between stored candles at "
            "%s and %s (> %.1f day(s) is unusual for this granularity; a normal "
            "weekend/holiday gap is well under that)",
            instrument,
            granularity,
            float(diffs[idx]) / 86400,
            np.datetime64(int(times[idx]), "s"),
            np.datetime64(int(times[idx + 1]), "s"),
            float(start_threshold_s) / 86400,
        )

    first_gap_s = int(times[0]) - start_s
    if first_gap_s > start_threshold_s:
        logger.warning(
            "fetch_candles: %s %s's first stored candle (%s) is %.1f day(s) "
            "after the requested start (%s); expected within %.1f day(s) "
            "(2x granularity, or up to 10 days across a weekend/holiday)",
            instrument,
            granularity,
            np.datetime64(int(times[0]), "s"),
            float(first_gap_s) / 86400,
            np.datetime64(start_s, "s"),
            float(start_threshold_s) / 86400,
        )


def fetch_candles(
    client: _Client,
    instrument: str,
    granularity: str,
    start: TimeLike,
    end: TimeLike | None = None,
    *,
    clock: Callable[[], float] = time.time,
) -> FetchCandlesResult:
    """Paginate `GET /v3/instruments/{instrument}/candles` over `[start, end)`.

    See docs/PLAN.md §3.8 for the exact request parameters, stop
    conditions, and coverage-end rule. `client` only needs a
    `get_json(path, params)` method, so tests can inject a fake instead
    of a real `OandaClient`.
    """
    validate_instrument_name(instrument)
    granularity_s = granularity_seconds(granularity)

    start_s = _to_epoch_s(start)
    now_s = int(clock())
    requested_end_s = _to_epoch_s(end) if end is not None else now_s
    to_s = min(requested_end_s, now_s)

    if to_s <= start_s:
        return FetchCandlesResult(
            candles=_empty_candles(instrument, granularity), pages=0, coverage_end=to_s
        )

    page_bound = _page_bound(start_s, to_s, granularity_s)

    cursor_s = start_s
    include_first = True
    pages = 0
    coverage_end_s = to_s
    seen_times: set[int] = set()
    times: list[int] = []
    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[int] = []

    while True:
        pages += 1
        if pages > page_bound:
            raise PaginationError(
                f"fetch_candles: pagination for {instrument} {granularity} exceeded its "
                f"page bound of {page_bound} page(s); the server never terminated the "
                "page sequence"
            )

        params = {
            "price": cache.PRICE,
            "granularity": granularity,
            "from": to_iso(np.datetime64(cursor_s, "s")),
            "count": PAGE_SIZE,
            "includeFirst": "true" if include_first else "false",
            **cache.ALIGNMENT,
        }
        body = client.get_json(f"/v3/instruments/{instrument}/candles", params=params)
        if not isinstance(body, dict):
            raise PaginationError(
                f"fetch_candles: {instrument} {granularity}: response has no " "'candles' list"
            )
        raw_candles = body.get("candles")
        if not isinstance(raw_candles, list):
            raise PaginationError(
                f"fetch_candles: {instrument} {granularity}: response has no " "'candles' list"
            )
        page_candles = raw_candles
        if not page_candles:
            break

        last_time_s: int | None = None
        incomplete_seen_at: int | None = None
        for raw_candle in page_candles:
            t_s = _parse_candle_time_s(raw_candle["time"])
            last_time_s = t_s
            if not raw_candle.get("complete", False):
                incomplete_seen_at = (
                    t_s if incomplete_seen_at is None else min(incomplete_seen_at, t_s)
                )
                continue
            if t_s in seen_times:
                continue
            if t_s < start_s or t_s >= to_s:
                continue
            seen_times.add(t_s)
            mid = raw_candle["mid"]
            times.append(t_s)
            opens.append(float(mid["o"]))
            highs.append(float(mid["h"]))
            lows.append(float(mid["l"]))
            closes.append(float(mid["c"]))
            volumes.append(int(raw_candle.get("volume", 0)))

        if incomplete_seen_at is not None:
            coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))

        include_first = False

        # fix/fetch-short-page: a page shorter than PAGE_SIZE is NOT, by
        # itself, a sign that pagination is done -- see the owner's bug
        # report in docs/tasks/t_e84bfc69. Only these end pagination:
        #   - the server returned an empty page (handled above, before
        #     this point, by `if not page_candles: break`)
        #   - the last candle time on this page is >= `to`
        #   - an incomplete candle was seen (there is nothing to fetch
        #     past "now")
        stop = False
        if last_time_s is not None and last_time_s >= to_s:
            stop = True
        if incomplete_seen_at is not None:
            stop = True
        if stop:
            break

        assert last_time_s is not None  # page_candles was non-empty
        cursor_s = last_time_s

    order = np.argsort(times, kind="stable")
    sorted_times = np.array(times, dtype=np.int64)[order]
    candles = Candles(
        time=sorted_times,
        open=np.array(opens, dtype=np.float64)[order],
        high=np.array(highs, dtype=np.float64)[order],
        low=np.array(lows, dtype=np.float64)[order],
        close=np.array(closes, dtype=np.float64)[order],
        volume=np.array(volumes, dtype=np.int64)[order],
        instrument=instrument,
        granularity=granularity,
    )
    _check_candle_integrity(sorted_times, start_s, granularity_s, instrument, granularity)
    return FetchCandlesResult(candles=candles, pages=pages, coverage_end=coverage_end_s)


def _lookup_instrument_info(
    client: _Client, instrument: str, *, account_id: str | None
) -> dict[str, Any] | None:
    """Return `{"pipLocation": ..., ...}` for `instrument`, or None on failure.

    Per docs/PLAN.md §3.8: when `account_id` is not given, `GET
    /v3/accounts` is called first to find one. Any failure along this
    path (network, HTTP, a missing/malformed field) is swallowed here;
    the caller logs a warning and falls back to the default pip size.
    """
    try:
        resolved_account_id = account_id
        if not resolved_account_id:
            accounts_body = client.get_json("/v3/accounts")
            accounts = accounts_body.get("accounts") or []
            if not accounts or not isinstance(accounts[0], dict):
                return None
            resolved_account_id = accounts[0].get("id")
            if not resolved_account_id:
                return None

        body = client.get_json(
            f"/v3/accounts/{resolved_account_id}/instruments",
            params={"instruments": instrument},
        )
        for entry in body.get("instruments") or []:
            if not isinstance(entry, dict) or entry.get("name") != instrument:
                continue
            pip_location = entry.get("pipLocation")
            if type(pip_location) is not int:
                return None
            info: dict[str, Any] = {"pipLocation": pip_location}
            if "displayPrecision" in entry:
                info["displayPrecision"] = entry["displayPrecision"]
            if "type" in entry:
                info["type"] = entry["type"]
            return info
        return None
    except Exception as exc:  # noqa: BLE001 - a lookup failure must never abort the fetch
        logger.warning(
            "fetch: instrument info lookup for %s failed (%s); using the fallback pip size",
            instrument,
            type(exc).__name__,
        )
        return None


def fetch(
    instrument: str,
    granularity: str,
    start: TimeLike,
    end: TimeLike | None = None,
    *,
    cache_dir: str | Path,
    client: _Client,
    account_id: str | None = None,
    clock: Callable[[], float] = time.time,
) -> FetchResult:
    """Fetch `[start, end)` for one instrument/granularity into the cache.

    Only the ranges `fxbt.cache.missing_intervals` reports as missing are
    actually requested from OANDA; a fully covered request makes zero
    HTTP calls. `end` defaults to now (clamped to `clock()`), like
    `fxbt fetch --to`.

    The instrument's `pipLocation` is looked up (and cached into
    `<cache_dir>/oanda/instruments.json`) the first time a fetch for this
    instrument actually downloads at least one gap; a fully covered fetch
    makes zero HTTP calls, even if an earlier lookup failed. The next
    fetch that downloads new data retries the lookup.
    """
    validate_instrument_name(instrument)
    granularity_seconds(granularity)  # raises ValueError before any path is built

    start_s = _to_epoch_s(start)
    now_s = int(clock())
    requested_end_s = _to_epoch_s(end) if end is not None else now_s
    end_s = min(requested_end_s, now_s)
    if end_s <= start_s:
        raise ValueError("fetch: end must be after start")

    gaps = cache.missing_intervals(cache_dir, instrument, granularity, start_s, end_s)

    pages_total = 0
    new_candles_total = 0
    covered: list[tuple[np.datetime64, np.datetime64]] = []
    for gap_start, gap_end in gaps:
        gap_start_s = _to_epoch_s(gap_start)
        gap_end_s = _to_epoch_s(gap_end)
        result = fetch_candles(client, instrument, granularity, gap_start_s, gap_end_s, clock=clock)
        pages_total += result.pages
        new_candles_total += len(result.candles)
        cache.store(
            cache_dir,
            instrument,
            granularity,
            result.candles,
            covered=(gap_start_s, result.coverage_end),
        )
        covered.append((np.datetime64(gap_start_s, "s"), np.datetime64(result.coverage_end, "s")))

    existing_instruments = cache.read_instruments(cache_dir).get("instruments", {})
    if gaps and instrument not in existing_instruments:
        info = _lookup_instrument_info(client, instrument, account_id=account_id)
        if info is not None:
            existing_instruments = dict(existing_instruments)
            existing_instruments[instrument] = info
            cache.write_instruments(cache_dir, existing_instruments)

    return FetchResult(
        instrument=instrument,
        granularity=granularity,
        pages=pages_total,
        new_candles=new_candles_total,
        covered=covered,
    )
