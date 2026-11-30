"""Tests for fxbt.commands.run / the `fxbt run` CLI (docs/PLAN.md §3.11, T15)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from fxbt.commands import run as run_cmd

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OANDA_API_TOKEN", raising=False)
    monkeypatch.delenv("OANDA_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("OANDA_API_URL", raising=False)
    monkeypatch.delenv("FXBT_CACHE_DIR", raising=False)


def _synthetic_args(tmp_path, out, **extra) -> list[str]:
    args = [
        "--algo",
        "sma_cross",
        "--param",
        "fast=5",
        "--param",
        "slow=10",
        "-i",
        "EUR_USD",
        "-g",
        "H1",
        "--from",
        "2024-01-01",
        "--to",
        "2024-02-01",
        "--synthetic",
        "--cache-dir",
        str(tmp_path / "cache"),
        "--out",
        str(out),
        "--workers",
        "1",
    ]
    for key, value in extra.items():
        args.extend([f"--{key}", str(value)])
    return args


def test_bare_invocation_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    rc = run_cmd.main([])
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "not implemented" not in captured.err


def test_synthetic_run_succeeds_and_writes_batch_dir(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(_synthetic_args(tmp_path, out))
    assert rc == 0
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    batch_dir_line = lines[0]
    # R3: --out is the batch directory itself, used as given -- no
    # timestamp subdirectory underneath it.
    assert batch_dir_line == str(out)
    assert out.exists()
    assert (out / "summary.json").exists()


def test_help_flag_exits_0_and_mentions_offline(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        run_cmd.main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--offline" in out
    assert "--overwrite" in out


def test_config_combined_with_flags_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    rc = run_cmd.main(["--config", "x.yaml", "--algo", "sma_cross"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--config" in err


def test_missing_required_flags_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    rc = run_cmd.main(["--algo", "sma_cross"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "required" in err


def test_bad_algorithm_params_exit_2_not_1(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "sma_cross",
            "--param",
            "fast=50",
            "--param",
            "slow=10",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "algorithms[0].params" in err
    assert not out.exists()


def test_unknown_algorithm_exits_2(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "no_such_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    assert "unknown algorithm" in capsys.readouterr().err


def test_requested_algorithm_that_fails_to_import_shows_the_import_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """m4: when the algorithm the user actually requested is the one whose
    file failed to import, the ConfigError names the real import error
    instead of a bare "unknown algorithm"."""
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "broken_algo.py").write_text(
        "raise ValueError('boom at import time')\n", encoding="utf-8"
    )
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "broken_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--algos-dir",
            str(algos_dir),
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "boom at import time" in err
    assert "broken_algo.py" in err
    assert not out.exists()


def test_a_run_whose_algorithm_raises_exits_1(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "boom.py").write_text(
        "class BoomAlgo:\n"
        '    name = "boom_algo"\n'
        "    def signals(self, candles):\n"
        '        raise RuntimeError("boom")\n',
        encoding="utf-8",
    )
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "boom_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--algos-dir",
            str(algos_dir),
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["rows"][0]["status"] == "error"


def test_existing_nonempty_out_without_overwrite_exits_2(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R3: the refusal is checked against the real `--out` directory
    (no timestamp subdirectory, no timing dependency), and the first
    run's files are left byte-identical."""
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out)
    rc1 = run_cmd.main(args)
    assert rc1 == 0
    capsys.readouterr()

    summary_before = (out / "summary.json").read_bytes()
    run_json_before = {path: path.read_bytes() for path in sorted((out / "runs").rglob("run.json"))}
    assert run_json_before, "expected at least one runs/<id>/run.json"

    rc2 = run_cmd.main(args)
    assert rc2 == 2
    err = capsys.readouterr().err
    assert "already exists" in err
    assert "--overwrite" in err

    assert (out / "summary.json").read_bytes() == summary_before
    for path, content in run_json_before.items():
        assert path.read_bytes() == content


def test_existing_nonempty_out_with_overwrite_succeeds(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out)
    rc1 = run_cmd.main(args)
    assert rc1 == 0
    capsys.readouterr()

    # R3: --out is the literal batch directory, so the second call lands
    # in the exact same (now non-empty) directory with no monkeypatching
    # or timing games needed.
    rc2 = run_cmd.main([*args, "--overwrite"])
    assert rc2 == 0


def test_overwrite_removes_stale_error_txt_for_a_run_that_now_succeeds(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R3: `--overwrite` deletes only the known per-run files inside
    `runs/<run_id>/` before writing, so a stale `error.txt` left over
    from a previous attempt at this run_id does not survive a run that
    now succeeds."""
    out = tmp_path / "reports"
    # _run_id's format (fxbt.batch._run_id): deterministic from the
    # algorithm/instrument/granularity/dates _synthetic_args always uses.
    run_id = "000-sma_cross-EUR_USD-H1-20240101-20240201"
    run_dir = out / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "error.txt").write_text(
        "stale traceback from a previous attempt\n", encoding="utf-8"
    )

    args = _synthetic_args(tmp_path, out)
    rc = run_cmd.main([*args, "--overwrite"])
    assert rc == 0
    assert not (run_dir / "error.txt").exists()
    assert (run_dir / "run.json").exists()


def test_out_dir_is_the_batch_dir_itself_no_timestamp_subdir(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(_synthetic_args(tmp_path, out))
    assert rc == 0
    assert (out / "summary.json").exists()
    # No extra "<timestamp>-..." directory level between --out and the
    # summary files.
    assert not any(child.is_dir() and child.name != "runs" for child in out.iterdir())


def test_offline_with_missing_oanda_coverage_exits_2_and_lists_the_range(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "sma_cross",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-08",
            "--offline",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "EUR_USD" in err
    assert "H1" in err
    assert "2024-01-01" in err


def test_missing_token_for_oanda_source_exits_2(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "sma_cross",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-08",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    assert "OANDA_API_TOKEN" in capsys.readouterr().err


def test_broken_unused_algo_file_is_only_a_warning_not_an_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "broken.py").write_text("def broken(\n", encoding="utf-8")
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out)
    args.extend(["--algos-dir", str(algos_dir)])
    rc = run_cmd.main(args)
    assert rc == 0
    err = capsys.readouterr().err
    assert "broken.py" in err


# ---------------------------------------------------------------------------
# R2: positional CONFIG (fxbt run cfg.yaml), kept alongside --config FILE.
# ---------------------------------------------------------------------------


def _write_synthetic_config_file(tmp_path, out) -> Path:
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(
        "data:\n"
        "  source: synthetic\n"
        f"cache_dir: {tmp_path / 'cache'}\n"
        f"out_dir: {out}\n"
        "algorithms:\n"
        "  - name: sma_cross\n"
        "    params: {fast: 5, slow: 10}\n"
        "instruments: [EUR_USD]\n"
        "granularities: [H1]\n"
        "ranges:\n"
        "  - from: 2024-01-01\n"
        "    to: 2024-02-01\n",
        encoding="utf-8",
    )
    return cfg_path


def test_positional_config_works(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "reports"
    cfg_path = _write_synthetic_config_file(tmp_path, out)
    rc = run_cmd.main([str(cfg_path), "--out", str(out), "--workers", "1"])
    assert rc == 0
    assert (out / "summary.json").exists()


def test_positional_config_and_flag_config_together_is_a_usage_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    cfg_path = _write_synthetic_config_file(tmp_path, out)
    rc = run_cmd.main([str(cfg_path), "--config", str(cfg_path)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "CONFIG" in err


def test_positional_config_combined_with_flags_is_a_usage_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    cfg_path = _write_synthetic_config_file(tmp_path, out)
    rc = run_cmd.main([str(cfg_path), "--algo", "sma_cross"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "CONFIG" in err


# ---------------------------------------------------------------------------
# m7: --name with a config file (positional or --config) is a usage error.
# ---------------------------------------------------------------------------


def test_name_with_config_file_is_a_usage_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    cfg_path = _write_synthetic_config_file(tmp_path, out)
    rc = run_cmd.main([str(cfg_path), "--name", "my-batch"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--name" in err


# ---------------------------------------------------------------------------
# m3: --workers below 1 is a usage error, matching the config-file form.
# ---------------------------------------------------------------------------


def test_workers_below_1_is_a_usage_error(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out, workers="0")
    rc = run_cmd.main(args)
    assert rc == 2
    err = capsys.readouterr().err
    assert "workers" in err
    assert not out.exists()


# ---------------------------------------------------------------------------
# R4: a user algorithm's sys.exit(n) is caught as a per-run error, not a
# raw process exit (carry-over (7): exit codes are only 0, 1, 2).
# ---------------------------------------------------------------------------

_SYS_EXIT_ALGO_SOURCE = (
    "import sys\n\n"
    "class ExitAlgo:\n"
    '    name = "exit_algo"\n\n'
    "    def signals(self, candles):\n"
    "        sys.exit(3)\n"
)


@pytest.mark.parametrize("workers", ["1", "2"])
def test_a_run_whose_algorithm_calls_sys_exit_is_status_error_not_a_raw_exit(
    tmp_path, capsys: pytest.CaptureFixture[str], workers: str
) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "exit_algo.py").write_text(_SYS_EXIT_ALGO_SOURCE, encoding="utf-8")
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "exit_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--algos-dir",
            str(algos_dir),
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
            "--workers",
            workers,
        ]
    )
    # Carry-over (7): exit codes are only 0, 1 or 2 -- never the user
    # algorithm's own sys.exit(3).
    assert rc == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["rows"][0]["status"] == "error"


_SYS_EXIT_CTOR_ALGO_SOURCE = (
    "import sys\n\n"
    "class ExitCtorAlgo:\n"
    '    name = "exit_ctor_algo"\n\n'
    "    def __init__(self):\n"
    "        sys.exit(3)\n\n"
    "    def signals(self, candles):\n"
    "        return []\n"
)


def test_a_constructor_that_calls_sys_exit_is_a_config_error_exit_2(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "exit_ctor_algo.py").write_text(_SYS_EXIT_CTOR_ALGO_SOURCE, encoding="utf-8")
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "exit_ctor_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--algos-dir",
            str(algos_dir),
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "algorithms[0].params" in err
    assert not out.exists()


# ---------------------------------------------------------------------------
# R6: a spawn worker never sees OANDA_API_TOKEN, even though the parent's
# environment carries it and spawn workers inherit os.environ by default
# (architect carry-over (4)/D1; kills the "pool always in-process" and
# "workers override ignored" mutants: both would make the probe algorithm
# run in the *test* process, giving the test's own pid and token=True).
# ---------------------------------------------------------------------------

_TOKEN_PROBE_ALGO_SOURCE = (
    "import os\n\n"
    "class TokenProbeAlgo:\n"
    '    name = "token_probe_algo"\n\n'
    "    def signals(self, candles):\n"
    "        raise RuntimeError(\n"
    "            f\"pid={os.getpid()} token={'OANDA_API_TOKEN' in os.environ}\"\n"
    "        )\n"
)


def test_worker_pool_never_sees_the_oanda_token(
    tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "token_probe_algo.py").write_text(_TOKEN_PROBE_ALGO_SOURCE, encoding="utf-8")
    out = tmp_path / "reports"
    rc = run_cmd.main(
        [
            "--algo",
            "token_probe_algo",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--algos-dir",
            str(algos_dir),
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
            "--workers",
            "2",
        ]
    )
    assert rc == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    row = summary["rows"][0]
    assert row["status"] == "error"
    assert "token=False" in row["error"]
    pid_match = re.search(r"pid=(\d+)", row["error"])
    assert pid_match is not None
    assert int(pid_match.group(1)) != os.getpid()


# ---------------------------------------------------------------------------
# R7: at least one AC5 E2E test through fxbt.commands.run.main([...]),
# not only through fxbt.batch.run_batch directly.
# ---------------------------------------------------------------------------


def _mk_candle(time_s: int, o: float, h: float, low: float, c: float) -> dict:
    t = datetime.fromtimestamp(time_s, tz=UTC)
    iso = t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")
    return {
        "complete": True,
        "volume": 100,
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


def test_ac5_oanda_two_instruments_two_granularities_workers_2_via_cli(
    tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OANDA_API_TOKEN", CANARY_TOKEN)
    cache_dir = tmp_path / "cache"
    out = tmp_path / "reports"
    transport = httpx.MockTransport(_oanda_success_handler)

    rc = run_cmd.main(
        [
            "--algo",
            "sma_cross",
            "--param",
            "fast=5",
            "--param",
            "slow=10",
            "-i",
            "EUR_USD",
            "-i",
            "USD_JPY",
            "-g",
            "H1",
            "-g",
            "M15",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-08",
            "--cache-dir",
            str(cache_dir),
            "--out",
            str(out),
            "--workers",
            "2",
        ],
        transport=transport,
    )
    assert rc == 0
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert len(summary["rows"]) == 4
    assert all(row["status"] == "ok" for row in summary["rows"])


# ---------------------------------------------------------------------------
# Real CLI entry point dispatch (cli.py routes "run" here)
# ---------------------------------------------------------------------------


def test_run_via_the_real_cli_entry_point(tmp_path) -> None:
    out = tmp_path / "reports"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fxbt",
            "run",
            "--algo",
            "sma_cross",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--cache-dir",
            str(tmp_path / "cache"),
            "--out",
            str(out),
            "--workers",
            "1",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert str(out) in result.stdout


def test_run_help_via_the_real_cli_entry_point_reaches_subcommand(tmp_path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "run", "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "--offline" in result.stdout


def test_canary_token_never_leaks_on_live_host_refusal_via_subprocess(tmp_path) -> None:
    """Mirrors tests/cli/test_fetch_cli.py's own live-host canary check:
    the only path a subprocess test can safely drive without a real
    network call is the live-host guard, which fires before any request.
    """
    out = tmp_path / "reports"
    full_env = {
        "OANDA_API_TOKEN": CANARY_TOKEN,
        "OANDA_API_URL": "https://api-fxtrade.oanda.com",
        "PATH": __import__("os").environ.get("PATH", ""),
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fxbt",
            "run",
            "--algo",
            "sma_cross",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-08",
            "--cache-dir",
            str(tmp_path / "cache"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        env=full_env,
    )
    assert result.returncode == 2
    assert CANARY_TOKEN not in result.stdout
    assert CANARY_TOKEN not in result.stderr
    assert not out.exists()
