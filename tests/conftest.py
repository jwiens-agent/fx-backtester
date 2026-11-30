"""Shared pytest fixtures for the fxbt test suite.

This module is written once in T1 (docs/PLAN.md §2.2 hotspot rules). Later
tasks add their own conftest.py files in subfolders instead of editing this
one.
"""

from __future__ import annotations

import socket

import pytest

_ALLOWED_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _is_loopback(address: object) -> bool:
    if isinstance(address, tuple) and address:
        host = address[0]
    else:
        host = address
    return isinstance(host, str) and host in _ALLOWED_HOSTS


@pytest.fixture(autouse=True)
def _block_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make real network access fail everywhere except loopback.

    Tests exercising HTTP code must inject a transport (e.g.
    httpx.MockTransport) instead of making a real connection.
    """

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create_connection = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self: socket.socket, address: object, *args: object, **kwargs: object):
        if _is_loopback(address):
            return real_connect(self, address, *args, **kwargs)
        raise OSError(f"network access blocked in tests: connect to {address!r}")

    def guarded_connect_ex(self: socket.socket, address: object, *args: object, **kwargs: object):
        if _is_loopback(address):
            return real_connect_ex(self, address, *args, **kwargs)
        raise OSError(f"network access blocked in tests: connect_ex to {address!r}")

    def guarded_create_connection(address: object, *args: object, **kwargs: object):
        if _is_loopback(address):
            return real_create_connection(address, *args, **kwargs)
        raise OSError(f"network access blocked in tests: create_connection to {address!r}")

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object):
        if host in _ALLOWED_HOSTS:
            return real_getaddrinfo(host, *args, **kwargs)
        raise OSError(f"network access blocked in tests: getaddrinfo for {host!r}")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
