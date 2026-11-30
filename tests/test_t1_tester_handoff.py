"""Independent tester verification for T1 (card t_9f3114e9), per
docs/tasks/t_9f3114e9/TEST_HANDOFF.md.

These are additive, test-only cases written by the tester lane. They do not
modify application code and exercise the exact behaviors the handoff
describes that are not already covered byte-for-byte by the developer's
own test modules (test_smoke.py, test_offline_guard.py,
test_repo_hygiene.py):

- `python -m fxbt --version` (handoff case 3)
- stub subcommands print to stderr only, with empty stdout, exit 2
  (handoff case 4 + edge case "must print to stderr, not stdout")
- no subcommand prints usage/help and exits 2 (handoff case 5)
- `.gitignore` contains every entry the plan requires (edge case)
- the console script `fxbt` (installed entry point) behaves the same as
  `python -m fxbt` (acceptance: "pip install -e works", console script)
"""

from __future__ import annotations

import shutil
import subprocess
import sys

import fxbt


def test_module_version_matches_dunder() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == fxbt.__version__ == "0.1.0"


def test_stub_commands_write_only_to_stderr_with_empty_stdout() -> None:
    # "fetch" is implemented as of T12 and "list-algos" as of T13, so
    # neither prints the stub message any more; "fetch" is still a
    # usage error (exit 2) with nothing on stdout when given no
    # arguments, which is the behavior this test actually checks.
    # "list-algos" takes no required arguments any more (it lists the
    # builtins), so it is checked separately in test_cli_list_algos.py
    # instead of belonging in this stub-command loop. "run" remains
    # stubbed.
    still_stubbed = ("run",)
    for subcommand in ("fetch", *still_stubbed):
        result = subprocess.run(
            [sys.executable, "-m", "fxbt", subcommand],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 2, subcommand
        assert result.stdout == "", f"{subcommand} must not write to stdout"
        if subcommand in still_stubbed:
            assert "not implemented yet" in result.stderr, subcommand


def test_no_subcommand_prints_usage_and_exits_2() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    # argparse help/usage text goes to stderr via print_help(sys.stderr).
    assert "usage" in result.stderr.lower()


def test_gitignore_covers_required_entries() -> None:
    import pathlib

    repo_root = pathlib.Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    gitignore = (repo_root / ".gitignore").read_text()
    required = {
        ".env",
        ".venv/",
        ".fxbt/",
        "reports/",
        "__pycache__/",
        "*.egg-info/",
        ".pytest_cache/",
        ".ruff_cache/",
    }
    lines = {line.strip() for line in gitignore.splitlines() if line.strip()}
    missing = required - lines
    assert not missing, f".gitignore is missing entries: {missing}"


def test_console_script_entry_point_matches_module_invocation() -> None:
    import pathlib

    # The console script is installed next to the interpreter running this
    # test (same venv/bin), regardless of whether that bin dir is on PATH.
    candidate = pathlib.Path(sys.executable).parent / "fxbt"
    fxbt_bin = str(candidate) if candidate.exists() else shutil.which("fxbt")
    assert fxbt_bin is not None, "the 'fxbt' console script must be installed"

    version_result = subprocess.run(
        [fxbt_bin, "--version"], capture_output=True, text=True, check=False
    )
    assert version_result.returncode == 0
    assert version_result.stdout.strip() == "0.1.0"

    fetch_result = subprocess.run([fxbt_bin, "fetch"], capture_output=True, text=True, check=False)
    assert fetch_result.returncode == 2
    assert fetch_result.stdout == ""
