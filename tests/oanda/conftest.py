"""Shared fixtures for fxbt.oanda tests (docs/PLAN.md §3.8, §4).

Everything here is deterministic and offline: a fake monotonic clock, a
sleep spy that can be chained to the clock, the canary token §4 requires
every test in this package to use instead of a real one, and a real
loopback HTTP server for the R1 canary-through-the-real-stack tests (the
offline guard in tests/conftest.py explicitly allows 127.0.0.1/localhost).
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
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


class _CapturingHandler(BaseHTTPRequestHandler):
    """Records the headers of the first request and replies with 200 JSON."""

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's naming
        self.server.captured_headers = dict(self.headers.items())  # type: ignore[attr-defined]
        self.server.captured_path = self.path  # type: ignore[attr-defined]
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass  # keep test output quiet


@pytest.fixture
def loopback_server():
    """A real, single-threaded HTTP server bound to 127.0.0.1 on an ephemeral port.

    Used only by the R1 canary tests that must drive the real httpx/httpcore/h11
    stack (a MockTransport never runs h11's header validation, so it can't
    reproduce the bug those tests guard against).
    """
    server = HTTPServer(("127.0.0.1", 0), _CapturingHandler)
    server.captured_headers = None  # type: ignore[attr-defined]
    server.captured_path = None  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
