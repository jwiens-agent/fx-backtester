"""`fxbt run`: run a backtest batch (docs/PLAN.md §3.11, T15).

This module owns its own argument parsing and its own `-h`/`--help`
(see `fxbt.cli`'s module docstring: `add_help=False` on the root
subparser exists exactly so this module's own parser handles help).

All the actual work -- discovery, planning, parent-side coverage
check/fetch, spawning the worker pool, and writing the summary files --
lives in `fxbt.batch.run_batch`; this module only parses arguments,
resolves the batch output directory, dispatches to `run_batch`, and
maps whatever it raises (or its `BatchResult.had_error`) onto one of
the three documented exit codes (§3.11): 0 success, 1 runtime failure,
2 usage/config/safety error.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fxbt.batch import CoverageError, run_batch
from fxbt.config import ConfigError, config_from_args, load_config
from fxbt.discovery import DiscoveryError
from fxbt.oanda.client import LiveHostRefused, OandaError, UnsupportedHost
from fxbt.oanda.fetcher import PaginationError
from fxbt.oanda.secrets import MissingToken

#: docs/PLAN.md §3.10 defaults, duplicated here only for the --help text;
#: the actual defaults live in fxbt.config.
_DEFAULT_OUT_DIR = "reports"

_FLAGS_FORM_ATTRS = (
    "algo",
    "param",
    "instrument",
    "granularity",
    "date_from",
    "date_to",
    "spread",
    "synthetic",
    "seed",
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fxbt run", description="Run a backtest batch.")
    parser.add_argument(
        "config_positional",
        nargs="?",
        metavar="CONFIG",
        default=None,
        help="Run config file (YAML or JSON), given positionally. See docs/PLAN.md §3.11.",
    )
    parser.add_argument(
        "--config", metavar="FILE", help="Run config file (YAML or JSON). See docs/PLAN.md §3.10."
    )
    parser.add_argument("--algo", metavar="NAME", help="Algorithm name (flags form).")
    parser.add_argument(
        "--param",
        action="append",
        metavar="KEY=VALUE",
        help="One algorithm parameter, parsed as a YAML scalar. Repeatable.",
    )
    parser.add_argument(
        "-i",
        "--instrument",
        dest="instrument",
        action="append",
        metavar="INSTR",
        help="Instrument to run, e.g. EUR_USD. Repeatable.",
    )
    parser.add_argument(
        "-g",
        "--granularity",
        dest="granularity",
        action="append",
        metavar="GRAN",
        help="Granularity to run, e.g. H1. Repeatable.",
    )
    parser.add_argument(
        "--from", dest="date_from", metavar="DATE", help="Start date/time (UTC) of the one range."
    )
    parser.add_argument("--to", dest="date_to", metavar="DATE", help="End date/time (UTC).")
    parser.add_argument("--spread", type=float, metavar="PIPS", help="Top-level spread_pips.")
    parser.add_argument(
        "--synthetic", action="store_true", help="Use deterministic synthetic data."
    )
    parser.add_argument("--seed", type=int, metavar="N", help="Synthetic data seed.")
    parser.add_argument("--name", metavar="NAME", help="Batch name (used in the output path).")
    parser.add_argument("--cache-dir", dest="cache_dir", metavar="DIR", help="Cache directory.")
    parser.add_argument(
        "--algos-dir", dest="algos_dir", metavar="DIR", help="User algorithms directory."
    )
    parser.add_argument(
        "--out",
        dest="out",
        metavar="DIR",
        help=f"Output base directory (default: {_DEFAULT_OUT_DIR}).",
    )
    parser.add_argument("--workers", type=int, metavar="N", help="Worker process count.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow writing into an existing, non-empty --out directory.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Never fetch; missing OANDA coverage is a usage error (exit 2).",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose (DEBUG) logging on stderr."
    )
    return parser


def _resolve_config_path(args: argparse.Namespace) -> str | None:
    """Resolve R2's positional `CONFIG` and `--config FILE` into one
    path, or raise if both were given."""
    if args.config_positional and args.config:
        raise ConfigError("cannot give CONFIG both positionally and as --config")
    return args.config_positional or args.config


def _build_config(args: argparse.Namespace) -> Any:
    config_path = _resolve_config_path(args)
    flags_given = any(getattr(args, name) for name in _FLAGS_FORM_ATTRS)
    if config_path and flags_given:
        raise ConfigError(
            "CONFIG/--config cannot be combined with --algo/--param/-i/-g/--from/--to/--spread/"
            "--synthetic/--seed"
        )
    if config_path and args.name is not None:
        # m7: --name is applied only in the flags form (config_from_args);
        # silently ignoring it with a config file would be surprising, so
        # treat it the same as any other flags-form option.
        raise ConfigError("CONFIG/--config cannot be combined with --name")
    if not config_path and not (
        args.algo and args.instrument and args.granularity and args.date_from
    ):
        raise ConfigError(
            "either CONFIG/--config, or --algo, -i/--instrument, -g/--granularity and --from "
            "are all required"
        )

    if config_path:
        config = load_config(config_path)
    else:
        ns = SimpleNamespace(
            algo=args.algo,
            param=args.param,
            instrument=args.instrument,
            granularity=args.granularity,
            from_=args.date_from,
            to=args.date_to,
            spread=args.spread,
            synthetic=args.synthetic,
            seed=args.seed,
            name=args.name,
        )
        config = config_from_args(ns)

    overrides: dict[str, Any] = {}
    if args.cache_dir is not None:
        overrides["cache_dir"] = args.cache_dir
    if args.algos_dir is not None:
        overrides["algos_dir"] = args.algos_dir
    if args.workers is not None:
        # m3: validate the CLI override the same way the file form does
        # (dataclasses.replace below bypasses RunConfig's own __post_init__
        # validation, so an unvalidated override would silently let
        # --workers 0/-3 through and run in-process).
        if args.workers < 1:
            raise ConfigError(f"workers: must be an int >= 1, got {args.workers}")
        overrides["workers"] = args.workers
    # R3: --out is NOT routed into config.out_dir -- it is the batch
    # directory itself, resolved directly in main() below.
    if overrides:
        config = dataclasses.replace(config, **overrides)
    return config


def _batch_dir(config: Any, *, now: datetime | None = None) -> Path:
    """§3.11: `<out_dir>/<UTC YYYYmmddTHHMMSSZ>-<name>` (or no `-<name>`
    suffix when the config has none)."""
    ts = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    dir_name = f"{ts}-{config.name}" if config.name else ts
    return Path(config.out_dir) / dir_name


def _format_summary_table(rows: Sequence[dict]) -> str:
    headers = ("RUN_ID", "STATUS", "TRADES", "TOTAL_PIPS", "ERROR")
    body_rows = []
    for row in rows:
        trades = "" if row["trades"] is None else str(row["trades"])
        total_pips = "" if row["total_pips"] is None else f"{row['total_pips']:.1f}"
        body_rows.append((row["run_id"], row["status"], trades, total_pips, row["error"]))
    all_rows = [headers, *body_rows]
    widths = [max(len(str(r[col])) for r in all_rows) for col in range(len(headers))]
    lines = []
    for r in all_rows:
        padded = [str(cell).ljust(width) for cell, width in zip(r, widths, strict=True)]
        lines.append("  ".join(padded).rstrip())
    return "\n".join(lines)


def _resolve_batch_dir(args: argparse.Namespace, config: Any) -> Path:
    """R3 (§3.11): `--out DIR` is the batch directory itself, used as
    given -- never a base that gets a timestamp appended, and never
    routed into `config.out_dir`. Without `--out`, fall back to the
    `<config.out_dir>/<UTC timestamp>-<name>` default (`_batch_dir`)."""
    if args.out is not None:
        return Path(args.out)
    return _batch_dir(config)


def main(argv: Sequence[str] | None = None, *, transport: Any | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )

    try:
        config = _build_config(args)
    except ConfigError as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2

    batch_dir = _resolve_batch_dir(args, config)
    # R3: the refusal check runs before discovery, fetch or any write --
    # this happens here, before run_batch is even called.
    if batch_dir.exists() and any(batch_dir.iterdir()) and not args.overwrite:
        print(
            f"fxbt run: output directory {batch_dir} already exists and is not empty "
            "(use --overwrite)",
            file=sys.stderr,
        )
        return 2

    try:
        result = run_batch(
            config,
            batch_dir,
            offline=args.offline,
            overwrite=args.overwrite,
            transport=transport,
        )
    except ConfigError as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2
    except DiscoveryError as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2
    except CoverageError as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2
    except MissingToken as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2
    except (LiveHostRefused, UnsupportedHost) as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 2
    except (OandaError, PaginationError) as exc:
        print(f"fxbt run: {exc}", file=sys.stderr)
        return 1

    for warning in result.warnings:
        print(f"fxbt run: {warning}", file=sys.stderr)

    print(str(result.batch_dir))
    if result.rows:
        print(_format_summary_table(result.rows))

    return 1 if result.had_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
