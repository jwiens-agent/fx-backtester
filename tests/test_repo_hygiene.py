"""Repo hygiene checks (docs/PLAN.md §4): no real token ever committed.

- `.env` is git-ignored.
- No tracked file is named `.env`.
- No tracked file contains a 65-character OANDA-token-shaped string
  (`[0-9a-f]{32}-[0-9a-f]{32}`).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

TOKEN_PATTERN = re.compile(r"[0-9a-f]{32}-[0-9a-f]{32}")


def _repo_root() -> Path:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(result.stdout.strip())


def _tracked_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"],
        capture_output=True,
        text=True,
        check=True,
        cwd=repo_root,
    )
    return [line for line in result.stdout.splitlines() if line]


def _find_token_shaped_strings(paths: list[Path]) -> list[str]:
    """Return the subset of `paths` (as strings) whose text content matches
    the OANDA-token shape `[0-9a-f]{32}-[0-9a-f]{32}`."""
    offenders = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            text = path.read_text(errors="ignore")
        except (UnicodeDecodeError, OSError):
            continue
        if TOKEN_PATTERN.search(text):
            offenders.append(str(path))
    return offenders


def test_env_file_is_gitignored() -> None:
    repo_root = _repo_root()
    result = subprocess.run(
        ["git", "check-ignore", ".env"],
        capture_output=True,
        text=True,
        cwd=repo_root,
        check=False,
    )
    assert result.returncode == 0, ".env must be listed in .gitignore"


def test_no_tracked_file_named_env() -> None:
    repo_root = _repo_root()
    tracked = _tracked_files(repo_root)
    offenders = [f for f in tracked if Path(f).name == ".env"]
    assert offenders == [], f"tracked .env file(s) found: {offenders}"


def test_no_tracked_file_contains_token_shaped_string() -> None:
    repo_root = _repo_root()
    tracked = _tracked_files(repo_root)
    paths = [repo_root / rel_path for rel_path in tracked]
    offenders = _find_token_shaped_strings(paths)
    assert offenders == [], f"token-shaped string found in: {offenders}"


def test_token_scan_helper_flags_a_token_shaped_string(tmp_path: Path) -> None:
    """Positive control: the detector must actually fire on a token-shaped
    string. Built at runtime so no token-shaped literal is ever committed
    to this repo (which would itself trip the repo-wide scan above)."""
    token = "a" * 32 + "-" + "b" * 32
    offending_file = tmp_path / "leaked.txt"
    offending_file.write_text(f"OANDA_TOKEN={token}\n")

    offenders = _find_token_shaped_strings([offending_file])

    assert offenders == [str(offending_file)]


def test_token_scan_helper_does_not_flag_the_canary(tmp_path: Path) -> None:
    """Negative control: the documented test canary must never be flagged,
    so tests that legitimately reference it are not false positives."""
    canary = "fxbt-test-CANARY-0123456789abcdef"
    canary_file = tmp_path / "uses_canary.txt"
    canary_file.write_text(f"token = {canary!r}\n")

    offenders = _find_token_shaped_strings([canary_file])

    assert offenders == []


def test_token_scan_helper_does_not_flag_a_near_miss(tmp_path: Path) -> None:
    """A 31-character half (one short of the real shape) must not match."""
    near_miss = "a" * 31 + "-" + "b" * 32
    near_miss_file = tmp_path / "near_miss.txt"
    near_miss_file.write_text(near_miss)

    offenders = _find_token_shaped_strings([near_miss_file])

    assert offenders == []
