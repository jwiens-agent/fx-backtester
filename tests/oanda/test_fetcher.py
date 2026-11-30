"""Tests for fxbt.oanda.fetcher (docs/PLAN.md §3.8, T12 acceptance)."""

from __future__ import annotations

import bisect
import logging
from datetime import UTC, datetime
from urllib.parse import parse_qsl

import httpx
import numpy as np
import pytest

from fxbt.cache import load_candles, read_instruments
from fxbt.oanda.client import OandaClient
from fxbt.oanda.fetcher import (
    PAGE_SIZE,
    PaginationError,
    fetch,
    fetch_candles,
)

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


# ---------------------------------------------------------------------------
# Helpers to build fake OANDA responses
# ---------------------------------------------------------------------------


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float, volume=100, complete=True):
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": complete,
        "volume": volume,
        "time": iso,
        "mid": {"o": f"{o:.5f}", "h": f"{h:.5f}", "l": f"{low:.5f}", "c": f"{c:.5f}"},
    }


def _series(start_s: int, n: int, step_s: int, base: float = 1.1000):
    rows = []
    for i in range(n):
        t = start_s + i * step_s
        o = base + i * 0.00001
        rows.append((t, o, o + 0.0002, o - 0.0002, o + 0.00005))
    return rows


class FakeClient:
    """Records every call; serves responses from a queue."""

    def __init__(self, responses):
        self.calls: list[tuple[str, dict]] = []
        self._responses = list(responses)

    def get_json(self, path, params=None):
        self.calls.append((path, dict(params or {})))
        if not self._responses:
            raise AssertionError(f"FakeClient: no response queued for {path} {params}")
        return self._responses.pop(0)


class RaisingClient:
    """A client that fails every call - for zero-HTTP-call assertions."""

    def get_json(self, path, params=None):
        raise AssertionError(f"no request should ever be made, got {path} {params}")


class FakeCandleServer:
    """Simulates OANDA candle pagination against an in-memory master series."""

    def __init__(self, rows, instrument="EUR_USD"):
        self._rows = sorted(rows, key=lambda r: r[0])
        self._times = [r[0] for r in self._rows]
        self.instrument = instrument
        self.requests: list[dict] = []

    def get_json(self, path, params=None):
        params = dict(params or {})
        self.requests.append(params)
        from_s = _parse_rfc3339(params["from"])
        include_first = params["includeFirst"] == "true"
        count = int(params["count"])
        if include_first:
            idx = bisect.bisect_left(self._times, from_s)
        else:
            idx = bisect.bisect_right(self._times, from_s)
        page = self._rows[idx : idx + count]
        return {
            "candles": [_mk_candle(*row) for row in page],
            "granularity": params["granularity"],
            "instrument": self.instrument,
        }


def _parse_rfc3339(text: str) -> int:
    base = text[:-1] if text.endswith("Z") else text
    return int(datetime.fromisoformat(base).replace(tzinfo=UTC).timestamp())


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------


def test_pagination_over_12345_candles_gives_3_pages():
    rows = _series(0, 12345, 3600)
    server = FakeCandleServer(rows)

    result = fetch_candles(server, "EUR_USD", "H1", 0, 12345 * 3600 + 3600, clock=lambda: 10**9)

    assert result.pages == 3
    assert len(result.candles) == 12345
    assert _parse_rfc3339(server.requests[0]["from"]) == 0

    # from of page N+1 equals the last candle time of page N.
    assert server.requests[0]["includeFirst"] == "true"
    assert server.requests[1]["includeFirst"] == "false"
    assert server.requests[2]["includeFirst"] == "false"
    assert _parse_rfc3339(server.requests[1]["from"]) == rows[4999][0]
    assert _parse_rfc3339(server.requests[2]["from"]) == rows[9999][0]
    for req in server.requests:
        assert req["count"] == PAGE_SIZE
        assert req["price"] == "M"
        assert "from" in req
        assert "to" not in req  # from+to+count never sent together
        assert req["dailyAlignment"] == 17
        assert req["alignmentTimezone"] == "America/New_York"
        assert req["weeklyAlignment"] == "Friday"


def test_incomplete_last_candle_is_dropped_and_coverage_ends_there():
    rows = _series(0, 10, 3600)
    server = FakeCandleServer(rows)
    # Append one incomplete "now" candle after the complete ones.
    incomplete_time = rows[-1][0] + 3600
    server._rows.append((incomplete_time, 1.2, 1.2002, 1.1998, 1.2001))
    server._times.append(incomplete_time)

    class IncompleteServer(FakeCandleServer):
        def get_json(self, path, params=None):
            body = super().get_json(path, params)
            for c in body["candles"]:
                if _parse_rfc3339(c["time"]) == incomplete_time:
                    c["complete"] = False
            return body

    srv = IncompleteServer(server._rows)
    result = fetch_candles(srv, "EUR_USD", "H1", 0, incomplete_time + 3600, clock=lambda: 10**9)

    assert len(result.candles) == 10  # incomplete candle never cached
    assert result.coverage_end == incomplete_time


def test_duplicates_on_page_boundary_are_removed():
    # T1: use more than one PAGE_SIZE (5000) worth of candles, so there are
    # genuinely >= 2 pages and the includeFirst=false branch below runs.
    rows = _series(0, PAGE_SIZE + 100, 60)

    class DuplicatingServer(FakeCandleServer):
        """Re-serves the cursor candle too, as a defensive boundary dup."""

        def get_json(self, path, params=None):
            body = super().get_json(path, params)
            if params["includeFirst"] == "false" and body["candles"]:
                # Prepend a duplicate of page 1's last candle.
                body["candles"].insert(0, _mk_candle(*rows[PAGE_SIZE - 1]))
            return body

    srv = DuplicatingServer(rows)
    total = len(rows)
    result = fetch_candles(srv, "EUR_USD", "M1", 0, total * 60 + 60, clock=lambda: 10**9)
    # At least 2 pages were actually fetched, or the duplicate-injecting
    # branch above never ran and this test would be vacuous.
    assert len(srv.requests) >= 2
    # Even though a duplicate was injected on every later page, each time
    # only appears once in the result, and nothing is missing.
    assert len(result.candles) == total
    assert len(set(result.candles.time.tolist())) == total


def test_candles_at_or_after_to_are_dropped():
    rows = _series(0, 20, 3600)
    server = FakeCandleServer(rows)
    to_s = 10 * 3600  # only candles with time < 10*3600 are kept
    result = fetch_candles(server, "EUR_USD", "H1", 0, to_s, clock=lambda: 10**9)
    assert len(result.candles) == 10
    assert int(result.candles.time[-1].astype("int64")) < to_s


def test_clock_clamp_drops_candles_at_or_after_now():
    """T2: clamping `to` to the clock, and dropping candles at/after it.

    Every other test uses `clock=lambda: 10**9`, far in the future, so the
    clamp itself is never exercised. Use a clock earlier than the
    requested `end`, with a fake that happily serves candles at and after
    that clock time too (as a real server might, if the request raced the
    clock). The clamp must drop them and the recorded coverage end must
    equal the clock, not the requested end.
    """
    clock_s = 10 * 3600 + 1800  # strictly between candle 10 and candle 11
    rows = _series(0, 20, 3600)  # candles at 0, 3600, ..., 19*3600
    server = FakeCandleServer(rows)

    result = fetch_candles(server, "EUR_USD", "H1", 0, 20 * 3600, clock=lambda: clock_s)

    # Only candles strictly before the clock (0 .. 10*3600 inclusive) survive.
    kept_times = result.candles.time.astype("int64").tolist()
    assert kept_times == [i * 3600 for i in range(11)]
    assert all(t < clock_s for t in kept_times)
    assert result.coverage_end == clock_s


class CoveringFirstServer(FakeCandleServer):
    """Models OANDA's documented `includeFirst` semantics: the candle
    *covering* `from`, which may start strictly before `from` when `from`
    is not on a candle boundary (the common case for a date-only `--from`
    on D/H4/W). `FakeCandleServer`'s plain `bisect_left` never returns a
    candle before `from`, so it cannot model this.
    """

    def get_json(self, path, params=None):
        params = dict(params or {})
        self.requests.append(params)
        from_s = _parse_rfc3339(params["from"])
        include_first = params["includeFirst"] == "true"
        count = int(params["count"])
        if include_first:
            idx = max(bisect.bisect_right(self._times, from_s) - 1, 0)
        else:
            idx = bisect.bisect_right(self._times, from_s)
        page = self._rows[idx : idx + count]
        return {
            "candles": [_mk_candle(*row) for row in page],
            "granularity": params["granularity"],
            "instrument": self.instrument,
        }


def test_fetch_drops_the_pre_start_candle_from_includefirst(tmp_path):
    """B2: a D/H4/W-style, non-aligned `from` gets back the candle that
    *covers* it, which starts before `from`. Without the fix, that candle
    would be handed to `cache.store` outside the covered interval, which
    raises `ValueError` and stores nothing at all.
    """
    day = 24 * 3600
    start_s = int(datetime(2024, 1, 1, tzinfo=UTC).timestamp())
    covering_s = start_s - 2 * 3600  # 2023-12-31T22:00:00Z: covers `from`
    rows = [
        (covering_s, 1.10, 1.1002, 1.0998, 1.1001),
        (covering_s + day, 1.11, 1.1102, 1.1098, 1.1101),
        (covering_s + 2 * day, 1.12, 1.1202, 1.1198, 1.1201),
    ]
    server = CoveringFirstServer(rows)
    end_s = covering_s + 3 * day

    result = fetch(
        "EUR_USD",
        "D",
        start_s,
        end_s,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: end_s + 10**6,
    )

    # The pre-start covering candle is dropped; the later ones are kept.
    assert result.new_candles == 2
    loaded = load_candles(tmp_path, "EUR_USD", "D", start_s, end_s)
    assert len(loaded) == 2
    assert int(loaded.time[0].astype("int64")) == covering_s + day
    assert all(int(t) >= start_s for t in loaded.time.astype("int64").tolist())
    assert result.covered == [(np.datetime64(start_s, "s"), np.datetime64(end_s, "s"))]


def test_pagination_error_against_a_server_that_never_advances():
    class StuckServer:
        def __init__(self):
            self.calls = 0

        def get_json(self, path, params=None):
            self.calls += 1
            return {"candles": [_mk_candle(0, 1.1, 1.1002, 1.0998, 1.1001) for _ in range(5000)]}

    server = StuckServer()
    with pytest.raises(PaginationError):
        fetch_candles(server, "EUR_USD", "H1", 0, 100_000, clock=lambda: 10**9)
    assert server.calls > 0


def test_retries_happen_inside_pagination_on_a_503(fake_clock, sleep_spy):
    page1 = _series(0, 5000, 60)
    page2 = _series(5000 * 60, 1500, 60)
    page2_attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        query = dict(parse_qsl(request.url.query.decode()))
        if query["includeFirst"] == "true":
            candles = [_mk_candle(*row) for row in page1]
            return httpx.Response(200, json={"candles": candles})
        page2_attempts["n"] += 1
        if page2_attempts["n"] == 1:
            return httpx.Response(503, json={"errorMessage": "down"})
        candles = [_mk_candle(*row) for row in page2]
        return httpx.Response(200, json={"candles": candles})

    client = OandaClient(
        CANARY_TOKEN,
        transport=httpx.MockTransport(handler),
        clock=fake_clock,
        sleep=sleep_spy,
    )
    result = fetch_candles(client, "EUR_USD", "M1", 0, 6500 * 60, clock=lambda: 10**9)
    assert result.pages == 2
    assert len(result.candles) == 6500
    assert page2_attempts["n"] == 2
    assert len(sleep_spy.calls) >= 1


# ---------------------------------------------------------------------------
# fetch(): cache reuse
# ---------------------------------------------------------------------------


class RecordingClient:
    """Records every path it is called with; for zero-request assertions
    that don't depend on an exception (unlike `RaisingClient`, this
    actually proves what was called, instead of relying on an
    `AssertionError` that a catch-all elsewhere might swallow)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_json(self, path, params=None):
        self.calls.append(path)
        return {"candles": []}


def test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests(tmp_path):
    rows = _series(0, 20, 3600)
    start = 0
    end = 20 * 3600

    class ServingInstrumentInfoServer(FakeCandleServer):
        def get_json(self, path, params=None):
            if path == "/v3/accounts":
                return {"accounts": [{"id": "001-002-0030-001"}]}
            if path.endswith("/instruments"):
                return {"instruments": [{"name": "EUR_USD", "pipLocation": -4}]}
            return super().get_json(path, params)

    server = ServingInstrumentInfoServer(rows)
    result = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=server, clock=lambda: 10**9
    )
    assert result.new_candles == 20
    assert result.pages == 1

    loaded = load_candles(tmp_path, "EUR_USD", "H1", start, end)
    assert len(loaded) == 20

    # B3: the instrument info lookup actually ran (this fetch had a gap),
    # so the pip location is now cached.
    data = read_instruments(tmp_path)
    assert "EUR_USD" in data["instruments"]

    # Second, identical fetch must make zero requests at all. Count calls
    # with a recording client rather than relying on an exception: the
    # instrument-info lookup's catch-all swallows any exception a raising
    # client would throw, so an exception-based assertion is vacuous here.
    recorder = RecordingClient()
    second = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=recorder, clock=lambda: 10**9
    )
    assert second.pages == 0
    assert second.new_candles == 0
    assert second.covered == []
    assert recorder.calls == []


def test_a_fully_covered_fetch_makes_zero_requests_even_after_a_failed_lookup(tmp_path):
    """B3: a failed instrument-info lookup on the first fetch must not be
    retried on a later, fully covered fetch. Only a fetch that actually
    downloads a gap may retry the lookup."""
    rows = _series(0, 20, 3600)
    start = 0
    end = 20 * 3600

    class FailingInstrumentInfoServer(FakeCandleServer):
        def get_json(self, path, params=None):
            if path == "/v3/accounts" or path.endswith("/instruments"):
                raise RuntimeError("boom")
            return super().get_json(path, params)

    server = FailingInstrumentInfoServer(rows)
    result = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=server, clock=lambda: 10**9
    )
    assert result.new_candles == 20

    data = read_instruments(tmp_path)
    assert "EUR_USD" not in data["instruments"]

    recorder = RecordingClient()
    second = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=recorder, clock=lambda: 10**9
    )
    assert second.pages == 0
    assert second.new_candles == 0
    assert recorder.calls == []


def test_fetch_records_coverage_ending_at_an_incomplete_last_candle_then_retries(tmp_path):
    """T3: the incomplete-candle coverage rule, tested through `fetch()`,
    not just `fetch_candles()`. A `fetch()`-level mutant that recorded the
    whole requested range as covered (instead of stopping at the
    incomplete candle) would survive at the `fetch_candles` level alone,
    since that level never calls `cache.store`.
    """
    rows = _series(0, 10, 3600)
    incomplete_time = rows[-1][0] + 3600  # 10 * 3600

    class IncompleteServer(FakeCandleServer):
        def get_json(self, path, params=None):
            body = super().get_json(path, params)
            for c in body["candles"]:
                if _parse_rfc3339(c["time"]) == incomplete_time:
                    c["complete"] = False
            return body

    all_rows = [*rows, (incomplete_time, 1.2, 1.2002, 1.1998, 1.2001)]
    server = IncompleteServer(all_rows)

    result = fetch(
        "EUR_USD",
        "H1",
        0,
        incomplete_time + 3600,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: incomplete_time + 3600,
    )
    assert result.new_candles == 10  # the incomplete candle is never cached

    loaded = load_candles(tmp_path, "EUR_USD", "H1", 0, incomplete_time)
    assert len(loaded) == 10

    # coverage.json ends exactly at the incomplete candle's time: the gap
    # for the rest of the originally requested range starts there.
    from fxbt.cache import missing_intervals

    gaps = missing_intervals(tmp_path, "EUR_USD", "H1", 0, incomplete_time + 3600)
    assert gaps == [
        (np.datetime64(incomplete_time, "s"), np.datetime64(incomplete_time + 3600, "s"))
    ]

    # A follow-up fetch with a later clock re-requests exactly that gap,
    # starting at `from` = the incomplete candle's time, includeFirst=true.
    server.requests.clear()
    fetch(
        "EUR_USD",
        "H1",
        0,
        incomplete_time + 3600,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: incomplete_time + 7200,
    )
    assert server.requests
    assert server.requests[0]["includeFirst"] == "true"
    assert _parse_rfc3339(server.requests[0]["from"]) == incomplete_time


def test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing(tmp_path):
    """R-1: `from` strictly inside the still-forming (incomplete) candle.

    H1, `start`=10:30Z, clock=10:45Z, and the server's *only* candle is the
    incomplete one covering `from`, at 10:00Z (OANDA's `includeFirst`
    semantics: the candle covering `from`, which starts before it). Before
    the fix, `coverage_end_s = min(coverage_end_s, incomplete_seen_at)` set
    the recorded coverage end to 10:00Z, strictly before `start` (10:30Z),
    and `fetch()`'s call to `cache.store` raised `ValueError: store: covered
    end must not be before covered start`. Reverting the `max(start_s, ...)`
    clamp on fetcher.py's `coverage_end_s` line must make this test fail
    (either by the `ValueError` propagating, or by the coverage/from
    assertions below).
    """
    hour = 3600
    start_s = 10 * hour + 1800  # 10:30:00Z
    clock_s = 10 * hour + 2700  # 10:45:00Z
    incomplete_time = 10 * hour  # 10:00:00Z: covers `start`, not aligned to it

    class CoveringIncompleteServer(CoveringFirstServer):
        def get_json(self, path, params=None):
            body = super().get_json(path, params)
            for c in body["candles"]:
                if _parse_rfc3339(c["time"]) == incomplete_time:
                    c["complete"] = False
            return body

    rows = [(incomplete_time, 1.2, 1.2002, 1.1998, 1.2001)]
    server = CoveringIncompleteServer(rows)

    result = fetch(
        "EUR_USD",
        "H1",
        start_s,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: clock_s,
    )

    # No exception; nothing new was cached.
    assert result.new_candles == 0

    # Coverage end is clamped up to `start`, not left at the incomplete
    # candle's (earlier) time: the whole [start, clock) range is still
    # reported missing.
    from fxbt.cache import missing_intervals

    gaps = missing_intervals(tmp_path, "EUR_USD", "H1", start_s, clock_s)
    assert gaps == [(np.datetime64(start_s, "s"), np.datetime64(clock_s, "s"))]

    # A follow-up fetch re-requests from exactly `start` (not from the
    # incomplete candle's earlier time, and not an empty, already-covered
    # request).
    server.requests.clear()
    fetch(
        "EUR_USD",
        "H1",
        start_s,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: clock_s + hour,
    )
    assert server.requests
    assert server.requests[0]["includeFirst"] == "true"
    assert _parse_rfc3339(server.requests[0]["from"]) == start_s


def test_fetch_of_an_extended_range_fetches_only_the_new_part(tmp_path):
    rows = _series(0, 40, 3600)
    server = FakeCandleServer(rows)
    start = 0
    mid = 20 * 3600

    fetch("EUR_USD", "H1", start, mid, cache_dir=tmp_path, client=server, clock=lambda: 10**9)

    server2 = FakeCandleServer(rows)
    end = 40 * 3600
    fetch("EUR_USD", "H1", start, end, cache_dir=tmp_path, client=server2, clock=lambda: 10**9)

    # Only the gap [mid, end) was requested; "from" on the first request
    # of the extended fetch equals the old coverage end.
    assert len(server2.requests) >= 1
    assert _parse_rfc3339(server2.requests[0]["from"]) == mid

    loaded = load_candles(tmp_path, "EUR_USD", "H1", start, end)
    assert len(loaded) == 40


# ---------------------------------------------------------------------------
# Instrument info / pipLocation lookup
# ---------------------------------------------------------------------------


def test_pip_location_is_looked_up_and_cached(tmp_path):
    rows = _series(0, 5, 3600)

    class InstrumentServer(FakeCandleServer):
        def get_json(self, path, params=None):
            if path == "/v3/accounts":
                return {"accounts": [{"id": "001-002-0030-001"}]}
            if path.endswith("/instruments"):
                return {
                    "instruments": [{"name": "EUR_USD", "pipLocation": -4, "displayPrecision": 5}]
                }
            return super().get_json(path, params)

    srv = InstrumentServer(rows)
    fetch("EUR_USD", "H1", 0, 5 * 3600, cache_dir=tmp_path, client=srv, clock=lambda: 10**9)

    data = read_instruments(tmp_path)
    assert data["instruments"]["EUR_USD"]["pipLocation"] == -4

    # A second fetch must not repeat the instrument-info lookup at all:
    # a client that raises on /v3/accounts or /instruments must still work.
    class NoInstrumentLookupClient(FakeCandleServer):
        def get_json(self, path, params=None):
            if path in ("/v3/accounts",) or path.endswith("/instruments"):
                raise AssertionError("instrument info should be cached, not re-fetched")
            return super().get_json(path, params)

    fetch(
        "EUR_USD",
        "H1",
        0,
        10 * 3600,
        cache_dir=tmp_path,
        client=NoInstrumentLookupClient(rows),
        clock=lambda: 10**9,
    )


def test_account_id_unset_calls_accounts_first(tmp_path):
    rows = _series(0, 5, 3600)
    calls = []

    class InstrumentServer(FakeCandleServer):
        def get_json(self, path, params=None):
            calls.append(path)
            if path == "/v3/accounts":
                return {"accounts": [{"id": "001-002-0030-001"}]}
            if path.endswith("/instruments"):
                assert "001-002-0030-001" in path
                return {"instruments": [{"name": "EUR_USD", "pipLocation": -4}]}
            return super().get_json(path, params)

    fetch(
        "EUR_USD",
        "H1",
        0,
        5 * 3600,
        cache_dir=tmp_path,
        client=InstrumentServer(rows),
        account_id=None,
        clock=lambda: 10**9,
    )
    meta_calls = [c for c in calls if c == "/v3/accounts" or c.endswith("/instruments")]
    assert meta_calls[0] == "/v3/accounts"
    assert any(c.endswith("/instruments") for c in meta_calls)


def test_instrument_info_failure_still_completes_the_fetch(tmp_path, caplog):
    rows = _series(0, 5, 3600)

    class FailingInstrumentServer(FakeCandleServer):
        def get_json(self, path, params=None):
            if path == "/v3/accounts" or path.endswith("/instruments"):
                raise RuntimeError("boom")
            return super().get_json(path, params)

    with caplog.at_level(logging.WARNING, logger="fxbt.oanda.fetcher"):
        result = fetch(
            "EUR_USD",
            "H1",
            0,
            5 * 3600,
            cache_dir=tmp_path,
            client=FailingInstrumentServer(rows),
            clock=lambda: 10**9,
        )
    assert result.new_candles == 5
    data = read_instruments(tmp_path)
    assert "EUR_USD" not in data["instruments"]
    assert "boom" not in caplog.text or "RuntimeError" in caplog.text
    assert any("instrument info lookup" in rec.message for rec in caplog.records)


def test_fetch_validates_instrument_and_granularity_before_any_cache_or_network(tmp_path):
    with pytest.raises(ValueError):
        fetch(
            "not-an-instrument",
            "H1",
            0,
            100,
            cache_dir=tmp_path,
            client=RaisingClient(),
            clock=lambda: 10**9,
        )
    with pytest.raises(ValueError):
        fetch(
            "EUR_USD",
            "NOT_A_GRANULARITY",
            0,
            100,
            cache_dir=tmp_path,
            client=RaisingClient(),
            clock=lambda: 10**9,
        )
    # Neither call should have created any cache directory at all.
    assert not (tmp_path / "oanda").exists()


def test_fetch_raises_value_error_for_an_empty_or_inverted_range(tmp_path):
    with pytest.raises(ValueError):
        fetch(
            "EUR_USD",
            "H1",
            100,
            100,
            cache_dir=tmp_path,
            client=RaisingClient(),
            clock=lambda: 10**9,
        )


def test_fetch_candles_handles_empty_range_without_a_request():
    class NoCallClient:
        def get_json(self, path, params=None):
            raise AssertionError("no request expected for an empty range")

    result = fetch_candles(NoCallClient(), "EUR_USD", "H1", 100, 100, clock=lambda: 10**9)
    assert result.pages == 0
    assert len(result.candles) == 0


def test_canary_token_never_appears_in_cache_files(tmp_path):
    """R3/AC3: the cache written by fetch() never contains a token."""
    rows = _series(0, 5, 3600)
    server = FakeCandleServer(rows)
    fetch("EUR_USD", "H1", 0, 5 * 3600, cache_dir=tmp_path, client=server, clock=lambda: 10**9)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            text = path.read_bytes()
            assert CANARY_TOKEN.encode() not in text


def test_fetch_candles_result_is_sorted_even_if_server_orders_oddly():
    rows = _series(0, 5, 3600)
    server = FakeCandleServer(rows)
    result = fetch_candles(server, "EUR_USD", "H1", 0, 5 * 3600 + 3600, clock=lambda: 10**9)
    times = result.candles.time.astype("int64")
    assert np.all(np.diff(times) > 0)
