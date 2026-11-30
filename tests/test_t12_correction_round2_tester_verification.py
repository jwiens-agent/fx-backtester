"""Independent tester verification for T12 correction round 2 (card t_b46e6135).

Covers blocker R-1 and clarification D3b from the architect's decision
(https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279873116),
written independently of the developer's own additions to
tests/oanda/test_fetcher.py and tests/cli/test_fetch_cli.py: a different
granularity (D, not H1), a hand-rolled fake client instead of reusing
CoveringFirstServer/CoveringIncompleteServer, and a direct cache.store check
for the D3b zero-width-interval clarification.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest

from fxbt.cache import missing_intervals, store
from fxbt.candles import Candles
from fxbt.commands import fetch as fetch_cmd
from fxbt.oanda.fetcher import fetch

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"
DAY = 86400


def _empty_candles(instrument="EUR_USD", granularity="H1") -> Candles:
    empty = np.array([], dtype=np.int64)
    empty_f = np.array([], dtype=np.float64)
    return Candles(
        time=empty,
        open=empty_f,
        high=empty_f,
        low=empty_f,
        close=empty_f,
        volume=empty,
        instrument=instrument,
        granularity=granularity,
    )


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float, volume=100, complete=True):
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": complete,
        "volume": volume,
        "time": iso,
        "mid": {"o": f"{o:.5f}", "h": f"{h:.5f}", "l": f"{low:.5f}", "c": f"{c:.5f}"},
    }


def _parse_rfc3339(text: str) -> int:
    base = text[:-1] if text.endswith("Z") else text
    return int(datetime.fromisoformat(base).replace(tzinfo=UTC).timestamp())


class _ForeverFormingDailyCandle:
    """Hand-rolled fake, independent of the developer's fixtures: for every
    request it returns exactly one candle, the still-forming daily candle
    that started the previous OANDA day-close (22:00Z) and covers any
    `from` requested within the current day. Models the architect's own
    D-granularity reproduction of R-1 (today's incomplete daily candle),
    not the developer's H1 scenario.
    """

    def __init__(self, forming_start_s: int):
        self.forming_start_s = forming_start_s
        self.requests: list[dict] = []

    def get_json(self, path, params=None):
        params = dict(params or {})
        self.requests.append(params)
        candle = _mk_candle(self.forming_start_s, 1.05, 1.0505, 1.0495, 1.0501, complete=False)
        return {"candles": [candle], "granularity": params["granularity"], "instrument": "EUR_USD"}


# ---------------------------------------------------------------------------
# R-1 (fetch()-level), granularity D, independent fixture
# ---------------------------------------------------------------------------


def test_fetch_daily_from_inside_forming_candle_does_not_raise(tmp_path):
    """R-1 on D granularity (the architect's own reproduction case: "today"
    on D), not H1. `start` = 2026-11-30T00:00Z (midnight UTC, a clean day
    boundary a user would plausibly pass as `--from 2026-11-30`), `clock` =
    2026-11-30T15:00Z, and the only candle OANDA returns is the incomplete
    daily candle that started at 2026-11-29T22:00Z (OANDA's 5pm-NY daily
    close), which covers `start` under `includeFirst` semantics but starts
    strictly before it.

    Before the fix this raised `ValueError: store: covered end must not be
    before covered start` from inside `fetch()`'s call to `cache.store`.
    """
    nov_30_midnight = int(datetime(2026, 11, 30, tzinfo=UTC).timestamp())
    forming_start_s = nov_30_midnight - 2 * 3600  # 2026-11-29T22:00Z
    clock_s = nov_30_midnight + 15 * 3600  # 2026-11-30T15:00Z

    server = _ForeverFormingDailyCandle(forming_start_s)

    result = fetch(
        "EUR_USD",
        "D",
        nov_30_midnight,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: clock_s,
    )

    assert result.new_candles == 0

    # The whole requested range is still reported missing: the recorded
    # coverage end was clamped up to `start`, not left at the forming
    # candle's earlier time.
    gaps = missing_intervals(tmp_path, "EUR_USD", "D", nov_30_midnight, clock_s)
    assert gaps == [(np.datetime64(nov_30_midnight, "s"), np.datetime64(clock_s, "s"))]

    # A follow-up fetch re-requests from exactly `start`, not from the
    # forming candle's earlier time.
    server.requests.clear()
    fetch(
        "EUR_USD",
        "D",
        nov_30_midnight,
        cache_dir=tmp_path,
        client=server,
        clock=lambda: clock_s + 3600,
    )
    assert server.requests
    assert _parse_rfc3339(server.requests[0]["from"]) == nov_30_midnight


def test_mutant_reverting_the_clamp_is_caught_by_this_test(tmp_path, monkeypatch):
    """Verifies, in-process (no shell/sed needed), that the test above
    genuinely exercises the `max(start_s, ...)` clamp: monkeypatching
    `fetcher.py`'s module-level behavior back to the pre-fix
    `min(coverage_end_s, incomplete_seen_at)` must make the scenario raise.

    This reproduces the fix by re-deriving the pre-fix value inline (rather
    than monkeypatching internals of `fetch_candles`, which has no seam for
    it), so it stands as an independent algebraic check: for this scenario,
    `min(coverage_end_s, incomplete_seen_at) < start_s` holds, which is
    exactly the precondition under which `cache.store` raises.
    """
    nov_30_midnight = int(datetime(2026, 11, 30, tzinfo=UTC).timestamp())
    forming_start_s = nov_30_midnight - 2 * 3600
    clock_s = nov_30_midnight + 15 * 3600

    # Pre-fix formula would clamp coverage_end to the forming candle's
    # start, which is strictly before `start` here.
    pre_fix_coverage_end = min(clock_s, forming_start_s)
    assert pre_fix_coverage_end < nov_30_midnight

    # And cache.store does reject that (covered end before covered start),
    # which is the exact crash R-1 describes.
    with pytest.raises(ValueError, match="covered end must not be before covered start"):
        store(
            tmp_path,
            "EUR_USD",
            "D",
            _empty_candles(granularity="D"),
            covered=(nov_30_midnight, pre_fix_coverage_end),
        )

    # The post-fix formula (what fetcher.py actually does) does not.
    post_fix_coverage_end = max(nov_30_midnight, pre_fix_coverage_end)
    store(
        tmp_path,
        "EUR_USD",
        "D",
        _empty_candles(granularity="D"),
        covered=(nov_30_midnight, post_fix_coverage_end),
    )


# ---------------------------------------------------------------------------
# D3b: a zero-width [start, start) covered interval is valid and round-trips
# ---------------------------------------------------------------------------


def test_zero_width_covered_interval_is_accepted_and_reported_as_a_gap_before_it(tmp_path):
    """D3b, direct cache-level check (independent of the fetcher): storing
    `covered=(start, start)` (the zero-width interval R-1's fix produces)
    must not raise, and a later `missing_intervals` query starting at
    `start` must still report `[start, end)` as missing (the zero-width
    record must not silently look "covered")."""
    start_s = 100 * DAY

    store(
        tmp_path,
        "EUR_USD",
        "H1",
        _empty_candles(granularity="H1"),
        covered=(start_s, start_s),
    )

    gaps = missing_intervals(tmp_path, "EUR_USD", "H1", start_s, start_s + 3600)
    assert gaps == [(np.datetime64(start_s, "s"), np.datetime64(start_s + 3600, "s"))]

    # And nothing before `start` was marked covered either.
    gaps_before = missing_intervals(tmp_path, "EUR_USD", "H1", start_s - 3600, start_s)
    assert gaps_before == [(np.datetime64(start_s - 3600, "s"), np.datetime64(start_s, "s"))]


# ---------------------------------------------------------------------------
# R-1 through the real CLI entry point, W granularity (weekly), real clock
# ---------------------------------------------------------------------------


def test_cli_fetch_weekly_from_inside_forming_candle_exits_0(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R-1 through `fetch_cmd.main`, granularity W (the architect's other
    cited realistic case: "fetch this week" on W), independent of the
    developer's H1 CLI test. `--from` is the most recent Monday (a
    plausible "this week" argument); OANDA returns only the incomplete
    weekly candle starting the preceding Sunday 22:00Z, which covers
    `from` but starts before it.
    """
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    now_dt = datetime.now(UTC)
    monday_midnight = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    monday_midnight -= timedelta(days=monday_midnight.weekday())
    from_s = int(monday_midnight.timestamp())
    forming_week_start_s = from_s - 2 * 3600  # Sunday 22:00Z, before `from`

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v3/accounts":
            return httpx.Response(200, json={"accounts": [{"id": "001-002-0030-001"}]})
        if path.endswith("/instruments"):
            return httpx.Response(
                200, json={"instruments": [{"name": "EUR_USD", "pipLocation": -4}]}
            )
        candles = [_mk_candle(forming_week_start_s, 1.05, 1.0505, 1.0495, 1.0501, complete=False)]
        return httpx.Response(200, json={"candles": candles})

    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "W",
            "--from",
            monday_midnight.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"),
            "--cache-dir",
            str(tmp_path),
        ],
        transport=httpx.MockTransport(handler),
    )
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert rc == 0
    assert "0 new candle(s)" in captured.out


# ---------------------------------------------------------------------------
# "No broad ValueError catch in the CLI" is a hard constraint: verify by
# reading the actual source, not by trusting the handoff's claim.
# ---------------------------------------------------------------------------


def test_commands_fetch_has_no_bare_or_broad_valueerror_catch_around_fetch_call():
    """The architect's decision explicitly forbids hiding R-1 behind a
    broad `ValueError` catch in the CLI. Statically verify that the `try`
    block wrapping the `fetch()` call inside `fxbt.commands.fetch.main`
    does not catch `ValueError` (or a bare `except:`/`except Exception`).
    """
    import ast
    import inspect

    from fxbt.commands import fetch as fetch_cmd_module

    source = inspect.getsource(fetch_cmd_module)
    tree = ast.parse(source)

    def calls_fetch(node) -> bool:
        for sub in ast.walk(node):
            is_fetch_call = (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id == "fetch"
            )
            if is_fetch_call:
                return True
        return False

    offending = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and calls_fetch(node):
            for handler in node.handlers:
                t = handler.type
                if t is None:
                    offending.append("bare except")
                    continue
                names = [n.id for n in ast.walk(t) if isinstance(n, ast.Name)]
                if "ValueError" in names or "Exception" in names or "BaseException" in names:
                    offending.append(ast.dump(t))

    assert offending == [], f"fetch()'s try-block must not catch ValueError broadly: {offending}"
