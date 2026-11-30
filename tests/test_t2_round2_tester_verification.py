"""Independent tester verification for T2 correction round 2 (card t_a2405916).

These tests reproduce, independently of the implementer's own test suite,
the architect's required changes
(PR #4 comment 7275148444) at this round's head. They are written cold
against the architect's decision text and the tester's own manual probes
in TEST_REPORT.md, not copied from tests/test_candles.py,
tests/test_instruments.py or tests/test_synthetic.py.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.instruments import resolve_pip_size
from fxbt.synthetic import synthetic_candles


def _arrays(n: int = 5, **overrides: object) -> dict[str, object]:
    base = {
        "time": np.array(
            [np.datetime64("2024-01-01T00:00:00", "s") + np.timedelta64(i, "m") for i in range(n)]
        ),
        "open": np.array([1.1 + 0.01 * i for i in range(n)]),
        "high": np.array([1.15 + 0.01 * i for i in range(n)]),
        "low": np.array([1.05 + 0.01 * i for i in range(n)]),
        "close": np.array([1.1 + 0.01 * i for i in range(n)]),
        "volume": np.array([10 * (i + 1) for i in range(n)], dtype=np.int64),
    }
    base.update(overrides)
    return base


def _candles(**overrides: object) -> Candles:
    return Candles(instrument="EUR_USD", granularity="M1", **_arrays(**overrides))


# --- MJ1: non-positive slice step, reproduced independently ---


def test_mj1_full_reverse_slice_raises() -> None:
    c = synthetic_candles(n=10, start="2024-01-01", seed=0)
    with pytest.raises(ValueError):
        c[::-1]


def test_mj1_bounded_negative_step_slice_raises() -> None:
    c = synthetic_candles(n=10, start="2024-01-01", seed=0)
    with pytest.raises(ValueError):
        c[3:0:-1]


def test_mj1_positive_step_two_is_still_a_valid_readonly_increasing_view() -> None:
    c = synthetic_candles(n=10, start="2024-01-01", seed=0)
    sub = c[::2]
    assert np.shares_memory(sub.open, c.open)
    assert sub.open.flags.writeable is False
    assert (sub.time[1:] > sub.time[:-1]).all()


def test_mj1_explicit_bounds_with_step_two_is_a_valid_view_of_length_six() -> None:
    c = synthetic_candles(n=10, start="2024-01-01", seed=0)
    sub = c[2:8:2]
    assert len(sub) == 3
    assert np.shares_memory(sub.open, c.open)
    assert (sub.time[1:] > sub.time[:-1]).all()


# --- MJ2: the variance-ratio statistic actually distinguishes regimes ---
# kills the drift_sd=0 mutant, reproduced here by running the real
# synthetic_candles source against a patched copy in a subprocess, cold
# (not relying on the developer's own test for the claim).


def test_mj2_drift_sd_zero_mutant_fails_the_variance_ratio_threshold(tmp_path: Path) -> None:
    import fxbt

    src_root = Path(fxbt.__file__).resolve().parent.parent
    mutant_root = tmp_path / "mutant_src"
    import shutil

    shutil.copytree(src_root, mutant_root)
    synthetic_py = mutant_root / "fxbt" / "synthetic.py"
    original = synthetic_py.read_text()
    patched = original.replace(
        "drift_sd = sigma / np.sqrt(_REGIME_LEN)",
        "drift_sd = 0.0",
    )
    assert patched != original, "expected drift_sd assignment not found; probe is stale"
    synthetic_py.write_text(patched)

    probe = dedent(
        """
        import numpy as np
        from fxbt.synthetic import synthetic_candles
        ratios = []
        for seed in range(5):
            c = synthetic_candles(n=300_000, start="2024-01-01", granularity="M1", seed=seed)
            lr = np.log(c.close) - np.log(c.open)
            nb = len(lr) // 300
            blocks = lr[: nb * 300].reshape(nb, 300)
            ratio = blocks.mean(axis=1).var() / (blocks.var(axis=1).mean() / 300)
            ratios.append(ratio)
        print(",".join(str(r) for r in ratios))
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        env={"PYTHONPATH": str(mutant_root), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    ratios = [float(x) for x in result.stdout.strip().split(",")]
    assert len(ratios) == 5
    # Real code gives 1.86-2.10 (regimes present); the drift_sd=0 mutant
    # must give well under the architect's 1.5 threshold for every seed,
    # confirming the real variance-ratio test would kill this mutant.
    for ratio in ratios:
        assert (
            ratio < 1.5
        ), f"mutant ratio {ratio} unexpectedly exceeds 1.5 — test would not kill it"


# --- m1: volume range-checked before the int64 cast, platform independent ---


def test_m1_float_volume_at_int64_boundary_raises_with_index() -> None:
    with pytest.raises(ValueError, match=r"volume.*\b2\b"):
        _candles(volume=np.array([1.0, 2.0, 2.0**63, 1.0, 1.0]))


def test_m1_float_volume_just_under_boundary_is_accepted() -> None:
    # 2**63 - 1024 is exactly representable as float64 and integral, and
    # strictly less than 2**63, so it must be accepted (not an off-by-one
    # rejection of all large floats).
    value = float(2**63 - 1024)
    c = _candles(volume=np.array([1.0, 2.0, value, 1.0, 1.0]))
    assert c.volume[2] == int(value)


# --- m3: pipLocation plausibility bound and RecursionError tolerance ---


def test_m3_pip_location_far_out_of_range_falls_back(tmp_path: Path) -> None:
    import json as json_mod

    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json_mod.dumps({"instruments": [{"name": "EUR_USD", "pipLocation": -400}]})
    )
    assert resolve_pip_size("EUR_USD", cache_dir=tmp_path) == (0.0001, "fallback")


def test_m3_deeply_nested_json_falls_back_without_recursion_error(tmp_path: Path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text("[" * 100_000)
    # Must not raise RecursionError (or anything else) out of resolve_pip_size.
    assert resolve_pip_size("EUR_USD", cache_dir=tmp_path) == (0.0001, "fallback")
