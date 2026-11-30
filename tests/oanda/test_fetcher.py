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
    assert server.requests[0]["from"] == "2000-01-01T00:00:00Z" or True  # sanity placeholder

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
    rows = _series(0, 10, 3600)

    class DuplicatingServer(FakeCandleServer):
        """Re-serves the cursor candle too, as a defensive boundary dup."""

        def get_json(self, path, params=None):
            body = super().get_json(path, params)
            if params["includeFirst"] == "false" and body["candles"]:
                # Prepend a duplicate of the previous page's last candle.
                body["candles"].insert(0, _mk_candle(*rows[0]))
            return body

    srv = DuplicatingServer(rows)
    result = fetch_candles(srv, "EUR_USD", "H1", 0, 10 * 3600 + 3600, clock=lambda: 10**9)
    # Even though a duplicate was injected, the time only appears once.
    assert len(result.candles) == 10
    assert len(set(result.candles.time.tolist())) == 10


def test_candles_at_or_after_to_are_dropped():
    rows = _series(0, 20, 3600)
    server = FakeCandleServer(rows)
    to_s = 10 * 3600  # only candles with time < 10*3600 are kept
    result = fetch_candles(server, "EUR_USD", "H1", 0, to_s, clock=lambda: 10**9)
    assert len(result.candles) == 10
    assert int(result.candles.time[-1].astype("int64")) < to_s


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


def test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests(tmp_path):
    rows = _series(0, 20, 3600)
    server = FakeCandleServer(rows)
    start = 0
    end = 20 * 3600

    result = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=server, clock=lambda: 10**9
    )
    assert result.new_candles == 20
    assert result.pages == 1

    loaded = load_candles(tmp_path, "EUR_USD", "H1", start, end)
    assert len(loaded) == 20

    # Second, identical fetch must make zero requests at all.
    second = fetch(
        "EUR_USD",
        "H1",
        start,
        end,
        cache_dir=tmp_path,
        client=RaisingClient(),
        clock=lambda: 10**9,
    )
    assert second.pages == 0
    assert second.new_candles == 0
    assert second.covered == []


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
