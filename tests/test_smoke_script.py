"""Tests for scripts/smoke_test.py (docs/PLAN.md §8 T19, AC11).

Everything here runs fully offline: `fxbt.oanda.client.OandaClient` is
given an `httpx.MockTransport`, and the OANDA token used throughout is
the documented test canary (never a real token). The canary is checked
to never appear in stdout, stderr, or any file written under the cache
or out directories.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

import fxbt.batch as batch_mod

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"
_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "smoke_test.py"


def _load_smoke_test_module():
    """Import scripts/smoke_test.py by path (it is not an installed package)."""
    spec = importlib.util.spec_from_file_location("smoke_test_script", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["smoke_test_script"] = module
    spec.loader.exec_module(module)
    return module


smoke_test = _load_smoke_test_module()

_GRANULARITY_SECONDS = {"H1": 3600}


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float, volume=100, complete=True):
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": complete,
        "volume": volume,
        "time": iso,
        "mid": {"o": f"{o:.5f}", "h": f"{h:.5f}", "l": f"{low:.5f}", "c": f"{c:.5f}"},
    }


def _success_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v3/accounts":
        return httpx.Response(200, json={"accounts": [{"id": "001-002-0030-001"}]})
    if path.endswith("/instruments"):
        return httpx.Response(200, json={"instruments": [{"name": "EUR_USD", "pipLocation": -4}]})

    params = dict(request.url.params)
    from_raw = params["from"].rstrip("Z") + "+00:00"
    start_dt = datetime.fromisoformat(from_raw)
    start_s = int(start_dt.timestamp())
    granularity = params.get("granularity", "H1")
    gran_s = _GRANULARITY_SECONDS[granularity]
    requested_count = int(params.get("count", 5000))
    # Always answer with fewer than the requested count (and well under
    # OANDA's PAGE_SIZE), so fetch_candles's pagination stops after one
    # page: the handler never needs to know the caller's exact `to`.
    n = min(requested_count, 200)
    candles = [
        _mk_candle(
            start_s + i * gran_s,
            1.10 + 0.0006 * math.sin(i / 4),
            1.10 + 0.0006 * math.sin(i / 4) + 0.0003,
            1.10 + 0.0006 * math.sin(i / 4) - 0.0003,
            1.10 + 0.0006 * math.sin(i / 4) + 0.0001,
        )
        for i in range(n)
    ]
    return httpx.Response(200, json={"candles": candles})


def _no_request_handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
    raise AssertionError(f"no request should ever be sent, got {request.url}")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OANDA_API_TOKEN", raising=False)
    monkeypatch.delenv("OANDA_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("OANDA_API_URL", raising=False)
    monkeypatch.delenv("FXBT_CACHE_DIR", raising=False)


def _scan_dir_for_canary(path: Path) -> list[str]:
    if not path.exists():
        return []
    offenders = []
    for p in path.rglob("*"):
        if p.is_file():
            try:
                data = p.read_bytes()
            except OSError:  # pragma: no cover - defensive
                continue
            if CANARY_TOKEN.encode() in data:
                offenders.append(str(p))
    return offenders


def test_smoke_test_completes_and_reuses_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    cache_dir = tmp_path / "cache"
    out_dir = tmp_path / "out"

    rc = smoke_test.main(
        [
            "--instrument",
            "EUR_USD",
            "--granularity",
            "H1",
            "--days",
            "3",
            "--cache-dir",
            str(cache_dir),
            "--out",
            str(out_dir),
        ],
        transport=httpx.MockTransport(_success_handler),
    )

    captured = capsys.readouterr()
    assert rc == 0, f"stdout={captured.out!r} stderr={captured.err!r}"

    # AC11 step 1: the token is reported present, as a length only.
    assert f"token: set ({len(CANARY_TOKEN)} chars)" in captured.out

    # AC11 step 4: the second run made exactly zero requests.
    assert "cache check: 0 request(s) made on the second run" in captured.out

    # Both batches ran and are reported, each with at least the one row.
    assert "run1:" in captured.out
    assert "run2:" in captured.out
    assert "status=ok" in captured.out

    # The canary never appears anywhere: not on stdout, not on stderr, and
    # not in any file written under the cache or out directories.
    assert CANARY_TOKEN not in captured.out
    assert CANARY_TOKEN not in captured.err
    assert _scan_dir_for_canary(cache_dir) == []
    assert _scan_dir_for_canary(out_dir) == []


def test_missing_token_exits_nonzero_with_a_clear_message(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = smoke_test.main(
        ["--cache-dir", str(tmp_path / "cache"), "--out", str(tmp_path / "out")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc != 0
    assert rc == 2
    assert "OANDA_API_TOKEN" in captured.err
    assert captured.out == ""


def test_live_host_setting_is_refused_before_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    monkeypatch.setenv("OANDA_API_URL", "https://api-fxtrade.oanda.com")

    rc = smoke_test.main(
        ["--cache-dir", str(tmp_path / "cache"), "--out", str(tmp_path / "out")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc != 0
    assert rc == 2
    assert "live host" in captured.err
    assert CANARY_TOKEN not in captured.out
    assert CANARY_TOKEN not in captured.err


def test_a_401_gives_a_clear_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)

    def _unauthorized_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"errorMessage": "Insufficient authorization"})

    rc = smoke_test.main(
        ["--cache-dir", str(tmp_path / "cache"), "--out", str(tmp_path / "out")],
        transport=httpx.MockTransport(_unauthorized_handler),
    )
    captured = capsys.readouterr()
    assert rc != 0
    assert "401" in captured.err
    assert CANARY_TOKEN not in captured.out
    assert CANARY_TOKEN not in captured.err


def test_bad_instrument_is_a_usage_error_before_any_token_check(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = smoke_test.main(
        ["--instrument", "not-valid", "--cache-dir", str(tmp_path / "cache")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "token:" not in captured.out


def test_bad_granularity_is_a_usage_error(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = smoke_test.main(
        ["--granularity", "BOGUS", "--cache-dir", str(tmp_path / "cache")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "token:" not in captured.out


@pytest.mark.parametrize("bad_days", [0, -5])
def test_non_positive_days_is_a_usage_error(
    bad_days: int, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = smoke_test.main(
        ["--days", str(bad_days), "--cache-dir", str(tmp_path / "cache")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "--days" in captured.err


def test_days_above_the_sane_bound_is_a_usage_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = smoke_test.main(
        ["--days", "999999", "--cache-dir", str(tmp_path / "cache")],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "--days" in captured.err


def test_nonempty_out_dir_is_refused_without_clobbering(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "existing.txt").write_text("pre-existing data\n")

    rc = smoke_test.main(
        ["--cache-dir", str(tmp_path / "cache"), "--out", str(out_dir)],
        transport=httpx.MockTransport(_no_request_handler),
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "already exists" in captured.err
    # Refused before touching the token step, let alone the network.
    assert "token:" not in captured.out
    # The pre-existing file is untouched.
    assert (out_dir / "existing.txt").read_text() == "pre-existing data\n"


def test_second_run_detects_a_broken_cache_reuse_mutant(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mutant guard: if the batch coverage check always reported data as
    missing (i.e. caching were broken), the second run must actually try
    to fetch -- and since it is given a transport that fails on any
    request, the smoke test must fail loudly instead of silently passing.

    This proves the cache-reuse check in step 4 is not vacuous: it fails
    under the obvious "second run hits the network" mutant.
    """
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    real_missing_intervals = batch_mod.cache.missing_intervals
    call_count = {"n": 0}

    def _lying_missing_intervals(cache_dir, instrument, granularity, start, end):
        call_count["n"] += 1
        if call_count["n"] <= 2:
            # Call 1 is fetch()'s own internal check (step 2); call 2 is
            # smoke_test.py's own post-fetch range computation. Both must
            # see the truth so the script's own setup is unaffected --
            # only run_batch's internal coverage checks (calls 3 and 4,
            # one per run) see the lie.
            return real_missing_intervals(cache_dir, instrument, granularity, start, end)
        # Every call from inside run_batch (run1 and run2) lies and
        # reports the whole range as missing, exactly like a broken
        # cache-coverage check would.
        return [(start, end)]

    monkeypatch.setattr(batch_mod.cache, "missing_intervals", _lying_missing_intervals)

    rc = smoke_test.main(
        [
            "--days",
            "3",
            "--cache-dir",
            str(tmp_path / "cache"),
            "--out",
            str(tmp_path / "out"),
        ],
        transport=httpx.MockTransport(_success_handler),
    )
    captured = capsys.readouterr()
    assert rc != 0, "a broken cache-reuse check must make the smoke test fail, not pass"
    assert "cache-reuse check failed" in captured.err
    assert CANARY_TOKEN not in captured.out
    assert CANARY_TOKEN not in captured.err
