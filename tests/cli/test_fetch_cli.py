"""Tests for fxbt.commands.fetch / the `fxbt fetch` CLI (docs/PLAN.md §3.11, T12)."""

from __future__ import annotations

import bisect
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fxbt.commands import fetch as fetch_cmd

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


def _epoch_s(iso_text: str) -> int:
    base = iso_text[:-1] if iso_text.endswith("Z") else iso_text
    if "." in base:
        base = base.split(".", 1)[0]
    return int(datetime.fromisoformat(base).replace(tzinfo=UTC).timestamp())


# fix/fetch-short-page: the master data for the fake OANDA server below is
# deliberately shorter (5 hourly candles) than some requested ranges, so a
# realistic, cursor-aware fake is required -- a fake that always serves the
# same fixed candles regardless of `from` (the old handler here) looks like
# a server that never advances, and now correctly raises PaginationError
# instead of silently stopping after one short page.
_SUCCESS_ROWS = [
    (
        i * 3600,
        1.1 + i * 0.0001,
        1.1 + i * 0.0001 + 0.0002,
        1.1 + i * 0.0001 - 0.0002,
        1.1 + i * 0.0001 + 0.00005,
    )
    for i in range(5)
]
_SUCCESS_TIMES = [row[0] for row in _SUCCESS_ROWS]


def _success_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v3/accounts":
        return httpx.Response(200, json={"accounts": [{"id": "001-002-0030-001"}]})
    if path.endswith("/instruments"):
        return httpx.Response(200, json={"instruments": [{"name": "EUR_USD", "pipLocation": -4}]})
    params = dict(request.url.params)
    from_s = _epoch_s(params["from"])
    count = int(params.get("count", 5000))
    if params.get("includeFirst") == "true":
        idx = bisect.bisect_left(_SUCCESS_TIMES, from_s)
    else:
        idx = bisect.bisect_right(_SUCCESS_TIMES, from_s)
    page = _SUCCESS_ROWS[idx : idx + count]
    candles = [_mk_candle(*row) for row in page]
    return httpx.Response(200, json={"candles": candles})


@pytest.fixture(autouse=True)
def _no_dotenv_token(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Keep every test's token/account-id resolution isolated to its own env."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OANDA_API_TOKEN", raising=False)
    monkeypatch.delenv("OANDA_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("OANDA_API_URL", raising=False)
    monkeypatch.delenv("FXBT_CACHE_DIR", raising=False)


def test_fetch_prints_a_summary_line_with_an_injected_transport(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    cache_dir = tmp_path / "cache"
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "1970-01-01",
            "--to",
            "1970-01-01T06:00:00Z",
            "--cache-dir",
            str(cache_dir),
        ],
        transport=httpx.MockTransport(_success_handler),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "EUR_USD H1:" in out
    assert "page(s)" in out
    assert "new candle(s)" in out
    assert "covered" in out


def test_fetch_from_inside_the_forming_candle_exits_0_with_no_traceback(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R-1: `--from` inside the still-forming (incomplete) H1 candle, via
    the real CLI entry point and the real clock, must not crash.

    Before the fix, `fetch_candles` recorded a coverage end earlier than
    `start` whenever the only candle OANDA returned for `includeFirst=true`
    was the incomplete one covering `from`. `fetch()` then passed that to
    `cache.store`, which raised `ValueError`, and `commands/fetch.py` (which
    only catches `OandaError`/`PaginationError`, by design: no broad
    `ValueError` catch) let it propagate as an uncaught traceback (exit 1).
    """
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    now_dt = datetime.now(UTC)
    hour_start = now_dt.replace(minute=0, second=0, microsecond=0)
    # Strictly inside the current, still-forming hour candle.
    start_dt = max(hour_start, now_dt - timedelta(seconds=5))
    start_s = int(hour_start.timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v3/accounts":
            return httpx.Response(200, json={"accounts": [{"id": "001-002-0030-001"}]})
        if path.endswith("/instruments"):
            return httpx.Response(
                200, json={"instruments": [{"name": "EUR_USD", "pipLocation": -4}]}
            )
        # Only the candle covering `from`: the current, incomplete hour.
        candles = [_mk_candle(start_s, 1.2, 1.2002, 1.1998, 1.2001, complete=False)]
        return httpx.Response(200, json={"candles": candles})

    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            start_dt.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"),
            "--cache-dir",
            str(tmp_path),
        ],
        transport=httpx.MockTransport(handler),
    )
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert rc == 0
    assert "0 new candle(s)" in captured.out


def test_missing_token_exits_2_with_no_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever be sent")

    rc = fetch_cmd.main(
        ["-i", "EUR_USD", "-g", "H1", "--from", "1970-01-01", "--cache-dir", str(tmp_path)],
        transport=httpx.MockTransport(handler),
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "OANDA_API_TOKEN" in err


def test_bad_instrument_exits_2_before_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever be sent")

    rc = fetch_cmd.main(
        ["-i", "not-valid", "-g", "H1", "--from", "1970-01-01", "--cache-dir", str(tmp_path)],
        transport=httpx.MockTransport(handler),
    )
    assert rc == 2


def test_bad_granularity_exits_2_before_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever be sent")

    rc = fetch_cmd.main(
        ["-i", "EUR_USD", "-g", "BOGUS", "--from", "1970-01-01", "--cache-dir", str(tmp_path)],
        transport=httpx.MockTransport(handler),
    )
    assert rc == 2


def test_missing_required_flags_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        fetch_cmd.main([])
    assert excinfo.value.code == 2


class _CountingTransport(httpx.BaseTransport):
    """Counts every request it would have sent; B1 requires exactly zero."""

    def __init__(self) -> None:
        self.request_count = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:  # pragma: no cover
        self.request_count += 1
        raise AssertionError(f"no request should ever be sent, got {request.url}")


def test_to_before_from_exits_2_with_no_traceback_and_no_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B1: an inverted range is a usage error (exit 2), not a traceback."""
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    transport = _CountingTransport()
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-02-01",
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
    assert "--from" in captured.err
    assert "--to" in captured.err
    assert transport.request_count == 0


def test_future_from_exits_2_with_no_traceback_and_no_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B1: a `--from` in the future (with `--to` defaulting to now) is a
    usage error (exit 2), not a traceback."""
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    transport = _CountingTransport()
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2099-01-01",
            "--cache-dir",
            str(tmp_path),
        ],
        transport=transport,
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "--from" in captured.err
    assert transport.request_count == 0


def test_from_and_to_both_in_the_future_exits_2_with_no_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B1/N-3: `--from` and `--to` both in the future. `effective_end =
    min(end, now)` must clamp `--to` down to `now`, so this is still
    `start >= effective_end` (a usage error, exit 2), even though
    `start < end` on their own. Without the `min(end, now)` clamp, this
    would reach `fetch()`, which raises an uncaught `ValueError` for a
    fully-future range."""
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    transport = _CountingTransport()
    rc = fetch_cmd.main(
        [
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2099-01-01",
            "--to",
            "2099-02-01",
            "--cache-dir",
            str(tmp_path),
        ],
        transport=transport,
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "--from" in captured.err
    assert "--to" in captured.err
    assert transport.request_count == 0


def test_config_flag_is_not_yet_implemented(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = fetch_cmd.main(["--config", str(tmp_path / "cfg.yaml")])
    assert rc == 2
    err = capsys.readouterr().err
    assert "not implemented" in err


def test_config_combined_with_flags_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as excinfo:
        fetch_cmd.main(["--config", "x.yaml", "-i", "EUR_USD"])
    assert excinfo.value.code == 2


def test_cache_is_reused_across_two_cli_invocations(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    cache_dir = tmp_path / "cache"
    args = [
        "-i",
        "EUR_USD",
        "-g",
        "H1",
        "--from",
        "1970-01-01",
        "--to",
        "1970-01-01T05:00:00Z",
        "--cache-dir",
        str(cache_dir),
    ]
    rc1 = fetch_cmd.main(args, transport=httpx.MockTransport(_success_handler))
    assert rc1 == 0
    capsys.readouterr()

    def failing_handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever be sent on a fully cached fetch")

    rc2 = fetch_cmd.main(args, transport=httpx.MockTransport(failing_handler))
    assert rc2 == 0
    out = capsys.readouterr().out
    assert "already covered" in out


# ---------------------------------------------------------------------------
# Subprocess checks (architect note (c): no mocked transport is possible
# through a separate process, so these only exercise paths that make no
# network call at all - the live-host refusal happens before any request).
# ---------------------------------------------------------------------------


def _run_subprocess(
    args: list[str], env: dict[str, str], cwd, *, unset: tuple[str, ...] = ()
) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    for key in unset:
        full_env.pop(key, None)
    full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "fxbt", "fetch", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        env=full_env,
    )


def test_live_host_via_env_var_exits_2_via_subprocess(tmp_path) -> None:
    result = _run_subprocess(
        ["-i", "EUR_USD", "-g", "H1", "--from", "1970-01-01", "--cache-dir", str(tmp_path)],
        env={
            "OANDA_API_TOKEN": CANARY_TOKEN,
            "OANDA_API_URL": "https://api-fxtrade.oanda.com",
        },
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert "live host" in result.stderr
    # No cache files were ever written, and the host guard fires before
    # any network attempt, so the canary never has a chance to leak.
    assert CANARY_TOKEN not in result.stdout
    assert CANARY_TOKEN not in result.stderr
    assert not (tmp_path / "oanda").exists()


def test_canary_token_never_leaks_at_verbose_logging_via_subprocess(tmp_path) -> None:
    """R3/AC3 canary check at -v: the token never reaches stdout, stderr or disk.

    Exercises the live-host-refusal path (the only path a subprocess test
    can safely drive without a real network call, per architect note (c))
    with -v, so DEBUG-level logging is active, and scans everything the
    process produced plus the (nonexistent) cache tree for the canary.
    """
    result = _run_subprocess(
        ["-i", "EUR_USD", "-g", "H1", "--from", "1970-01-01", "-v", "--cache-dir", str(tmp_path)],
        env={
            "OANDA_API_TOKEN": CANARY_TOKEN,
            "OANDA_API_URL": "https://api-fxtrade.oanda.com",
        },
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert CANARY_TOKEN not in result.stdout
    assert CANARY_TOKEN not in result.stderr
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert CANARY_TOKEN.encode() not in path.read_bytes()


def test_missing_token_via_subprocess_exits_2(tmp_path) -> None:
    result = _run_subprocess(
        ["-i", "EUR_USD", "-g", "H1", "--from", "1970-01-01", "--cache-dir", str(tmp_path)],
        env={},
        cwd=tmp_path,
        unset=("OANDA_API_TOKEN", "OANDA_ACCOUNT_ID"),
    )
    assert result.returncode == 2
    assert "OANDA_API_TOKEN" in result.stderr
