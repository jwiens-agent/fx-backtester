"""Tests for fxbt.commands.run / the `fxbt run` CLI (docs/PLAN.md §3.11, T15)."""

from __future__ import annotations

import json
import subprocess
import sys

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
    assert str(out) in batch_dir_line
    assert (out).exists()
    batch_dirs = list(out.iterdir())
    assert len(batch_dirs) == 1
    assert (batch_dirs[0] / "summary.json").exists()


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
    out_dirs = list(out.iterdir())
    assert len(out_dirs) == 1
    summary = json.loads((out_dirs[0] / "summary.json").read_text(encoding="utf-8"))
    assert summary["rows"][0]["status"] == "error"


def test_existing_nonempty_out_without_overwrite_exits_2(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out)
    rc1 = run_cmd.main(args)
    assert rc1 == 0
    capsys.readouterr()

    rc2 = run_cmd.main(args)
    assert rc2 == 2
    err = capsys.readouterr().err
    assert "already exists" in err
    assert "--overwrite" in err


def test_existing_nonempty_out_with_overwrite_succeeds(
    tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "reports"
    args = _synthetic_args(tmp_path, out)
    rc1 = run_cmd.main(args)
    assert rc1 == 0
    capsys.readouterr()

    # _batch_dir uses the current timestamp, so two calls within the same
    # second would collide on a *new* directory name even without
    # --overwrite. Force the second call to resolve to the exact same
    # directory the first call used, so --overwrite's refusal check is
    # actually exercised against a real existing non-empty directory.
    first_dir = next(out.iterdir())

    def _fixed_batch_dir(config, *, now=None):
        return first_dir

    monkeypatch.setattr(run_cmd, "_batch_dir", _fixed_batch_dir)
    rc2 = run_cmd.main([*args, "--overwrite"])
    assert rc2 == 0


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
