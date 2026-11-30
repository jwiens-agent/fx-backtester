"""`fxbt fetch`: download candles into the local cache (docs/PLAN.md §3.11, T12).

This module owns its own argument parsing and its own `-h`/`--help`
(see `fxbt.cli`'s module docstring: `add_help=False` on the root
subparser exists exactly so this module's own parser handles help).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import Sequence
from typing import Any

import numpy as np

from fxbt.instruments import validate_instrument_name
from fxbt.oanda.client import (
    LiveHostRefused,
    OandaClient,
    OandaError,
    UnsupportedHost,
    resolve_base_url,
)
from fxbt.oanda.fetcher import FetchResult, PaginationError, fetch
from fxbt.oanda.secrets import MissingToken, load_account_id, load_token
from fxbt.timeutil import granularity_seconds, parse_utc, to_iso

#: docs/PLAN.md §3.7: the cache lives here unless overridden.
DEFAULT_CACHE_DIR = "./.fxbt/cache"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fxbt fetch", description="Download OANDA candles into the local cache."
    )
    parser.add_argument(
        "--config",
        metavar="FILE",
        help="Fetch every OANDA dataset in this run config. Not yet implemented (see T14).",
    )
    parser.add_argument(
        "-i",
        "--instrument",
        dest="instruments",
        action="append",
        metavar="INSTR",
        help="Instrument to fetch, e.g. EUR_USD. Repeatable.",
    )
    parser.add_argument(
        "-g",
        "--granularity",
        dest="granularities",
        action="append",
        metavar="GRAN",
        help="Granularity to fetch, e.g. H1. Repeatable.",
    )
    parser.add_argument(
        "--from", dest="date_from", metavar="DATE", help="Start date/time (UTC), e.g. 2024-01-01."
    )
    parser.add_argument(
        "--to", dest="date_to", metavar="DATE", help="End date/time (UTC); defaults to now."
    )
    parser.add_argument(
        "--cache-dir",
        dest="cache_dir",
        metavar="DIR",
        help=f"Cache directory (default: {DEFAULT_CACHE_DIR}, or $FXBT_CACHE_DIR).",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose (DEBUG) logging on stderr."
    )
    return parser


def _format_summary(result: FetchResult) -> str:
    if result.covered:
        covered = ", ".join(f"[{to_iso(s)}, {to_iso(e)})" for s, e in result.covered)
    else:
        covered = "(already covered; 0 requests made)"
    return (
        f"{result.instrument} {result.granularity}: {result.pages} page(s), "
        f"{result.new_candles} new candle(s), covered {covered}"
    )


def main(argv: Sequence[str] | None = None, *, transport: Any | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )

    if args.config:
        if args.instruments or args.granularities or args.date_from or args.date_to:
            parser.error("--config cannot be combined with -i/-g/--from/--to")
        print(
            "fxbt fetch: --config is not implemented yet; use -i/-g/--from[/--to] instead",
            file=sys.stderr,
        )
        return 2

    if not args.instruments or not args.granularities or not args.date_from:
        parser.error(
            "either --config, or at least one -i/--instrument, at least one "
            "-g/--granularity, and --from are required"
        )

    try:
        start = parse_utc(args.date_from)
    except (TypeError, ValueError) as exc:
        print(f"fxbt fetch: invalid --from {args.date_from!r}: {exc}", file=sys.stderr)
        return 2

    end = None
    if args.date_to is not None:
        try:
            end = parse_utc(args.date_to)
        except (TypeError, ValueError) as exc:
            print(f"fxbt fetch: invalid --to {args.date_to!r}: {exc}", file=sys.stderr)
            return 2

    # B1 (§3.11): a usage error, not a traceback: --to before --from, or a
    # --from in the future, is caught here, before the client/token are
    # built and before any request is made.
    now = np.datetime64(int(time.time()), "s")
    effective_end = min(end, now) if end is not None else now
    if start >= effective_end:
        print("fxbt fetch: --from must be before --to and not in the future", file=sys.stderr)
        return 2

    for instrument in args.instruments:
        try:
            validate_instrument_name(instrument)
        except ValueError as exc:
            print(f"fxbt fetch: {exc}", file=sys.stderr)
            return 2
    for granularity in args.granularities:
        try:
            granularity_seconds(granularity)
        except ValueError as exc:
            print(f"fxbt fetch: {exc}", file=sys.stderr)
            return 2

    try:
        token = load_token()
    except MissingToken as exc:
        print(f"fxbt fetch: {exc}", file=sys.stderr)
        return 2

    try:
        base_url = resolve_base_url(None)
    except (LiveHostRefused, UnsupportedHost) as exc:
        print(f"fxbt fetch: {exc}", file=sys.stderr)
        return 2

    cache_dir = args.cache_dir or os.environ.get("FXBT_CACHE_DIR") or DEFAULT_CACHE_DIR
    account_id = load_account_id()

    client = OandaClient(token, base_url=base_url, transport=transport)
    exit_code = 0
    try:
        for instrument in args.instruments:
            for granularity in args.granularities:
                try:
                    result = fetch(
                        instrument,
                        granularity,
                        start,
                        end,
                        cache_dir=cache_dir,
                        client=client,
                        account_id=account_id,
                    )
                except (OandaError, PaginationError) as exc:
                    print(f"fxbt fetch: {instrument} {granularity}: {exc}", file=sys.stderr)
                    exit_code = 1
                    continue
                print(_format_summary(result))
    finally:
        client.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
