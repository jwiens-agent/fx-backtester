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
import shlex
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


def _console_blocks(text: str) -> list[str]:
    """All fenced ```console ... ``` blocks in the tutorial, in order."""
    return re.findall(r"```console\n(.*?)```", text, re.DOTALL)


def _find_documented_command(blocks: list[str], needle: str) -> tuple[list[str], str | None]:
    """Find the first `$ fxbt ...` line containing `needle` in any console
    block (R4: the command is extracted from the doc, never hand-copied),
    and return its argv (without the leading "fxbt") plus the line right
    after it in that block -- the documented output/stderr line -- or
    `None` if the following line is itself another `$ ...` command (i.e.
    there was no single-line captured output, as for a success case whose
    output is a multi-line table).
    """
    for block in blocks:
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("$ fxbt") and needle in line:
                argv = shlex.split(line[2:])
                assert argv[0] == "fxbt", argv
                next_line = lines[i + 1] if i + 1 < len(lines) else None
                if next_line is not None and next_line.startswith("$"):
                    next_line = None
                return argv[1:], next_line
    raise AssertionError(
        f"docs/TUTORIAL.md: no documented '$ fxbt ...' command containing "
        f"{needle!r} found in any ```console block"
    )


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


# --- R1/R4: §5's run then §8's unknown-param command, in document order,
# in ONE tmp_path -- the architect's F1 finding was exactly that §8's
# command (as originally written) stopped working once §5 had already
# created `reports/`. This test extracts both commands straight out of
# docs/TUTORIAL.md (never hand-copied), so a doc edit that reintroduces
# the same `--out` collision, or changes the documented stderr line to
# something the real CLI does not produce, fails this test. ------------


def test_section5_then_section8_commands_run_in_document_order(tmp_path: Path) -> None:
    """R4 regression test: §5's `fxbt run cfg.yaml ... --out reports` must
    still be followed by a working §8 unknown-parameter example when both
    are run in one directory, in the order the tutorial presents them."""
    text = _tutorial_text()
    algo_code = _extract_block(text, "algo")
    config_code = _extract_block(text, "config")

    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "volume_breakout.py").write_text(algo_code, encoding="utf-8")
    (tmp_path / "cfg.yaml").write_text(config_code, encoding="utf-8")

    blocks = _console_blocks(text)

    # §5: `fxbt run cfg.yaml --algos-dir algos --out reports` (the command
    # that creates and populates `reports/`).
    run5_argv, _ = _find_documented_command(blocks, "cfg.yaml")
    run5 = _run_fxbt(run5_argv, cwd=tmp_path)
    assert run5.returncode == 0, (run5.stdout, run5.stderr)
    assert (tmp_path / "reports").is_dir()

    # §8: the unknown-parameter command, run right after, in the same dir.
    run8_argv, documented_stderr = _find_documented_command(blocks, "not_a_param")
    assert documented_stderr is not None, (
        "docs/TUTORIAL.md: expected a one-line documented stderr right "
        "after the §8 unknown-parameter command"
    )
    run8 = _run_fxbt(run8_argv, cwd=tmp_path)
    assert run8.returncode == 2, (run8.stdout, run8.stderr)
    assert run8.stderr.strip() == documented_stderr.strip()
    assert "algorithms[0].params.not_a_param" in run8.stderr
    # The whole point of R1: this must be the *parameter* error, not the
    # "--out already exists" error that §8's command used to hit here.
    assert "already exists" not in run8.stderr
    out_dir_name = run8_argv[run8_argv.index("--out") + 1]
    assert out_dir_name != "reports", (
        "§8's documented --out must not collide with §5's reports/ "
        "directory when both commands run in document order"
    )
    assert not (tmp_path / out_dir_name).exists()


def test_rerun_into_existing_nonempty_out_without_overwrite_exits_2(
    tmp_path: Path, algos_dir: Path, config_path: Path
) -> None:
    """The sentence added to §5/§8 about re-running into a non-empty
    `--out`: a second `fxbt run` into the same populated directory, with
    no `--overwrite`, exits 2 and names the directory."""
    first = _run_fxbt(["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path)
    assert first.returncode == 0, (first.stdout, first.stderr)

    second = _run_fxbt(
        ["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path
    )
    assert second.returncode == 2
    assert "reports" in second.stderr
    assert "already exists" in second.stderr
    assert "--overwrite" in second.stderr


# --- R2: the two §8 error-message examples, verified against the real
# `Signals`/`Signals.from_masks` API, and against `fxbt run`'s exit code
# for each (per-run status="error", exit 1 -- not a config error). ------


def test_doc_wrong_length_from_masks_message_matches_real_error() -> None:
    """§8 "Wrong length": `Signals.from_masks` on a too-short mask."""
    import numpy as np

    from fxbt.signals import Signals

    assert (
        "long_entry: length N does not match n=M" in _tutorial_text()
    ), "docs/TUTORIAL.md: the documented long_entry length-mismatch message appears to have drifted"
    with pytest.raises(ValueError, match=r"long_entry: length \d+ does not match n=\d+"):
        Signals.from_masks(10, long_entry=np.zeros(9, dtype=bool))


def test_doc_wrong_length_compute_signals_message_matches_real_error() -> None:
    """§8 "Wrong length", second case: a self-consistent but too-short
    `Signals` caught one level up, by `fxbt.algorithm.compute_signals`."""
    from fxbt.algorithm import compute_signals
    from fxbt.signals import Signals
    from fxbt.synthetic import synthetic_candles

    assert (
        "signals length N\ndoes not match candles length M" in _tutorial_text()
    ), "docs/TUTORIAL.md: compute_signals length-mismatch message appears to have drifted"

    class TooShort:
        name = "too_short"

        def signals(self, candles):
            n = len(candles) - 1
            return Signals.from_masks(n, long_entry=None)

    candles = synthetic_candles(50, start="2024-01-01", granularity="H1", seed=0)
    with pytest.raises(ValueError, match=r"signals length \d+ does not match candles length \d+"):
        compute_signals(TooShort(), candles)


def test_doc_size_le_zero_message_matches_real_error() -> None:
    """§8 "Sizes ≤ 0 ... at an entry"."""
    import numpy as np

    from fxbt.signals import Signals

    assert (
        "size: value <= 0 at index N where an\nentry is set" in _tutorial_text()
    ), "docs/TUTORIAL.md: the documented size<=0 message appears to have drifted"
    action = np.array([Signals.LONG] + [Signals.NONE] * 9, dtype=np.int8)
    size = np.array([0.0] + [1.0] * 9)
    with pytest.raises(ValueError, match=r"size: value <= 0 at index \d+ where an entry is set"):
        Signals(action, size=size)


def test_wrong_length_and_size_errors_are_a_per_run_error_exit_1_under_fxbt_run(
    tmp_path: Path,
) -> None:
    """R2: under `fxbt run`, a Signals validation failure is a per-run
    `status="error"` (exit 1), not a config error (exit 2)."""
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "bad_size.py").write_text(
        "from __future__ import annotations\n"
        "import numpy as np\n"
        "from fxbt.signals import Signals\n\n\n"
        "class BadSize:\n"
        '    name = "bad_size"\n\n'
        "    def signals(self, candles):\n"
        "        n = len(candles)\n"
        "        long_entry = np.zeros(n, dtype=bool)\n"
        "        long_entry[5] = True\n"
        "        size = np.ones(n, dtype=np.float64)\n"
        "        size[5] = 0.0\n"
        "        return Signals.from_masks(n, long_entry=long_entry, size=size)\n",
        encoding="utf-8",
    )
    config = tmp_path / "cfg_bad_size.yaml"
    config.write_text(
        "name: bad_size_demo\n"
        "data:\n  source: synthetic\n  seed: 0\n"
        "algorithms:\n  - name: bad_size\n"
        "instruments:\n  - EUR_USD\n"
        "granularities:\n  - H1\n"
        'ranges:\n  - from: "2024-01-01"\n    to: "2024-02-01"\n',
        encoding="utf-8",
    )
    result = _run_fxbt(
        ["run", "cfg_bad_size.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path
    )
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert "error" in result.stdout
    assert "value <= 0 at index 5" in result.stdout


# --- R4: the §4/§5 documented output lines are compared against the real
# CLI, closing the "cannot silently drift" claim's previous gap (F7). ---


def test_section4_params_row_matches_doc(tmp_path: Path, algos_dir: Path) -> None:
    text = _tutorial_text()
    block = next(b for b in _console_blocks(text) if "list-algos" in b)
    doc_row = next(line for line in block.splitlines() if line.startswith("volume_breakout"))

    result = _run_fxbt(["list-algos", "--algos-dir", "algos"], cwd=tmp_path)
    real_row = next(
        line for line in result.stdout.splitlines() if line.startswith("volume_breakout")
    )

    assert re.sub(r"\s+", " ", doc_row).strip() == re.sub(r"\s+", " ", real_row).strip()


def test_section5_stats_row_matches_doc(tmp_path: Path, algos_dir: Path, config_path: Path) -> None:
    text = _tutorial_text()
    block = next(b for b in _console_blocks(text) if "cfg.yaml" in b)
    doc_row = next(line for line in block.splitlines() if line.startswith("000-volume_breakout"))

    result = _run_fxbt(
        ["run", "cfg.yaml", "--algos-dir", "algos", "--out", "reports"], cwd=tmp_path
    )
    real_row = next(
        line for line in result.stdout.splitlines() if line.startswith("000-volume_breakout")
    )

    assert re.sub(r"\s+", " ", doc_row).strip() == re.sub(r"\s+", " ", real_row).strip()
