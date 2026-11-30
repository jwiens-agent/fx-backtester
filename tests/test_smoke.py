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


def test_cli_fetch_not_implemented() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "fetch"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "not implemented yet" in result.stderr


def test_cli_run_not_implemented() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "not implemented yet" in result.stderr


def test_cli_list_algos_not_implemented() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "not implemented yet" in result.stderr
