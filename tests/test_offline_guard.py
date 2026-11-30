"""Meta-test: proves the offline network guard in conftest.py actually blocks
a real connection attempt."""

from __future__ import annotations

import socket

import pytest


def test_real_socket_connect_is_blocked() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1)
    try:
        with pytest.raises(OSError, match="network access blocked in tests"):
            sock.connect(("example.com", 80))
    finally:
        sock.close()


def test_real_getaddrinfo_is_blocked() -> None:
    with pytest.raises(OSError, match="network access blocked in tests"):
        socket.getaddrinfo("example.com", 80)


def test_real_create_connection_is_blocked() -> None:
    with pytest.raises(OSError, match="network access blocked in tests"):
        socket.create_connection(("example.com", 80), timeout=1)


def test_real_connect_ex_is_blocked() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1)
    try:
        with pytest.raises(OSError, match="network access blocked in tests"):
            sock.connect_ex(("example.com", 80))
    finally:
        sock.close()


def test_loopback_connect_is_not_blocked() -> None:
    # Loopback is allowed so local test servers / httpx MockTransport-adjacent
    # code is unaffected. We don't need a listener; a refused connection
    # (ConnectionRefusedError, a subclass of OSError that is NOT our guard's
    # OSError message) still proves the guard let it through to the real
    # socket layer rather than raising our synthetic block message.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1)
    try:
        try:
            sock.connect(("127.0.0.1", 1))
        except OSError as exc:
            assert "network access blocked in tests" not in str(exc)
    finally:
        sock.close()
