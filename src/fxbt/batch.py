"""`RunSpec` and `plan()`: expand a `RunConfig` into runs (docs/PLAN.md §3.12).

This module only plans runs so far; execution (`run_batch`) is added in T15.
`plan(config, registry)` is the only place that needs *both* a `RunConfig`
(from `fxbt.config`, no registry needed) and an algorithm registry (from
`fxbt.discovery.discover`), so unknown-algorithm and unknown-parameter checks
-- which need the registry -- live here rather than in `fxbt.config`.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

#: Re-exported so callers only need to import one error type from
#: fxbt.batch for everything plan() can raise.
from fxbt.config import AlgorithmConfig, ConfigError, RunConfig  # noqa: F401
from fxbt.discovery import BUILTIN_SOURCE, AlgoInfo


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
        # §3.10: the per-run seed is `seed + crc32(...)`, so synthetic data
        # needs a fixed default; `oanda` has no notion of a seed and stays
        # `None` (architect decision, T14 correction round 1, R3).
        seed = 0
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
