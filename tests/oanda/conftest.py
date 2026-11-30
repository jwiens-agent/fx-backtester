"""Shared fixtures for fxbt.oanda tests (docs/PLAN.md §3.8, §4).

Everything here is deterministic and offline: a fake monotonic clock, a
sleep spy that can be chained to the clock, and the canary token §4
requires every test in this package to use instead of a real one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# The exact canary from docs/PLAN.md §4. Never a real token.
CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


class FakeClock:
    """An injectable monotonic clock that only advances when told to."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class SleepSpy:
    """An injectable sleep that records every call instead of blocking.

    When given a `FakeClock`, each recorded sleep also advances it, so
    code that measures elapsed time via the same clock sees consistent
    results without a real delay.
    """

    def __init__(self, clock: FakeClock | None = None) -> None:
        self.calls: list[float] = []
        self._clock = clock

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        if self._clock is not None:
            self._clock.advance(seconds)


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def sleep_spy(fake_clock: FakeClock) -> SleepSpy:
    return SleepSpy(fake_clock)


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "fixtures" / "oanda"
