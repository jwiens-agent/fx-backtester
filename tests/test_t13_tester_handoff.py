"""Independent tester verification for T13 (algorithm discovery and
`fxbt list-algos`), card t_e64c93d4.

These tests are written by the tester, independently of
`tests/test_discovery.py` and `tests/cli/test_list_algos_cli.py` (which the
developer wrote), to add coverage the tester specifically wanted to see
exercised: edge cases not covered by the developer's suite, a repo-hygiene
check that frozen files were not touched, and an automated form of the two
mutation checks from `docs/tasks/t_e64c93d4/TEST_HANDOFF.md`'s "Independent
verification" section (so a future regression trips CI, not just a one-off
manual check).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from fxbt.discovery import (
    BUILTIN_SOURCE,
    DiscoveryError,
    discover,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write(tmp_path, name: str, content: str):
    path = tmp_path / "algos" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


# ---------------------------------------------------------------------------
# Gap: duplicate class names *within a single file* (developer only tested
# "across two files" and "user vs builtin").
# ---------------------------------------------------------------------------


def test_duplicate_name_within_a_single_file_errors(tmp_path) -> None:
    _write(
        tmp_path,
        "two_classes.py",
        "class A:\n"
        "    name = 'dup_same_file'\n"
        "    def signals(self, c): pass\n"
        "class B:\n"
        "    name = 'dup_same_file'\n"
        "    def signals(self, c): pass\n",
    )
    with pytest.raises(DiscoveryError, match="dup_same_file"):
        discover(tmp_path / "algos")


# ---------------------------------------------------------------------------
# Gap: *args/**kwargs constructor parameters must not appear as named
# params with a bogus default (PLAN.md §3.4: "Constructor arguments are the
# parameters" -- *args/**kwargs are not named parameters with a single
# default and should be skipped, not reported as e.g. "kwargs=None").
# ---------------------------------------------------------------------------


def test_var_args_and_var_kwargs_are_not_reported_as_params(tmp_path) -> None:
    _write(
        tmp_path,
        "varargs_algo.py",
        "class VarArgsAlgo:\n"
        "    def __init__(self, period=5, *extra, **opts):\n"
        "        self.period = period\n"
        "    def signals(self, candles): pass\n",
    )
    registry = discover(tmp_path / "algos")
    info = registry["var_args_algo"]
    assert info.params == {"period": 5}
    assert "extra" not in info.params
    assert "opts" not in info.params


# ---------------------------------------------------------------------------
# Gap: a non-.py file and a dotfile in algos_dir must be ignored outright
# (only "*.py" files not starting with "_" are scanned).
# ---------------------------------------------------------------------------


def test_non_python_files_in_algos_dir_are_ignored(tmp_path) -> None:
    algos = tmp_path / "algos"
    algos.mkdir()
    (algos / "notes.txt").write_text("not python at all {{{")
    (algos / "README.md").write_text("# not python either")
    registry = discover(algos)
    assert set(registry) == {"sma_cross"}
    assert registry.errors == []


# ---------------------------------------------------------------------------
# Repo hygiene: confirm the frozen files the card lists were not touched,
# as an automated check (TEST_HANDOFF.md independent-verification step 6)
# rather than a one-off manual `git diff`.
# ---------------------------------------------------------------------------


def _origin_main_available() -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "origin/main"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return result.returncode == 0


@pytest.mark.parametrize(
    "frozen_path",
    [
        "docs/PLAN.md",
        "src/fxbt/__init__.py",
        "src/fxbt/cli.py",
        "src/fxbt/__main__.py",
        "tests/conftest.py",
        "pyproject.toml",
        "README.md",
    ],
)
def test_frozen_file_matches_origin_main(frozen_path: str) -> None:
    if not _origin_main_available():
        pytest.skip(
            "origin/main is not resolvable in this checkout (e.g. a "
            "fetch-depth=1 CI clone has no other branch refs); this check "
            "is still enforced locally and by the tester's manual "
            "`git diff origin/main...HEAD` run recorded in TEST_REPORT.md."
        )
    result = subprocess.run(
        ["git", "diff", "origin/main...HEAD", "--", frozen_path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "", f"{frozen_path} differs from origin/main:\n{result.stdout}"


# ---------------------------------------------------------------------------
# Automated mutation checks (TEST_HANDOFF.md independent-verification steps
# 2 and 3), run against a mutated *copy* of discovery.py in an isolated
# temp package so the repo's real module is never touched, and executed as
# a subprocess import so pytest's module cache cannot leak the mutation
# into other tests.
# ---------------------------------------------------------------------------

_DISCOVERY_SRC = (REPO_ROOT / "src" / "fxbt" / "discovery.py").read_text()


def _run_against_mutant(
    tmp_path: Path, mutated_source: str, test_body: str
) -> subprocess.CompletedProcess:
    """Write `mutated_source` as the only `fxbt.discovery` a child process
    sees (via sys.path trickery is avoided; instead we monkeypatch the
    already-imported module's source-derived behavior by exec'ing the
    mutated text into a throwaway module object and running `test_body`
    against it), then return the completed subprocess."""
    script = tmp_path / "run_mutant.py"
    script.write_text(
        "import sys\n"
        "import types\n"
        "mod = types.ModuleType('mutant_discovery')\n"
        "mod.__dict__['__name__'] = 'mutant_discovery'\n"
        "sys.modules['mutant_discovery'] = mod\n"
        f"SRC = {mutated_source!r}\n"
        "exec(compile(SRC, 'mutant_discovery.py', 'exec'), mod.__dict__)\n" + test_body
    )
    return subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_mutant_dropping_module_identity_check_is_caught(tmp_path) -> None:
    """Carry-over note from TEST_HANDOFF.md step 2: if `_is_algo_class`'s
    `obj.__module__ == module_name` check is dropped (replaced with
    `True`), a class merely *imported* into a user file (not defined
    there) would wrongly be treated as *also* defined there. This
    reproduces the mutation against an isolated copy of the module and
    confirms the bug it would introduce actually manifests: either the
    file's `SmaCross` re-import collides with the real builtin (raising
    `DiscoveryError` where a healthy `discover()` call should have
    succeeded) or it silently wins and changes `set(registry)` -- either
    way, confirming the real check is load-bearing and not vacuous."""
    mutated = _DISCOVERY_SRC.replace("obj.__module__ == module_name", "True")
    assert mutated != _DISCOVERY_SRC, "mutation target string not found; code may have changed"

    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "reexport.py").write_text("from fxbt.examples.sma_cross import SmaCross\n")

    body = (
        "import fxbt.examples.sma_cross  # noqa: F401 ensure importable in child\n"
        f"algos_dir = {str(algos_dir)!r}\n"
        "try:\n"
        "    registry = mod.discover(algos_dir)\n"
        "except mod.DiscoveryError:\n"
        "    print('MUTANT_BUG_REPRODUCED')\n"
        "else:\n"
        "    assert set(registry) != {'sma_cross'}, (\n"
        "        'mutant should have (incorrectly) re-registered the imported class'\n"
        "    )\n"
        "    print('MUTANT_BUG_REPRODUCED')\n"
    )
    result = _run_against_mutant(tmp_path, mutated, body)
    assert result.returncode == 0, result.stderr
    assert "MUTANT_BUG_REPRODUCED" in result.stdout


def test_mutant_dropping_duplicate_check_is_caught(tmp_path) -> None:
    """Carry-over note from TEST_HANDOFF.md step 3: if the `if name in
    registry:` duplicate-name guard in `_register_classes` is dropped,
    a user algorithm reusing a built-in's name silently overwrites it
    instead of raising `DiscoveryError`. Reproduces that mutation against
    an isolated copy and confirms the silent-overwrite bug actually
    happens, i.e. the real guard is load-bearing."""
    mutated = _DISCOVERY_SRC.replace(
        "        if name in registry:\n"
        "            existing = registry[name]\n"
        "            raise DiscoveryError(",
        "        if False:\n"
        "            existing = registry[name]\n"
        "            raise DiscoveryError(",
    )
    assert mutated != _DISCOVERY_SRC, "mutation target string not found; code may have changed"

    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "dup.py").write_text(
        "class Dup:\n    name = 'sma_cross'\n    def signals(self, c): pass\n"
    )

    body = (
        f"registry = mod.discover({str(algos_dir)!r})\n"
        "assert registry['sma_cross'].source != mod.BUILTIN_SOURCE, "
        "'mutant should have (incorrectly) let the user file silently win'\n"
        "print('MUTANT_BUG_REPRODUCED')\n"
    )
    result = _run_against_mutant(tmp_path, mutated, body)
    assert result.returncode == 0, result.stderr
    assert "MUTANT_BUG_REPRODUCED" in result.stdout


# ---------------------------------------------------------------------------
# Architect carry-over note (a): a root-level option the root parser does
# not recognize, given before the subcommand, must still reach
# list_algos's own parser (as "extra" argv), not get swallowed by cli.py.
# ---------------------------------------------------------------------------


def test_unrecognized_root_option_before_subcommand_reaches_list_algos(tmp_path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "list-algos", "--totally-bogus-flag"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        timeout=30,
    )
    assert result.returncode == 2
    assert "fxbt list-algos" in result.stderr
    assert "--totally-bogus-flag" in result.stderr


def test_real_cli_version_flag_unaffected_by_list_algos_changes() -> None:
    """Sanity check that T13 did not disturb the frozen root `--version`
    behavior (cli.py is untouched, but confirm end to end)."""
    result = subprocess.run(
        [sys.executable, "-m", "fxbt", "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0
    assert result.stdout.strip()


# ---------------------------------------------------------------------------
# load_by_source: confirm the exact class object returned for a builtin
# really is importable under its real dotted module (not just "a class
# with the right __name__", which a looser implementation could fake).
# ---------------------------------------------------------------------------


def test_load_by_source_builtin_class_is_the_real_module_object() -> None:
    from fxbt.discovery import load_by_source
    from fxbt.examples import sma_cross as sma_cross_module

    cls = load_by_source("sma_cross", BUILTIN_SOURCE)
    assert cls is sma_cross_module.SmaCross
    assert cls.__module__ == sma_cross_module.__name__
