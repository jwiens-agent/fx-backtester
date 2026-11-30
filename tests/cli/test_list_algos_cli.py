"""Tests for fxbt.commands.list_algos / the `fxbt list-algos` CLI
(docs/PLAN.md §3.11, T13)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from fxbt.commands import list_algos


def _write(tmp_path, name: str, content: str):
    path = tmp_path / "algos" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def test_lists_sma_cross_with_defaults_and_doc(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    rc = list_algos.main([])
    assert rc == 0
    out = capsys.readouterr().out
    assert "sma_cross" in out
    assert "builtin" in out
    assert "fast=10" in out
    assert "slow=30" in out


def test_header_row_is_present(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    rc = list_algos.main([])
    assert rc == 0
    out = capsys.readouterr().out
    first_line = out.splitlines()[0]
    assert "NAME" in first_line
    assert "SOURCE" in first_line
    assert "PARAMS" in first_line
    assert "DOC" in first_line


def test_missing_algos_dir_is_fine_default_builtins_only(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    rc = list_algos.main([])
    assert rc == 0
    out = capsys.readouterr().out
    assert "sma_cross" in out


def test_user_algo_appears_with_custom_algos_dir(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write(
        tmp_path,
        "my_algo.py",
        "class MyAlgo:\n    def signals(self, candles): pass\n",
    )
    rc = list_algos.main(["--algos-dir", str(tmp_path / "algos")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "my_algo" in out
    assert str(path) in out


def test_syntax_error_in_user_file_exits_1_and_reports_path_others_still_list(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_path = _write(tmp_path, "broken.py", "def broken(\n")
    rc = list_algos.main(["--algos-dir", str(tmp_path / "algos")])
    assert rc == 1
    captured = capsys.readouterr()
    assert "sma_cross" in captured.out
    assert str(bad_path) in captured.err


def test_duplicate_name_exits_2_and_names_both_sources(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write(
        tmp_path,
        "dup.py",
        "class Dup:\n    name = 'sma_cross'\n    def signals(self, c): pass\n",
    )
    rc = list_algos.main(["--algos-dir", str(tmp_path / "algos")])
    assert rc == 2
    err = capsys.readouterr().err
    assert "sma_cross" in err
    assert "builtin" in err
    assert str(path) in err


def test_algos_dir_pointing_at_a_file_is_a_usage_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    not_a_dir = tmp_path / "not_a_dir.txt"
    not_a_dir.write_text("hello")
    rc = list_algos.main(["--algos-dir", str(not_a_dir)])
    assert rc == 2
    err = capsys.readouterr().err
    assert str(not_a_dir) in err


def test_private_file_is_skipped_in_output(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(
        tmp_path,
        "_hidden.py",
        "class ShouldNotAppear:\n    def signals(self, c): pass\n",
    )
    rc = list_algos.main(["--algos-dir", str(tmp_path / "algos")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "ShouldNotAppear" not in out
    assert "should_not_appear" not in out


def test_help_flag_exits_0_and_mentions_algos_dir(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as excinfo:
        list_algos.main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--algos-dir" in out


def test_unknown_flag_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as excinfo:
        list_algos.main(["--bogus"])
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------------
# Real CLI entry point dispatch (cli.py routes "list-algos" here)
# ---------------------------------------------------------------------------


def test_list_algos_via_the_real_cli_entry_point(tmp_path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "sma_cross" in result.stdout


def test_list_algos_help_via_the_real_cli_entry_point_reaches_subcommand(tmp_path) -> None:
    """The root cli.py dispatches with add_help=False specifically so
    `fxbt list-algos --help` reaches this module's own parser instead of
    being swallowed by argparse's option-less stub subparser."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos", "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "--algos-dir" in result.stdout
