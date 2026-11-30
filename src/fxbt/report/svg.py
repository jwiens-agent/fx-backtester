"""Inline SVG equity step chart with decimation (docs/PLAN.md §3.13).

`render_equity_svg` draws the realized-cumulative-pips curve returned by
`fxbt.stats.equity_curve` as a self-contained `<svg>...</svg>` string: a
step line, a zero line, min/max y labels, and 5 time ticks. There is no
external resource (no `xlink:href` to anything, no CSS `url(...)`), so
the output is safe to inline directly into `report.html`.

Decimation (§3.13): "If the curve has more than 4000 points, it is
decimated with per-bucket min and max for the chart only (the CSV keeps
every point)." The curve is split into contiguous time buckets; each
bucket contributes its min and max value (ordered by original index, so
the chart line never runs backwards in time), which keeps every local
extremum visible while bounding the point count at `2 * n_buckets`.
"""

from __future__ import annotations

import math

import numpy as np

from fxbt.report.fmt import escape
from fxbt.timeutil import to_iso

__all__ = ["decimate", "render_equity_svg"]

_MAX_POINTS = 4000


def decimate(
    time_arr: np.ndarray, values: np.ndarray, max_points: int = _MAX_POINTS
) -> tuple[np.ndarray, np.ndarray]:
    """Return `(time, values)` decimated to at most `max_points` points.

    Each bucket of (approximately) `ceil(n / n_buckets)` consecutive
    points contributes its min and max value, in original (time) order.
    A bucket of a single point contributes just that one point, so the
    result never exceeds `2 * n_buckets <= max_points` points. Returns
    the input unchanged if it already has `max_points` or fewer.
    """
    n = len(values)
    if n != len(time_arr):
        raise ValueError(f"time_arr and values must have the same length ({len(time_arr)} vs {n})")
    if max_points < 2:
        raise ValueError(f"max_points must be at least 2, got {max_points}")
    if n <= max_points:
        return time_arr, values

    n_buckets = max_points // 2
    bucket_size = math.ceil(n / n_buckets)

    out_time: list[np.datetime64] = []
    out_values: list[float] = []
    for start in range(0, n, bucket_size):
        end = min(start + bucket_size, n)
        chunk = values[start:end]
        if end - start == 1:
            out_time.append(time_arr[start])
            out_values.append(float(chunk[0]))
            continue
        local_min = int(np.argmin(chunk))
        local_max = int(np.argmax(chunk))
        first, second = sorted((local_min, local_max))
        out_time.append(time_arr[start + first])
        out_values.append(float(chunk[first]))
        if second != first:
            out_time.append(time_arr[start + second])
            out_values.append(float(chunk[second]))

    return np.array(out_time, dtype=time_arr.dtype), np.array(out_values, dtype=np.float64)


def _x(t: np.datetime64, t0: int, t1: int, left: float, right: float) -> float:
    if t1 == t0:
        return (left + right) / 2.0
    frac = (int(t.astype("int64")) - t0) / (t1 - t0)
    return left + frac * (right - left)


def _y(v: float, y0: float, y1: float, top: float, bottom: float) -> float:
    if y1 == y0:
        return (top + bottom) / 2.0
    frac = (v - y0) / (y1 - y0)
    return bottom - frac * (bottom - top)


def render_equity_svg(
    time_arr: np.ndarray,
    cum_pips: np.ndarray,
    *,
    width: int = 760,
    height: int = 220,
    max_points: int = _MAX_POINTS,
) -> str:
    """Render the equity curve `(time, cum_pips)` as an inline `<svg>`.

    Works for the zero-trade case (a flat line at 0, §3.13 acceptance):
    `time_arr`/`cum_pips` must still have at least 1 point (the
    `equity_curve` contract always has at least the initial point).
    """
    n = len(cum_pips)
    if n != len(time_arr):
        raise ValueError(
            f"time_arr and cum_pips must have the same length ({len(time_arr)} vs {n})"
        )
    if n == 0:
        raise ValueError("render_equity_svg requires at least one point")

    bad = np.flatnonzero(~np.isfinite(cum_pips))
    if bad.size:
        raise ValueError(f"cum_pips: non-finite value at index {int(bad[0])}")

    dec_time, dec_values = decimate(time_arr, cum_pips, max_points=max_points)

    margin_left, margin_right = 56.0, 16.0
    margin_top, margin_bottom = 16.0, 28.0
    plot_left, plot_right = margin_left, width - margin_right
    plot_top, plot_bottom = margin_top, height - margin_bottom

    t0 = int(time_arr[0].astype("int64"))
    t1 = int(time_arr[-1].astype("int64"))

    data_min = float(np.min(cum_pips))
    data_max = float(np.max(cum_pips))
    y_min = min(0.0, data_min)
    y_max = max(0.0, data_max)
    if y_max - y_min < 1e-9:
        # Degenerate range (e.g. the all-zero flat line of the
        # zero-trade case): pad symmetrically so the geometry below
        # never divides by zero.
        y_min -= 0.5
        y_max += 0.5

    points = [
        (_x(t, t0, t1, plot_left, plot_right), _y(float(v), y_min, y_max, plot_top, plot_bottom))
        for t, v in zip(dec_time, dec_values, strict=True)
    ]

    path_parts = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for px, py in points[1:]:
        # Step line: hold the previous value until the next time, then
        # jump. "H" then "V" draws exactly that horizontal-then-vertical
        # step.
        path_parts.append(f"H {px:.2f}")
        path_parts.append(f"V {py:.2f}")
    path_d = " ".join(path_parts)

    zero_y = _y(0.0, y_min, y_max, plot_top, plot_bottom)

    time_ticks_n = min(5, n)
    if time_ticks_n <= 1:
        tick_positions = [0]
    else:
        tick_positions = [round(i * (n - 1) / (time_ticks_n - 1)) for i in range(time_ticks_n)]
    tick_labels = []
    for idx in sorted(set(tick_positions)):
        tx = _x(time_arr[idx], t0, t1, plot_left, plot_right)
        label = escape(to_iso(time_arr[idx]))
        tick_labels.append(
            f'<text x="{tx:.2f}" y="{height - 8:.2f}" font-size="10" '
            f'text-anchor="middle">{label}</text>'
        )

    svg_parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        'role="img" aria-label="Equity curve (cumulative pips)" '
        'xmlns="http://www.w3.org/2000/svg">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff" />',
        f'<line x1="{plot_left:.2f}" y1="{zero_y:.2f}" x2="{plot_right:.2f}" '
        f'y2="{zero_y:.2f}" stroke="#bbbbbb" stroke-width="1" stroke-dasharray="4,3" />',
        f'<path d="{path_d}" fill="none" stroke="#1a56db" stroke-width="1.5" />',
        f'<text x="4" y="{plot_top + 10:.2f}" font-size="10">{escape(f"{y_max:.1f}")}</text>',
        f'<text x="4" y="{plot_bottom:.2f}" font-size="10">{escape(f"{y_min:.1f}")}</text>',
        *tick_labels,
        "</svg>",
    ]
    return "\n".join(svg_parts)
