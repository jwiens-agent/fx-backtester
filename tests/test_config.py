"""Tests for fxbt.config (docs/PLAN.md §8 T14, contract §3.10)."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
import yaml

from fxbt.config import (
    AlgorithmConfig,
    ConfigError,
    DataConfig,
    RangeConfig,
    config_from_args,
    load_config,
)

YAML_TEXT = """
name: majors-h1-m15
data:
  source: oanda
cache_dir: .fxbt/cache
algos_dir: algos
out_dir: reports
workers: 2
spread_pips: {EUR_USD: 1.2, default: 0.8}
algorithms:
  - name: sma_cross
    params: {fast: 10, slow: 30}
  - name: donchian_atr
    params: {period: 20}
    spread_pips: 1.0
instruments: [EUR_USD, USD_JPY]
granularities: [H1, M15]
ranges:
  - {from: 2024-01-01, to: 2024-07-01}
"""


def _as_dict(text: str) -> dict:
    return yaml.safe_load(text)


def test_yaml_and_json_forms_give_equal_run_configs(tmp_path) -> None:
    yaml_path = tmp_path / "cfg.yaml"
    yaml_path.write_text(YAML_TEXT)

    json_path = tmp_path / "cfg.json"
    json_path.write_text(json.dumps(_as_dict(YAML_TEXT), default=str))

    cfg_yaml = load_config(yaml_path)
    cfg_json = load_config(json_path)
    assert cfg_yaml == cfg_json


def test_load_config_full_shape(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_text(YAML_TEXT)
    cfg = load_config(path)

    assert cfg.name == "majors-h1-m15"
    assert cfg.data == DataConfig(source="oanda", seed=None)
    assert cfg.cache_dir == ".fxbt/cache"
    assert cfg.algos_dir == "algos"
    assert cfg.out_dir == "reports"
    assert cfg.workers == 2
    assert cfg.spread_pips == {"EUR_USD": 1.2, "default": 0.8}
    assert cfg.algorithms == (
        AlgorithmConfig(name="sma_cross", params={"fast": 10, "slow": 30}, spread_pips=None),
        AlgorithmConfig(name="donchian_atr", params={"period": 20}, spread_pips=1.0),
    )
    assert cfg.instruments == ("EUR_USD", "USD_JPY")
    assert cfg.granularities == ("H1", "M15")
    assert len(cfg.ranges) == 1
    assert isinstance(cfg.ranges[0], RangeConfig)


def test_defaults_when_optional_keys_are_omitted(tmp_path) -> None:
    minimal = {
        "algorithms": [{"name": "sma_cross"}],
        "instruments": ["EUR_USD"],
        "granularities": ["H1"],
        "ranges": [{"from": "2024-01-01", "to": "2024-02-01"}],
    }
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(minimal))
    cfg = load_config(path)

    assert cfg.name is None
    assert cfg.data.source == "oanda"
    assert cfg.data.seed is None
    assert cfg.cache_dir == ".fxbt/cache"
    assert cfg.algos_dir == "algos"
    assert cfg.out_dir == "reports"
    assert cfg.spread_pips == 0.0
    assert cfg.algorithms[0].params == {}
    assert cfg.algorithms[0].spread_pips is None


def test_unsupported_extension_raises(tmp_path) -> None:
    path = tmp_path / "cfg.toml"
    path.write_text("x = 1")
    with pytest.raises(ConfigError, match="unsupported config file extension"):
        load_config(path)


# ---------------------------------------------------------------------------
# R2(a) (T14 correction round 1): `name` is a safe path segment.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_name",
    ["../../etc/x", "/etc/passwd", "..", "a/b", "a\\b", "", "a\nb", "a b"],
)
def test_bad_name_rejected(tmp_path, bad_name) -> None:
    with pytest.raises(ConfigError, match=r"^name: "):
        _write_and_load(tmp_path, _base_config(name=bad_name))


@pytest.mark.parametrize("good_name", ["majors-h1", "run.1", "A_b-C.9", "x"])
def test_good_name_accepted(tmp_path, good_name) -> None:
    cfg = _write_and_load(tmp_path, _base_config(name=good_name))
    assert cfg.name == good_name


def test_yaml_loader_is_safe_load_only(tmp_path) -> None:
    """A config file can never trigger an unsafe YAML constructor.

    `load_config`'s custom `_ConfigLoader` is a `yaml.SafeLoader`
    subclass that adds no constructor for any tag (it only removes the
    implicit timestamp resolver -- see R1 of T14 correction round 1), so
    it can never build an arbitrary Python object. This is pinned by
    `test_python_tag_is_rejected_as_config_error` below, which would
    fail under a mutant that switches to `yaml.load`/`yaml.unsafe_load`/
    `yaml.full_load` with an unsafe loader: such a loader would at least
    try to construct the `!!python/object/apply` target instead of
    raising a YAML error.
    """
    from fxbt.config import _ConfigLoader

    assert issubclass(_ConfigLoader, yaml.SafeLoader)
    assert not issubclass(_ConfigLoader, yaml.UnsafeLoader | yaml.FullLoader)


# ---------------------------------------------------------------------------
# Structural validation errors (field path + message)
# ---------------------------------------------------------------------------


def _write_and_load(tmp_path, data: dict):
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(data))
    return load_config(path)


def _base_config(**overrides) -> dict:
    cfg = {
        "algorithms": [{"name": "sma_cross", "params": {"fast": 10, "slow": 30}}],
        "instruments": ["EUR_USD"],
        "granularities": ["H1"],
        "ranges": [{"from": "2024-01-01", "to": "2024-02-01"}],
    }
    cfg.update(overrides)
    return cfg


def test_unknown_top_level_key(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"<config>\.bogus: unknown key"):
        _write_and_load(tmp_path, _base_config(bogus=1))


def test_unknown_data_key(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"data\.weird: unknown key"):
        _write_and_load(tmp_path, _base_config(data={"weird": True}))


def test_unknown_algorithm_entry_key(tmp_path) -> None:
    cfg = _base_config()
    cfg["algorithms"][0]["bogus"] = 1
    with pytest.raises(ConfigError, match=r"algorithms\[0\]\.bogus: unknown key"):
        _write_and_load(tmp_path, cfg)


def test_unknown_range_key(tmp_path) -> None:
    cfg = _base_config(ranges=[{"from": "2024-01-01", "to": "2024-02-01", "bogus": 1}])
    with pytest.raises(ConfigError, match=r"ranges\[0\]\.bogus: unknown key"):
        _write_and_load(tmp_path, cfg)


def test_bad_instrument_format(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"instruments\[0\]: invalid instrument name"):
        _write_and_load(tmp_path, _base_config(instruments=["eurusd"]))


def test_bad_granularity(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"granularities\[0\]: invalid granularity"):
        _write_and_load(tmp_path, _base_config(granularities=["H5"]))


def test_from_not_before_to(tmp_path) -> None:
    cfg = _base_config(ranges=[{"from": "2024-07-01", "to": "2024-01-01"}])
    with pytest.raises(ConfigError, match=r"ranges\[0\]: from must be before to"):
        _write_and_load(tmp_path, cfg)


def test_from_equal_to_is_rejected(tmp_path) -> None:
    """from == to is also rejected: the range must be non-empty."""
    cfg = _base_config(ranges=[{"from": "2024-01-01", "to": "2024-01-01"}])
    with pytest.raises(ConfigError, match=r"ranges\[0\]: from must be before to"):
        _write_and_load(tmp_path, cfg)


def test_empty_algorithms_list_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match="algorithms: must be a non-empty list"):
        _write_and_load(tmp_path, _base_config(algorithms=[]))


def test_empty_instruments_list_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match="instruments: must be a non-empty list"):
        _write_and_load(tmp_path, _base_config(instruments=[]))


def test_empty_granularities_list_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match="granularities: must be a non-empty list"):
        _write_and_load(tmp_path, _base_config(granularities=[]))


def test_empty_ranges_list_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match="ranges: must be a non-empty list"):
        _write_and_load(tmp_path, _base_config(ranges=[]))


def test_algorithm_missing_name_key(tmp_path) -> None:
    cfg = _base_config(algorithms=[{"params": {}}])
    with pytest.raises(ConfigError, match=r"algorithms\[0\]: missing required key 'name'"):
        _write_and_load(tmp_path, cfg)


def test_range_missing_from_key(tmp_path) -> None:
    cfg = _base_config(ranges=[{"to": "2024-02-01"}])
    with pytest.raises(ConfigError, match=r"ranges\[0\]: missing required key 'from'"):
        _write_and_load(tmp_path, cfg)


def test_range_missing_to_key(tmp_path) -> None:
    cfg = _base_config(ranges=[{"from": "2024-01-01"}])
    with pytest.raises(ConfigError, match=r"ranges\[0\]: missing required key 'to'"):
        _write_and_load(tmp_path, cfg)


def test_top_level_must_be_a_mapping(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump([1, 2, 3]))
    with pytest.raises(ConfigError, match="must be a mapping"):
        load_config(path)


def test_empty_file_is_a_config_error(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_text("")
    with pytest.raises(ConfigError):
        load_config(path)


# ---------------------------------------------------------------------------
# R1 (T14 correction round 1): every read/parse failure is a ConfigError
# whose message starts with the file path or field path, raised `from
# None`. One test per row of the architect's table
# (PR #16, https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7286801297).
# ---------------------------------------------------------------------------


def test_yaml_syntax_error_is_config_error(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_text("algorithms: [{name: sma_cross}\n  bad: [1, 2\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_python_tag_is_rejected_as_config_error(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_text("!!python/object/apply:builtins.list\n- [1]\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_truncated_json_is_config_error(tmp_path) -> None:
    path = tmp_path / "cfg.json"
    path.write_text('{"algorithms": [{"name": "sma_cross"')
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_yaml_invalid_calendar_date_is_config_error_with_field_path(tmp_path) -> None:
    """`to: 2024-02-30` (written LITERALLY, unquoted) is not a valid
    calendar date. `yaml.safe_dump` would quote this string because it
    matches YAML's timestamp resolver pattern, which would make the test
    pass even without `_ConfigLoader` (mutant L1: reverting to plain
    `yaml.SafeLoader`) -- so the YAML text is written by hand here, with
    the date bare. Thanks to `_ConfigLoader` (R1), the value reaches
    `parse_utc` as the plain string `\"2024-02-30\"`, exactly like the
    JSON form would, so the error names the field path `ranges[0].to`
    instead of escaping as a bare `ValueError: day is out of range for
    month` from inside `yaml.load`.

    Kills mutant L1 (`_ConfigLoader` -> `yaml.SafeLoader`): with the
    timestamp resolver active, `yaml.load` itself raises `ValueError`
    while constructing the implicit timestamp, before `ConfigError` with
    the `ranges[0].to` field path is ever raised.
    """
    path = tmp_path / "cfg.yaml"
    path.write_text(
        "algorithms:\n"
        "  - {name: sma_cross, params: {fast: 10, slow: 30}}\n"
        "instruments: [EUR_USD]\n"
        "granularities: [H1]\n"
        "ranges:\n"
        "  - {from: 2024-01-01, to: 2024-02-30}\n"
    )
    with pytest.raises(ConfigError, match=r"ranges\[0\]\.to:"):
        load_config(path)


def test_yaml_int_tag_bad_value_is_config_error(tmp_path) -> None:
    """YAML `!!int abc` raises a raw `ValueError` from inside `yaml.load`
    (the int constructor calls `int("abc")`) unless `load_config` wraps
    it. Kills mutant: removing the `except (ValueError, TypeError,
    RecursionError)` clause added to the YAML branch in R1 (F2); without
    it this raw `ValueError` escapes `load_config` instead of becoming a
    `ConfigError` naming the file path.
    """
    path = tmp_path / "cfg.yaml"
    path.write_text("workers: !!int abc\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_yaml_timestamp_tag_bad_calendar_date_is_config_error(tmp_path) -> None:
    """An explicit `!!timestamp` tag bypasses `_ConfigLoader`'s removed
    *implicit* resolver (the tag is explicit), so PyYAML's timestamp
    constructor still runs and raises a raw `ValueError` for an invalid
    calendar date. Kills the same R1/F2 `ValueError` catch in the YAML
    branch of `load_config` as the test above, via a different trigger
    (an explicit tag instead of the implicit resolver).
    """
    path = tmp_path / "cfg.yaml"
    path.write_text("name: !!timestamp 2024-02-30\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_yaml_5000_digit_integer_is_config_error(tmp_path) -> None:
    """A 5000-digit integer literal exceeds Python's (and PyYAML's)
    default integer-string conversion length limit, raising a raw
    `ValueError: Exceeds the limit (4300 digits) ...` while `yaml.load`
    itself resolves the scalar to an int -- before `_validate_number`
    ever runs. Kills the R1/F2 `ValueError` catch in the YAML branch.
    """
    path = tmp_path / "cfg.yaml"
    path.write_text(f"spread_pips: {'9' * 5000}\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_json_5000_digit_integer_is_config_error(tmp_path) -> None:
    """Same as the YAML case, but via `json.loads`: a 5000-digit integer
    literal raises a raw `ValueError` from the int-string conversion
    limit. Kills the R1/F2 `ValueError` catch in the JSON branch of
    `load_config`.
    """
    path = tmp_path / "cfg.json"
    path.write_text(f'{{"spread_pips": {"9" * 5000}}}')
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_json_deeply_nested_is_config_error(tmp_path) -> None:
    """Deeply nested JSON (100000 levels of `[`) exhausts the C stack
    during `json.loads`'s recursive descent and raises a raw
    `RecursionError`. Kills the R1/F2 `RecursionError` catch in the JSON
    branch of `load_config`.
    """
    path = tmp_path / "cfg.json"
    path.write_text("[" * 100_000)
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_huge_number_overflow_is_config_error(tmp_path) -> None:
    cfg = _base_config(spread_pips=int("9" * 400))
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ConfigError, match=r"spread_pips: must be a finite number"):
        load_config(path)


def test_non_utf8_file_is_config_error(tmp_path) -> None:
    path = tmp_path / "cfg.yaml"
    path.write_bytes(b"name: \xff\xfe bad bytes\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_missing_file_is_config_error(tmp_path) -> None:
    path = tmp_path / "does_not_exist.yaml"
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_directory_path_is_config_error(tmp_path) -> None:
    directory = tmp_path / "a_directory.yaml"
    directory.mkdir()
    with pytest.raises(ConfigError, match=re.escape(str(directory))):
        load_config(directory)


def test_cli_param_bad_yaml_is_config_error() -> None:
    with pytest.raises(ConfigError, match=r"--param 'fast=\[': "):
        config_from_args(_ns(param=["fast=["]))


def test_config_error_chains_are_raised_from_none(tmp_path) -> None:
    """Every R1 error is raised with `from None`: it has no `__cause__`
    pointing back at the original YAML/JSON/OS exception."""
    path = tmp_path / "does_not_exist.yaml"
    with pytest.raises(ConfigError) as excinfo:
        load_config(path)
    assert excinfo.value.__cause__ is None


# ---------------------------------------------------------------------------
# workers
# ---------------------------------------------------------------------------


def test_workers_default_is_min_4_cpu_count(tmp_path, monkeypatch) -> None:
    import os

    monkeypatch.setattr(os, "cpu_count", lambda: 2)
    cfg = _write_and_load(tmp_path, _base_config())
    assert cfg.workers == 2

    monkeypatch.setattr(os, "cpu_count", lambda: 64)
    cfg = _write_and_load(tmp_path, _base_config())
    assert cfg.workers == 4


def test_workers_zero_is_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"workers: must be an int"):
        _write_and_load(tmp_path, _base_config(workers=0))


def test_workers_bool_is_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"workers: must be an int"):
        _write_and_load(tmp_path, _base_config(workers=True))


def test_workers_float_is_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"workers: must be an int"):
        _write_and_load(tmp_path, _base_config(workers=2.5))


# ---------------------------------------------------------------------------
# spread_pips: scalar, mapping, invalid values
# ---------------------------------------------------------------------------


def test_spread_pips_scalar(tmp_path) -> None:
    cfg = _write_and_load(tmp_path, _base_config(spread_pips=0.8))
    assert cfg.spread_pips == 0.8


def test_spread_pips_mapping(tmp_path) -> None:
    cfg = _write_and_load(tmp_path, _base_config(spread_pips={"EUR_USD": 1.2, "default": 0.8}))
    assert cfg.spread_pips == {"EUR_USD": 1.2, "default": 0.8}


def test_spread_pips_mapping_bad_instrument_key(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"spread_pips\.eurusd: invalid instrument name"):
        _write_and_load(tmp_path, _base_config(spread_pips={"eurusd": 1.0}))


def test_spread_pips_negative_is_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"spread_pips: must be a finite number >= 0.0"):
        _write_and_load(tmp_path, _base_config(spread_pips=-1.0))


def test_spread_pips_bool_is_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"spread_pips: must be a number"):
        _write_and_load(tmp_path, _base_config(spread_pips=True))


def test_spread_pips_nan_is_rejected(tmp_path) -> None:
    cfg = _base_config()
    cfg["spread_pips"] = float("nan")
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ConfigError, match=r"spread_pips: must be a finite number"):
        load_config(path)


def test_spread_pips_inf_is_rejected(tmp_path) -> None:
    cfg = _base_config()
    cfg["spread_pips"] = float("inf")
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ConfigError, match=r"spread_pips: must be a finite number"):
        load_config(path)


def test_per_algorithm_spread_override(tmp_path) -> None:
    cfg = _base_config()
    cfg["algorithms"][0]["spread_pips"] = 1.0
    cfg = _write_and_load(tmp_path, cfg)
    assert cfg.algorithms[0].spread_pips == 1.0


def test_per_algorithm_spread_negative_rejected(tmp_path) -> None:
    cfg = _base_config()
    cfg["algorithms"][0]["spread_pips"] = -0.5
    with pytest.raises(ConfigError, match=r"algorithms\[0\]\.spread_pips: must be a finite"):
        _write_and_load(tmp_path, cfg)


def test_spread_pips_mapping_negative_instrument_rejected(tmp_path) -> None:
    """R4/M12: a negative value *inside* a per-instrument mapping is
    rejected too, not just a negative scalar."""
    with pytest.raises(ConfigError, match=r"spread_pips\.EUR_USD: must be a finite number >= 0"):
        _write_and_load(tmp_path, _base_config(spread_pips={"EUR_USD": -1}))


def test_per_algorithm_spread_pips_mapping_negative_instrument_rejected(tmp_path) -> None:
    """R4/M12, algorithm-override form of the same mapping check."""
    cfg = _base_config()
    cfg["algorithms"][0]["spread_pips"] = {"EUR_USD": -1}
    with pytest.raises(
        ConfigError,
        match=r"algorithms\[0\]\.spread_pips\.EUR_USD: must be a finite number >= 0",
    ):
        _write_and_load(tmp_path, cfg)


# ---------------------------------------------------------------------------
# data.source / data.seed
# ---------------------------------------------------------------------------


def test_data_source_synthetic_with_seed(tmp_path) -> None:
    cfg = _write_and_load(tmp_path, _base_config(data={"source": "synthetic", "seed": 42}))
    assert cfg.data == DataConfig(source="synthetic", seed=42)


def test_data_source_unknown_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"data\.source: unknown data source"):
        _write_and_load(tmp_path, _base_config(data={"source": "live"}))


def test_data_seed_bool_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"data\.seed: must be an int"):
        _write_and_load(tmp_path, _base_config(data={"source": "synthetic", "seed": True}))


def test_data_seed_negative_rejected(tmp_path) -> None:
    with pytest.raises(ConfigError, match=r"data\.seed: must be an int >= 0"):
        _write_and_load(tmp_path, _base_config(data={"source": "synthetic", "seed": -1}))


# ---------------------------------------------------------------------------
# config_from_args: CLI flags form
# ---------------------------------------------------------------------------


def _ns(**kwargs) -> SimpleNamespace:
    defaults = dict(
        algo="sma_cross",
        param=["fast=10", "slow=30"],
        instrument=["EUR_USD", "USD_JPY"],
        granularity=["H1", "M15"],
        from_="2024-01-01",
        to="2024-07-01",
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_flags_form_matches_file_form(tmp_path) -> None:
    cfg_from_args = config_from_args(_ns())

    file_cfg = _base_config(
        algorithms=[{"name": "sma_cross", "params": {"fast": 10, "slow": 30}}],
        instruments=["EUR_USD", "USD_JPY"],
        granularities=["H1", "M15"],
        ranges=[{"from": "2024-01-01", "to": "2024-07-01"}],
    )
    cfg_from_file = _write_and_load(tmp_path, file_cfg)

    assert cfg_from_args == cfg_from_file


def test_flags_form_requires_algo() -> None:
    with pytest.raises(ConfigError, match="algo: required"):
        config_from_args(_ns(algo=None))


def test_flags_param_parsed_as_yaml_scalar() -> None:
    cfg = config_from_args(_ns(param=["fast=10", "label=hello"]))
    assert cfg.algorithms[0].params == {"fast": 10, "label": "hello"}


def test_flags_param_without_equals_is_an_error() -> None:
    with pytest.raises(ConfigError, match=r"--param 'fast': must be of the form key=value"):
        config_from_args(_ns(param=["fast"]))


def test_flags_param_calendar_date_value_stays_a_string() -> None:
    """`--param fast=2024-02-30` has a date-shaped value that is not
    even a valid calendar day (there is no Feb 30th). With plain
    `yaml.safe_load` (the pre-R2 behavior) PyYAML's implicit timestamp
    resolver still tries to build a `datetime.date` from it and raises a
    raw `ValueError: day is out of range for month`, which escaped
    `_parse_cli_param` entirely (architect's probe table, round 2).
    `_parse_cli_param` now parses with `yaml.load(raw, Loader=
    _ConfigLoader)` (R2) -- the same loader `load_config` uses for files
    -- so the implicit timestamp resolver never runs and the value stays
    the plain string `\"2024-02-30\"`, exactly like `params: {fast:
    2024-02-30}` in a config file would (YAML/flags parity, §3.10). No
    `ConfigError` is raised: `config.py` does not validate algorithm
    param *values* (that is deferred to the algorithm itself, per T15),
    only that the raw scalar form is one of `None | bool | int | float
    | str`.

    Kills mutant: `_parse_cli_param` parsing with plain `yaml.safe_load`
    (R2 reverted) -- that raises a bare `ValueError` instead of
    returning the string, so this test's `config_from_args` call would
    raise instead of succeeding.
    """
    cfg = config_from_args(_ns(param=["fast=2024-02-30"]))
    assert cfg.algorithms[0].params["fast"] == "2024-02-30"
    assert isinstance(cfg.algorithms[0].params["fast"], str)


def test_flags_param_int_tag_bad_value_is_config_error() -> None:
    """`--param fast=!!int abc` raises a raw `ValueError` from PyYAML's
    int constructor unless `_parse_cli_param` catches it. Kills the R2
    `(yaml.YAMLError, ValueError, TypeError, RecursionError)` catch
    added to `_parse_cli_param`.
    """
    with pytest.raises(ConfigError, match=r"--param 'fast=!!int abc': "):
        config_from_args(_ns(param=["fast=!!int abc"]))


def test_flags_param_5000_digit_integer_is_config_error() -> None:
    """A 5000-digit `--param` integer exceeds Python's int-string
    conversion length limit, raising a raw `ValueError` from inside
    `yaml.load`. Kills the same R2 `ValueError` catch in
    `_parse_cli_param` via a different trigger (overflow, not a bad
    tag).
    """
    digits = "9" * 5000
    with pytest.raises(ConfigError, match=re.escape(f"--param 'fast={digits}': ")):
        config_from_args(_ns(param=[f"fast={digits}"]))


def test_flags_param_set_tag_is_rejected_as_not_a_scalar() -> None:
    """`--param fast=!!set {a}` parses to a Python `set`, which is not
    one of the §3.10 YAML scalar types (`None | bool | int | float |
    str`). Kills mutant: the R2 scalar check reverted to only rejecting
    `list | dict` (the pre-fix check), which lets a `set` (and `bytes`
    from `!!binary`) through unrejected.
    """
    with pytest.raises(
        ConfigError, match=r"--param 'fast=!!set \{a\}': value must be a scalar, got set"
    ):
        config_from_args(_ns(param=["fast=!!set {a}"]))


def test_flags_param_date_value_stays_a_string_like_the_file_form() -> None:
    """`--param start=2024-01-05` must give the plain string
    `\"2024-01-05\"`, exactly like the same value written in a config
    file would (YAML/flags parity, §3.10). Kills mutant: `_parse_cli_param`
    parsing with plain `yaml.safe_load` (or any loader that keeps the
    implicit timestamp resolver), which would instead construct a
    `datetime.date(2024, 1, 5)` object here.
    """
    cfg = config_from_args(_ns(param=["start=2024-01-05"]))
    assert cfg.algorithms[0].params["start"] == "2024-01-05"
    assert isinstance(cfg.algorithms[0].params["start"], str)


# ---------------------------------------------------------------------------
# R2(b) (T14 correction round 1): --param values must be YAML scalars.
# ---------------------------------------------------------------------------


def test_flags_param_list_value_rejected() -> None:
    with pytest.raises(ConfigError, match=r"--param 'fast=\[1, 2\]': value must be a scalar"):
        config_from_args(_ns(param=["fast=[1, 2]"]))


def test_flags_param_dict_value_rejected() -> None:
    with pytest.raises(ConfigError, match=r"--param 'fast=a: b': value must be a scalar"):
        config_from_args(_ns(param=["fast=a: b"]))


def test_flags_synthetic_and_seed() -> None:
    cfg = config_from_args(_ns(synthetic=True, seed=7))
    assert cfg.data == DataConfig(source="synthetic", seed=7)


def test_flags_default_source_is_oanda() -> None:
    cfg = config_from_args(_ns())
    assert cfg.data.source == "oanda"


def test_flags_spread_override() -> None:
    cfg = config_from_args(_ns(spread=0.8))
    assert cfg.spread_pips == 0.8


def test_flags_overrides_name_cache_out_algos_workers() -> None:
    cfg = config_from_args(
        _ns(
            name="my-run",
            cache_dir="/tmp/cache",
            algos_dir="/tmp/algos",
            out_dir="/tmp/out",
            workers=2,
        )
    )
    assert cfg.name == "my-run"
    assert cfg.cache_dir == "/tmp/cache"
    assert cfg.algos_dir == "/tmp/algos"
    assert cfg.out_dir == "/tmp/out"
    assert cfg.workers == 2


def test_flags_bad_instrument_still_validated() -> None:
    with pytest.raises(ConfigError, match=r"instruments\[0\]: invalid instrument name"):
        config_from_args(_ns(instrument=["eurusd"]))


def test_flags_from_after_to_still_validated() -> None:
    with pytest.raises(ConfigError, match=r"ranges\[0\]: from must be before to"):
        config_from_args(_ns(from_="2024-07-01", to="2024-01-01"))


# ---------------------------------------------------------------------------
# RunConfig is a plain, equality-comparable dataclass
# ---------------------------------------------------------------------------


def test_run_config_is_frozen() -> None:
    cfg = config_from_args(_ns())
    with pytest.raises(Exception):  # noqa: B017 - dataclasses.FrozenInstanceError
        cfg.name = "changed"


def test_run_config_equality_is_by_value(tmp_path) -> None:
    cfg1 = config_from_args(_ns())
    cfg2 = config_from_args(_ns())
    assert cfg1 == cfg2
    assert cfg1 is not cfg2


# ---------------------------------------------------------------------------
# F1 (T15 carry-over): a PyYAML tag constructor raising something other than
# yaml.YAMLError/ValueError/TypeError/RecursionError must still become a
# ConfigError naming the file or flag, not a bare uncaught exception.
# ---------------------------------------------------------------------------


def test_bad_bool_tag_in_yaml_file_is_a_config_error(tmp_path) -> None:
    """`!!bool foo` makes PyYAML's SafeConstructor.construct_yaml_bool raise
    a bare `KeyError('foo')` (its `bool_values` lookup has no 'foo' key),
    which escapes `yaml.load` as a plain `KeyError`, not a
    `yaml.YAMLError`/`ValueError`/`TypeError`/`RecursionError`. Without the
    F1 `except Exception` catch-all in `load_config`'s YAML branch, this
    would propagate out of `load_config` as an uncaught `KeyError` instead
    of a `ConfigError` naming the file.
    """
    path = tmp_path / "cfg.yaml"
    path.write_text("name: !!bool foo\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_config(path)


def test_flags_param_bad_int_tag_empty_value_is_a_config_error() -> None:
    """`--param fast=!!int ''` makes PyYAML's SafeConstructor.construct_yaml_int
    raise a bare `IndexError('string index out of range')` for the empty
    sign-prefix lookup, not a `yaml.YAMLError`/`ValueError`/`TypeError`/
    `RecursionError`. Without the F1 `except Exception` catch-all in
    `_parse_cli_param`, this would propagate as an uncaught `IndexError`
    instead of a `ConfigError` naming the `--param` flag.
    """
    with pytest.raises(ConfigError, match=r"--param \"fast=!!int ''\": "):
        config_from_args(_ns(param=["fast=!!int ''"]))
