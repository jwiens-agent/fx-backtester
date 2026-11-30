"""Tests for fxbt.cache (docs/PLAN.md §3.7, T11)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pytest

from fxbt.cache import (
    ALIGNMENT,
    PRICE,
    CacheMiss,
    _normalize_intervals,
    _subtract,
    load_candles,
    missing_intervals,
    read_instruments,
    store,
    write_instruments,
)
from fxbt.candles import Candles

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


def _candles(times, opens, highs, lows, closes, volumes, instrument="EUR_USD", granularity="H1"):
    return Candles(
        time=np.array(times, dtype="datetime64[s]"),
        open=np.array(opens, dtype=np.float64),
        high=np.array(highs, dtype=np.float64),
        low=np.array(lows, dtype=np.float64),
        close=np.array(closes, dtype=np.float64),
        volume=np.array(volumes, dtype=np.int64),
        instrument=instrument,
        granularity=granularity,
    )


def _hourly_candles(start_epoch_s: int, n: int, instrument="EUR_USD", granularity="H1"):
    times = [start_epoch_s + i * 3600 for i in range(n)]
    opens = [1.1000 + 0.0001 * i for i in range(n)]
    closes = [o + 0.00005 for o in opens]
    highs = [max(o, c) + 0.00002 for o, c in zip(opens, closes, strict=True)]
    lows = [min(o, c) - 0.00002 for o, c in zip(opens, closes, strict=True)]
    volumes = [100 + i for i in range(n)]
    return _candles(
        times, opens, highs, lows, closes, volumes, instrument=instrument, granularity=granularity
    )


def _arrays_equal(a: Candles, b: Candles) -> bool:
    return (
        np.array_equal(a.time, b.time)
        and np.array_equal(a.open, b.open)
        and np.array_equal(a.high, b.high)
        and np.array_equal(a.low, b.low)
        and np.array_equal(a.close, b.close)
        and np.array_equal(a.volume, b.volume)
    )


# ---------------------------------------------------------------------------
# Interval arithmetic
# ---------------------------------------------------------------------------


def test_normalize_intervals_sorts_and_merges_overlaps() -> None:
    assert _normalize_intervals([[10, 20], [5, 12], [25, 30]]) == [(5, 20), (25, 30)]


def test_normalize_intervals_merges_adjacent_touching_intervals() -> None:
    # Half-open [10, 20) and [20, 30) touch exactly at 20: no gap between them.
    assert _normalize_intervals([[10, 20], [20, 30]]) == [(10, 30)]


def test_normalize_intervals_drops_empty_and_inverted() -> None:
    assert _normalize_intervals([[10, 10], [20, 15], [5, 8]]) == [(5, 8)]


def test_normalize_intervals_of_empty_list_is_empty() -> None:
    assert _normalize_intervals([]) == []


def test_subtract_full_gap_when_nothing_covered() -> None:
    assert _subtract([], 0, 100) == [(0, 100)]


def test_subtract_empty_when_fully_covered() -> None:
    assert _subtract([(0, 100)], 10, 50) == []


def test_subtract_gap_inside_covered_range_is_not_reported() -> None:
    """A weekend-shaped internal gap in the *query* range that is still
    inside one covered interval must not show up as missing."""
    assert _subtract([(0, 1000)], 100, 900) == []


def test_subtract_partial_overlap_leaves_remaining_gaps() -> None:
    assert _subtract([(10, 20), (30, 40)], 0, 50) == [(0, 10), (20, 30), (40, 50)]


def test_subtract_union_of_adjacent_covered_pieces_closes_the_gap() -> None:
    covered = _normalize_intervals([[0, 10], [10, 20]])
    assert _subtract(covered, 0, 20) == []


def test_subtract_empty_query_range_has_no_gaps() -> None:
    assert _subtract([], 50, 50) == []
    assert _subtract([], 50, 10) == []


# ---------------------------------------------------------------------------
# missing_intervals / store / load_candles round trip
# ---------------------------------------------------------------------------


def test_missing_intervals_everything_missing_before_any_store(tmp_path: Path) -> None:
    gaps = missing_intervals(tmp_path, "EUR_USD", "H1", "2024-01-01", "2024-01-02")
    assert gaps == [(np.datetime64("2024-01-01T00:00:00"), np.datetime64("2024-01-02T00:00:00"))]


def test_store_then_load_round_trip_gives_identical_arrays(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    start = np.datetime64(1_700_000_000, "s")
    end = np.datetime64(1_700_000_000 + 5 * 3600, "s")

    store(tmp_path, "EUR_USD", "H1", candles, covered=(start, end))
    loaded = load_candles(tmp_path, "EUR_USD", "H1", start, end)

    assert _arrays_equal(loaded, candles)
    assert loaded.instrument == "EUR_USD"
    assert loaded.granularity == "H1"


def test_missing_intervals_empty_after_store(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    start = np.datetime64(1_700_000_000, "s")
    end = np.datetime64(1_700_000_000 + 5 * 3600, "s")
    store(tmp_path, "EUR_USD", "H1", candles, covered=(start, end))

    assert missing_intervals(tmp_path, "EUR_USD", "H1", start, end) == []


def test_load_outside_coverage_raises_cache_miss_listing_gaps(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    start = np.datetime64(1_700_000_000, "s")
    end = np.datetime64(1_700_000_000 + 5 * 3600, "s")
    store(tmp_path, "EUR_USD", "H1", candles, covered=(start, end))

    later_start = np.datetime64(1_700_000_000 + 10 * 3600, "s")
    later_end = np.datetime64(1_700_000_000 + 20 * 3600, "s")
    with pytest.raises(CacheMiss) as exc_info:
        load_candles(tmp_path, "EUR_USD", "H1", later_start, later_end)

    assert exc_info.value.missing == [(later_start, later_end)]
    assert "missing" in str(exc_info.value)


def test_load_spanning_covered_and_uncovered_raises_cache_miss_for_the_gap_only(
    tmp_path: Path,
) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    start = np.datetime64(1_700_000_000, "s")
    end = np.datetime64(1_700_000_000 + 5 * 3600, "s")
    store(tmp_path, "EUR_USD", "H1", candles, covered=(start, end))

    query_end = np.datetime64(1_700_000_000 + 8 * 3600, "s")
    with pytest.raises(CacheMiss) as exc_info:
        load_candles(tmp_path, "EUR_USD", "H1", start, query_end)
    assert exc_info.value.missing == [(end, query_end)]


def test_load_candles_requires_end_after_start(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="end"):
        load_candles(tmp_path, "EUR_USD", "H1", "2024-01-02", "2024-01-01")


def test_store_rejects_candles_dataset_mismatch(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 2, instrument="EUR_USD", granularity="H1")
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 2 * 3600, "s"))
    with pytest.raises(ValueError, match="does not match"):
        store(tmp_path, "USD_JPY", "H1", candles, covered=covered)


def test_store_rejects_candle_times_outside_the_covered_interval(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    # `covered` end excludes the last candle's time.
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 4 * 3600, "s"))
    with pytest.raises(ValueError, match="covered"):
        store(tmp_path, "EUR_USD", "H1", candles, covered=covered)


def test_store_rejects_a_candle_time_before_the_covered_lower_bound(tmp_path: Path) -> None:
    """Mirror of the test above, at the other edge: `covered` *starts*
    after the first candle's time. Kills the mutant that drops the
    `times.min() < cov_start_s` half of the bounds check."""
    candles = _hourly_candles(1_700_000_000, 5)
    covered = (
        np.datetime64(1_700_000_000 + 3600, "s"),
        np.datetime64(1_700_000_000 + 6 * 3600, "s"),
    )
    with pytest.raises(ValueError, match="covered"):
        store(tmp_path, "EUR_USD", "H1", candles, covered=covered)


# ---------------------------------------------------------------------------
# coverage.json price/alignment (PLAN.md §3.7/§3.8, architect M1)
# ---------------------------------------------------------------------------


def test_store_writes_the_fixed_price_and_alignment_into_coverage_json(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 3)
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 3 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    path = tmp_path / "oanda" / "EUR_USD" / "H1" / "coverage.json"
    on_disk = json.loads(path.read_text())

    assert on_disk["schema"] == 1
    assert on_disk["instrument"] == "EUR_USD"
    assert on_disk["granularity"] == "H1"
    assert on_disk["price"] == PRICE == "M"
    assert (
        on_disk["alignment"]
        == ALIGNMENT
        == {
            "dailyAlignment": 17,
            "alignmentTimezone": "America/New_York",
            "weeklyAlignment": "Friday",
        }
    )
    assert on_disk["intervals"] == [[1_700_000_000, 1_700_000_000 + 3 * 3600]]


def test_store_upgrades_a_null_alignment_to_the_fixed_constant(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "coverage.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "instrument": "EUR_USD",
                "granularity": "H1",
                "price": None,
                "alignment": None,
                "intervals": [],
            }
        )
    )

    candles = _hourly_candles(1_700_000_000, 2)
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 2 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    on_disk = json.loads((dataset_dir / "coverage.json").read_text())
    assert on_disk["price"] == PRICE
    assert on_disk["alignment"] == ALIGNMENT


def test_store_upgrade_preserves_existing_coverage_and_merges_new_range(
    tmp_path: Path,
) -> None:
    """Independent tester check: the null->constant upgrade (M1 point 2)
    must not be a standalone, data-losing rewrite. Build a *real* cache
    with an actual shard and non-empty `intervals` the normal way, then
    downgrade the coverage file to the old null format by hand (as if it
    had been written by a pre-M1 build), and confirm that the next
    `store()` call both upgrades price/alignment *and* correctly merges a
    new adjacent range on top of the existing one, without losing or
    corrupting the data that was already on disk.
    """
    base = 1_700_000_000
    first = _hourly_candles(base, 3)  # hours 0..2
    covered_first = (np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", first, covered=covered_first)

    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    coverage_path = dataset_dir / "coverage.json"
    on_disk_before = json.loads(coverage_path.read_text())
    assert on_disk_before["price"] == PRICE
    assert on_disk_before["alignment"] == ALIGNMENT

    # Simulate a pre-M1 cache: null out price/alignment but keep the real
    # shard and intervals exactly as they were just written.
    on_disk_before["price"] = None
    on_disk_before["alignment"] = None
    coverage_path.write_text(json.dumps(on_disk_before))

    second = _hourly_candles(base + 3 * 3600, 2)  # hours 3..4, adjacent
    covered_second = (
        np.datetime64(base + 3 * 3600, "s"),
        np.datetime64(base + 5 * 3600, "s"),
    )
    store(tmp_path, "EUR_USD", "H1", second, covered=covered_second)

    on_disk_after = json.loads(coverage_path.read_text())
    assert on_disk_after["price"] == PRICE
    assert on_disk_after["alignment"] == ALIGNMENT
    # The two adjacent intervals must merge into one, not be dropped or
    # duplicated by the upgrade path.
    assert on_disk_after["intervals"] == [[base, base + 5 * 3600]]

    loaded = load_candles(
        tmp_path,
        "EUR_USD",
        "H1",
        np.datetime64(base, "s"),
        np.datetime64(base + 5 * 3600, "s"),
    )
    assert len(loaded.time) == 5
    assert np.array_equal(loaded.time[:3], first.time)
    assert np.array_equal(loaded.time[3:], second.time)


def test_store_rejects_a_mismatched_alignment_before_writing_any_shard(
    tmp_path: Path,
) -> None:
    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    dataset_dir.mkdir(parents=True)
    coverage_path = dataset_dir / "coverage.json"
    bad_coverage = {
        "schema": 1,
        "instrument": "EUR_USD",
        "granularity": "H1",
        "price": "M",
        "alignment": {
            "dailyAlignment": 0,
            "alignmentTimezone": "UTC",
            "weeklyAlignment": "Sunday",
        },
        "intervals": [[1_700_000_000 - 3600, 1_700_000_000]],
    }
    coverage_path.write_text(json.dumps(bad_coverage))
    coverage_before = coverage_path.read_text()

    candles = _hourly_candles(1_700_000_000, 2)
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 2 * 3600, "s"))
    with pytest.raises(ValueError, match="alignment"):
        store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    # Nothing was written: no shard was created, and coverage.json is
    # byte-identical to what it was before the rejected store.
    assert list(dataset_dir.glob("*.npz")) == []
    assert coverage_path.read_text() == coverage_before


def test_store_rejects_a_mismatched_price_before_writing_any_shard(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    dataset_dir.mkdir(parents=True)
    coverage_path = dataset_dir / "coverage.json"
    bad_coverage = {
        "schema": 1,
        "instrument": "EUR_USD",
        "granularity": "H1",
        "price": "B",
        "alignment": ALIGNMENT,
        "intervals": [],
    }
    coverage_path.write_text(json.dumps(bad_coverage))
    coverage_before = coverage_path.read_text()

    candles = _hourly_candles(1_700_000_000, 2)
    covered = (np.datetime64(1_700_000_000, "s"), np.datetime64(1_700_000_000 + 2 * 3600, "s"))
    with pytest.raises(ValueError, match="price"):
        store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    assert list(dataset_dir.glob("*.npz")) == []
    assert coverage_path.read_text() == coverage_before


# ---------------------------------------------------------------------------
# Merging overlapping stores
# ---------------------------------------------------------------------------


def test_merging_overlapping_stores_gives_sorted_unique_times(tmp_path: Path) -> None:
    base = 1_700_000_000
    first = _hourly_candles(base, 5)  # hours 0..4
    second = _hourly_candles(base + 3 * 3600, 5)  # hours 3..7, overlaps 3,4

    store(
        tmp_path,
        "EUR_USD",
        "H1",
        first,
        covered=(np.datetime64(base, "s"), np.datetime64(base + 5 * 3600, "s")),
    )
    store(
        tmp_path,
        "EUR_USD",
        "H1",
        second,
        covered=(np.datetime64(base + 3 * 3600, "s"), np.datetime64(base + 8 * 3600, "s")),
    )

    loaded = load_candles(
        tmp_path, "EUR_USD", "H1", np.datetime64(base, "s"), np.datetime64(base + 8 * 3600, "s")
    )

    assert len(loaded) == 8
    expected_times = np.array([base + i * 3600 for i in range(8)], dtype="int64").astype(
        "datetime64[s]"
    )
    assert np.array_equal(loaded.time, expected_times)
    # Strictly increasing (Candles itself enforces this, but assert it was
    # actually de-duplicated/sorted rather than just happening not to fail).
    assert np.all(np.diff(loaded.time.astype("int64")) == 3600)


def test_merging_a_backfilled_earlier_range_still_gives_sorted_unique_times(
    tmp_path: Path,
) -> None:
    """Store the *later* range first, then an overlapping earlier range (a
    backfill): the shard must still come out sorted by time, not merely
    appended. Kills the mutant that drops `argsort` after the concatenate
    in `_merge_shard_columns` (every other test stores in ascending order,
    so only this one exercises the actual sort)."""
    base = 1_700_000_000
    later = _hourly_candles(base + 3 * 3600, 5)  # hours 3..7
    earlier = _hourly_candles(base, 5)  # hours 0..4, overlaps 3,4

    store(
        tmp_path,
        "EUR_USD",
        "H1",
        later,
        covered=(np.datetime64(base + 3 * 3600, "s"), np.datetime64(base + 8 * 3600, "s")),
    )
    store(
        tmp_path,
        "EUR_USD",
        "H1",
        earlier,
        covered=(np.datetime64(base, "s"), np.datetime64(base + 5 * 3600, "s")),
    )

    loaded = load_candles(
        tmp_path, "EUR_USD", "H1", np.datetime64(base, "s"), np.datetime64(base + 8 * 3600, "s")
    )

    assert len(loaded) == 8
    expected_times = np.array([base + i * 3600 for i in range(8)], dtype="int64").astype(
        "datetime64[s]"
    )
    assert np.array_equal(loaded.time, expected_times)
    assert np.all(np.diff(loaded.time.astype("int64")) == 3600)


def test_conflicting_duplicate_keeps_existing_value_and_logs_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    base = 1_700_000_000
    first = _hourly_candles(base, 3)
    store(
        tmp_path,
        "EUR_USD",
        "H1",
        first,
        covered=(np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s")),
    )

    # Same times as `first`, but a different (wrong) volume at index 1 and a
    # different (wrong) close at index 2, so the conflict check is exercised
    # against both an OHLC field and a non-OHLC field, not volume alone.
    close2 = float(first.close[2]) + 0.0003
    high2 = max(float(first.open[2]), close2) + 0.00002
    conflicting = _candles(
        times=[base, base + 3600, base + 2 * 3600],
        opens=first.open.tolist(),
        highs=[*first.high.tolist()[:2], high2],
        lows=first.low.tolist(),
        closes=[*first.close.tolist()[:2], close2],
        volumes=[int(first.volume[0]), 999999, int(first.volume[2])],
    )

    with caplog.at_level(logging.WARNING, logger="fxbt.cache"):
        store(
            tmp_path,
            "EUR_USD",
            "H1",
            conflicting,
            covered=(np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s")),
        )

    loaded = load_candles(
        tmp_path, "EUR_USD", "H1", np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s")
    )
    # The existing (original, correct) values must be kept, not the conflicts.
    assert int(loaded.volume[1]) == int(first.volume[1])
    assert int(loaded.volume[1]) != 999999
    assert float(loaded.close[2]) == float(first.close[2])

    # Exactly 2 of the 3 stored times conflicted (index 1 and index 2); the
    # warning must report that exact count, not a hardcoded constant.
    messages = [r.message for r in caplog.records]
    assert any("2" in m and ("conflict" in m or "kept" in m) for m in messages)


def test_restoring_identical_values_is_not_a_conflict_and_logs_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    base = 1_700_000_000
    candles = _hourly_candles(base, 3)
    covered = (np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    with caplog.at_level(logging.WARNING, logger="fxbt.cache"):
        store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    assert caplog.records == []


# ---------------------------------------------------------------------------
# Year-boundary shards
# ---------------------------------------------------------------------------


def test_range_crossing_a_year_boundary_spans_two_shards(tmp_path: Path) -> None:
    # 2023-12-31T22:00:00Z .. 2024-01-01T04:00:00Z, H1: 6 candles, 2 in 2023, 4 in 2024.
    start_epoch = int(np.datetime64("2023-12-31T22:00:00", "s").astype("int64"))
    candles = _hourly_candles(start_epoch, 6)
    covered = (np.datetime64(start_epoch, "s"), np.datetime64(start_epoch + 6 * 3600, "s"))

    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    assert (dataset_dir / "2023.npz").exists()
    assert (dataset_dir / "2024.npz").exists()

    loaded = load_candles(tmp_path, "EUR_USD", "H1", *covered)
    assert _arrays_equal(loaded, candles)


# ---------------------------------------------------------------------------
# Atomic writes
# ---------------------------------------------------------------------------


def test_crash_between_shard_write_and_coverage_write_leaves_old_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = 1_700_000_000
    first = _hourly_candles(base, 3)
    first_covered = (np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", first, covered=first_covered)

    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    coverage_before = json.loads((dataset_dir / "coverage.json").read_text())

    second = _hourly_candles(base + 3 * 3600, 3)
    second_covered = (np.datetime64(base + 3 * 3600, "s"), np.datetime64(base + 6 * 3600, "s"))

    import os as _os

    real_replace = _os.replace
    call_count = {"n": 0}

    def flaky_replace(src, dst, *a, **kw):
        call_count["n"] += 1
        # The shard's os.replace happens before coverage's; let the shard
        # write through, then fail exactly on the coverage.json replace.
        if str(dst).endswith("coverage.json"):
            raise OSError("simulated crash before coverage.json is written")
        return real_replace(src, dst, *a, **kw)

    monkeypatch.setattr(_os, "replace", flaky_replace)

    with pytest.raises(OSError, match="simulated crash"):
        store(tmp_path, "EUR_USD", "H1", second, covered=second_covered)

    monkeypatch.undo()

    coverage_after = json.loads((dataset_dir / "coverage.json").read_text())
    assert coverage_after == coverage_before

    # The old, still-covered data is still fully loadable.
    loaded = load_candles(tmp_path, "EUR_USD", "H1", *first_covered)
    assert _arrays_equal(loaded, first)

    # And the new range is correctly still reported as missing, because the
    # crash happened before coverage.json ever claimed it.
    assert missing_intervals(tmp_path, "EUR_USD", "H1", *second_covered) == [second_covered]


def test_crash_during_shard_write_leaves_coverage_and_shard_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mirror image of the test above: make the *shard's* `os.replace`
    fail instead of coverage's. coverage.json must still be unchanged
    afterwards and the new range still reported missing. This kills the
    mutant that writes coverage.json before the shards (X3): under that
    mutant, coverage's `os.replace` would be the first one and would raise
    before any shard write, so the test above still passes; this test
    forces the shard write to be attempted and fail instead."""
    base = 1_700_000_000
    first = _hourly_candles(base, 3)
    first_covered = (np.datetime64(base, "s"), np.datetime64(base + 3 * 3600, "s"))
    store(tmp_path, "EUR_USD", "H1", first, covered=first_covered)

    dataset_dir = tmp_path / "oanda" / "EUR_USD" / "H1"
    coverage_before = json.loads((dataset_dir / "coverage.json").read_text())

    second = _hourly_candles(base + 3 * 3600, 3)
    second_covered = (np.datetime64(base + 3 * 3600, "s"), np.datetime64(base + 6 * 3600, "s"))

    import os as _os

    real_replace = _os.replace

    def flaky_replace(src, dst, *a, **kw):
        if str(dst).endswith(".npz"):
            raise OSError("simulated crash during the shard write")
        return real_replace(src, dst, *a, **kw)

    monkeypatch.setattr(_os, "replace", flaky_replace)

    with pytest.raises(OSError, match="simulated crash"):
        store(tmp_path, "EUR_USD", "H1", second, covered=second_covered)

    monkeypatch.undo()

    coverage_after = json.loads((dataset_dir / "coverage.json").read_text())
    assert coverage_after == coverage_before

    # The new range must still be reported missing: coverage.json never
    # claimed it, because the shard write that was supposed to come first
    # failed.
    assert missing_intervals(tmp_path, "EUR_USD", "H1", *second_covered) == [second_covered]


def test_store_uses_allow_pickle_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as _np

    seen_kwargs = {}
    real_load = _np.load

    def spy_load(*args, **kwargs):
        seen_kwargs.update(kwargs)
        return real_load(*args, **kwargs)

    candles = _hourly_candles(1_700_000_000, 3)
    covered = (
        np.datetime64(1_700_000_000, "s"),
        np.datetime64(1_700_000_000 + 3 * 3600, "s"),
    )
    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)

    monkeypatch.setattr(_np, "load", spy_load)
    load_candles(tmp_path, "EUR_USD", "H1", *covered)

    assert seen_kwargs.get("allow_pickle") is False


# ---------------------------------------------------------------------------
# Instrument/granularity validation BEFORE building any path (security)
# ---------------------------------------------------------------------------

_MALICIOUS_INSTRUMENTS = [
    "../../../etc/passwd",
    "/etc/passwd",
    "EUR/USD",
    "EUR\\USD",
    "EUR_USD\x00",
    "EUR_USD\n",
    "..",
    "EUR_USD/../../x",
    "",
]

_MALICIOUS_GRANULARITIES = [
    "../../../etc/passwd",
    "/etc/passwd",
    "H1/../../x",
    "H1\x00",
    "H1\n",
    "..",
    "",
    "h1",
]


@pytest.mark.parametrize("bad_instrument", _MALICIOUS_INSTRUMENTS)
def test_store_rejects_malicious_instrument_before_touching_disk(
    tmp_path: Path, bad_instrument: str
) -> None:
    candles = _hourly_candles(1_700_000_000, 1, instrument=bad_instrument)
    covered = (
        np.datetime64(1_700_000_000, "s"),
        np.datetime64(1_700_000_000 + 3600, "s"),
    )
    with pytest.raises(ValueError):
        store(tmp_path, bad_instrument, "H1", candles, covered=covered)
    # Nothing escaped tmp_path, and nothing was created inside it either:
    # validation must happen before any directory is made.
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("bad_granularity", _MALICIOUS_GRANULARITIES)
def test_store_rejects_malicious_granularity_before_touching_disk(
    tmp_path: Path, bad_granularity: str
) -> None:
    candles = _hourly_candles(1_700_000_000, 1, granularity=bad_granularity)
    covered = (
        np.datetime64(1_700_000_000, "s"),
        np.datetime64(1_700_000_000 + 3600, "s"),
    )
    with pytest.raises(ValueError):
        store(tmp_path, "EUR_USD", bad_granularity, candles, covered=covered)
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("bad_instrument", _MALICIOUS_INSTRUMENTS)
def test_missing_intervals_rejects_malicious_instrument_before_touching_disk(
    tmp_path: Path, bad_instrument: str
) -> None:
    with pytest.raises(ValueError):
        missing_intervals(tmp_path, bad_instrument, "H1", "2024-01-01", "2024-01-02")
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("bad_granularity", _MALICIOUS_GRANULARITIES)
def test_load_candles_rejects_malicious_granularity_before_touching_disk(
    tmp_path: Path, bad_granularity: str
) -> None:
    with pytest.raises(ValueError):
        load_candles(tmp_path, "EUR_USD", bad_granularity, "2024-01-01", "2024-01-02")
    assert list(tmp_path.rglob("*")) == []


def test_malicious_instrument_cannot_escape_cache_dir(tmp_path: Path) -> None:
    """A concrete escape attempt: confirm nothing lands outside tmp_path."""
    outside_marker = tmp_path.parent / "fxbt_cache_escape_marker.txt"
    outside_marker.unlink(missing_ok=True)
    try:
        with pytest.raises(ValueError):
            missing_intervals(
                tmp_path, "../fxbt_cache_escape_marker.txt", "H1", "2024-01-01", "2024-01-02"
            )
        assert not outside_marker.exists()
    finally:
        outside_marker.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# No token ever in the cache (canary)
# ---------------------------------------------------------------------------


def _files_under(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


def _scan_for_canary(paths: list[Path], canary: str) -> list[Path]:
    offenders = []
    for path in paths:
        try:
            text = path.read_text(errors="ignore")
        except (UnicodeDecodeError, OSError):
            continue
        if canary in text:
            offenders.append(path)
    return offenders


def test_cache_files_never_contain_the_canary_token(tmp_path: Path) -> None:
    candles = _hourly_candles(1_700_000_000, 5)
    covered = (
        np.datetime64(1_700_000_000, "s"),
        np.datetime64(1_700_000_000 + 5 * 3600, "s"),
    )
    store(tmp_path, "EUR_USD", "H1", candles, covered=covered)
    write_instruments(
        tmp_path, {"EUR_USD": {"pipLocation": -4, "displayPrecision": 5, "type": "CURRENCY"}}
    )
    read_instruments(tmp_path)
    load_candles(tmp_path, "EUR_USD", "H1", *covered)

    offenders = _scan_for_canary(_files_under(tmp_path), CANARY_TOKEN)
    assert offenders == []


def test_canary_scan_helper_actually_detects_a_planted_token(tmp_path: Path) -> None:
    """Positive control: prove the scan above is not a vacuous pass by
    planting the canary in a file and confirming it is caught."""
    planted = tmp_path / "leaked.txt"
    planted.write_text(f"token={CANARY_TOKEN}\n")

    offenders = _scan_for_canary(_files_under(tmp_path), CANARY_TOKEN)

    assert offenders == [planted]


# ---------------------------------------------------------------------------
# instruments.json
# ---------------------------------------------------------------------------


def test_read_instruments_missing_file_gives_empty_registry(tmp_path: Path) -> None:
    data = read_instruments(tmp_path)
    assert data == {"schema": 1, "instruments": {}}


def test_write_then_read_instruments_round_trips(tmp_path: Path) -> None:
    payload = {
        "EUR_USD": {"pipLocation": -4, "displayPrecision": 5, "type": "CURRENCY"},
        "USD_JPY": {"pipLocation": -2, "displayPrecision": 3, "type": "CURRENCY"},
    }
    write_instruments(tmp_path, payload)

    data = read_instruments(tmp_path)

    assert data["schema"] == 1
    assert data["instruments"] == payload

    on_disk = json.loads((tmp_path / "oanda" / "instruments.json").read_text())
    assert on_disk == data


def test_write_instruments_is_atomic_temp_file_then_replace(tmp_path: Path) -> None:
    write_instruments(tmp_path, {"EUR_USD": {"pipLocation": -4}})
    path = tmp_path / "oanda" / "instruments.json"
    assert path.exists()
    assert not path.with_name("instruments.json.tmp").exists()
