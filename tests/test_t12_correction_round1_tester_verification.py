"""Independent tester verification for T12 correction round 1 (card t_e7e93321).

Covers B1, B2 and B3 from the architect's decision
(https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279163975), written
independently of the developer's own tests/oanda/test_fetcher.py and
tests/cli/test_fetch_cli.py additions, with different fixtures/edge cases to avoid
rubber-stamping the same inputs.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import numpy as np
import pytest

from fxbt.cache import read_instruments
from fxbt.commands import fetch as fetch_cmd
from fxbt.oanda.fetcher import fetch

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float, volume=100, complete=True):
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": complete,
        "volume": volume,
        "time": iso,
        "mid": {"o": f"{o:.5f}", "h": f"{h:.5f}", "l": f"{low:.5f}", "c": f"{c:.5f}"},
    }


class _CountingTransport(httpx.BaseTransport):
    """Counts every request it would have sent; B1 requires exactly zero."""

    def __init__(self) -> None:
        self.request_count = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:  # pragma: no cover
        self.request_count += 1
        raise AssertionError(f"no request should ever be sent, got {request.url}")


# ---------------------------------------------------------------------------
# B1: --to before --from / future --from is a clean usage error (exit 2)
# ---------------------------------------------------------------------------


def test_equal_from_and_to_exits_2_with_no_traceback_and_no_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B1 edge case not covered by the developer's tests: --from == --to
    (a zero-width, not just inverted, range) must also be a usage error."""
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    transport = _CountingTransport()
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "D",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-01",
            "--cache-dir",
            str(tmp_path),
        ],
        transport=transport,
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "--from" in captured.err or "--to" in captured.err
    assert transport.request_count == 0


def test_to_before_from_with_multiple_instruments_exits_2_before_first_instrument(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B1 must be checked once, globally, before the per-instrument loop:
    with two instruments requested, an inverted range must still make zero
    requests for either of them (not just the first)."""
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    transport = _CountingTransport()
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-i",
            "USD_JPY",
            "-g",
            "H4",
            "--from",
            "2024-06-01",
            "--to",
            "2024-05-01",
            "--cache-dir",
            str(tmp_path),
        ],
        transport=transport,
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert transport.request_count == 0


# ---------------------------------------------------------------------------
# B2: a candle covering `from` (OANDA includeFirst semantics) must not crash
# cache.store; this exercises the common date-only daily --from case with a
# *weekly* granularity gap and a server that returns several covering-style
# candles, unlike the developer's single-covering-candle fixture.
# ---------------------------------------------------------------------------


class _NonAlignedCoveringServer:
    """A minimal fake OANDA server whose `includeFirst=true` response
    always returns the candle that starts 90 minutes before the requested
    `from`, independent of the developer's `CoveringFirstServer` fixture."""

    def __init__(self, rows):
        self._rows = rows
        self.requests: list[dict] = []

    def get_json(self, path, params=None):
        params = dict(params or {})
        self.requests.append(params)
        count = int(params["count"])
        include_first = params["includeFirst"] == "true"
        # First call always serves from index 0 (the pre-start covering
        # candle) when includeFirst is requested; later pages advance past
        # it using the cursor, mirroring a real paginated response.
        if include_first:
            page = self._rows[:count]
        else:
            # cursor-based continuation: find the request's `from` among
            # row times and serve the next rows after it.
            from_iso = params["from"]
            idx = next(
                (i for i, r in enumerate(self._rows) if _iso(r[0]) == from_iso),
                len(self._rows),
            )
            page = self._rows[idx : idx + count]
        return {
            "candles": [_mk_candle(*row) for row in page],
            "granularity": params["granularity"],
            "instrument": "EUR_USD",
        }


def _iso(time_s: int) -> str:
    t = datetime.fromtimestamp(time_s, tz=UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")


def _epoch_s(iso_text: str) -> int:
    base = iso_text[:-1] if iso_text.endswith("Z") else iso_text
    if "." in base:
        base = base.split(".", 1)[0]
    return int(datetime.fromisoformat(base).replace(tzinfo=UTC).timestamp())


def test_fetch_of_daily_candles_handles_pre_start_covering_candle(tmp_path):
    """B2, independent fixture: a daily fetch whose `from` sits 90 minutes
    after the covering candle's own start time must succeed, drop the
    pre-start candle, and keep the later ones, without cache.store raising.
    """
    day = 24 * 3600
    start_s = int(datetime(2024, 3, 4, tzinfo=UTC).timestamp())  # a Monday
    covering_s = start_s - 90 * 60  # starts 90 min before `from`
    rows = [
        (covering_s, 1.08, 1.0802, 1.0798, 1.0801),
        (covering_s + day, 1.09, 1.0902, 1.0898, 1.0901),
        (covering_s + 2 * day, 1.095, 1.0952, 1.0948, 1.0951),
    ]
    server = _NonAlignedCoveringServer(rows)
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

    assert result.new_candles == 2
    assert result.covered == [
        (np.datetime64(start_s, "s"), np.datetime64(end_s, "s")),
    ]


def test_fetch_of_daily_candles_cache_not_corrupted_after_covering_candle(tmp_path):
    """B2: confirm the on-disk cache actually stores the two valid candles
    and that a follow-up fetch over the same range makes no new requests
    (i.e. the covering-candle drop did not leave coverage inconsistent)."""
    from fxbt.cache import load_candles

    day = 24 * 3600
    start_s = int(datetime(2024, 3, 4, tzinfo=UTC).timestamp())
    covering_s = start_s - 90 * 60
    rows = [
        (covering_s, 1.08, 1.0802, 1.0798, 1.0801),
        (covering_s + day, 1.09, 1.0902, 1.0898, 1.0901),
        (covering_s + 2 * day, 1.095, 1.0952, 1.0948, 1.0951),
    ]
    server = _NonAlignedCoveringServer(rows)
    end_s = covering_s + 3 * day

    fetch(
        "EUR_USD",
        "D",
        start_s,
        end_s,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: end_s + 10**6,
    )
    loaded = load_candles(tmp_path, "EUR_USD", "D", start_s, end_s)
    assert len(loaded) == 2
    assert all(int(t) >= start_s for t in loaded.time.astype("int64").tolist())

    class _RecordsCallsForThisCheck:
        """Records every call instead of raising: the instrument-info
        lookup's catch-all swallows exceptions, so a raising client would
        make this check vacuous for the lookup half of the claim."""

        def __init__(self) -> None:
            self.calls: list[str] = []

        def get_json(self, path, params=None):
            self.calls.append(path)
            return {"candles": []}

    recorder = _RecordsCallsForThisCheck()
    second = fetch(
        "EUR_USD",
        "D",
        start_s,
        end_s,
        cache_dir=tmp_path,
        client=recorder,
        clock=lambda: end_s + 10**6,
    )
    assert second.pages == 0
    assert second.new_candles == 0
    assert recorder.calls == []


# ---------------------------------------------------------------------------
# B3: a fully covered fetch makes zero HTTP calls, even after a failed pip
# lookup, independent of the developer's RecordingClient-based tests.
# ---------------------------------------------------------------------------


class _RecordsAnyCall:
    """Records every call instead of raising: the instrument-info lookup's
    catch-all swallows exceptions, so a raising client would make this
    test vacuous (it would pass even if the lookup were still attempted).
    Recording and asserting ``calls == []`` is the only reliable check."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_json(self, path, params=None):
        self.calls.append(path)
        return {"candles": []}


def test_second_fully_covered_fetch_makes_literally_no_calls_after_lookup_failure(tmp_path):
    """B3, independent check: after a first fetch whose instrument-info
    lookup fails, a second, fully covered fetch must not call the client
    at all -- not even once -- using a client that records every call it
    receives (a raising client would make this vacuous, since the
    instrument-info lookup's catch-all swallows any exception it raises)."""
    rows = [
        (i * 3600, 1.1 + i * 1e-5, 1.1002 + i * 1e-5, 1.0998 + i * 1e-5, 1.1001 + i * 1e-5)
        for i in range(15)
    ]
    start = 0
    end = 15 * 3600

    class _LookupFailsServer:
        def __init__(self, rows):
            self._rows = rows

        def get_json(self, path, params=None):
            if path == "/v3/accounts" or path.endswith("/instruments"):
                raise RuntimeError("lookup unavailable")
            count = int(params["count"])
            include_first = params["includeFirst"] == "true"
            from_s = _epoch_s(params["from"])
            if include_first:
                idx = next((i for i, r in enumerate(self._rows) if r[0] >= from_s), 0)
            else:
                # fix/fetch-short-page: a short (here, single-page) response
                # must not be re-served forever once the cursor has passed
                # it -- find the first row strictly after the cursor, and
                # fall through to an empty page once the data is exhausted.
                idx = next(
                    (i for i, r in enumerate(self._rows) if r[0] > from_s), len(self._rows)
                )
            page = self._rows[idx : idx + count]
            return {
                "candles": [_mk_candle(*row) for row in page],
                "granularity": params["granularity"],
                "instrument": "EUR_USD",
            }

    server = _LookupFailsServer(rows)
    first = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=server, clock=lambda: 10**9
    )
    assert first.new_candles == 15

    data = read_instruments(tmp_path)
    assert "EUR_USD" not in data["instruments"]

    recorder = _RecordsAnyCall()
    second = fetch(
        "EUR_USD", "H1", start, end, cache_dir=tmp_path, client=recorder, clock=lambda: 10**9
    )
    assert second.pages == 0
    assert second.new_candles == 0
    assert recorder.calls == []
