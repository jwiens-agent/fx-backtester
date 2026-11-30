"""`RunSpec`, `plan()` and `run_batch()`: expand and execute a batch
(docs/PLAN.md §3.12, T14/T15).

`plan(config, registry)` is the only place that needs *both* a `RunConfig`
(from `fxbt.config`, no registry needed) and an algorithm registry (from
`fxbt.discovery.discover`), so unknown-algorithm and unknown-parameter checks
-- which need the registry -- live here rather than in `fxbt.config`.

`run_batch(config, out_dir, ...)` (T15) is the parent-process orchestrator:

- Discovers algorithms and plans the runs (as above), then instantiates
  each *configured* algorithm once (`cls(**params)`) before any run
  starts, so a bad/missing constructor argument is a `ConfigError`
  (exit 2) naming `algorithms[i].params` -- never a per-run `status=
  "error"` (architect carry-over (1)).
- For the `oanda` data source, checks and fetches missing coverage in
  the parent (`--offline` makes missing coverage a `CoverageError`
  instead); the OANDA token is loaded and used only here, in the
  parent, and is never part of a `RunSpec` or any argument handed to a
  worker (architect carry-over (4)).
- Runs every `RunSpec` through `_execute_run`, either in-process
  (`workers <= 1`) or in a `ProcessPoolExecutor(mp_context=spawn)`
  (`workers > 1`); a failing run is recorded as `status="error"` with
  `runs/<run_id>/error.txt`, and the batch keeps going.
- Writes `summary.csv`/`summary.json`/`summary.html`/`batch.json`
  (`fxbt.report.summary`) from the collected rows, always in plan order.
"""

from __future__ import annotations

import dataclasses
import json
import os
import traceback
import zlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path
from typing import Any

from fxbt import cache

#: Re-exported so callers only need to import one error type from
#: fxbt.batch for everything plan() can raise.
from fxbt.config import AlgorithmConfig, ConfigError, RunConfig  # noqa: F401
from fxbt.discovery import BUILTIN_SOURCE, AlgoInfo, discover, load_by_source
from fxbt.engine import backtest
from fxbt.instruments import resolve_pip_size
from fxbt.oanda.client import OandaClient, resolve_base_url
from fxbt.oanda.fetcher import fetch
from fxbt.oanda.secrets import load_account_id, load_token
from fxbt.report.run_report import write_run_report
from fxbt.report.summary import round_stats, write_batch_files
from fxbt.stats import compute_stats
from fxbt.synthetic import synthetic_candles
from fxbt.timeutil import to_iso


@dataclasses.dataclass(frozen=True)
class RunSpec:
    """One fully-resolved backtest run (docs/PLAN.md §3.12).

    Frozen and picklable: every field is a plain str/float/int/dict of
    JSON-safe values or a numpy datetime64 scalar, so a `RunSpec` survives
    `pickle.dumps`/`pickle.loads` and can be sent to a `spawn` worker.
    `algo_source` is always `fxbt.discovery.BUILTIN_SOURCE` or an **absolute**
    file path (never a path relative to the current working directory),
    so a spawn worker started with a different cwd still finds the file
    (architect carry-over from T13).
    """

    run_id: str
    algo_name: str
    algo_source: str
    params: dict[str, Any]
    instrument: str
    granularity: str
    start: Any  # np.datetime64[s]
    end: Any  # np.datetime64[s]
    spread_pips: float
    data_source: str
    seed: int | None
    cache_dir: str


def _resolve_spread(spread: float | dict[str, float], instrument: str) -> float:
    """Resolve a (possibly per-instrument) spread value for `instrument`.

    docs/PLAN.md §3.10: "A mapping is looked up by instrument, then
    `default`, then 0."
    """
    if isinstance(spread, dict):
        if instrument in spread:
            return spread[instrument]
        return spread.get("default", 0.0)
    return spread


def _resolve_algo_source(info: AlgoInfo) -> str:
    """Return `info.source`, with a user file resolved to an absolute path.

    `AlgoInfo.source` itself is left untouched by `fxbt.discovery` (it
    records exactly what was discovered), but a `RunSpec` handed to a
    `spawn` worker must not depend on the parent's current working
    directory, so the resolution to an absolute path happens here, once,
    when the `RunSpec` is built (architect carry-over from T13).
    """
    if info.source == BUILTIN_SOURCE:
        return BUILTIN_SOURCE
    return str(Path(info.source).resolve())


def _check_algorithm(
    algo_cfg: AlgorithmConfig, registry: dict[str, AlgoInfo], path: str
) -> AlgoInfo:
    info = registry.get(algo_cfg.name)
    if info is None:
        valid = ", ".join(sorted(registry)) or "(none)"
        # m4: if the requested name matches the stem of a user file that
        # failed to import (`fxbt.discovery.AlgoRegistry.errors`), surface
        # that import error instead of a bare "unknown algorithm", so the
        # user sees *why* their own algorithm was never registered.
        import_error = next(
            (
                err
                for err in getattr(registry, "errors", ())
                if Path(err.path).stem == algo_cfg.name
            ),
            None,
        )
        if import_error is not None:
            raise ConfigError(
                f"{path}.name: algorithm {algo_cfg.name!r} failed to import from "
                f"{import_error.path}: {import_error.message}"
            )
        raise ConfigError(f"{path}.name: unknown algorithm {algo_cfg.name!r} (valid: {valid})")
    valid_params = info.params
    for key in algo_cfg.params:
        if key not in valid_params:
            valid = ", ".join(sorted(valid_params)) or "(none)"
            raise ConfigError(
                f"{path}.params.{key}: unknown parameter for {algo_cfg.name} (valid: {valid})"
            )
    return info


def _run_id(index: int, algo_name: str, instrument: str, granularity: str, start, end) -> str:
    # §3.12: "{index:03d}-{algo}-{instrument}-{granularity}-{YYYYMMDD}-{YYYYMMDD}".
    # Every component here already passed strict validation (algorithm name
    # via fxbt.discovery's identifier regex, instrument and granularity via
    # fxbt.config), and the dates are formatted digits-only, so the result
    # can never contain "/", "..", or any other character that would make it
    # unsafe to use as one path segment.
    start_str = _format_yyyymmdd(start)
    end_str = _format_yyyymmdd(end)
    return f"{index:03d}-{algo_name}-{instrument}-{granularity}-{start_str}-{end_str}"


def _format_yyyymmdd(t: Any) -> str:
    dt = t.astype("datetime64[s]").item()
    return dt.strftime("%Y%m%d")


def plan(config: RunConfig, registry: dict[str, AlgoInfo]) -> list[RunSpec]:
    """Expand `config` into a list of `RunSpec` (docs/PLAN.md §3.12).

    Runs are the cartesian product `algorithms x instruments x granularities
    x ranges`, in that nested order, which is also plan order and therefore
    `run_id` order (`run_id`'s numeric prefix is the 0-based index in this
    list). No run is executed; this function only builds the specs.

    Raises `fxbt.config.ConfigError` if a configured algorithm is not in
    `registry` (not found, or found only in `registry.errors` because its
    file failed to import -- either way it is a config error, exit 2 at the
    CLI level) or if a configured parameter is not one of that algorithm's
    constructor parameters. A broken *unused* user file (present only in
    `registry.errors` and never referenced by `config.algorithms`) does not
    affect planning at all -- it is a warning for the caller to surface, not
    a reason to fail here.
    """
    algo_infos = [
        _check_algorithm(algo_cfg, registry, f"algorithms[{i}]")
        for i, algo_cfg in enumerate(config.algorithms)
    ]
    algo_sources = [_resolve_algo_source(info) for info in algo_infos]

    specs: list[RunSpec] = []
    index = 0
    seed = config.data.seed
    if config.data.source == "synthetic" and seed is None:
        # §3.10: synthetic data needs a fixed default seed so a run without
        # one is still fully reproducible; `oanda` has no notion of a seed
        # and stays `None` (architect decision, T14 correction round 1, R3).
        seed = 0
    # §3.10/R1 (T15 correction round 1, architect decision B1): this
    # `seed` (== RunSpec.seed) is only the *base* of the per-run seed
    # formula, never the final seed used for a run's candles.
    # `_load_run_candles` computes the actual per-run seed as
    # `seed + zlib.crc32(f"{instrument}|{granularity}|{from}")`, so two
    # runs that share this same RunSpec.seed but differ in instrument,
    # granularity or start still see different synthetic candles. crc32
    # is a pure, deterministic function of those three strings, so this
    # per-run mixing never breaks the `--workers 1` == `--workers 2`
    # identity (architect carry-over (3)): every worker computes the
    # exact same per-run seed for the exact same `RunSpec`, in-process
    # or in a spawned worker, regardless of completion order.
    for algo_cfg, algo_source in zip(config.algorithms, algo_sources, strict=True):
        algo_spread = (
            algo_cfg.spread_pips if algo_cfg.spread_pips is not None else config.spread_pips
        )
        for instrument in config.instruments:
            spread_pips = _resolve_spread(algo_spread, instrument)
            for granularity in config.granularities:
                for range_cfg in config.ranges:
                    run_id = _run_id(
                        index,
                        algo_cfg.name,
                        instrument,
                        granularity,
                        range_cfg.start,
                        range_cfg.end,
                    )
                    specs.append(
                        RunSpec(
                            run_id=run_id,
                            algo_name=algo_cfg.name,
                            algo_source=algo_source,
                            params=dict(algo_cfg.params),
                            instrument=instrument,
                            granularity=granularity,
                            start=range_cfg.start,
                            end=range_cfg.end,
                            spread_pips=spread_pips,
                            data_source=config.data.source,
                            seed=seed,
                            cache_dir=config.cache_dir,
                        )
                    )
                    index += 1
    return specs


class CoverageError(RuntimeError):
    """Raised by `run_batch(..., offline=True)` when cache coverage is missing.

    docs/PLAN.md §8 T15 acceptance: "`--offline` with missing coverage
    exits 2 and lists the ranges." The message lists every
    instrument/granularity dataset and its missing `[start, end)`
    range(s), so the caller can fetch exactly what is needed (e.g. with
    `fxbt fetch`) without guessing.
    """

    def __init__(self, missing: dict[tuple[str, str], list[tuple[Any, Any]]]) -> None:
        self.missing = missing
        parts = []
        for (instrument, granularity), ranges in missing.items():
            ranges_text = ", ".join(f"[{to_iso(s)}, {to_iso(e)})" for s, e in ranges)
            parts.append(f"{instrument} {granularity}: {ranges_text}")
        # m8: no "run_batch: " prefix here -- the CLI layer already adds
        # its own "fxbt run: " prefix, and the old wording doubled up to
        # "fxbt run: run_batch: --offline but...".
        super().__init__("--offline but coverage is missing for: " + "; ".join(parts))


@dataclasses.dataclass(frozen=True)
class BatchResult:
    """The result of one `run_batch` call (docs/PLAN.md §3.12/§3.13).

    `rows` are the summary rows, always in plan order, whatever order
    the runs actually completed in. `had_error` is true iff at least
    one row has `status == "error"` (the CLI maps this to exit 1).
    `warnings` are messages about *unused* broken user algorithm files
    (`fxbt.discovery.AlgoRegistry.errors` entries that `plan()` never
    needed) for the caller to print; they never affect `had_error`.
    """

    batch_dir: Path
    rows: tuple[dict[str, Any], ...]
    had_error: bool
    warnings: tuple[str, ...]


def _check_algorithms_instantiate(config: RunConfig, registry: dict[str, AlgoInfo]) -> None:
    """Instantiate every *configured* algorithm once, before any run starts.

    Architect carry-over (1), T15: `cls(**params)` is called here, in the
    parent, for each `config.algorithms[i]`. A `TypeError` (missing/extra
    argument) or `ValueError` (an algorithm's own parameter validation)
    becomes a `ConfigError` naming `algorithms[i].params` -- a config
    problem (exit 2), never a per-run `status="error"` (exit 1). This
    runs after `plan()`, which has already confirmed every name and
    parameter *key* is valid; this step additionally confirms the
    parameter *values* actually construct the class.
    """
    for i, algo_cfg in enumerate(config.algorithms):
        info = registry[algo_cfg.name]
        try:
            info.cls(**algo_cfg.params)
        except SystemExit as exc:
            # R4: a constructor that calls sys.exit(...) is a config
            # problem here (exit 2), naming algorithms[i].params -- never
            # a raw process exit and never a per-run status="error".
            raise ConfigError(
                f"algorithms[{i}].params: constructor called sys.exit({exc.code!r})"
            ) from None
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"algorithms[{i}].params: {exc}") from None


def _dataset_triples(specs: list[RunSpec]) -> list[tuple[str, str, Any, Any]]:
    """Return the distinct (instrument, granularity, start, end) triples
    used by `specs`, in first-seen (plan) order -- the set of OANDA
    datasets `run_batch` must check/fetch coverage for.
    """
    seen: dict[tuple[str, str, Any, Any], None] = {}
    for spec in specs:
        key = (spec.instrument, spec.granularity, spec.start, spec.end)
        seen.setdefault(key, None)
    return list(seen)


def _ensure_oanda_coverage(
    config: RunConfig,
    specs: list[RunSpec],
    *,
    offline: bool,
    transport: Any | None,
) -> None:
    """Parent-side coverage check and fetch for the `oanda` data source.

    Only the gaps `fxbt.cache.missing_intervals` actually reports are
    fetched (docs/PLAN.md §3.12 "Coverage is checked and fetched in the
    parent"); a config that is already fully cached makes zero HTTP
    requests and never even loads a token or builds an `OandaClient`.
    With `offline=True`, any missing coverage raises `CoverageError`
    (mapped to exit 2 by the CLI) instead of fetching.
    """
    triples = _dataset_triples(specs)
    missing: dict[tuple[str, str], list[tuple[Any, Any]]] = {}
    for instrument, granularity, start, end in triples:
        gaps = cache.missing_intervals(config.cache_dir, instrument, granularity, start, end)
        if gaps:
            missing.setdefault((instrument, granularity), []).extend(gaps)

    if not missing:
        return
    if offline:
        raise CoverageError(missing)

    token = load_token()
    base_url = resolve_base_url(None)
    account_id = load_account_id()
    client = OandaClient(token, base_url=base_url, transport=transport)
    try:
        for instrument, granularity, start, end in triples:
            if (instrument, granularity) not in missing:
                continue
            fetch(
                instrument,
                granularity,
                start,
                end,
                cache_dir=config.cache_dir,
                client=client,
                account_id=account_id,
            )
    finally:
        client.close()


def _base_row(spec: RunSpec) -> dict[str, Any]:
    return {
        "run_id": spec.run_id,
        "algo": spec.algo_name,
        "params": json.dumps(spec.params, sort_keys=True),
        "instrument": spec.instrument,
        "granularity": spec.granularity,
        "from": to_iso(spec.start),
        "to": to_iso(spec.end),
        "spread_pips": spec.spread_pips,
    }


_ERROR_ROW_NULLS = {
    "candles": None,
    "trades": None,
    "total_pips": None,
    "win_rate": None,
    "profit_factor": None,
    "max_drawdown_pips": None,
    "avg_win": None,
    "avg_loss": None,
    "best_trade": None,
    "worst_trade": None,
    "end_of_data_closes": None,
    "report": "",
}


def _load_run_candles(spec: RunSpec):
    if spec.data_source == "synthetic":
        base_seed = spec.seed if spec.seed is not None else 0
        # §3.10/R1: the per-run seed is the base seed plus a stable
        # crc32 hash of "instrument|granularity|from" (see plan()'s
        # comment on `seed`), so every distinct dataset in a batch gets
        # its own synthetic candle series even though every RunSpec in
        # the batch shares the same `seed` field.
        mix_key = f"{spec.instrument}|{spec.granularity}|{to_iso(spec.start)}".encode()
        run_seed = base_seed + zlib.crc32(mix_key)
        return synthetic_candles(
            start=to_iso(spec.start),
            end=to_iso(spec.end),
            granularity=spec.granularity,
            instrument=spec.instrument,
            seed=run_seed,
        )
    return cache.load_candles(
        spec.cache_dir, spec.instrument, spec.granularity, spec.start, spec.end
    )


def _execute_run(spec: RunSpec, run_dir: str) -> dict[str, Any]:
    """Run one `RunSpec` to completion and return its summary row.

    This is the function that actually runs in a `spawn` worker (when
    `workers > 1`): its only arguments are `spec` (a plain, picklable
    dataclass -- no token, no client, no file handle) and a run
    directory path string, which is exactly what architect carry-over
    (4) requires ("spread pool workers must never receive or read the
    token"). Every exception is caught here so one failing run never
    takes the rest of the batch down with it (docs/PLAN.md §3.12): the
    traceback goes to `<run_dir>/error.txt` and the row comes back with
    `status="error"`.
    """
    run_path = Path(run_dir)
    row = _base_row(spec)
    try:
        candles = _load_run_candles(spec)
        cls = load_by_source(spec.algo_name, spec.algo_source)
        algo = cls(**spec.params)

        pip_size, pip_source = resolve_pip_size(spec.instrument, cache_dir=spec.cache_dir)
        result = backtest(algo, candles, spread_pips=spec.spread_pips, pip_size=pip_size)
        stats = compute_stats(result)
        # Architect carry-over (2)/m5: round the pip-valued stats keys
        # once here, on a *copy*, with the exact same
        # fxbt.report.fmt.round6 call fxbt.report.run_report applies
        # before writing run.json/report.html. The unrounded `stats`
        # dict (not this copy) is what actually gets passed to
        # write_run_report below -- it applies the identical rounding a
        # second time, to its own copy, which is a harmless no-op on an
        # already-rounded value and lets the two modules compute from
        # one shared key tuple (`fxbt.report.summary._STATS_ROUND6_KEYS`
        # imports `fxbt.report.run_report._STATS_ROUND6_KEYS` directly)
        # without either ever reaching into the other's private state.
        stats_rounded = round_stats(stats)

        from fxbt import __version__ as fxbt_version

        meta = {
            "run_id": spec.run_id,
            "algo": spec.algo_name,
            "instrument": spec.instrument,
            "granularity": spec.granularity,
            "from": to_iso(spec.start),
            "to": to_iso(spec.end),
            "data_source": spec.data_source,
            "pip_size": pip_size,
            "pip_source": pip_source,
            "spread_pips": spec.spread_pips,
            "candles": len(candles),
            "first_time": stats["first_time"],
            "last_time": stats["last_time"],
            "fxbt_version": fxbt_version,
        }
        write_run_report(run_path, result, stats, meta, spec.params)

        row.update(
            status="ok",
            error="",
            candles=stats_rounded["candles"],
            trades=stats_rounded["trades"],
            total_pips=stats_rounded["total_pips"],
            win_rate=stats_rounded["win_rate"],
            profit_factor=stats_rounded["profit_factor"],
            max_drawdown_pips=stats_rounded["max_drawdown_pips"],
            avg_win=stats_rounded["avg_win"],
            avg_loss=stats_rounded["avg_loss"],
            best_trade=stats_rounded["best_trade"],
            worst_trade=stats_rounded["worst_trade"],
            end_of_data_closes=stats_rounded["end_of_data_closes"],
            report=f"runs/{spec.run_id}/report.html",
        )
        return row
    except (
        Exception,
        SystemExit,
    ) as exc:  # noqa: BLE001 - one run's failure must not kill the batch
        # R4: SystemExit is caught alongside Exception so that
        # sys.exit(n) inside an algorithm's constructor, signals() or
        # on_candle() becomes this run's own status="error" row with
        # error.txt, instead of the ProcessPoolExecutor future re-raising
        # it and the whole batch exiting with that raw exit code.
        run_path.mkdir(parents=True, exist_ok=True)
        (run_path / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        row.update(status="error", error=str(exc) or type(exc).__name__, **_ERROR_ROW_NULLS)
        return row


def _worker_initializer() -> None:
    """`ProcessPoolExecutor(initializer=...)` (R6, architect carry-over
    (4)/D1): pop `OANDA_API_TOKEN` out of a spawn worker's environment
    before any run code or user algorithm module is imported.

    `spawn` workers inherit a copy of the parent's `os.environ` by
    default, so without this the token would be present (if set) in
    every worker even though nothing there ever reads it. Running this
    *before* `fxbt.discovery.load_by_source` imports the user's module
    means a malicious or merely curious algorithm file can never read
    the token from its own process environment either.
    """
    os.environ.pop("OANDA_API_TOKEN", None)


def _run_all(specs: list[RunSpec], out_path: Path, workers: int) -> list[dict[str, Any]]:
    tasks = [(i, spec, str(out_path / "runs" / spec.run_id)) for i, spec in enumerate(specs)]
    results: dict[int, dict[str, Any]] = {}

    if workers <= 1:
        for i, spec, run_dir in tasks:
            results[i] = _execute_run(spec, run_dir)
    else:
        ctx = get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=workers, mp_context=ctx, initializer=_worker_initializer
        ) as executor:
            futures = {
                executor.submit(_execute_run, spec, run_dir): i for i, spec, run_dir in tasks
            }
            for future in as_completed(futures):
                i = futures[future]
                results[i] = future.result()

    return [results[i] for i in range(len(specs))]


_KNOWN_RUN_FILES = ("run.json", "trades.csv", "equity.csv", "report.html", "error.txt")


def _clean_existing_run_files(out_path: Path, specs: list[RunSpec]) -> None:
    """R3 (§3.11, `--overwrite`): before this batch writes anything,
    delete only the known per-run output files inside each planned
    run's `runs/<run_id>/` directory, if they already exist from a
    previous attempt at this exact `--out` directory.

    This is never a recursive delete and never touches any file other
    than the five named here: a stale `error.txt` or `report.html`
    left over from a previous run of the *same* `run_id` must not sit
    next to a fresh result, but a run directory left over from a
    *different* plan (not in `specs`) is untouched, and nothing in
    `runs/<run_id>/` outside this exact file list is ever removed.
    """
    for spec in specs:
        run_dir = out_path / "runs" / spec.run_id
        if not run_dir.is_dir():
            continue
        for name in _KNOWN_RUN_FILES:
            path = run_dir / name
            if path.exists():
                path.unlink()


def run_batch(
    config: RunConfig,
    out_dir: str | Path,
    *,
    workers: int | None = None,
    offline: bool = False,
    overwrite: bool = False,
    transport: Any | None = None,
) -> BatchResult:
    """Run every backtest `plan(config, registry)` produces, into `out_dir`.

    docs/PLAN.md §3.12. `out_dir` is the batch directory itself (already
    resolved, e.g. `<out_base>/<timestamp>-<name>` -- the CLI computes
    that name and the "existing non-empty directory" refusal; this
    function just writes into whatever directory it is given).

    `workers` overrides `config.workers` when given (`<= 1` runs
    in-process; `> 1` uses a `ProcessPoolExecutor(mp_context=spawn)`).
    `offline=True` makes missing OANDA coverage a `CoverageError`
    instead of fetching it. `overwrite=True` (R3) deletes the known
    per-run files (see `_clean_existing_run_files`) for every run this
    batch is about to (re)write, before any run starts; the CLI layer
    is the one that decides whether `out_dir` may be written into at
    all (the "existing non-empty directory" refusal), so by the time
    `overwrite` reaches here it has already been granted. `transport`
    is forwarded to the `OandaClient` built for the parent-side fetch
    (tests only; there is no production override).

    Raises `fxbt.config.ConfigError` (unknown algorithm/parameter, or a
    configured algorithm's parameters that fail to construct it),
    `fxbt.discovery.DiscoveryError` (a duplicate algorithm name),
    `CoverageError` (`offline=True` with missing coverage),
    `fxbt.oanda.secrets.MissingToken`/`MalformedToken`,
    `fxbt.oanda.client.LiveHostRefused`/`UnsupportedHost`, or
    `fxbt.oanda.client.OandaError`/`fxbt.oanda.fetcher.PaginationError`
    (a parent-side fetch that failed after retries) -- all of these stop
    the whole batch before any run starts or executes. A failure *during*
    a run is instead recorded as that run's own `status="error"` row;
    see `BatchResult.had_error`.
    """
    out_path = Path(out_dir)

    registry = discover(config.algos_dir)
    specs = plan(config, registry)
    _check_algorithms_instantiate(config, registry)

    if config.data.source == "oanda":
        _ensure_oanda_coverage(config, specs, offline=offline, transport=transport)

    if overwrite:
        _clean_existing_run_files(out_path, specs)

    effective_workers = workers if workers is not None else config.workers
    rows = _run_all(specs, out_path, effective_workers)

    had_error = any(row["status"] == "error" for row in rows)
    warnings = tuple(f"{err.path}: {err.message}" for err in registry.errors)

    write_batch_files(out_path, config, rows)

    return BatchResult(
        batch_dir=out_path,
        rows=tuple(rows),
        had_error=had_error,
        warnings=warnings,
    )
