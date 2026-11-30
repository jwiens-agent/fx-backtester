"""T18 acceptance: docs/TUTORIAL.md's commands work exactly as written.

Extracts the two marked code blocks from docs/TUTORIAL.md (the algorithm,
marked `<!-- tutorial:algo -->` / `<!-- /tutorial:algo -->`, and the config,
marked `<!-- tutorial:config -->` / `<!-- /tutorial:config -->`), writes them
to a temp `algos/` and `cfg.yaml`, and drives `fxbt list-algos` and `fxbt run`
through `subprocess` against the real installed CLI -- the same way a reader
following the tutorial would. Everything here is offline: the config uses
`data.source: synthetic`, so no network access happens.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TUTORIAL_PATH = _REPO_ROOT / "docs" / "TUTORIAL.md"
_MAX_ALGO_LINES = 20


def _tutorial_text() -> str:
    return _TUTORIAL_PATH.read_text(encoding="utf-8")


def _extract_block(text: str, marker: str) -> str:
    """Extract the fenced code block immediately following `<!-- marker -->`.

    Raises `AssertionError` (not a silent empty match) if the marker, its
    closing counterpart, or a fenced code block in between is missing --
    so a doc edit that drops the marker/block fails this test loudly
    instead of extracting an empty string that would then pass every
    downstream assertion vacuously.
    """
    pattern = re.compile(
        r"<!--\s*tutorial:" + re.escape(marker) + r"\s*-->\s*"
        r"```[a-zA-Z0-9_+-]*\n(.*?)```\s*"
        r"<!--\s*/tutorial:" + re.escape(marker) + r"\s*-->",
        re.DOTALL,
    )
    match = pattern.search(text)
    assert match is not None, (
        f"docs/TUTORIAL.md: could not find a fenced code block between "
        f"<!-- tutorial:{marker} --> and <!-- /tutorial:{marker} --> markers"
    )
    code = match.group(1)
    assert code.strip(), f"docs/TUTORIAL.md: tutorial:{marker} block is empty"
    return code


def _non_blank_line_count(code: str) -> int:
    return sum(1 for line in code.splitlines() if line.strip())


@pytest.fixture(scope="module")
def algo_code() -> str:
    return _extract_block(_tutorial_text(), "algo")


@pytest.fixture(scope="module")
def config_code() -> str:
    return _extract_block(_tutorial_text(), "config")


def test_algo_block_is_valid_python(algo_code: str) -> None:
    # compile(), not just a regex check: a syntax error in the tutorial's
    # own example would otherwise only surface later, deep inside the
    # subprocess run, with a much less specific failure.
    compile(algo_code, "<tutorial:algo>", "exec")


def test_algo_block_is_at_most_20_non_blank_lines(algo_code: str) -> None:
    n = _non_blank_line_count(algo_code)
    assert n <= _MAX_ALGO_LINES, (
        f"docs/TUTORIAL.md tutorial:algo block has {n} non-blank lines, "
        f"must be <= {_MAX_ALGO_LINES} (docs/PLAN.md §8 T18)"
    )
    assert n > 0


def test_algo_block_defines_a_signals_or_on_candle_algorithm(algo_code: str) -> None:
    assert "def signals(" in algo_code or "def on_candle(" in algo_code


def test_algo_block_uses_an_fxbt_indicator(algo_code: str) -> None:
    assert "fxbt.indicators" in algo_code or "from fxbt.indicators import" in algo_code


def test_algo_block_uses_candles_volume(algo_code: str) -> None:
    assert "candles.volume" in algo_code


def test_config_block_is_valid_yaml_and_offline(config_code: str) -> None:
    import yaml

    config = yaml.safe_load(config_code)
    assert isinstance(config, dict)
    assert config.get("data", {}).get("source") == "synthetic"
    assert config["algorithms"], "config must list at least one algorithm"


@pytest.fixture
def algos_dir(tmp_path: Path, algo_code: str) -> Path:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "volume_breakout.py").write_text(algo_code, encoding="utf-8")
    return algos_dir


@pytest.fixture
def config_path(tmp_path: Path, config_code: str) -> Path:
    path = tmp_path / "cfg.yaml"
    path.write_text(config_code, encoding="utf-8")
    return path


def _run_fxbt(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "fxbt", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_list_algos_finds_the_tutorial_algorithm(tmp_path: Path, algos_dir: Path) -> None:
    result = _run_fxbt(["list-algos", "--algos-dir", "algos"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "volume_breakout" in result.stdout
    assert "window=20, volume_factor=1.5" in result.stdout


def test_run_executes_the_tutorial_config(
    tmp_path: Path, algos_dir: Path, config_path: Path
) -> None:
    result = _run_fxbt(
        ["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"],
        cwd=tmp_path,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "volume_breakout" in result.stdout
    assert "ok" in result.stdout

    batch_dir = tmp_path / "reports"
    run_dirs = sorted((batch_dir / "runs").iterdir())
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    assert "volume_breakout" in run_dir.name

    run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_json["schema"] == "fxbt.run/1"
    assert run_json["stats"]["trades"] >= 1
    assert (run_dir / "trades.csv").exists()
    assert (run_dir / "equity.csv").exists()
    assert (run_dir / "report.html").exists()


def test_run_rejects_a_non_iso_date_with_exit_2(tmp_path: Path, algos_dir: Path) -> None:
    """The tutorial's documented "only ISO-8601 dates" mistake, run for real."""
    result = _run_fxbt(
        [
            "run",
            "--algo",
            "volume_breakout",
            "--algos-dir",
            "algos",
            "-i",
            "EUR_USD",
            "-g",
            "H1",
            "--from",
            "2024-1-5",
            "--to",
            "2024-02-01",
            "--synthetic",
            "--out",
            "reports",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert "ranges[0].from" in result.stderr


def test_run_rejects_an_unknown_parameter_before_any_run_starts(
    tmp_path: Path, algos_dir: Path
) -> None:
    result = _run_fxbt(
        [
            "run",
            "--algo",
            "volume_breakout",
            "--algos-dir",
            "algos",
            "--param",
            "not_a_param=1",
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
            "reports",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert "unknown parameter" in result.stderr
    assert not (tmp_path / "reports").exists()


def test_assert_no_lookahead_passes_on_the_tutorial_algorithm(
    tmp_path: Path, algos_dir: Path
) -> None:
    """§7 of the tutorial: `assert_no_lookahead` accepts the example as-is."""
    import importlib.util

    from fxbt.synthetic import synthetic_candles
    from fxbt.testing import assert_no_lookahead

    module_path = algos_dir / "volume_breakout.py"
    spec = importlib.util.spec_from_file_location("tutorial_volume_breakout", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    candles = synthetic_candles(500, start="2024-01-01", granularity="H1", seed=0)
    assert_no_lookahead(module.VolumeBreakout(), candles)


def test_assert_no_lookahead_catches_a_real_lookahead_mutant() -> None:
    """A mutant of the tutorial's own claim: lookahead IS caught, not waved through."""
    import numpy as np

    from fxbt.indicators import sma
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles
    from fxbt.testing import assert_no_lookahead

    class Cheater:
        name = "cheater"

        def signals(self, candles):
            avg = sma(candles.close, 5)
            cheating_avg = np.roll(avg, -1)  # peeks one candle into the future
            long_entry = candles.close > cheating_avg
            return Signals.from_masks(len(candles), long_entry=long_entry)

    candles = synthetic_candles(200, start="2024-01-01", granularity="H1", seed=0)
    with pytest.raises(AssertionError, match="lookahead"):
        assert_no_lookahead(Cheater(), candles)
