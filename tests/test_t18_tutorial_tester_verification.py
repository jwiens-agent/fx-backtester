"""T18 tester verification: independent re-derivation of docs/TUTORIAL.md's
claims, separate from the developer's `tests/test_tutorial.py`.

Everything here is authored from scratch (own fixtures, own mutants, own
helpers) rather than re-running the developer's assertions, to re-derive
each acceptance criterion and each architect note (a)-(k) independently.
Offline only: synthetic data, no network.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TUTORIAL_PATH = _REPO_ROOT / "docs" / "TUTORIAL.md"
_FXBT = [sys.executable, "-m", "fxbt"]


def _tutorial_text() -> str:
    return _TUTORIAL_PATH.read_text(encoding="utf-8")


def _extract_block(text: str, marker: str) -> str:
    pattern = re.compile(
        r"<!--\s*tutorial:" + re.escape(marker) + r"\s*-->\s*"
        r"```[a-zA-Z0-9_+-]*\n(.*?)```\s*"
        r"<!--\s*/tutorial:" + re.escape(marker) + r"\s*-->",
        re.DOTALL,
    )
    match = pattern.search(text)
    assert (
        match is not None
    ), f"tester: could not find tutorial:{marker} marked block in docs/TUTORIAL.md"
    return match.group(1)


@pytest.fixture(scope="module")
def algo_code() -> str:
    return _extract_block(_tutorial_text(), "algo")


@pytest.fixture(scope="module")
def config_code() -> str:
    return _extract_block(_tutorial_text(), "config")


def _run(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*_FXBT, *args], cwd=cwd, capture_output=True, text=True, check=False, timeout=60
    )


@pytest.fixture
def algos_dir(tmp_path: Path, algo_code: str) -> Path:
    d = tmp_path / "algos"
    d.mkdir()
    (d / "volume_breakout.py").write_text(algo_code, encoding="utf-8")
    return d


@pytest.fixture
def config_path(tmp_path: Path, config_code: str) -> Path:
    p = tmp_path / "cfg.yaml"
    p.write_text(config_code, encoding="utf-8")
    return p


# --- mutant kill: marker removed ---------------------------------------


def test_removing_the_algo_marker_breaks_extraction() -> None:
    """Mutant: delete the opening <!-- tutorial:algo --> marker."""
    mutated = _tutorial_text().replace("<!-- tutorial:algo -->", "", 1)
    with pytest.raises(AssertionError):
        _extract_block(mutated, "algo")


def test_removing_the_config_marker_breaks_extraction() -> None:
    mutated = _tutorial_text().replace("<!-- tutorial:config -->", "", 1)
    with pytest.raises(AssertionError):
        _extract_block(mutated, "config")


# --- mutant kill: algorithm grown past 20 non-blank lines ---------------


def test_padding_the_algo_past_20_lines_fails_the_line_count_check(algo_code: str) -> None:
    """Mutant: pad the extracted block with 10 extra non-blank lines and
    confirm the line-count rule (independently re-implemented here, not
    imported from tests/test_tutorial.py) actually rejects it."""
    padded = algo_code + "\n".join(f"# padding line {i}" for i in range(10)) + "\n"
    n = sum(1 for line in padded.splitlines() if line.strip())
    assert n > 20
    # Independent re-check: the real block itself must stay under the limit.
    real_n = sum(1 for line in algo_code.splitlines() if line.strip())
    assert real_n <= 20
    assert real_n == 16, f"expected the documented 16 non-blank lines, got {real_n}"


# --- AC4: algorithm is self-contained, uses an indicator + candles.volume


def test_algo_uses_fxbt_indicators_and_candles_volume_independently(algo_code: str) -> None:
    assert "fxbt.indicators" in algo_code
    assert "candles.volume" in algo_code
    compile(algo_code, "<tutorial:algo>", "exec")


# --- CLI commands, exact exit codes (never truthiness) ------------------


def test_list_algos_exit_code_is_exactly_zero_not_just_truthy(
    tmp_path: Path, algos_dir: Path
) -> None:
    result = _run(["list-algos", "--algos-dir", "algos"], cwd=tmp_path)
    assert result.returncode == 0
    assert result.returncode is not True  # guards against a bool/int mixup
    for name in ("donchian_atr", "rsi_reversion", "sma_cross", "volume_breakout"):
        assert name in result.stdout


def test_run_produces_the_documented_trade_count_and_pips(
    tmp_path: Path, algos_dir: Path, config_path: Path
) -> None:
    """Independently re-derives the tutorial's claimed `15 trades, -13.0 pips`
    for the exact documented config, not just that *some* run happened.

    The CLI summary table formats `total_pips` with `:.1f` (one decimal),
    which is why it prints `-13.0`; `run.json["stats"]["total_pips"]` keeps
    the full round(x, 6) precision (-12.990959). Both are checked here so
    neither claim silently drifts."""
    result = _run(["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path)
    assert result.returncode == 0
    assert "-13.0" in result.stdout
    run_dir = next((tmp_path / "reports" / "runs").iterdir())
    run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_json["stats"]["trades"] == 15
    assert round(run_json["stats"]["total_pips"], 1) == -13.0
    assert round(run_json["stats"]["total_pips"], 6) == run_json["stats"]["total_pips"]


def test_bad_date_exit_code_is_exactly_2(tmp_path: Path, algos_dir: Path) -> None:
    result = _run(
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
    assert result.returncode != 1
    assert result.returncode != 0


def test_unknown_param_exit_code_is_exactly_2_and_nothing_runs(
    tmp_path: Path, algos_dir: Path
) -> None:
    result = _run(
        [
            "run",
            "--algo",
            "volume_breakout",
            "--algos-dir",
            "algos",
            "--param",
            "bogus=1",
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
    assert not (tmp_path / "reports").exists()


# --- architect note (a): sibling-file imports are not supported ---------


def test_sibling_file_import_fails_algos_dir_not_on_syspath(tmp_path: Path) -> None:
    algos = tmp_path / "algos"
    algos.mkdir()
    (algos / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (algos / "needs_sibling.py").write_text(
        "from helper import VALUE\n\n\nclass NeedsSibling:\n"
        "    name = 'needs_sibling'\n\n    def signals(self, candles):\n        pass\n",
        encoding="utf-8",
    )
    result = _run(["list-algos", "--algos-dir", "algos"], cwd=tmp_path)
    assert result.returncode == 1
    assert "needs_sibling.py" in result.stderr
    # Still prints the builtin table despite the broken file (per note (d)).
    assert "sma_cross" in result.stdout


# --- architect note (c): per-algo spread_pips mapping fallback is 0 -----


def test_spread_mapping_without_instrument_or_default_falls_back_to_zero(
    tmp_path: Path, algos_dir: Path
) -> None:
    cfg = tmp_path / "cfg_spread.yaml"
    cfg.write_text(
        "name: spread_test\n"
        "data:\n  source: synthetic\n  seed: 0\n"
        "spread_pips: 5.0\n"
        "algorithms:\n"
        "  - name: volume_breakout\n"
        "    spread_pips:\n"
        "      GBP_USD: 2.0\n"
        "instruments:\n  - EUR_USD\n"
        "granularities:\n  - H1\n"
        'ranges:\n  - from: "2024-01-01"\n    to: "2024-02-01"\n',
        encoding="utf-8",
    )
    result = _run(
        ["run", "cfg_spread.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path
    )
    assert result.returncode == 0
    run_dir = next((tmp_path / "reports" / "runs").iterdir())
    run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_json["trades"], "expected at least one trade to check spread cost on"
    for trade in run_json["trades"]:
        assert trade["spread_cost_pips"] == 0.0, (
            "per-algo spread_pips mapping without EUR_USD/default must fall back "
            "to 0, not the top-level spread_pips=5.0"
        )


# --- architect note (d): duplicate algorithm name is a config error (2) -


def test_duplicate_algorithm_name_exits_2_naming_both_sources(
    tmp_path: Path, algo_code: str
) -> None:
    algos = tmp_path / "algos"
    algos.mkdir()
    (algos / "dup_a.py").write_text(algo_code, encoding="utf-8")
    (algos / "dup_b.py").write_text(algo_code, encoding="utf-8")
    result = _run(["list-algos", "--algos-dir", "algos"], cwd=tmp_path)
    assert result.returncode == 2
    assert "duplicate" in result.stderr.lower()
    assert "dup_a.py" in result.stderr
    assert "dup_b.py" in result.stderr


# --- architect note (f): bad/unknown constructor parameter exits 2 before
# any run starts (re-derived against a referenced BROKEN file too) ------


def test_referencing_a_broken_algorithm_by_name_is_a_config_error_exit_2(
    tmp_path: Path,
) -> None:
    algos = tmp_path / "algos"
    algos.mkdir()
    (algos / "broken.py").write_text("this is not valid python $$$\n", encoding="utf-8")
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "name: broken_demo\n"
        "data:\n  source: synthetic\n  seed: 0\n"
        "algorithms:\n  - name: broken\n"
        "instruments:\n  - EUR_USD\n"
        "granularities:\n  - H1\n"
        'ranges:\n  - from: "2024-01-01"\n    to: "2024-02-01"\n',
        encoding="utf-8",
    )
    result = _run(["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path)
    assert result.returncode == 2
    assert not (tmp_path / "reports").exists()


# --- architect note (g): pips rounded to 6 decimals, breakeven on round(net,6)


def test_pip_values_in_run_json_are_rounded_to_6_decimals(
    tmp_path: Path, algos_dir: Path, config_path: Path
) -> None:
    result = _run(["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path)
    assert result.returncode == 0
    run_dir = next((tmp_path / "reports" / "runs").iterdir())
    run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    for trade in run_json["trades"]:
        for key in ("entry_price", "exit_price", "pips", "gross_pips", "net_pips"):
            value = trade[key]
            assert round(value, 6) == value, f"{key}={value!r} is not rounded to 6 decimals"


# --- architect note (k): signals must be finite, > 0 at entries, and the
# documented length/size ValueErrors fire (independent re-derivation of
# the "Common mistakes" section, not importing the developer's helpers) --


def test_wrong_length_signals_raises_value_error_naming_both_lengths() -> None:
    from fxbt.algorithm import compute_signals
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles

    candles = synthetic_candles(50, start="2024-01-01", granularity="H1", seed=0)

    class WrongLength:
        name = "wrong_length_tester"

        def signals(self, candles):
            long_entry = np.zeros(len(candles) - 1, dtype=bool)
            return Signals.from_masks(len(candles) - 1, long_entry=long_entry)

    with pytest.raises(ValueError, match=r"49.*50|does not match"):
        compute_signals(WrongLength(), candles)


def test_non_positive_size_at_entry_raises_value_error() -> None:
    from fxbt.algorithm import compute_signals
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles

    candles = synthetic_candles(50, start="2024-01-01", granularity="H1", seed=0)
    n = len(candles)

    class BadSize:
        name = "bad_size_tester"

        def signals(self, candles):
            long_entry = np.zeros(n, dtype=bool)
            long_entry[10] = True
            size = np.ones(n)
            size[10] = 0.0  # zero, not just negative
            return Signals.from_masks(n, long_entry=long_entry, size=size)

    with pytest.raises(ValueError):
        compute_signals(BadSize(), candles)


def test_non_finite_size_at_entry_raises_value_error() -> None:
    from fxbt.algorithm import compute_signals
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles

    candles = synthetic_candles(50, start="2024-01-01", granularity="H1", seed=0)
    n = len(candles)

    class NanSize:
        name = "nan_size_tester"

        def signals(self, candles):
            long_entry = np.zeros(n, dtype=bool)
            long_entry[10] = True
            size = np.ones(n)
            size[10] = np.nan
            return Signals.from_masks(n, long_entry=long_entry, size=size)

    with pytest.raises(ValueError):
        compute_signals(NanSize(), candles)


# --- mutant kill: a real lookahead violation, built independently -------


def test_assert_no_lookahead_catches_an_independent_lookahead_mutant(algo_code: str) -> None:
    """Separate mutant from the developer's `Cheater`: here the tutorial's
    own extracted algo_code is mutated in-place (roll avg_close forward),
    instead of writing an unrelated toy class, so this re-derives the
    exact §8 "lookahead" claim about `volume_breakout` itself."""
    from fxbt.synthetic import synthetic_candles
    from fxbt.testing import assert_no_lookahead

    mutated = algo_code.replace(
        "avg_close = sma(candles.close, self.window)",
        "avg_close = np.roll(sma(candles.close, self.window), -1)",
    )
    assert mutated != algo_code, "mutation did not match the tutorial's current source"

    namespace: dict = {}
    exec(compile(mutated, "<tutorial:algo:mutated>", "exec"), namespace)  # noqa: S102
    cls = namespace["VolumeBreakout"]

    candles = synthetic_candles(500, start="2024-01-01", granularity="H1", seed=0)
    with pytest.raises(AssertionError, match="lookahead"):
        assert_no_lookahead(cls(), candles)


def test_assert_no_lookahead_passes_on_the_real_tutorial_algorithm(algo_code: str) -> None:
    from fxbt.synthetic import synthetic_candles
    from fxbt.testing import assert_no_lookahead

    namespace: dict = {}
    exec(compile(algo_code, "<tutorial:algo>", "exec"), namespace)  # noqa: S102
    cls = namespace["VolumeBreakout"]
    candles = synthetic_candles(500, start="2024-01-01", granularity="H1", seed=0)
    assert_no_lookahead(cls(), candles)  # must not raise
