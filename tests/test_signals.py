"""Tests for fxbt.signals.Signals (docs/PLAN.md §3.4)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.signals import Signals


def test_init_with_action_only_defaults_size_to_ones() -> None:
    s = Signals([0, 1, 2, -1, 0])
    assert np.array_equal(s.action, [0, 1, 2, -1, 0])
    assert s.action.dtype == np.int8
    assert np.array_equal(s.size, [1.0, 1.0, 1.0, 1.0, 1.0])
    assert len(s) == 5


def test_init_with_explicit_size_array() -> None:
    s = Signals([1, 0, 2], size=[2.0, 1.0, 1.0])
    assert np.array_equal(s.size, [2.0, 1.0, 1.0])


def test_init_rejects_invalid_action_value() -> None:
    with pytest.raises(ValueError, match=r"action.*\b3\b"):
        Signals([0, 1, 3, 2])


def test_init_names_the_bad_index_for_invalid_action() -> None:
    with pytest.raises(ValueError, match=r"action.*index 2"):
        Signals([0, 1, 99, 2])


def test_init_rejects_boolean_action_array() -> None:
    with pytest.raises(ValueError, match="action"):
        Signals(np.array([True, False, True]))


def test_init_rejects_non_1d_action() -> None:
    with pytest.raises(ValueError, match="action"):
        Signals(np.array([[0, 1], [2, 0]]))


def test_init_rejects_string_action() -> None:
    with pytest.raises(ValueError, match="action"):
        Signals(np.array(["0", "1"]))


def test_init_accepts_integral_float_action() -> None:
    s = Signals(np.array([0.0, 1.0, -1.0, 2.0]))
    assert s.action.dtype == np.int8
    assert np.array_equal(s.action, [0, 1, -1, 2])


def test_init_rejects_fractional_float_action() -> None:
    with pytest.raises(ValueError, match="action"):
        Signals(np.array([0.0, 1.5, 2.0]))


def test_init_rejects_nonfinite_float_action() -> None:
    with pytest.raises(ValueError, match="action"):
        Signals(np.array([0.0, float("nan"), 2.0]))


def test_init_rejects_nonzero_size_where_no_entry_is_fine() -> None:
    # size is unconstrained where action is NONE/CLOSE, including <= 0.
    s = Signals([0, 2, 0], size=[-5.0, 0.0, -1.0])
    assert np.array_equal(s.size, [-5.0, 0.0, -1.0])


def test_init_rejects_zero_size_at_long_entry() -> None:
    with pytest.raises(ValueError, match=r"size.*index 1"):
        Signals([0, 1, 2], size=[1.0, 0.0, 1.0])


def test_init_rejects_negative_size_at_short_entry() -> None:
    with pytest.raises(ValueError, match=r"size.*index 0"):
        Signals([-1, 2, 0], size=[-1.0, 1.0, 1.0])


def test_init_rejects_nan_size_at_entry() -> None:
    with pytest.raises(ValueError, match=r"size.*index 0"):
        Signals([1, 2, 0], size=[float("nan"), 1.0, 1.0])


def test_init_rejects_inf_size_at_entry() -> None:
    with pytest.raises(ValueError, match=r"size.*index 0"):
        Signals([1, 2, 0], size=[float("inf"), 1.0, 1.0])


def test_init_scalar_size_broadcasts() -> None:
    s = Signals([1, 0, 2], size=3.0)
    assert np.array_equal(s.size, [3.0, 3.0, 3.0])


def test_init_rejects_mismatched_size_length() -> None:
    with pytest.raises(ValueError, match="size"):
        Signals([1, 0, 2], size=[1.0, 2.0])


def test_init_rejects_boolean_size() -> None:
    with pytest.raises(ValueError, match="size"):
        Signals([1, 0, 2], size=[True, False, True])


# ---------------------------------------------------------------------------
# from_masks
# ---------------------------------------------------------------------------


def test_from_masks_long_and_short_entries() -> None:
    s = Signals.from_masks(
        5,
        long_entry=[True, False, False, False, False],
        short_entry=[False, False, True, False, False],
    )
    assert np.array_equal(s.action, [Signals.LONG, 0, Signals.SHORT, 0, 0])


def test_from_masks_exit_mask() -> None:
    s = Signals.from_masks(4, exit=[False, True, False, False])
    assert np.array_equal(s.action, [0, Signals.CLOSE, 0, 0])


def test_from_masks_entry_beats_exit_on_same_index() -> None:
    s = Signals.from_masks(
        3,
        long_entry=[True, False, False],
        exit=[True, False, False],
    )
    assert s.action[0] == Signals.LONG


def test_from_masks_short_entry_beats_exit_on_same_index() -> None:
    s = Signals.from_masks(
        3,
        short_entry=[True, False, False],
        exit=[True, False, False],
    )
    assert s.action[0] == Signals.SHORT


def test_from_masks_long_and_short_same_index_raises() -> None:
    with pytest.raises(ValueError, match=r"index 1"):
        Signals.from_masks(
            3,
            long_entry=[False, True, False],
            short_entry=[False, True, False],
        )


def test_from_masks_no_masks_gives_all_none() -> None:
    s = Signals.from_masks(4)
    assert np.array_equal(s.action, [0, 0, 0, 0])
    assert np.array_equal(s.size, [1.0, 1.0, 1.0, 1.0])


def test_from_masks_size_scalar() -> None:
    s = Signals.from_masks(3, long_entry=[True, False, False], size=2.5)
    assert np.array_equal(s.size, [2.5, 2.5, 2.5])


def test_from_masks_size_array_validated_at_entries() -> None:
    with pytest.raises(ValueError, match=r"size.*index 0"):
        Signals.from_masks(3, long_entry=[True, False, False], size=[0.0, 1.0, 1.0])


def test_from_masks_rejects_mask_wrong_length() -> None:
    with pytest.raises(ValueError, match="long_entry"):
        Signals.from_masks(3, long_entry=[True, False])


def test_from_masks_rejects_non_boolean_mask() -> None:
    with pytest.raises(ValueError, match="long_entry"):
        Signals.from_masks(3, long_entry=[1, 0, 0])


def test_from_masks_rejects_bad_n() -> None:
    with pytest.raises(ValueError, match="n"):
        Signals.from_masks(0)


def test_from_masks_rejects_bool_n() -> None:
    with pytest.raises(TypeError, match="n"):
        Signals.from_masks(True)


def test_from_masks_accepts_numpy_integer_n() -> None:
    s = Signals.from_masks(np.int64(4))
    assert len(s) == 4
