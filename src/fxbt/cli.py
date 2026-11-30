"""Root argparse CLI for fxbt.

This module is written once in T1 and not edited by later tasks (docs/PLAN.md
§2.2 hotspot rules). Each subcommand lives in its own fxbt.commands.<name>
module and is dispatched to from here.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from fxbt import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fxbt", description="Fast forex backtesting.")
    parser.add_argument("--version", action="version", version=__version__)

    subparsers = parser.add_subparsers(dest="command")

    fetch_parser = subparsers.add_parser("fetch", help="Download candles into the cache.")
    fetch_parser.set_defaults(_module="fetch")

    run_parser = subparsers.add_parser("run", help="Run a backtest batch.")
    run_parser.set_defaults(_module="run")

    list_algos_parser = subparsers.add_parser("list-algos", help="List available algorithms.")
    list_algos_parser.set_defaults(_module="list_algos")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args, extra = parser.parse_known_args(argv)

    module_name = getattr(args, "_module", None)
    if module_name is None:
        parser.print_help(sys.stderr)
        return 2

    import importlib

    module = importlib.import_module(f"fxbt.commands.{module_name}")
    return module.main(extra)


if __name__ == "__main__":
    raise SystemExit(main())
