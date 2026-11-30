"""Smoke tests: import, version, and the fxbt console script."""

from __future__ import annotations

import subprocess
import sys

import fxbt


def test_import_and_version() -> None:
    assert fxbt.__version__ == "0.1.0"


def test_cli_version_flag() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "0.1.0"


def test_cli_fetch_without_args_is_a_usage_error() -> None:
    """`fetch` is implemented as of T12; bare invocation is a usage error
    (exit 2), not the old "not implemented yet" stub message."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "fetch"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert result.stdout == ""


def test_cli_run_without_args_is_a_usage_error() -> None:
    """`run` is implemented as of T15; bare invocation is a usage error
    (exit 2), not the old "not implemented yet" stub message."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "not implemented" not in result.stderr


def test_cli_list_algos_runs_and_lists_sma_cross() -> None:
    # "list-algos" is implemented as of T13: it no longer prints the
    # stub message, exits 0 and lists the sma_cross builtin.
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "sma_cross" in result.stdout
