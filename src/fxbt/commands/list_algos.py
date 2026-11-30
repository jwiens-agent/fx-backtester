"""`fxbt list-algos`: list built-in and user algorithms (docs/PLAN.md §3.11, T13).

This module owns its own argument parsing and its own `-h`/`--help`
(see `fxbt.cli`'s module docstring: `add_help=False` on the root
subparser exists exactly so this module's own parser handles help).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from fxbt.discovery import AlgoInfo, DiscoveryError, discover

#: docs/PLAN.md §3.10: the user algorithms folder, unless overridden.
DEFAULT_ALGOS_DIR = "algos"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fxbt list-algos", description="List available algorithms."
    )
    parser.add_argument(
        "--algos-dir",
        dest="algos_dir",
        metavar="DIR",
        default=DEFAULT_ALGOS_DIR,
        help=f"User algorithms directory (default: {DEFAULT_ALGOS_DIR}).",
    )
    return parser


def _format_params(params: dict[str, object]) -> str:
    if not params:
        return "-"
    return ", ".join(f"{name}={value}" for name, value in params.items())


def _format_table(rows: list[tuple[str, str, str, str]]) -> str:
    headers = ("NAME", "SOURCE", "PARAMS", "DOC")
    all_rows = [headers, *rows]
    widths = [max(len(row[col]) for row in all_rows) for col in range(len(headers))]
    lines = []
    for row in all_rows:
        padded = [cell.ljust(width) for cell, width in zip(row, widths, strict=True)]
        lines.append("  ".join(padded).rstrip())
    return "\n".join(lines)


def _rows_from_registry(registry: dict[str, AlgoInfo]) -> list[tuple[str, str, str, str]]:
    return [
        (info.name, info.source, _format_params(info.params), info.doc)
        for info in (registry[name] for name in sorted(registry))
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    algos_path = Path(args.algos_dir)
    if algos_path.exists() and not algos_path.is_dir():
        print(
            f"fxbt list-algos: --algos-dir {args.algos_dir!r} is not a directory",
            file=sys.stderr,
        )
        return 2

    try:
        registry = discover(args.algos_dir)
    except DiscoveryError as exc:
        print(f"fxbt list-algos: {exc}", file=sys.stderr)
        return 2

    print(_format_table(_rows_from_registry(registry)))

    exit_code = 0
    for error in registry.errors:
        print(f"fxbt list-algos: {error.path}: {error.message}", file=sys.stderr)
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
