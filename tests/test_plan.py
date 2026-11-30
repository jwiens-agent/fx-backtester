"""Tests for fxbt.batch.plan (docs/PLAN.md §8 T14, contract §3.12)."""

from __future__ import annotations

import pickle

import pytest

from fxbt.batch import ConfigError, RunSpec, plan
from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
from fxbt.discovery import BUILTIN_SOURCE, discover


def _cfg(
    *,
    algorithms,
    instruments=("EUR_USD",),
    granularities=("H1",),
    ranges=None,
    spread_pips=0.0,
    data=None,
    cache_dir=".fxbt/cache",
    algos_dir="algos",
    out_dir="reports",
    workers=4,
    name=None,
) -> RunConfig:
    if ranges is None:
        ranges = (RangeConfig(start=_t("2024-01-01"), end=_t("2024-02-01")),)
    return RunConfig(
        name=name,
        data=data or DataConfig(),
        cache_dir=cache_dir,
        algos_dir=algos_dir,
        out_dir=out_dir,
        workers=workers,
        spread_pips=spread_pips,
        algorithms=tuple(algorithms),
        instruments=tuple(instruments),
        granularities=tuple(granularities),
        ranges=tuple(ranges),
    )


def _t(s: str):
    from fxbt.timeutil import parse_utc

    return parse_utc(s)


@pytest.fixture
def registry():
    return discover()


# ---------------------------------------------------------------------------
# Cartesian product: count and order
# ---------------------------------------------------------------------------


def test_cartesian_count_and_nested_order(registry) -> None:
    """2 algorithms x 2 instruments x 2 granularities x 1 range = 8 runs,
    in algorithms -> instruments -> granularities -> ranges nested order."""
    cfg = _cfg(
        algorithms=[
            AlgorithmConfig(name="sma_cross", params={}),
            AlgorithmConfig(name="sma_cross", params={"fast": 5}),
        ],
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1", "M15"),
    )
    specs = plan(cfg, registry)
    assert len(specs) == 8

    # Nested order: the second-level key (instrument) only changes after
    # the first algorithm has been fully expanded over granularities and
    # ranges; this would fail under a mutant that swaps the loop nesting
    # (e.g. instruments outermost).
    expected_order = [
        (0, "EUR_USD", "H1"),
        (0, "EUR_USD", "M15"),
        (0, "USD_JPY", "H1"),
        (0, "USD_JPY", "M15"),
        (1, "EUR_USD", "H1"),
        (1, "EUR_USD", "M15"),
        (1, "USD_JPY", "H1"),
        (1, "USD_JPY", "M15"),
    ]
    actual = [(0 if s.params == {} else 1, s.instrument, s.granularity) for s in specs]
    assert actual == expected_order


def test_single_algorithm_instrument_granularity_range_gives_one_run(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})])
    specs = plan(cfg, registry)
    assert len(specs) == 1


def test_two_ranges_multiply_the_count(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        ranges=[
            RangeConfig(start=_t("2024-01-01"), end=_t("2024-02-01")),
            RangeConfig(start=_t("2024-03-01"), end=_t("2024-04-01")),
        ],
    )
    specs = plan(cfg, registry)
    assert len(specs) == 2


# ---------------------------------------------------------------------------
# run_id: unique, stable, safe
# ---------------------------------------------------------------------------


def test_run_ids_are_unique(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1", "M15"),
    )
    specs = plan(cfg, registry)
    run_ids = [s.run_id for s in specs]
    assert len(run_ids) == len(set(run_ids))


def test_run_id_format_and_stability(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})])
    specs = plan(cfg, registry)
    assert specs[0].run_id == "000-sma_cross-EUR_USD-H1-20240101-20240201"
    # Stable: re-planning the same config gives the same ids.
    specs2 = plan(cfg, registry)
    assert [s.run_id for s in specs2] == [s.run_id for s in specs]


def test_run_id_index_matches_plan_position(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        instruments=("EUR_USD", "USD_JPY"),
    )
    specs = plan(cfg, registry)
    for i, spec in enumerate(specs):
        assert spec.run_id.startswith(f"{i:03d}-")


@pytest.mark.parametrize("instrument", ["EUR_USD", "USD_JPY", "GBP_USD"])
def test_run_id_has_no_path_traversal_characters(registry, instrument) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})], instruments=(instrument,))
    specs = plan(cfg, registry)
    for spec in specs:
        assert "/" not in spec.run_id
        assert ".." not in spec.run_id
        assert "\\" not in spec.run_id


# ---------------------------------------------------------------------------
# Spread resolution
# ---------------------------------------------------------------------------


def test_spread_top_level_number(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})], spread_pips=0.8)
    specs = plan(cfg, registry)
    assert specs[0].spread_pips == 0.8


def test_spread_mapping_with_default(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        instruments=("EUR_USD", "USD_JPY"),
        spread_pips={"EUR_USD": 1.2, "default": 0.8},
    )
    specs = plan(cfg, registry)
    by_instrument = {s.instrument: s.spread_pips for s in specs}
    assert by_instrument == {"EUR_USD": 1.2, "USD_JPY": 0.8}


def test_spread_mapping_no_default_falls_back_to_zero(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        instruments=("USD_JPY",),
        spread_pips={"EUR_USD": 1.2},
    )
    specs = plan(cfg, registry)
    assert specs[0].spread_pips == 0.0


def test_per_algorithm_spread_override_wins_over_top_level(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={}, spread_pips=1.0)],
        spread_pips=0.8,
    )
    specs = plan(cfg, registry)
    assert specs[0].spread_pips == 1.0


def test_algorithm_without_override_uses_top_level(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={}, spread_pips=None)],
        spread_pips=0.8,
    )
    specs = plan(cfg, registry)
    assert specs[0].spread_pips == 0.8


def test_mixed_algorithm_overrides(registry) -> None:
    """One algorithm overrides, the other inherits the top-level value --
    this fails under a mutant that resolves spread once for the whole
    config instead of per algorithm."""
    cfg = _cfg(
        algorithms=[
            AlgorithmConfig(name="sma_cross", params={}, spread_pips=2.0),
            AlgorithmConfig(name="sma_cross", params={"fast": 5}, spread_pips=None),
        ],
        spread_pips=0.8,
    )
    specs = plan(cfg, registry)
    by_params = {str(s.params): s.spread_pips for s in specs}
    assert by_params["{}"] == 2.0
    assert by_params["{'fast': 5}"] == 0.8


# ---------------------------------------------------------------------------
# R3 (T14 correction round 1): synthetic data gets a deterministic
# default seed; oanda has no notion of a seed and stays None.
# ---------------------------------------------------------------------------


def test_synthetic_source_without_seed_defaults_to_zero(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        data=DataConfig(source="synthetic", seed=None),
    )
    specs = plan(cfg, registry)
    assert specs[0].seed == 0


def test_synthetic_source_with_explicit_seed_is_unchanged(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        data=DataConfig(source="synthetic", seed=42),
    )
    specs = plan(cfg, registry)
    assert specs[0].seed == 42


def test_oanda_source_without_seed_stays_none(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        data=DataConfig(source="oanda", seed=None),
    )
    specs = plan(cfg, registry)
    assert specs[0].seed is None


# ---------------------------------------------------------------------------
# R4/M01 (T14 correction round 1): the order test must distinguish
# granularity-major from range-major order, not just algorithm/instrument
# swaps.
# ---------------------------------------------------------------------------


def test_order_distinguishes_granularity_major_from_range_major(registry) -> None:
    """2 granularities x 2 ranges: plan order is granularities outermost,
    ranges innermost (algorithms -> instruments -> granularities ->
    ranges, per docs/PLAN.md §3.12). This fails under a mutant that
    swaps the granularity/range loop nesting, which the pre-R4 order
    test (algorithm/instrument swap only) did not catch."""
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        granularities=("H1", "M15"),
        ranges=[
            RangeConfig(start=_t("2024-01-01"), end=_t("2024-02-01")),
            RangeConfig(start=_t("2024-03-01"), end=_t("2024-04-01")),
        ],
    )
    specs = plan(cfg, registry)
    run_ids = [s.run_id for s in specs]
    assert run_ids == [
        "000-sma_cross-EUR_USD-H1-20240101-20240201",
        "001-sma_cross-EUR_USD-H1-20240301-20240401",
        "002-sma_cross-EUR_USD-M15-20240101-20240201",
        "003-sma_cross-EUR_USD-M15-20240301-20240401",
    ]


# ---------------------------------------------------------------------------
# Unknown algorithm / unknown param
# ---------------------------------------------------------------------------


def test_unknown_algorithm_raises_with_field_path(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="no_such_algo", params={})])
    with pytest.raises(ConfigError, match=r"algorithms\[0\]\.name: unknown algorithm"):
        plan(cfg, registry)


def test_unknown_algorithm_lists_valid_names(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="no_such_algo", params={})])
    with pytest.raises(ConfigError, match="sma_cross"):
        plan(cfg, registry)


def test_unknown_param_raises_with_field_path(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={"fsat": 10})])
    with pytest.raises(
        ConfigError, match=r"algorithms\[0\]\.params\.fsat: unknown parameter for sma_cross"
    ):
        plan(cfg, registry)


def test_unknown_param_lists_valid_params(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={"fsat": 10})])
    with pytest.raises(ConfigError, match=r"\(valid: fast, slow\)"):
        plan(cfg, registry)


def test_unknown_param_index_matches_which_algorithm(registry) -> None:
    cfg = _cfg(
        algorithms=[
            AlgorithmConfig(name="sma_cross", params={"fast": 10}),
            AlgorithmConfig(name="sma_cross", params={"bogus": 1}),
        ]
    )
    with pytest.raises(ConfigError, match=r"algorithms\[1\]\.params\.bogus"):
        plan(cfg, registry)


def test_valid_params_pass_through_unmodified(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 20})])
    specs = plan(cfg, registry)
    assert specs[0].params == {"fast": 5, "slow": 20}


# ---------------------------------------------------------------------------
# A broken, unused user file is only a warning for the caller -- plan()
# itself must not fail because of registry.errors it never touches.
# ---------------------------------------------------------------------------


def test_broken_unused_user_file_does_not_block_planning(tmp_path) -> None:
    (tmp_path / "algos").mkdir()
    (tmp_path / "algos" / "broken.py").write_text("def broken(\n")
    registry = discover(tmp_path / "algos")
    assert registry.errors  # the broken file really did fail to import

    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})])
    specs = plan(cfg, registry)
    assert len(specs) == 1


def test_requesting_the_broken_algorithm_itself_is_a_config_error(tmp_path) -> None:
    """m4 (T15 correction round 1): a run that requests an algorithm
    whose file failed to import by the file's own stem gets a config
    error naming the real import error, not a bare "unknown algorithm"
    -- the name was never missing by chance, so the message should say
    why.
    """
    (tmp_path / "algos").mkdir()
    (tmp_path / "algos" / "broken.py").write_text("def broken(\n")
    registry = discover(tmp_path / "algos")

    cfg = _cfg(algorithms=[AlgorithmConfig(name="broken", params={})])
    with pytest.raises(
        ConfigError, match=r"algorithms\[0\]\.name: algorithm 'broken' failed to import"
    ):
        plan(cfg, registry)


def test_requesting_an_unknown_algorithm_with_no_matching_broken_file_says_unknown(
    tmp_path,
) -> None:
    """The "unknown algorithm" wording is still used when there is no
    broken file whose stem matches the requested name."""
    (tmp_path / "algos").mkdir()
    (tmp_path / "algos" / "broken.py").write_text("def broken(\n")
    registry = discover(tmp_path / "algos")

    cfg = _cfg(algorithms=[AlgorithmConfig(name="no_such_algo", params={})])
    with pytest.raises(ConfigError, match=r"algorithms\[0\]\.name: unknown algorithm"):
        plan(cfg, registry)


# ---------------------------------------------------------------------------
# Absolute source paths (architect carry-over from T13)
# ---------------------------------------------------------------------------


def test_builtin_algo_source_is_the_builtin_sentinel(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})])
    specs = plan(cfg, registry)
    assert specs[0].algo_source == BUILTIN_SOURCE


def test_user_algo_source_is_resolved_to_an_absolute_path(tmp_path, monkeypatch) -> None:
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "my_algo.py").write_text("class MyAlgo:\n    def signals(self, candles): pass\n")
    registry = discover(algos_dir)
    assert registry["my_algo"].source == str(algos_dir / "my_algo.py")

    # Changing the cwd must not change the resolved absolute path: this
    # is exactly the "spawn workers must not depend on cwd" requirement.
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    monkeypatch.chdir(other_dir)

    cfg = _cfg(algorithms=[AlgorithmConfig(name="my_algo", params={})])
    specs = plan(cfg, registry)
    assert specs[0].algo_source == str((algos_dir / "my_algo.py").resolve())
    assert specs[0].algo_source.startswith("/")


def test_user_algo_source_resolution_is_independent_of_relative_registry_path(
    tmp_path, monkeypatch
) -> None:
    """Same as above, but discover() itself is called with a *relative*
    algos_dir, so AlgoInfo.source is a relative path string -- plan()
    must still produce an absolute algo_source."""
    algos_dir = tmp_path / "algos"
    algos_dir.mkdir()
    (algos_dir / "rel_algo.py").write_text("class RelAlgo:\n    def signals(self, candles): pass\n")
    monkeypatch.chdir(tmp_path)
    registry = discover("algos")
    assert not registry["rel_algo"].source.startswith("/")

    cfg = _cfg(algorithms=[AlgorithmConfig(name="rel_algo", params={})])
    specs = plan(cfg, registry)
    assert specs[0].algo_source.startswith("/")
    assert specs[0].algo_source == str((tmp_path / "algos" / "rel_algo.py").resolve())


# ---------------------------------------------------------------------------
# RunSpec fields and pickling
# ---------------------------------------------------------------------------


def test_run_spec_fields(registry) -> None:
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5})],
        instruments=("EUR_USD",),
        granularities=("H1",),
        spread_pips=0.5,
        data=DataConfig(source="synthetic", seed=7),
        cache_dir="/tmp/cache",
    )
    specs = plan(cfg, registry)
    spec = specs[0]
    assert spec.algo_name == "sma_cross"
    assert spec.params == {"fast": 5}
    assert spec.instrument == "EUR_USD"
    assert spec.granularity == "H1"
    assert spec.spread_pips == 0.5
    assert spec.data_source == "synthetic"
    assert spec.seed == 7
    assert spec.cache_dir == "/tmp/cache"
    assert spec.start == _t("2024-01-01")
    assert spec.end == _t("2024-02-01")


def test_run_spec_survives_pickle_round_trip(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={"fast": 5})])
    specs = plan(cfg, registry)
    restored = pickle.loads(pickle.dumps(specs[0]))
    assert restored == specs[0]
    assert isinstance(restored, RunSpec)


def test_run_spec_is_frozen(registry) -> None:
    cfg = _cfg(algorithms=[AlgorithmConfig(name="sma_cross", params={})])
    spec = plan(cfg, registry)[0]
    with pytest.raises(Exception):  # noqa: B017 - dataclasses.FrozenInstanceError
        spec.run_id = "changed"


def test_plan_returns_empty_list_is_impossible_with_nonempty_config(registry) -> None:
    """A sanity check that plan() never silently drops runs: every
    combination in a small config shows up exactly once."""
    cfg = _cfg(
        algorithms=[AlgorithmConfig(name="sma_cross", params={})],
        instruments=("EUR_USD", "USD_JPY", "GBP_USD"),
        granularities=("H1", "M15", "D"),
    )
    specs = plan(cfg, registry)
    combos = {(s.instrument, s.granularity) for s in specs}
    assert len(combos) == 9
    assert len(specs) == 9
