#!/usr/bin/env python3
"""Owner smoke test: exercise the real OANDA demo path end to end (docs/PLAN.md §8 T19, AC11).

This script is **never run in CI**. It talks to the real OANDA demo
(fxpractice) API using the owner's own `OANDA_API_TOKEN`, so it only makes
sense to run by hand, on a machine where that token is set:

    export OANDA_API_TOKEN=<your demo token>
    python scripts/smoke_test.py

It does five things, reusing the existing fetcher/cache/batch/report APIs
(`fxbt.oanda.fetcher.fetch`, `fxbt.batch.run_batch`) rather than duplicating
any of their logic:

1. Checks that a token is present, without ever printing it -- only
   `token: set (N chars)`.
2. Fetches `--days` of `--instrument`/`--granularity` candles through the
   real `OandaClient` (the demo host only; a live-host setting is refused,
   exactly as `fxbt.oanda.client` refuses it).
3. Runs the built-in `sma_cross` algorithm over that data.
4. Runs it again with a transport that fails on *any* request, to prove
   the second run served everything from the local cache and made zero
   network calls.
5. Prints the report paths and the run stats.

`main(argv, transport=None)` takes an optional `httpx.BaseTransport` so
tests can inject an `httpx.MockTransport` instead of this script ever
touching the network: see `tests/test_smoke_script.py`, which runs this
script fully offline with the documented test canary token.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np

# Make `import fxbt` work when running this script directly from a source
# checkout without an editable install (e.g. `python scripts/smoke_test.py`).
_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from fxbt import cache  # noqa: E402
from fxbt.batch import CoverageError, run_batch  # noqa: E402
from fxbt.config import ConfigError, config_from_args  # noqa: E402
from fxbt.discovery import DiscoveryError  # noqa: E402
from fxbt.instruments import validate_instrument_name  # noqa: E402
from fxbt.oanda.client import (  # noqa: E402
    LiveHostRefused,
    OandaClient,
    OandaError,
    OandaHTTPError,
    UnsupportedHost,
    resolve_base_url,
)
from fxbt.oanda.fetcher import PaginationError, fetch  # noqa: E402
from fxbt.oanda.secrets import MissingToken, load_account_id, load_token  # noqa: E402
from fxbt.timeutil import granularity_seconds, to_iso  # noqa: E402

DEFAULT_INSTRUMENT = "EUR_USD"
DEFAULT_GRANULARITY = "H1"
DEFAULT_DAYS = 30
DEFAULT_CACHE_DIR = ".fxbt/smoke-cache"
#: A sane upper bound on `--days`; well beyond anything a smoke test needs,
#: but small enough that a typo (e.g. an extra zero) fails fast with a
#: clear message instead of trying to fetch decades of candles.
MAX_DAYS = 3650


class _CountingFailTransport(httpx.BaseTransport):
    """Fails any request it receives, while counting how many it got.

    Used for the "run again" step: if the cache from step 2/3 is really
    being reused, `run_batch` never needs to fetch anything, so this
    transport is never actually called and `request_count` stays 0.
    """

    def __init__(self) -> None:
        self.request_count = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.request_count += 1
        raise AssertionError(
            f"smoke_test: unexpected OANDA request to {request.url} -- the cache "
            "should have made this request unnecessary"
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smoke_test.py",
        description=(
            "Owner smoke test of the real OANDA demo path (fetch + sma_cross). "
            "Never run in CI; requires OANDA_API_TOKEN."
        ),
    )
    parser.add_argument(
        "--instrument", default=DEFAULT_INSTRUMENT, help=f"default: {DEFAULT_INSTRUMENT}"
    )
    parser.add_argument(
        "--granularity", default=DEFAULT_GRANULARITY, help=f"default: {DEFAULT_GRANULARITY}"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS,
        help=f"how many days of history to fetch (default: {DEFAULT_DAYS})",
    )
    parser.add_argument(
        "--cache-dir",
        default=DEFAULT_CACHE_DIR,
        help=f"cache directory (default: {DEFAULT_CACHE_DIR})",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="output directory (default: reports/smoke-<UTC timestamp>)",
    )
    return parser


def _default_out_dir() -> Path:
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return Path("reports") / f"smoke-{ts}"


def _print_rows(label: str, batch_dir: Path, rows: Sequence[dict[str, Any]]) -> None:
    print(f"{label}: {batch_dir}")
    for row in rows:
        print(
            f"  {row['run_id']}: status={row['status']} candles={row['candles']} "
            f"trades={row['trades']} total_pips={row['total_pips']} "
            f"win_rate={row['win_rate']}"
        )
        if row["status"] != "ok":
            print(f"    error: {row['error']}")


def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Instrument/granularity are validated first, before any URL or path
    # (cache-dir, out-dir, request path) is built from them.
    try:
        validate_instrument_name(args.instrument)
    except ValueError as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 2
    try:
        granularity_seconds(args.granularity)
    except ValueError as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 2

    if (
        isinstance(args.days, bool)
        or not isinstance(args.days, int)
        or not (1 <= args.days <= MAX_DAYS)
    ):
        print(
            f"smoke_test: --days must be an int between 1 and {MAX_DAYS}, got {args.days!r}",
            file=sys.stderr,
        )
        return 2

    if not args.cache_dir:
        print("smoke_test: --cache-dir must not be empty", file=sys.stderr)
        return 2
    cache_dir = Path(args.cache_dir)

    out_dir = Path(args.out) if args.out else _default_out_dir()
    if out_dir.exists() and any(out_dir.iterdir()):
        print(
            f"smoke_test: --out {out_dir} already exists and is not empty; refusing to "
            "overwrite it (pass a fresh --out)",
            file=sys.stderr,
        )
        return 2

    # Step 1: the token must be present, but is never printed -- only its length.
    try:
        token = load_token()
    except MissingToken as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 2
    print(f"token: set ({len(token.reveal())} chars)")

    # The live-host refusal lives in fxbt.oanda.client; this just surfaces
    # it with a smoke_test-prefixed message before any request is built.
    try:
        base_url = resolve_base_url(None)
    except (LiveHostRefused, UnsupportedHost) as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 2

    now = np.datetime64(int(time.time()), "s")
    start = now - np.timedelta64(args.days, "D")
    account_id = load_account_id()

    # Step 2: fetch through the real client (demo host only).
    client = OandaClient(token, base_url=base_url, transport=transport)
    try:
        try:
            fetch_result = fetch(
                args.instrument,
                args.granularity,
                start,
                now,
                cache_dir=str(cache_dir),
                client=client,
                account_id=account_id,
            )
        except OandaHTTPError as exc:
            if exc.status == 401:
                print(f"smoke_test: {exc}", file=sys.stderr)
                return 2
            print(f"smoke_test: fetch failed: {exc}", file=sys.stderr)
            return 1
        except (OandaError, PaginationError) as exc:
            print(f"smoke_test: fetch failed: {exc}", file=sys.stderr)
            return 1
    finally:
        client.close()

    print(
        f"fetch: {fetch_result.pages} page(s), {fetch_result.new_candles} new candle(s) "
        f"for {args.instrument} {args.granularity}"
    )

    # The newest candle for the current granularity may still be forming
    # (incomplete), so the cache's actual coverage can trail `now` by up
    # to one candle. Use the range the cache really covers for the batch
    # below, so steps 3/4 see a fully-covered request and never need a
    # real network call themselves.
    remaining_gaps = cache.missing_intervals(
        str(cache_dir), args.instrument, args.granularity, start, now
    )
    effective_end = remaining_gaps[0][0] if remaining_gaps else now
    if effective_end <= start:
        print(
            "smoke_test: no fully-covered range remains after fetching (try a larger --days)",
            file=sys.stderr,
        )
        return 1

    ns = argparse.Namespace(
        algo="sma_cross",
        param=None,
        instrument=[args.instrument],
        granularity=[args.granularity],
        from_=to_iso(start),
        to=to_iso(effective_end),
        spread=None,
        synthetic=False,
        seed=None,
        cache_dir=str(cache_dir),
        algos_dir=None,
        out_dir=None,
        workers=1,
        name=None,
    )
    try:
        config = config_from_args(ns)
    except ConfigError as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 1

    # Step 3: run sma_cross (data is already cached; this is the same
    # `transport` as step 2, used only if a gap somehow remains).
    run1_dir = out_dir / "run1"
    try:
        result1 = run_batch(config, run1_dir, transport=transport)
    except (ConfigError, DiscoveryError, CoverageError, MissingToken) as exc:
        print(f"smoke_test: sma_cross run failed: {exc}", file=sys.stderr)
        return 1
    except (LiveHostRefused, UnsupportedHost) as exc:
        print(f"smoke_test: {exc}", file=sys.stderr)
        return 2
    except (OandaError, PaginationError) as exc:
        print(f"smoke_test: sma_cross run failed: {exc}", file=sys.stderr)
        return 1
    if result1.had_error:
        print("smoke_test: sma_cross run (1) reported at least one failed run", file=sys.stderr)
        return 1

    # Step 4: run again with a transport that fails on any request, to
    # prove the second run is served entirely from the cache.
    run2_dir = out_dir / "run2"
    fail_transport = _CountingFailTransport()
    try:
        result2 = run_batch(config, run2_dir, transport=fail_transport)
    except Exception as exc:  # noqa: BLE001 - catches our own injected failure too
        print(
            f"smoke_test: cache-reuse check failed ({fail_transport.request_count} "
            f"request(s) attempted): {exc}",
            file=sys.stderr,
        )
        return 1
    if result2.had_error:
        print("smoke_test: sma_cross run (2) reported at least one failed run", file=sys.stderr)
        return 1

    print(f"cache check: {fail_transport.request_count} request(s) made on the second run")

    # Step 5: print the report paths and the stats.
    print(f"out: {out_dir}")
    _print_rows("run1", result1.batch_dir, result1.rows)
    _print_rows("run2", result2.batch_dir, result2.rows)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
