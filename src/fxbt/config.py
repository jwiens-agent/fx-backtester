"""Run config: YAML/JSON file or CLI flags -> RunConfig (docs/PLAN.md §3.10).

`load_config(path)` reads a YAML or JSON run config file. `config_from_args(ns)`
builds the equivalent `RunConfig` from a parsed CLI-flags namespace (the §3.10
"CLI flags form"). Both funnel through the same `_run_config_from_dict`, so a
YAML file, the equivalent JSON file, and the equivalent CLI flags all produce
an equal `RunConfig` -- there is exactly one place that implements the rules.

Every validation error is a `ConfigError` (a `ValueError` subclass) whose
message starts with the offending field's path, e.g.
`"algorithms[1].spread_pips.default: must be a finite number >= 0, got -1.0"`.
Unknown-algorithm and unknown-parameter checks need the algorithm registry and
so are **not** done here; they happen in `fxbt.batch.plan`, which is the only
place that has both a `RunConfig` and a registry.

Every failure to read or parse a config file -- a missing file, a
directory given as the path, a non-UTF-8 file, a YAML or JSON syntax
error, an unsafe YAML tag, or a value that is syntactically fine but
semantically bad (an impossible calendar date, a number too large to
convert to `float`) -- is also raised as a `ConfigError`, with the file
path at the start of the message, using `raise ... from None`.

YAML is parsed with `_ConfigLoader` (a `yaml.SafeLoader` subclass) for
both a config file and a `--param` value -- never `yaml.load`/
`yaml.unsafe_load`/`yaml.full_load` with an unsafe loader -- so a
config file can never construct an arbitrary Python object.
`_ConfigLoader` additionally leaves YAML timestamps as plain
strings (instead of letting PyYAML construct a `date`/`datetime` while
parsing), so a bad date in a YAML file surfaces through this module's
own `parse_utc`/`ConfigError` path exactly like the JSON form, instead
of escaping as a bare `ValueError` from inside `yaml.load`.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import yaml

from fxbt.instruments import validate_instrument_name
from fxbt.timeutil import granularity_seconds, parse_utc

#: §3.10 defaults.
DEFAULT_CACHE_DIR = ".fxbt/cache"
DEFAULT_ALGOS_DIR = "algos"
DEFAULT_OUT_DIR = "reports"
DEFAULT_SPREAD_PIPS = 0.0
DATA_SOURCES = ("oanda", "synthetic")

#: §3.11: `name` becomes a path segment of the output directory
#: (`<out_dir>/<ts>-<name>`), so it must be a single safe segment: no `/`,
#: no `..`, no leading dot-dot, no control characters.
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class _ConfigLoader(yaml.SafeLoader):
    """A `yaml.SafeLoader` that leaves YAML 1.1 timestamps as plain strings.

    PyYAML's built-in timestamp constructor calls `datetime.date`/
    `datetime.datetime` directly while *parsing*, so an invalid calendar
    date such as `to: 2024-02-30` raises a bare `ValueError` from inside
    `yaml.load`/`yaml.safe_load`, before this module's own validation
    (`parse_utc`, called from `_validate_range`) ever sees the value --
    breaking YAML/JSON parity (the JSON form, where dates are always
    strings, already gets a proper `ConfigError` naming `ranges[i].to`).

    Removing the implicit timestamp resolver means an unquoted YAML date
    is handed to `_run_config_from_dict` as the same plain string the
    JSON form would produce, so both forms go through the exact same
    `parse_utc` call and produce the exact same `ConfigError`.

    This loader is still a `yaml.SafeLoader` subclass: it adds no
    constructor for any tag, so it can never build an arbitrary Python
    object. `load_config` never uses `yaml.load`/`yaml.unsafe_load`/
    `yaml.full_load` with an unsafe loader.
    """


_ConfigLoader.yaml_implicit_resolvers = {
    first_char: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for first_char, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}

_TOP_LEVEL_KEYS = frozenset(
    {
        "name",
        "data",
        "cache_dir",
        "algos_dir",
        "out_dir",
        "workers",
        "spread_pips",
        "algorithms",
        "instruments",
        "granularities",
        "ranges",
    }
)
_DATA_KEYS = frozenset({"source", "seed"})
_ALGORITHM_KEYS = frozenset({"name", "params", "spread_pips"})
_RANGE_KEYS = frozenset({"from", "to"})


class ConfigError(ValueError):
    """A run-config validation error. The message starts with the field path."""


def _default_workers() -> int:
    return min(4, os.cpu_count() or 1)


@dataclasses.dataclass(frozen=True)
class DataConfig:
    """`data:` block (docs/PLAN.md §3.10)."""

    source: str = "oanda"
    seed: int | None = None


@dataclasses.dataclass(frozen=True)
class AlgorithmConfig:
    """One entry of the `algorithms:` list (docs/PLAN.md §3.10)."""

    name: str
    params: dict[str, Any] = dataclasses.field(default_factory=dict)
    #: `None` means "inherit the top-level `RunConfig.spread_pips`".
    spread_pips: float | dict[str, float] | None = None


@dataclasses.dataclass(frozen=True)
class RangeConfig:
    """One entry of the `ranges:` list; half-open `[start, end)`."""

    start: Any  # np.datetime64[s]
    end: Any  # np.datetime64[s]


@dataclasses.dataclass(frozen=True)
class RunConfig:
    """A fully validated, normalized run config (docs/PLAN.md §3.10)."""

    name: str | None
    data: DataConfig
    cache_dir: str
    algos_dir: str
    out_dir: str
    workers: int
    spread_pips: float | dict[str, float]
    algorithms: tuple[AlgorithmConfig, ...]
    instruments: tuple[str, ...]
    granularities: tuple[str, ...]
    ranges: tuple[RangeConfig, ...]


def _unknown_key_error(path: str, bad_key: str, allowed: frozenset[str]) -> ConfigError:
    valid = ", ".join(sorted(allowed))
    return ConfigError(f"{path}.{bad_key}: unknown key (valid: {valid})")


def _require_mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: must be a mapping, got {type(value).__name__}")
    return value


def _check_known_keys(mapping: dict[str, Any], allowed: frozenset[str], path: str) -> None:
    for key in mapping:
        if not isinstance(key, str) or key not in allowed:
            raise _unknown_key_error(path, str(key), allowed)


def _validate_number(
    path: str, value: Any, *, minimum: float | None = None, allow_equal: bool = True
) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"{path}: must be a number, got {type(value).__name__}")
    try:
        number = float(value)
    except OverflowError:
        raise ConfigError(f"{path}: must be a finite number, value too large") from None
    if math.isnan(number) or math.isinf(number):
        raise ConfigError(f"{path}: must be a finite number, got {number}")
    if minimum is not None:
        if allow_equal and number < minimum:
            raise ConfigError(f"{path}: must be a finite number >= {minimum}, got {number}")
        if not allow_equal and number <= minimum:
            raise ConfigError(f"{path}: must be a finite number > {minimum}, got {number}")
    return number


def _validate_int(path: str, value: Any, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{path}: must be an int, got {type(value).__name__}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{path}: must be an int >= {minimum}, got {value}")
    return value


def _validate_str(path: str, value: Any, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{path}: must be a string, got {type(value).__name__}")
    if not allow_empty and not value:
        raise ConfigError(f"{path}: must be a non-empty string")
    return value


def _validate_instrument(path: str, value: Any) -> str:
    name = _validate_str(path, value)
    try:
        validate_instrument_name(name)
    except ValueError as exc:
        raise ConfigError(f"{path}: {exc}") from None
    return name


def _validate_granularity(path: str, value: Any) -> str:
    name = _validate_str(path, value)
    try:
        granularity_seconds(name)
    except ValueError as exc:
        raise ConfigError(f"{path}: {exc}") from None
    return name


def _validate_spread(path: str, value: Any) -> float | dict[str, float]:
    """Validate a `spread_pips` value: a number, or a per-instrument mapping."""
    if isinstance(value, dict):
        resolved: dict[str, float] = {}
        for key, number in value.items():
            if not isinstance(key, str):
                raise ConfigError(f"{path}: mapping keys must be strings, got {key!r}")
            if key != "default":
                _validate_instrument(f"{path}.{key}", key)
            resolved[key] = _validate_number(f"{path}.{key}", number, minimum=0.0)
        return resolved
    return _validate_number(path, value, minimum=0.0)


def _validate_range(value: Any, path: str) -> RangeConfig:
    mapping = _require_mapping(value, path)
    _check_known_keys(mapping, _RANGE_KEYS, path)
    if "from" not in mapping:
        raise ConfigError(f"{path}: missing required key 'from'")
    if "to" not in mapping:
        raise ConfigError(f"{path}: missing required key 'to'")
    raw_start, raw_end = mapping["from"], mapping["to"]
    try:
        start = parse_utc(raw_start)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{path}.from: {exc}") from None
    try:
        end = parse_utc(raw_end)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{path}.to: {exc}") from None
    if not start < end:
        raise ConfigError(
            f"{path}: from must be before to (got from={raw_start!r}, to={raw_end!r})"
        )
    return RangeConfig(start=start, end=end)


def _validate_algorithm(value: Any, path: str) -> AlgorithmConfig:
    mapping = _require_mapping(value, path)
    _check_known_keys(mapping, _ALGORITHM_KEYS, path)
    if "name" not in mapping:
        raise ConfigError(f"{path}: missing required key 'name'")
    name = _validate_str(f"{path}.name", mapping["name"])
    params_raw = mapping.get("params", {})
    params = _require_mapping(params_raw, f"{path}.params")
    for key in params:
        if not isinstance(key, str):
            raise ConfigError(f"{path}.params: parameter names must be strings, got {key!r}")
    spread_pips = None
    if "spread_pips" in mapping:
        spread_pips = _validate_spread(f"{path}.spread_pips", mapping["spread_pips"])
    return AlgorithmConfig(name=name, params=dict(params), spread_pips=spread_pips)


def _validate_data(value: Any, path: str) -> DataConfig:
    if value is None:
        return DataConfig()
    mapping = _require_mapping(value, path)
    _check_known_keys(mapping, _DATA_KEYS, path)
    source = mapping.get("source", "oanda")
    source = _validate_str(f"{path}.source", source)
    if source not in DATA_SOURCES:
        raise ConfigError(
            f"{path}.source: unknown data source {source!r} (valid: {', '.join(DATA_SOURCES)})"
        )
    seed = mapping.get("seed")
    if seed is not None:
        seed = _validate_int(f"{path}.seed", seed, minimum=0)
    return DataConfig(source=source, seed=seed)


def _run_config_from_dict(raw: Any) -> RunConfig:
    mapping = _require_mapping(raw, "<config>")
    _check_known_keys(mapping, _TOP_LEVEL_KEYS, "<config>")

    name = mapping.get("name")
    if name is not None:
        name = _validate_str("name", name)
        if not _NAME_RE.fullmatch(name):
            raise ConfigError(
                f"name: must match [A-Za-z0-9][A-Za-z0-9._-]{{0,63}} (a safe path "
                f"segment with no '/', '..' or control characters), got {name!r}"
            )

    data = _validate_data(mapping.get("data"), "data")

    cache_dir = _validate_str("cache_dir", mapping.get("cache_dir", DEFAULT_CACHE_DIR))
    algos_dir = _validate_str("algos_dir", mapping.get("algos_dir", DEFAULT_ALGOS_DIR))
    out_dir = _validate_str("out_dir", mapping.get("out_dir", DEFAULT_OUT_DIR))

    workers_raw = mapping.get("workers")
    workers = (
        _default_workers()
        if workers_raw is None
        else _validate_int("workers", workers_raw, minimum=1)
    )

    spread_pips = _validate_spread("spread_pips", mapping.get("spread_pips", DEFAULT_SPREAD_PIPS))

    algorithms_raw = mapping.get("algorithms")
    if not isinstance(algorithms_raw, list) or not algorithms_raw:
        raise ConfigError("algorithms: must be a non-empty list")
    algorithms = tuple(
        _validate_algorithm(item, f"algorithms[{i}]") for i, item in enumerate(algorithms_raw)
    )

    instruments_raw = mapping.get("instruments")
    if not isinstance(instruments_raw, list) or not instruments_raw:
        raise ConfigError("instruments: must be a non-empty list")
    instruments = tuple(
        _validate_instrument(f"instruments[{i}]", item) for i, item in enumerate(instruments_raw)
    )

    granularities_raw = mapping.get("granularities")
    if not isinstance(granularities_raw, list) or not granularities_raw:
        raise ConfigError("granularities: must be a non-empty list")
    granularities = tuple(
        _validate_granularity(f"granularities[{i}]", item)
        for i, item in enumerate(granularities_raw)
    )

    ranges_raw = mapping.get("ranges")
    if not isinstance(ranges_raw, list) or not ranges_raw:
        raise ConfigError("ranges: must be a non-empty list")
    ranges = tuple(_validate_range(item, f"ranges[{i}]") for i, item in enumerate(ranges_raw))

    return RunConfig(
        name=name,
        data=data,
        cache_dir=cache_dir,
        algos_dir=algos_dir,
        out_dir=out_dir,
        workers=workers,
        spread_pips=spread_pips,
        algorithms=algorithms,
        instruments=instruments,
        granularities=granularities,
        ranges=ranges,
    )


def load_config(path: str | Path) -> RunConfig:
    """Load a YAML (`.yaml`/`.yml`) or JSON (`.json`) run config file.

    Raises `ConfigError` for an unsupported extension, a top-level value
    that is not a mapping, an unknown key, or any other validation
    failure, with the field path at the start of the message.
    `ConfigError` is also raised -- instead of letting a raw exception
    escape -- for every way reading or parsing the file can fail: a
    missing file, a directory given as the path, a non-UTF-8 file, a
    YAML or JSON syntax error, or a value only parsing reveals is bad
    (e.g. a YAML date like `2024-02-30` that is not a real calendar
    date). In every case the message starts with the file path.

    YAML is parsed with a `yaml.SafeLoader` subclass only (see
    `_ConfigLoader`); `yaml.load`/`yaml.unsafe_load`/`yaml.full_load`
    with an unsafe loader are never used, so a config file can never
    construct an arbitrary Python object.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"{path}: config file not found") from None
    except IsADirectoryError:
        raise ConfigError(f"{path}: is a directory, not a config file") from None
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{path}: cannot read config file: {exc}") from None
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read config file: {exc}") from None

    if suffix in (".yaml", ".yml"):
        try:
            raw = yaml.load(text, Loader=_ConfigLoader)  # noqa: S506 - SafeLoader subclass
        except yaml.MarkedYAMLError as exc:
            mark = exc.problem_mark
            loc = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
            problem = exc.problem or str(exc)
            raise ConfigError(f"{path}: invalid YAML{loc}: {problem}") from None
        except yaml.YAMLError as exc:
            raise ConfigError(f"{path}: invalid YAML: {exc}") from None
        except (ValueError, TypeError, RecursionError) as exc:
            raise ConfigError(f"{path}: invalid YAML: {exc}") from None
        except Exception as exc:  # noqa: BLE001 - F1: PyYAML's constructors for
            # some tags (e.g. `!!bool foo`) raise a bare KeyError/other
            # exception instead of yaml.YAMLError/ValueError/TypeError/
            # RecursionError; without this catch-all it would escape
            # load_config as an uncaught, un-ConfigError'd exception.
            raise ConfigError(f"{path}: invalid YAML: {exc}") from None
    elif suffix == ".json":
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path}: invalid JSON: {exc}") from None
        except (ValueError, TypeError, RecursionError) as exc:
            raise ConfigError(f"{path}: invalid JSON: {exc}") from None
    else:
        raise ConfigError(
            f"{path}: unsupported config file extension {path.suffix!r} "
            "(expected .yaml, .yml or .json)"
        )
    if raw is None:
        raw = {}
    return _run_config_from_dict(raw)


def _parse_cli_param(item: str) -> tuple[str, Any]:
    key, sep, raw_value = item.partition("=")
    if not sep:
        raise ConfigError(f"--param {item!r}: must be of the form key=value")
    if not key:
        raise ConfigError(f"--param {item!r}: key must not be empty")
    # §3.10: "--param values are parsed as YAML scalars." Use the same
    # `_ConfigLoader` as the file form so dates stay plain strings (YAML/
    # flags parity) and no YAML 1.1 timestamp resolver runs during parsing.
    try:
        value = yaml.load(raw_value, Loader=_ConfigLoader)  # noqa: S506 - SafeLoader subclass
    except (yaml.YAMLError, ValueError, TypeError, RecursionError) as exc:
        raise ConfigError(f"--param {item!r}: invalid YAML scalar: {exc}") from None
    except Exception as exc:  # noqa: BLE001 - F1: same catch-all as load_config's
        # YAML branch, for the same reason (a PyYAML tag constructor
        # raising something other than YAMLError/ValueError/TypeError/
        # RecursionError, e.g. `!!int ''`).
        raise ConfigError(f"--param {item!r}: invalid YAML scalar: {exc}") from None
    if not isinstance(value, bool | int | float | str) and value is not None:
        raise ConfigError(f"--param {item!r}: value must be a scalar, got {type(value).__name__}")
    return key, value


def config_from_args(ns: object) -> RunConfig:
    """Build a `RunConfig` from a parsed CLI-flags namespace (docs/PLAN.md §3.10).

    `ns` is read with `getattr`/defaults, so any object with the right
    attributes works (an `argparse.Namespace`, a `types.SimpleNamespace`, or a
    test double). Expected attributes, all optional unless noted:

    - `algo` (str, required): the single algorithm name.
    - `param` (list[str]): repeated `key=value` strings, parsed as YAML
      scalars, collected into that algorithm's `params`.
    - `instrument` (list[str], required, non-empty): `-i`.
    - `granularity` (list[str], required, non-empty): `-g`.
    - `from_`, `to` (str, required): the single date range.
    - `spread` (float | None): top-level `spread_pips`.
    - `synthetic` (bool): `data.source = "synthetic"` when true, else `"oanda"`.
    - `seed` (int | None): `data.seed`.
    - `cache_dir`, `algos_dir`, `out_dir` (str | None).
    - `workers` (int | None).
    - `name` (str | None).

    Builds exactly the same kind of raw mapping `load_config` would get from
    a file, then validates it through the same code path, so the flags form
    and the file form of an equivalent config produce an equal `RunConfig`.
    """
    algo_name = getattr(ns, "algo", None)
    if not algo_name:
        raise ConfigError("algo: required when using CLI flags")

    params: dict[str, Any] = {}
    for item in getattr(ns, "param", None) or []:
        key, value = _parse_cli_param(item)
        params[key] = value

    algorithm: dict[str, Any] = {"name": algo_name, "params": params}
    spread = getattr(ns, "spread", None)

    raw: dict[str, Any] = {
        "data": {
            "source": "synthetic" if getattr(ns, "synthetic", False) else "oanda",
        },
        "algorithms": [algorithm],
        "instruments": list(getattr(ns, "instrument", None) or []),
        "granularities": list(getattr(ns, "granularity", None) or []),
        "ranges": [{"from": getattr(ns, "from_", None), "to": getattr(ns, "to", None)}],
    }

    seed = getattr(ns, "seed", None)
    if seed is not None:
        raw["data"]["seed"] = seed
    if spread is not None:
        raw["spread_pips"] = spread

    name = getattr(ns, "name", None)
    if name is not None:
        raw["name"] = name
    cache_dir = getattr(ns, "cache_dir", None)
    if cache_dir is not None:
        raw["cache_dir"] = cache_dir
    algos_dir = getattr(ns, "algos_dir", None)
    if algos_dir is not None:
        raw["algos_dir"] = algos_dir
    out_dir = getattr(ns, "out_dir", None)
    if out_dir is not None:
        raw["out_dir"] = out_dir
    workers = getattr(ns, "workers", None)
    if workers is not None:
        raw["workers"] = workers

    return _run_config_from_dict(raw)
