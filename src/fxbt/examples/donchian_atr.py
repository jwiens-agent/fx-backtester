"""Example 3: Donchian breakout, ATR-scaled size, volume confirmation.

docs/PLAN.md §8 T17, with the Algorithm contract §3.4, and the owner's
volume amendment (§0). This is the third built-in and the one the
owner specifically asked for: it is the only example that uses candle
`volume`, and it demonstrates a per-trade size that is not always 1.0.

Entries: a long opens when `close[i]` breaks above the `period`-candle
high (`rolling_max_prev(high, period)[i]`, i.e. the highest high over
the `period` candles *before* `i`, not including `i`) **and** `i`'s
volume confirms the breakout: `volume[i] > volume_factor *
sma(volume, volume_period)[i]` (the volume's own `volume_period`-candle
moving average, which includes candle `i` itself -- that is not
lookahead, since `sma` only ever looks at indices `<= i`). A short is
the exact mirror on the `period`-candle low, with the same volume
condition. A breakout on a candle whose volume does not clear the
average gives no signal at all on that candle.

Exit: the opposite, volume-confirmed breakout reverses the position
(the engine's state machine, §3.5). Otherwise, a position closes when
`close` crosses the channel midline against its own direction: a long
exits on `cross_below(close, midline)`, a short exits on
`cross_above(close, midline)`. Which one applies at index `i` depends
on `last_dir[i]`, the direction of the most recent entry at or before
`i` (`+1` after a long entry, `-1` after a short entry, `0` before the
first entry), computed without a per-candle loop: an index array that
is only set at entry candles and `-1` elsewhere, pushed forward with
`np.maximum.accumulate`, then mapped back to `+1`/`-1`/`0`. The merged
exit mask is
`((last_dir == 1) & cross_below(close, midline)) | ((last_dir == -1)
& cross_above(close, midline))`. This matters at an exact touch:
`cross_above`/`cross_below` both require the *previous* candle to be
on (or at) the other side, so if `close` sits exactly on the midline
one candle and then crosses it, a direction-naive merged mask
(`cross_below | cross_above`) would close a long on the very crossing
that is actually a move in its favour. Gating each half by
`last_dir` prevents that: an entry still beats an exit on the same
candle (the engine's precedence, §3.4), and an exit mask bit while
flat (before the first entry, or after a close and before the next
entry) is a documented no-op.

Size: `size = clip(target_atr / atr[i], min_size, max_size)`. When
`target_atr` is `None` (the default), the target is the *expanding*
mean of ATR up to and including `i` (`cumsum / count` over the
non-NaN ATR values seen so far) -- never a full-series mean or median,
which would use future data and break the no-lookahead guarantee.
Entries require the channel, ATR and volume to have all finished their
warm-up (no entry ever carries a NaN size).

Volume note (docs/PLAN.md R12): `candles.volume` is OANDA *tick*
volume (the count of price updates in the candle), not traded volume.
Comparing it to its own recent average is the standard proxy for
"unusual activity" in OTC FX, where no consolidated traded-volume tape
exists.
"""

from __future__ import annotations

import operator

import numpy as np

from fxbt.candles import Candles
from fxbt.indicators import atr, cross_above, cross_below, rolling_max_prev, rolling_min_prev, sma
from fxbt.signals import Signals


def _validate_positive_int(name: str, value: object) -> int:
    """Validate a strictly-positive int parameter with a clear message.

    Mirrors `fxbt.examples.sma_cross._validate_positive_int`: `bool` is
    rejected even though it satisfies `operator.index`, and any
    non-integer type (float, str, ...) raises `TypeError` before the
    `>= 1` value check (`ValueError`).
    """
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    try:
        value = operator.index(value)
    except TypeError:
        raise TypeError(f"{name} must be an int, got {type(value).__name__}") from None
    if value < 1:
        raise ValueError(f"{name} must be >= 1, got {value}")
    return value


def _validate_positive_float(name: str, value: object) -> float:
    """Validate a strictly-positive, finite float/int parameter.

    `bool` is rejected (it is technically an `int` subclass but never a
    sane size/factor). Any other non-numeric type raises `TypeError`.
    NaN, +-inf and non-positive values all raise `ValueError`.
    """
    if isinstance(value, bool) or not isinstance(value, int | float | np.integer | np.floating):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__}")
    value = float(value)
    if not np.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if value <= 0:
        raise ValueError(f"{name} must be > 0, got {value}")
    return value


class DonchianAtr:
    """Donchian channel breakout, ATR-scaled size, volume-confirmed entries.

    Params:
        period: the Donchian channel window (default 20). Positive int.
        atr_period: the ATR window (default 14). Positive int.
        target_atr: the ATR level the size targets (default `None`).
            `None` uses the *expanding* mean of ATR up to and including
            the current candle (never a full-series statistic, which
            would look ahead). If given, must be a finite number > 0.
        min_size, max_size: the size clip bounds (defaults 0.25, 3.0).
            Both must be finite and > 0, and `min_size <= max_size`.
        volume_period: the volume moving-average window (default 20).
            Positive int.
        volume_factor: the volume confirmation multiplier (default
            1.0). Must be finite and > 0.

    No lookahead: every indicator comes from `fxbt.indicators`, which
    only ever looks at indices `<= i` (`rolling_max_prev`/
    `rolling_min_prev` strictly `< i`); the expanding-mean size target
    is a running `cumsum`/`count` over `<= i` as well.
    """

    name = "donchian_atr"

    def __init__(
        self,
        period: int = 20,
        atr_period: int = 14,
        target_atr: float | None = None,
        min_size: float = 0.25,
        max_size: float = 3.0,
        volume_period: int = 20,
        volume_factor: float = 1.0,
    ) -> None:
        period = _validate_positive_int("period", period)
        atr_period = _validate_positive_int("atr_period", atr_period)
        volume_period = _validate_positive_int("volume_period", volume_period)
        if target_atr is not None:
            target_atr = _validate_positive_float("target_atr", target_atr)
        min_size = _validate_positive_float("min_size", min_size)
        max_size = _validate_positive_float("max_size", max_size)
        if min_size > max_size:
            raise ValueError(
                f"min_size must be <= max_size, got min_size={min_size}, max_size={max_size}"
            )
        volume_factor = _validate_positive_float("volume_factor", volume_factor)

        self.period = period
        self.atr_period = atr_period
        self.target_atr = target_atr
        self.min_size = min_size
        self.max_size = max_size
        self.volume_period = volume_period
        self.volume_factor = volume_factor

    def _size_array(self, atr_vals: np.ndarray) -> np.ndarray:
        """`clip(target / atr, min_size, max_size)`, NaN-preserving."""
        if self.target_atr is not None:
            target = np.full_like(atr_vals, self.target_atr)
        else:
            valid = np.isfinite(atr_vals)
            cumsum = np.cumsum(np.where(valid, atr_vals, 0.0))
            count = np.cumsum(valid.astype(np.float64))
            with np.errstate(invalid="ignore", divide="ignore"):
                target = np.where(count > 0, cumsum / count, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            raw = target / atr_vals
        # np.clip propagates NaN through unchanged, so a NaN target
        # stays NaN here, never a fabricated finite size. A NaN
        # atr_vals[i] (warm-up) also stays NaN, but a *zero* atr_vals[i]
        # with a positive target gives +inf, which np.clip clips down
        # to max_size (not NaN).
        return np.clip(raw, self.min_size, self.max_size)

    def signals(self, candles: Candles) -> Signals:
        high = candles.high
        n = len(high)
        low = candles.low
        close = candles.close

        volume = np.asarray(candles.volume, dtype=np.float64)
        bad = np.flatnonzero(~np.isfinite(volume))
        if bad.size:
            raise ValueError(f"{self.name}: volume is non-finite at index {int(bad[0])}")

        upper = rolling_max_prev(high, self.period)
        lower = rolling_min_prev(low, self.period)
        midline = (upper + lower) / 2.0

        atr_vals = atr(high, low, close, self.atr_period)
        size = self._size_array(atr_vals)
        size_ready = np.isfinite(size)

        volume_avg = sma(volume, self.volume_period)
        volume_confirmed = (
            np.isfinite(volume_avg)
            & np.isfinite(volume)
            & (volume > self.volume_factor * volume_avg)
        )

        breakout_long = np.isfinite(close) & np.isfinite(upper) & (close > upper)
        breakout_short = np.isfinite(close) & np.isfinite(lower) & (close < lower)

        long_entry = breakout_long & volume_confirmed & size_ready
        short_entry = breakout_short & volume_confirmed & size_ready

        # Direction of the most recent entry at or before i: +1 after a
        # long entry, -1 after a short entry, 0 before the first entry.
        # Computed without a per-candle loop: seed an index array with
        # the entry position wherever an entry happened and -1
        # elsewhere, forward-fill with a running max (entries only move
        # the index forward), then look up the direction at that index.
        entry_idx = np.where(long_entry | short_entry, np.arange(n), -1)
        last_entry_idx = np.maximum.accumulate(entry_idx)
        last_dir = np.where(
            last_entry_idx < 0,
            0,
            np.where(long_entry[np.clip(last_entry_idx, 0, n - 1)], 1, -1),
        )

        exit_mask = ((last_dir == 1) & cross_below(close, midline)) | (
            (last_dir == -1) & cross_above(close, midline)
        )

        return Signals.from_masks(
            n, long_entry=long_entry, short_entry=short_entry, exit=exit_mask, size=size
        )
