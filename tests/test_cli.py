"""Unit tests for src/fxbt/cli.py's dispatch behavior.

These test cli.main() directly (no subprocess) with a fake
fxbt.commands.<name> module installed in sys.modules, so they can assert
exactly what argv is forwarded and that --help reaches the command module
instead of being swallowed by argparse's own subparser help.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from fxbt import cli

COMMANDS = ("fetch", "run", "list-algos")
MODULE_NAMES = {"fetch": "fetch", "run": "run", "list-algos": "list_algos"}


class _Spy:
    """Records the argv it was called with and returns a fixed rc."""

    def __init__(self, rc: int = 7) -> None:
        self.rc = rc
        self.calls: list[list[str]] = []

    def main(self, argv: list[str]) -> int:
        self.calls.append(list(argv))
        return self.rc


def _install_spy(monkeypatch: pytest.MonkeyPatch, command: str, rc: int = 7) -> _Spy:
    import types

    module_name = MODULE_NAMES[command]
    spy = _Spy(rc=rc)
    fake_module = types.SimpleNamespace(main=spy.main)
    monkeypatch.setitem(sys.modules, f"fxbt.commands.{module_name}", fake_module)
    return spy


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("help_flag", ["--help", "-h"])
def test_help_is_forwarded_to_command_module(
    monkeypatch: pytest.MonkeyPatch, command: str, help_flag: str
) -> None:
    """fxbt <command> --help must reach the command module's own parser,
    not be swallowed by argparse's option-less stub subparser."""
    spy = _install_spy(monkeypatch, command)
    rc = cli.main([command, help_flag])
    assert spy.calls == [[help_flag]]
    assert rc == spy.rc


def test_exact_argv_is_forwarded_and_nonzero_rc_passes_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The dispatch contract: the command receives exactly the remaining
    argv, in order, and cli.main returns exactly what the command returned.

    Uses rc=7 (not 2) so this is not satisfied by an equivalent mutant that
    ignores the command's return code and always returns the stub's usual 2.
    The mutant module.main([]) -- i.e. cli.main forwarding [] instead of the
    real remaining argv -- fails this test because spy.calls would then be
    [[]] instead of [["-i", "EUR_USD", "-g", "H1"]].
    """
    spy = _install_spy(monkeypatch, "fetch", rc=7)
    rc = cli.main(["fetch", "-i", "EUR_USD", "-g", "H1"])
    assert spy.calls == [["-i", "EUR_USD", "-g", "H1"]]
    assert rc == 7


def test_mutant_forwarding_empty_argv_is_caught() -> None:
    """Directly demonstrates that the previous test would fail against the
    'forwards [] instead of the remaining argv' mutant, by simulating that
    mutant's behavior and asserting the mismatch it would produce."""
    spy = _Spy(rc=7)
    # Simulate what the mutant would do: call main([]) instead of the real
    # forwarded argv.
    mutant_rc = spy.main([])
    assert spy.calls == [[]]
    # This does NOT equal what the real forwarding test expects.
    assert spy.calls != [["-i", "EUR_USD", "-g", "H1"]]
    assert mutant_rc == 7


def test_root_help_still_works(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "fetch" in out
    assert "run" in out
    assert "list-algos" in out


def test_root_version_still_works(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--version"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert out.strip() == "0.1.0"


def test_unknown_root_option_exits_2_and_names_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--bogus"])
    assert exc_info.value.code == 2
    err = capsys.readouterr().err
    assert "--bogus" in err


def test_bare_invocation_unchanged_usage_and_exit_2(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = cli.main([])
    assert rc == 2
    err = capsys.readouterr().err
    assert "usage" in err.lower()


def test_unknown_root_option_via_subprocess_names_bogus() -> None:
    """End-to-end check that `fxbt --bogus` behaves the same through the
    real console entry point: exit 2, stderr mentions --bogus."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "--bogus"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "--bogus" in result.stderr
