"""assert_no_lookahead(): detect lookahead in a vectorized algorithm.

See docs/PLAN.md §3.4 (R4). The engine already enforces next-open fills,
but a vectorized `signals(candles)` can still cheat (e.g. `np.roll(close,
-1)`). This recomputes signals on several prefixes of `candles` and checks
they agree with the full-series signals up to each cut.
"""

from __future__ import annotations

import numpy as np

from fxbt.algorithm import _algo_name, compute_signals
from fxbt.candles import Candles


def _default_cuts(n: int) -> list[int]:
    cuts = {
        max(1, round(n * 0.25)),
        max(1, round(n * 0.5)),
        max(1, round(n * 0.75)),
    }
    if n >= 3:
        cuts.add(n - 2)
    return sorted(c for c in cuts if 1 <= c <= n)


def assert_no_lookahead(algo: object, candles: Candles, cuts: object = None) -> None:
    """Assert that `algo` produces no lookahead on `candles`.

    For each cut `c` in `cuts` (default: 25%, 50%, 75% of `len(candles)`
    plus `n - 2`), recomputes signals on the prefix `candles[:c]` and
    asserts they equal the full-series signals' first `c` entries.
    Raises `AssertionError` on any mismatch, naming the algorithm, the
    cut and the first differing index.
    """
    n = len(candles)
    name = _algo_name(algo)

    if cuts is None:
        cuts = _default_cuts(n)
    else:
        cuts = sorted(int(c) for c in cuts)

    full = compute_signals(algo, candles)

    for cut in cuts:
        if not (1 <= cut <= n):
            raise ValueError(f"{name}: cut {cut} is out of range for {n} candles")

        prefix_signals = compute_signals(algo, candles[:cut])

        expected_action = full.action[:cut]
        if not np.array_equal(prefix_signals.action, expected_action):
            bad = np.flatnonzero(prefix_signals.action != expected_action)
            idx = int(bad[0])
            raise AssertionError(
                f"{name}: lookahead detected in action at index {idx} for cut={cut} "
                f"(prefix gave {int(prefix_signals.action[idx])}, "
                f"full series gave {int(expected_action[idx])})"
            )

        expected_size = full.size[:cut]
        if not np.array_equal(prefix_signals.size, expected_size):
            bad = np.flatnonzero(prefix_signals.size != expected_size)
            idx = int(bad[0])
            raise AssertionError(
                f"{name}: lookahead detected in size at index {idx} for cut={cut} "
                f"(prefix gave {prefix_signals.size[idx]!r}, "
                f"full series gave {expected_size[idx]!r})"
            )
