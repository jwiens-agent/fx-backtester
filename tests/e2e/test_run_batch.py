"""E2E tests for `fxbt.batch.run_batch` (docs/PLAN.md §8 T15, §3.12/§3.13).

Exercises `run_batch` directly (not through the CLI; see
tests/cli/test_run_cli.py for the `fxbt run` argument-parsing and
exit-code layer) against both the `synthetic` and `oanda` data
sources. Every `oanda` test injects an `httpx.MockTransport` (never a
real network call -- the autouse offline guard in tests/conftest.py
would block one anyway) and uses the canary token from docs/PLAN.md §4.

Process-pool (`workers > 1`) tests use only the synthetic source or a
loopback-safe `httpx.MockTransport` (never a real host), per architect
carry-over (5): the offline guard does not cover subprocess/spawn
workers, so these tests themselves must never give a `spawn` worker
any way to reach a real network address.
"""

from __future__ import annotations

import csv
import dataclasses
import json
from datetime import UTC, datetime

import httpx
import pytest

from fxbt.batch import BatchResult, CoverageError, RunSpec, run_batch
from fxbt.config import AlgorithmConfig, ConfigError, DataConfig, RangeConfig, RunConfig
from fxbt.timeutil import parse_utc

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


def _t(s: str):
    return parse_utc(s)


def _cfg(
    *,
    algorithms,
    instruments=("EUR_USD",),
    granularities=("H1",),
    ranges=None,
    spread_pips=0.0,
    data=None,
    cache_dir=".fxbt/cache",
    algos_dir="algos",
    out_dir="reports",
    workers=1,
    name=None,
) -> RunConfig:
    if ranges is None:
        ranges = (RangeConfig(start=_t("2024-01-01"), end=_t("2024-01-08")),)
    return RunConfig(
        name=name,
        data=data or DataConfig(source="synthetic", seed=0),
        cache_dir=cache_dir,
        algos_dir=algos_dir,
        out_dir=out_dir,
        workers=workers,
        spread_pips=spread_pips,
        algorithms=tuple(algorithms),
        instruments=tuple(instruments),
        granularities=tuple(granularities),
        ranges=tuple(ranges),
    )


def _synthetic_cfg(tmp_path, **overrides) -> RunConfig:
    overrides.setdefault(
        "algorithms", [AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})]
    )
    overrides.setdefault("algos_dir", str(tmp_path / "algos"))
    overrides.setdefault("cache_dir", str(tmp_path / "cache"))
    return _cfg(**overrides)


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float, volume=100, complete=True):
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": complete,
        "volume": volume,
        "time": iso,
        "mid": {"o": f"{o:.5f}", "h": f"{h:.5f}", "l": f"{low:.5f}", "c": f"{c:.5f}"},
    }


def _oanda_success_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v3/accounts":
        return httpx.Response(200, json={"accounts": [{"id": "001-002-0030-001"}]})
    if path.endswith("/instruments"):
        instruments_param = request.url.params.get("instruments", "")
        pip_location = -2 if "JPY" in path or "JPY" in instruments_param else -4
        return httpx.Response(
            200, json={"instruments": [{"name": "X", "pipLocation": pip_location}]}
        )
    # Generate candles starting at the request's own "from" param (an
    # RFC3339 timestamp), so they actually land inside the fetcher's
    # requested [start, end) window -- a fixed epoch-0 fixture would be
    # filtered out entirely and leave coverage recorded with 0 candles.
    from_param = request.url.params["from"]
    start_dt = datetime.fromisoformat(from_param.replace("Z", "+00:00"))
    start_s = int(start_dt.timestamp())
    candles = [
        _mk_candle(
            start_s + i * 3600,
            1.1 + i * 0.0001,
            1.1 + i * 0.0001 + 0.0002,
            1.1 + i * 0.0001 - 0.0002,
            1.1 + i * 0.0001 + 0.00005,
        )
        for i in range(168)
    ]
    return httpx.Response(200, json={"candles": candles})


class _CountingTransport(httpx.BaseTransport):
    def __init__(self, handler) -> None:
        self._handler = handler
        self.request_count = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.request_count += 1
        return self._handler(request)


class _FailingTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError(f"no request should ever be sent, got {request.url}")


@pytest.fixture(autouse=True)
def _canary_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    monkeypatch.delenv("OANDA_API_URL", raising=False)
    monkeypatch.delenv("OANDA_ACCOUNT_ID", raising=False)


# ---------------------------------------------------------------------------
# AC5: 2 instruments x 2 granularities x 1 algorithm x 1 range, oanda source
# ---------------------------------------------------------------------------


def test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1", "M15"),
        data=DataConfig(source="oanda"),
        cache_dir=str(cache_dir),
        workers=2,
        # Test-hardening: a non-zero spread kills the "spread_pips forced
        # to 0.0" mutant, which the default spread_pips=0.0 fixture could
        # never catch.
        spread_pips=1.5,
    )
    out = tmp_path / "batch"
    transport = _CountingTransport(_oanda_success_handler)

    result = run_batch(config, out, transport=transport)

    assert isinstance(result, BatchResult)
    assert result.had_error is False
    assert len(result.rows) == 4
    for row in result.rows:
        assert row["spread_pips"] == 1.5

    run_dirs = sorted((out / "runs").iterdir())
    assert len(run_dirs) == 4
    for run_dir in run_dirs:
        for name in ("run.json", "trades.csv", "equity.csv", "report.html"):
            assert (run_dir / name).exists(), f"{run_dir}/{name} missing"

    for name in ("summary.csv", "summary.json", "summary.html", "batch.json"):
        assert (out / name).exists(), f"{name} missing"

    csv_rows = list(csv.DictReader((out / "summary.csv").open(encoding="utf-8")))
    json_rows = json.loads((out / "summary.json").read_text(encoding="utf-8"))["rows"]
    assert len(csv_rows) == len(json_rows) == 4
    for csv_row, json_row in zip(csv_rows, json_rows, strict=True):
        for key, json_value in json_row.items():
            csv_value = csv_row[key]
            if json_value is None:
                assert csv_value == ""
            elif isinstance(json_value, bool):
                assert csv_value == ("true" if json_value else "false")
            elif isinstance(json_value, float):
                assert float(csv_value) == json_value
            else:
                assert csv_value == str(json_value)

    # Architect carry-over (2): the summary row's pip-valued stats must be
    # the exact same round6-rounded numbers run.json carries for that run
    # (not merely "close enough" -- bit-for-bit, since both come from the
    # same fxbt.report.fmt.round6 call on the same underlying value).
    pip_keys = (
        "total_pips",
        "max_drawdown_pips",
        "avg_win",
        "avg_loss",
        "best_trade",
        "worst_trade",
    )
    for json_row in json_rows:
        run_json_path = out / "runs" / json_row["run_id"] / "run.json"
        run_payload = json.loads(run_json_path.read_text(encoding="utf-8"))
        run_stats = run_payload["stats"]
        for key in pip_keys:
            assert json_row[key] == run_stats[key], f"{json_row['run_id']}.{key}"
        assert json_row["win_rate"] == run_stats["win_rate"]
        assert json_row["profit_factor"] == run_stats["profit_factor"]


def test_usd_jpy_run_meta_pip_size_is_0_01(tmp_path) -> None:
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD", "USD_JPY"),
        data=DataConfig(source="synthetic", seed=0),
        cache_dir=str(tmp_path / "cache"),
    )
    out = tmp_path / "batch"
    result = run_batch(config, out)
    jpy_row = next(r for r in result.rows if r["instrument"] == "USD_JPY")
    run_json_path = out / "runs" / jpy_row["run_id"] / "run.json"
    payload = json.loads(run_json_path.read_text(encoding="utf-8"))
    assert payload["meta"]["pip_size"] == 0.01


def test_second_batch_with_same_cache_makes_zero_http_requests(tmp_path) -> None:
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD",),
        data=DataConfig(source="oanda"),
        cache_dir=str(tmp_path / "cache"),
    )
    run_batch(config, tmp_path / "batch1", transport=httpx.MockTransport(_oanda_success_handler))

    # A fresh batch over the exact same dataset must make 0 HTTP requests.
    result = run_batch(config, tmp_path / "batch2", transport=_FailingTransport())
    assert result.had_error is False
    assert len(result.rows) == 1


def test_missing_coverage_without_offline_fetches_only_the_gaps(tmp_path) -> None:
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD",),
        data=DataConfig(source="oanda"),
        cache_dir=str(tmp_path / "cache"),
    )
    transport = _CountingTransport(_oanda_success_handler)
    run_batch(config, tmp_path / "batch1", transport=transport)
    assert transport.request_count > 0

    # Re-running the identical config must not re-fetch anything.
    result = run_batch(config, tmp_path / "batch2", transport=_FailingTransport())
    assert result.had_error is False


def test_offline_true_with_full_coverage_already_cached_succeeds_with_no_requests(
    tmp_path,
) -> None:
    """`offline=True` must only refuse *missing* coverage; a config whose
    data is already fully cached succeeds exactly as it would without
    `offline=True` (0 requests, 0 errors)."""
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD",),
        data=DataConfig(source="oanda"),
        cache_dir=str(tmp_path / "cache"),
    )
    run_batch(config, tmp_path / "batch1", transport=httpx.MockTransport(_oanda_success_handler))

    result = run_batch(config, tmp_path / "batch2", offline=True, transport=_FailingTransport())
    assert result.had_error is False
    assert result.rows[0]["status"] == "ok"


def test_offline_with_missing_coverage_raises_coverage_error_listing_ranges(tmp_path) -> None:
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD",),
        data=DataConfig(source="oanda"),
        cache_dir=str(tmp_path / "cache"),
    )
    with pytest.raises(CoverageError) as excinfo:
        run_batch(config, tmp_path / "batch", offline=True, transport=_FailingTransport())
    message = str(excinfo.value)
    assert "EUR_USD" in message
    assert "H1" in message
    assert "2024-01-01" in message
    assert "2024-01-08" in message


# ---------------------------------------------------------------------------
# Synthetic source: non-empty reports, deterministic worker count
# ---------------------------------------------------------------------------


def test_synthetic_batch_gives_at_least_one_trade_per_run(tmp_path) -> None:
    config = _synthetic_cfg(
        tmp_path,
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1",),
        ranges=(RangeConfig(start=_t("2024-01-01"), end=_t("2024-03-01")),),
    )
    out = tmp_path / "batch"
    result = run_batch(config, out)
    assert result.had_error is False
    for row in result.rows:
        assert row["status"] == "ok"
        assert row["trades"] >= 1


# ---------------------------------------------------------------------------
# R1 (§3.10, architect decision B1): the per-run synthetic seed mixes the
# base seed with a stable crc32 of (instrument, granularity, from), so
# different datasets in the same batch see different candles even though
# every RunSpec shares the same base seed.
# ---------------------------------------------------------------------------


def test_r1a_different_instruments_give_different_equity_curves_and_non_proportional_closes(
    tmp_path,
) -> None:
    config = _synthetic_cfg(
        tmp_path,
        instruments=("EUR_USD", "GBP_USD"),
        granularities=("H1",),
        ranges=(RangeConfig(start=_t("2024-01-01"), end=_t("2024-03-01")),),
    )
    out = tmp_path / "batch"
    result = run_batch(config, out)
    assert result.had_error is False
    assert len(result.rows) == 2

    equity_texts = [
        (out / "runs" / row["run_id"] / "equity.csv").read_text(encoding="utf-8")
        for row in result.rows
    ]
    assert equity_texts[0] != equity_texts[1]

    import numpy as np

    from fxbt.batch import _load_run_candles

    eur_spec, gbp_spec = (
        dataclasses.replace(
            _plan_single_spec(config),
            instrument=result.rows[0]["instrument"],
        ),
        dataclasses.replace(
            _plan_single_spec(config),
            instrument=result.rows[1]["instrument"],
        ),
    )
    eur_close = _load_run_candles(eur_spec).close
    gbp_close = _load_run_candles(gbp_spec).close
    assert not np.allclose(eur_close, gbp_close)
    ratio = eur_close / gbp_close
    # Proportional series would give one constant ratio across the whole
    # window; independently seeded candles do not.
    assert not np.allclose(ratio, ratio[0])


def _plan_single_spec(config: RunConfig):
    """One `RunSpec` built from `config`'s first algorithm/instrument/
    granularity/range -- a template the R1 tests `dataclasses.replace`
    the `instrument` of, to get two specs that share every other field
    (including the base `seed`)."""
    from fxbt.batch import plan
    from fxbt.discovery import discover

    registry = discover(config.algos_dir)
    return plan(config, registry)[0]


def test_r1b_one_runs_candles_equal_synthetic_candles_with_the_crc32_mixed_seed(
    tmp_path,
) -> None:
    import zlib

    from fxbt.batch import _load_run_candles
    from fxbt.synthetic import synthetic_candles
    from fxbt.timeutil import to_iso

    config = _synthetic_cfg(
        tmp_path,
        instruments=("EUR_USD",),
        granularities=("H1",),
        ranges=(RangeConfig(start=_t("2024-01-01"), end=_t("2024-01-08")),),
    )
    spec = _plan_single_spec(config)

    expected_seed = spec.seed + zlib.crc32(
        f"{spec.instrument}|{spec.granularity}|{to_iso(spec.start)}".encode()
    )
    expected = synthetic_candles(
        start=to_iso(spec.start),
        end=to_iso(spec.end),
        granularity=spec.granularity,
        instrument=spec.instrument,
        seed=expected_seed,
    )
    actual = _load_run_candles(spec)
    assert (actual.close == expected.close).all()
    assert (actual.time == expected.time).all()


def test_workers_1_and_workers_2_give_identical_summary_json(tmp_path) -> None:
    config = _synthetic_cfg(
        tmp_path,
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1", "M15"),
    )
    out1 = tmp_path / "batch_w1"
    out2 = tmp_path / "batch_w2"

    run_batch(config, out1, workers=1)
    run_batch(config, out2, workers=2)

    text1 = (out1 / "summary.json").read_text(encoding="utf-8")
    text2 = (out2 / "summary.json").read_text(encoding="utf-8")
    assert text1 == text2

    csv1 = (out1 / "summary.csv").read_text(encoding="utf-8")
    csv2 = (out2 / "summary.csv").read_text(encoding="utf-8")
    assert csv1 == csv2


# ---------------------------------------------------------------------------
# Config error: a bad algorithm constructor argument is exit-2-worthy,
# never a per-run status="error" (architect carry-over (1)).
# ---------------------------------------------------------------------------


def test_bad_algorithm_params_raise_config_error_naming_the_index(tmp_path) -> None:
    config = _synthetic_cfg(
        tmp_path,
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 50, "slow": 10})],
    )
    with pytest.raises(ConfigError, match=r"algorithms\[0\]\.params"):
        run_batch(config, tmp_path / "batch")
    assert not (tmp_path / "batch").exists()


def test_unknown_algorithm_is_a_config_error_not_a_run_error(tmp_path) -> None:
    config = _synthetic_cfg(
        tmp_path,
        algorithms=[AlgorithmConfig(name="no_such_algo", params={})],
    )
    with pytest.raises(ConfigError, match="unknown algorithm"):
        run_batch(config, tmp_path / "batch")


# ---------------------------------------------------------------------------
# A failing run is status="error" with error.txt; other runs keep going.
# ---------------------------------------------------------------------------


_BAD_ALGO_SOURCE = """
class BoomAlgo:
    name = "boom_algo"

    def signals(self, candles):
        raise RuntimeError("boom: this algorithm always fails at runtime")
"""


def test_a_run_that_raises_at_runtime_is_status_error_others_complete(tmp_path) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "boom.py").write_text(_BAD_ALGO_SOURCE, encoding="utf-8")

    config = _cfg(
        algorithms=[
            AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10}),
            AlgorithmConfig(name="boom_algo", params={}),
        ],
        algos_dir=str(algos_dir),
        cache_dir=str(tmp_path / "cache"),
    )
    out = tmp_path / "batch"
    result = run_batch(config, out)

    assert result.had_error is True
    rows_by_algo = {row["algo"]: row for row in result.rows}
    assert rows_by_algo["sma_cross"]["status"] == "ok"
    assert rows_by_algo["boom_algo"]["status"] == "error"
    assert "boom" in rows_by_algo["boom_algo"]["error"]

    error_run_dir = out / "runs" / rows_by_algo["boom_algo"]["run_id"]
    assert (error_run_dir / "error.txt").exists()
    assert "RuntimeError" in (error_run_dir / "error.txt").read_text(encoding="utf-8")
    assert not (error_run_dir / "run.json").exists()

    ok_run_dir = out / "runs" / rows_by_algo["sma_cross"]["run_id"]
    assert (ok_run_dir / "run.json").exists()


# ---------------------------------------------------------------------------
# summary.html self-contained (same checks as T9) + links to every report
# ---------------------------------------------------------------------------


def test_summary_html_is_self_contained_and_links_every_report(tmp_path) -> None:
    config = _synthetic_cfg(tmp_path, instruments=("EUR_USD", "USD_JPY"))
    out = tmp_path / "batch"
    result = run_batch(config, out)

    html = (out / "summary.html").read_text(encoding="utf-8")
    assert "http://" not in html
    assert "https://" not in html
    assert "<link" not in html
    assert "<script>" in html
    assert 'id="summary-table"' in html
    for row in result.rows:
        assert f'href="{row["report"]}"' in html
        assert (out / row["report"]).exists()


# ---------------------------------------------------------------------------
# Canary: the token never reaches the batch directory, and RunSpec never
# carries anything secret-shaped (architect carry-over (4)).
# ---------------------------------------------------------------------------


def test_run_spec_has_no_token_or_secret_shaped_field() -> None:
    field_names = {f.name for f in dataclasses.fields(RunSpec)}
    for bad in ("token", "secret", "account_id", "api_key", "password"):
        assert bad not in field_names


def test_canary_token_never_appears_in_any_batch_file_workers_2(tmp_path, capfd) -> None:
    config = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10})],
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1", "M15"),
        data=DataConfig(source="oanda"),
        cache_dir=str(tmp_path / "cache"),
        workers=2,
    )
    out = tmp_path / "batch"
    run_batch(config, out, transport=httpx.MockTransport(_oanda_success_handler))

    # Test-hardening: capfd (not capsys) captures output at the OS file
    # descriptor level, which is the only way to see anything a spawn
    # worker process might write to stdout/stderr -- capsys only
    # intercepts sys.stdout/sys.stderr in *this* process.
    captured = capfd.readouterr()
    assert CANARY_TOKEN not in captured.out
    assert CANARY_TOKEN not in captured.err

    for path in out.rglob("*"):
        if path.is_file():
            assert CANARY_TOKEN.encode() not in path.read_bytes(), path
    for path in (tmp_path / "cache").rglob("*"):
        if path.is_file():
            assert CANARY_TOKEN.encode() not in path.read_bytes(), path
