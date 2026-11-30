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
    offenders = []
    for rel_path in tracked:
        path = repo_root / rel_path
        if not path.is_file():
            continue
        try:
            text = path.read_text(errors="ignore")
        except (UnicodeDecodeError, OSError):
            continue
        if TOKEN_PATTERN.search(text):
            offenders.append(rel_path)
    assert offenders == [], f"token-shaped string found in: {offenders}"
