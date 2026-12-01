"""T20 acceptance: README.md's synthetic quickstart works exactly as written.

Extracts the marked synthetic quickstart command block from README.md
(marked `<!-- readme:quickstart -->` / `<!-- /readme:quickstart -->`),
copies the real `examples/configs/` directory into a tmp dir, and runs the
documented `fxbt run examples/configs/synthetic_demo.yaml --out reports`
command through `subprocess` against the real installed CLI -- the same
way a reader following the README would. Entirely offline: the config
uses `data.source: synthetic`.

Also checks that both demo configs (`synthetic_demo.yaml`, `oanda_demo.yaml`)
load via `fxbt.load_config` and plan to exactly 12 runs each via
`fxbt.batch.plan` (docs/PLAN.md §8 T20 Build).
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_README_PATH = _REPO_ROOT / "README.md"
_EXAMPLES_CONFIGS_DIR = _REPO_ROOT / "examples" / "configs"
_EXPECTED_RUN_COUNT = 12


def _readme_text() -> str:
    return _README_PATH.read_text(encoding="utf-8")


def _extract_quickstart_block(text: str) -> str:
    """Extract the fenced ```console block between the readme:quickstart markers.

    Raises `AssertionError` (not a silent empty match) if the marker, its
    closing counterpart, or the fenced block between them is missing, so a
    README edit that drops the marked block fails this test loudly instead
    of silently skipping the check it exists to run.
    """
    pattern = re.compile(
        r"<!--\s*readme:quickstart\s*-->\s*"
        r"```[a-zA-Z0-9_+-]*\n(.*?)```\s*"
        r"<!--\s*/readme:quickstart\s*-->",
        re.DOTALL,
    )
    match = pattern.search(text)
    assert match is not None, (
        "README.md: could not find a fenced code block between "
        "<!-- readme:quickstart --> and <!-- /readme:quickstart --> markers"
    )
    block = match.group(1)
    assert block.strip(), "README.md: readme:quickstart block is empty"
    return block


def _extract_run_command(block: str) -> list[str]:
    """Pull the `$ fxbt ...` command (without the leading `fxbt`) out of the block."""
    for line in block.splitlines():
        if line.startswith("$ fxbt "):
            return line[len("$ fxbt ") :].split()
    raise AssertionError("README.md: readme:quickstart block has no '$ fxbt ...' command line")


def _extract_section1_commands(text: str) -> list[list[str]]:
    """Pull all three `$ fxbt run ...` commands out of README §1 ("Run all
    three example algorithms on synthetic data"), the ```console block that
    sits right before the <!-- readme:quickstart --> marker.

    Raises `AssertionError` if §1's heading, or any `$ fxbt ...` line in
    its block, cannot be found, so a README edit that drops or renames §1
    fails this test loudly rather than silently running zero commands.
    """
    heading = "### 1. Run all three example algorithms on synthetic data"
    marker = "<!-- readme:quickstart -->"
    start = text.find(heading)
    assert start != -1, f"README.md: could not find heading {heading!r}"
    end = text.find(marker, start)
    assert end != -1, "README.md: could not find <!-- readme:quickstart --> after §1"
    section1_text = text[start:end]

    block_match = re.search(r"```console\n(.*?)```", section1_text, re.DOTALL)
    assert block_match is not None, "README.md: §1 has no fenced ```console block"
    commands = [
        line[len("$ fxbt ") :].split()
        for line in block_match.group(1).splitlines()
        if line.startswith("$ fxbt ")
    ]
    assert (
        len(commands) == 3
    ), f"README.md: expected 3 '$ fxbt ...' commands in §1, found {len(commands)}"
    return commands


def _extract_expected_exit_code(block: str) -> int:
    match = re.search(r"exit code:\s*(\d+)", block)
    assert (
        match is not None
    ), "README.md: readme:quickstart block does not document an 'exit code: N' line"
    return int(match.group(1))


@pytest.fixture(scope="module")
def quickstart_block() -> str:
    return _extract_quickstart_block(_readme_text())


def test_quickstart_block_documents_a_zero_exit_code(quickstart_block: str) -> None:
    """Mutant guard: if the README ever claims a non-zero exit code here, say so."""
    assert _extract_expected_exit_code(quickstart_block) == 0


def test_quickstart_block_runs_the_demo_config(quickstart_block: str) -> None:
    assert "examples/configs/synthetic_demo.yaml" in quickstart_block
    assert "--out reports/synthetic_demo" in quickstart_block
    # R1: the marked quickstart's --out must not be the README §1 --out
    # (reports/sma_cross, reports/rsi_reversion, reports/donchian_atr) or
    # their shared parent "reports" bare -- see
    # test_quickstart_output_dir_does_not_collide_with_section1_dirs below.
    assert "--out reports\n" not in quickstart_block
    assert not quickstart_block.rstrip().endswith("--out reports")


def _run_fxbt(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "fxbt", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


@pytest.fixture
def repo_copy(tmp_path: Path) -> Path:
    """A tmp dir with the real examples/configs/ copied in, nothing else."""
    dest = tmp_path / "examples" / "configs"
    dest.mkdir(parents=True)
    for config_file in _EXAMPLES_CONFIGS_DIR.glob("*.yaml"):
        (dest / config_file.name).write_text(
            config_file.read_text(encoding="utf-8"), encoding="utf-8"
        )
    return tmp_path


def _extract_out_dir(argv: list[str]) -> str:
    """Pull the `--out <dir>` value out of the extracted argv (R1: the
    batch directory must be read from the doc, never hard-coded)."""
    assert "--out" in argv, argv
    return argv[argv.index("--out") + 1]


def test_readme_quickstart_command_produces_12_runs_and_summary_exit_0(
    repo_copy: Path, quickstart_block: str
) -> None:
    """The documented command, run verbatim: 12 run dirs, exit code 0, summary files."""
    argv = _extract_run_command(quickstart_block)
    expected_exit = _extract_expected_exit_code(quickstart_block)

    result = _run_fxbt(argv, cwd=repo_copy)
    assert result.returncode == expected_exit == 0, (result.stdout, result.stderr)

    batch_dir = repo_copy / _extract_out_dir(argv)
    assert batch_dir.is_dir()

    for name in ("batch.json", "summary.csv", "summary.json", "summary.html"):
        assert (batch_dir / name).exists(), f"missing {name}"

    run_dirs = sorted((batch_dir / "runs").iterdir())
    assert len(run_dirs) == _EXPECTED_RUN_COUNT, (
        f"expected {_EXPECTED_RUN_COUNT} run directories, found {len(run_dirs)}: "
        f"{[d.name for d in run_dirs]}"
    )

    for run_dir in run_dirs:
        for name in ("run.json", "trades.csv", "equity.csv", "report.html"):
            assert (run_dir / name).exists(), f"{run_dir.name} is missing {name}"
        run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        assert run_json["schema"] == "fxbt.run/1"
        assert run_json["meta"]["run_id"] == run_dir.name

    with (batch_dir / "summary.csv").open(encoding="utf-8") as fh:
        csv_rows = list(csv.DictReader(fh))
    assert len(csv_rows) == _EXPECTED_RUN_COUNT
    assert all(row["status"] == "ok" for row in csv_rows)

    summary_json = json.loads((batch_dir / "summary.json").read_text(encoding="utf-8"))
    assert len(summary_json["rows"]) == _EXPECTED_RUN_COUNT


def test_readme_quickstart_output_matches_doc_summary_table(
    repo_copy: Path, quickstart_block: str
) -> None:
    """Byte-for-byte (modulo whitespace) match of the summary table in the README."""
    argv = _extract_run_command(quickstart_block)
    result = _run_fxbt(argv, cwd=repo_copy)
    assert result.returncode == 0, (result.stdout, result.stderr)

    doc_rows = [
        line
        for line in quickstart_block.splitlines()
        if line and (line.startswith("0") or line.startswith("RUN_ID"))
    ]
    real_rows = [
        line
        for line in result.stdout.splitlines()
        if line and (line.startswith("0") or line.startswith("RUN_ID"))
    ]
    assert len(doc_rows) == _EXPECTED_RUN_COUNT + 1, doc_rows  # + header
    assert len(real_rows) == _EXPECTED_RUN_COUNT + 1, real_rows
    for doc_line, real_line in zip(doc_rows, real_rows, strict=True):
        assert re.sub(r"\s+", " ", doc_line).strip() == re.sub(r"\s+", " ", real_line).strip()


def test_quickstart_mutant_a_missing_marker_fails_loudly() -> None:
    """Mutant guard: if the marked block vanishes, extraction raises, not silently no-ops."""
    text_without_marker = _readme_text().replace("<!-- readme:quickstart -->", "")
    with pytest.raises(AssertionError, match="could not find a fenced code block"):
        _extract_quickstart_block(text_without_marker)


# --- R1: a doc-order regression test. README §1 writes into
# reports/sma_cross, reports/rsi_reversion and reports/donchian_atr; the
# marked quickstart, run right after in the same directory, must still
# succeed with its own --out. This is the same shape as T18's R1 --out
# collision, caught the same way: run both, in order, in one tmp dir. ----


def test_section1_then_quickstart_run_in_document_order(
    repo_copy: Path, quickstart_block: str
) -> None:
    """R1 regression test: run README §1's three `$ fxbt run ...` commands
    (each extracted from README.md, not hard-coded) and then the marked
    quickstart block's command, in that order, in one `repo_copy` dir --
    asserting exit code 0 for every single step.

    Mutant guard: this test is named REVERT_QUICKSTART_OUT_TO_REPORTS in
    `test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`
    below, which shows that reverting the quickstart's `--out` back to the
    bare `reports` directory (the pre-R1 bug) makes exactly this scenario
    fail with exit 2, not 0 -- because `reports/` is already populated by
    §1 at that point.
    """
    section1_commands = _extract_section1_commands(_readme_text())
    assert len(section1_commands) == 3

    for argv in section1_commands:
        result = _run_fxbt(argv, cwd=repo_copy)
        assert result.returncode == 0, (argv, result.stdout, result.stderr)

    quickstart_argv = _extract_run_command(quickstart_block)
    result = _run_fxbt(quickstart_argv, cwd=repo_copy)
    assert result.returncode == 0, (quickstart_argv, result.stdout, result.stderr)


def test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1(
    repo_copy: Path, quickstart_block: str
) -> None:
    """Mutant guard REVERT_QUICKSTART_OUT_TO_REPORTS: if the marked
    quickstart's `--out` is reverted from `reports/synthetic_demo` back to
    the bare `reports` (R1's original bug), running it right after
    README §1 (which already wrote `reports/sma_cross`, `reports/rsi_reversion`
    and `reports/donchian_atr`) must fail: `reports/` already exists and is
    not empty, so the batch exits 2, not the 0 the README claims. This is
    exactly the failure `test_section1_then_quickstart_run_in_document_order`
    above would have shown under that mutant.
    """
    section1_commands = _extract_section1_commands(_readme_text())
    for argv in section1_commands:
        result = _run_fxbt(argv, cwd=repo_copy)
        assert result.returncode == 0, (argv, result.stdout, result.stderr)

    quickstart_argv = _extract_run_command(quickstart_block)
    mutated_argv = list(quickstart_argv)
    out_index = mutated_argv.index("--out") + 1
    assert mutated_argv[out_index] == "reports/synthetic_demo"
    mutated_argv[out_index] = "reports"  # the mutant: undo R1's fix

    result = _run_fxbt(mutated_argv, cwd=repo_copy)
    assert result.returncode == 2, (mutated_argv, result.stdout, result.stderr)
    assert "already exists" in result.stderr


def test_quickstart_mutant_b_a_failing_run_is_caught(tmp_path: Path) -> None:
    """Mutant guard: an exit-code-ignoring test would pass even on real failure.

    Run the documented command with a bogus `--algo`-style corruption (here:
    point it at a config that does not exist) and confirm this test's own
    assertion style (`returncode == 0`) actually fails on a real error,
    rather than the run just being ignored.
    """
    result = _run_fxbt(
        ["run", "examples/configs/does_not_exist.yaml", "--out", "reports"], cwd=tmp_path
    )
    assert result.returncode != 0


@pytest.mark.parametrize(
    "config_name",
    ["synthetic_demo.yaml", "oanda_demo.yaml"],
)
def test_demo_config_loads_and_plans_to_12_runs(config_name: str) -> None:
    """docs/PLAN.md §8 T20 Build: both demo configs plan to exactly 12 runs.

    `oanda_demo.yaml` uses `data.source: oanda`, so this only exercises
    `load_config`/`plan` (pure config parsing and cartesian expansion) --
    it never touches the network or needs a token, exactly like
    `fxbt.batch.plan` for any other OANDA-source config.
    """
    from fxbt.batch import plan
    from fxbt.config import load_config
    from fxbt.discovery import discover

    config_path = _EXAMPLES_CONFIGS_DIR / config_name
    config = load_config(config_path)
    assert len(config.algorithms) == 3
    assert len(config.instruments) == 2
    assert len(config.granularities) == 2
    assert len(config.ranges) == 1

    registry = discover(None)  # built-ins only; no user algos dir needed
    specs = plan(config, registry)
    assert (
        len(specs) == _EXPECTED_RUN_COUNT
    ), f"{config_name}: expected {_EXPECTED_RUN_COUNT} planned runs, got {len(specs)}"
    # Every run_id must be unique (docs/PLAN.md §3.12).
    assert len({spec.run_id for spec in specs}) == _EXPECTED_RUN_COUNT


def test_synthetic_demo_config_is_actually_synthetic() -> None:
    from fxbt.config import load_config

    config = load_config(_EXAMPLES_CONFIGS_DIR / "synthetic_demo.yaml")
    assert config.data.source == "synthetic"


def test_oanda_demo_config_is_actually_oanda() -> None:
    from fxbt.config import load_config

    config = load_config(_EXAMPLES_CONFIGS_DIR / "oanda_demo.yaml")
    assert config.data.source == "oanda"
