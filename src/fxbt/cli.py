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

    # add_help=False: each subcommand's own module handles -h/--help itself
    # (architect decision D1, PR #3 comment 7273187732). Without this,
    # argparse's own option-less stub subparser would intercept --help/-h
    # and never call the command module at all.
    fetch_parser = subparsers.add_parser(
        "fetch", help="Download candles into the cache.", add_help=False
    )
    fetch_parser.set_defaults(_module="fetch")

    run_parser = subparsers.add_parser("run", help="Run a backtest batch.", add_help=False)
    run_parser.set_defaults(_module="run")

    list_algos_parser = subparsers.add_parser(
        "list-algos", help="List available algorithms.", add_help=False
    )
    list_algos_parser.set_defaults(_module="list_algos")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args, extra = parser.parse_known_args(argv)

    module_name = getattr(args, "_module", None)
    if module_name is None:
        if extra:
            parser.error(f"unrecognized arguments: {' '.join(extra)}")
        parser.print_help(sys.stderr)
        return 2

    import importlib

    module = importlib.import_module(f"fxbt.commands.{module_name}")
    return module.main(extra)


if __name__ == "__main__":
    raise SystemExit(main())
