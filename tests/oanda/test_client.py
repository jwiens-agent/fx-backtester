"""Tests for fxbt.oanda.client (docs/PLAN.md §3.8, T10 acceptance)."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from fxbt.oanda.client import (
    DEMO_BASE_URL,
    LiveHostRefused,
    MissingToken,
    OandaClient,
    OandaHTTPError,
    RequestRefused,
    UnsupportedHost,
    resolve_base_url,
    validate_base_url,
)

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


class _LoopbackRewriteTransport(httpx.BaseTransport):
    """Wraps a real `httpx.HTTPTransport`, rewriting every request to loopback.

    `OandaClient` only accepts the demo host as its base URL, so the
    request that is *built* (and guarded) always targets
    `https://api-fxpractice.oanda.com`. This transport rewrites the URL to
    `http://127.0.0.1:<port>` only at send time, after the guard has run,
    so the bytes that actually cross the wire - and the real h11 header
    validation that runs on them - go to the test's loopback server
    instead of the network.
    """

    def __init__(self, port: int) -> None:
        self._inner = httpx.HTTPTransport()
        self._port = port

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


class CallRecorder:
    """Wraps a handler, recording every request it is asked to serve."""

    def __init__(self, handler):
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


def make_client(handler, *, clock=None, sleep=None, rng=None, token=CANARY_TOKEN, base_url=None):
    recorder = CallRecorder(handler)
    client = OandaClient(
        token,
        base_url=base_url,
        transport=httpx.MockTransport(recorder),
        clock=clock if clock is not None else lambda: 0.0,
        sleep=sleep if sleep is not None else (lambda s: None),
        rng=rng,
    )
    return client, recorder


def json_response(status: int, body: dict | None = None, headers: dict | None = None):
    return httpx.Response(status, json=body if body is not None else {}, headers=headers)


# ---------------------------------------------------------------------------
# Host validation (no network call either way)
# ---------------------------------------------------------------------------


def test_validate_base_url_accepts_the_demo_host() -> None:
    assert validate_base_url(DEMO_BASE_URL) == DEMO_BASE_URL


@pytest.mark.parametrize(
    "live_url", ["https://api-fxtrade.oanda.com", "https://stream-fxtrade.oanda.com"]
)
def test_live_hosts_are_refused_with_the_clear_message(live_url: str) -> None:
    with pytest.raises(LiveHostRefused, match="live host"):
        validate_base_url(live_url)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://api-fxpractice.oanda.com",  # wrong scheme
        "https://example.com",
        "https://api-fxpractice.oanda.com/v3",  # has a path
        "not-a-url",
    ],
)
def test_other_hosts_raise_unsupported_host(bad_url: str) -> None:
    with pytest.raises(UnsupportedHost):
        validate_base_url(bad_url)


def test_constructing_a_client_with_a_live_host_refuses_before_any_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    recorder = CallRecorder(handler)
    with pytest.raises(LiveHostRefused):
        OandaClient(
            CANARY_TOKEN,
            base_url="https://api-fxtrade.oanda.com",
            transport=httpx.MockTransport(recorder),
        )
    assert recorder.requests == []


def test_constructing_a_client_with_an_unsupported_host_refuses_before_any_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    recorder = CallRecorder(handler)
    with pytest.raises(UnsupportedHost):
        OandaClient(
            CANARY_TOKEN,
            base_url="https://example.com",
            transport=httpx.MockTransport(recorder),
        )
    assert recorder.requests == []


def test_oanda_api_url_env_var_is_validated_like_an_explicit_base_url(monkeypatch) -> None:
    monkeypatch.setenv("OANDA_API_URL", "https://api-fxtrade.oanda.com")
    with pytest.raises(LiveHostRefused):
        resolve_base_url(None)


def test_no_env_var_and_no_base_url_defaults_to_demo(monkeypatch) -> None:
    monkeypatch.delenv("OANDA_API_URL", raising=False)
    assert resolve_base_url(None) == DEMO_BASE_URL


def test_explicit_base_url_overrides_the_env_var(monkeypatch) -> None:
    monkeypatch.setenv("OANDA_API_URL", "https://api-fxtrade.oanda.com")
    # The explicit demo URL must win even though the env var is a live host.
    assert resolve_base_url(DEMO_BASE_URL) == DEMO_BASE_URL


# ---------------------------------------------------------------------------
# Request-time guard
# ---------------------------------------------------------------------------


def test_non_get_request_is_refused_before_sending() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client._guard_request("POST", "/v3/instruments/EUR_USD/candles")
    assert recorder.requests == []


@pytest.mark.parametrize(
    "path",
    [
        "/v3/accounts/001/orders",
        "/v3/instruments/EUR_USD/pricing",
        "/v3/instruments/EUR_USD/candles/extra",
        "/../etc/passwd",
    ],
)
def test_non_allowlisted_path_is_refused(path: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json(path)
    assert recorder.requests == []


@pytest.mark.parametrize("path", ["/v3/accounts", "/v3/accounts/001-002-0030-001/instruments"])
def test_accounts_paths_are_allowed(path: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"ok": True})

    client, recorder = make_client(handler)
    assert client.get_json(path) == {"ok": True}
    assert len(recorder.requests) == 1


def test_candles_path_with_an_invalid_instrument_name_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json("/v3/instruments/eur-usd/candles")
    assert recorder.requests == []


def test_candles_path_with_a_valid_instrument_name_is_allowed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"candles": []})

    client, recorder = make_client(handler)
    assert client.get_json("/v3/instruments/EUR_USD/candles") == {"candles": []}
    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/v3/accounts/001-002-0030-001/../instruments", id="dotdot"),
        pytest.param("/v3/accounts/001-002-0030-001#/instruments", id="hash"),
        pytest.param("/v3/accounts/001-002-0030-001?x=/instruments", id="question"),
        pytest.param("/v3/accounts/%2e%2e/instruments", id="percent_dotdot"),
        pytest.param("/v3/accounts/001-002-0030-001%2Forders/instruments", id="percent_slash"),
        pytest.param("/v3/accounts/001-002-0030-001;x/instruments", id="semicolon"),
    ],
)
def test_each_b2_probe_is_refused_with_zero_transport_calls(path: str) -> None:
    """Every B2 probe from the review report is refused before sending."""

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json(path)
    assert recorder.requests == []


def test_non_default_port_in_the_built_request_is_refused() -> None:
    """Defense-in-depth: the built-request guard checks the port directly.

    `validate_base_url` already refuses a base URL with a port before any
    client is even constructed, so this exercises `_guard_built_request`
    directly against a request that was built against a non-default port.
    """

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    bad_request = client._client.build_request(
        "GET", "https://api-fxpractice.oanda.com:8443/v3/accounts"
    )
    with pytest.raises(RequestRefused):
        client._guard_built_request(bad_request)
    assert recorder.requests == []


@pytest.mark.parametrize(
    "account_id",
    ["1", "abc", "001-002-0030", "001-002-0030-0011", "001_002_0030_001", "../001-002-0030-001"],
)
def test_malformed_account_id_is_refused(account_id: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json(f"/v3/accounts/{account_id}/instruments")
    assert recorder.requests == []


def test_get_json_sends_the_exact_request_it_guarded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The request `_guard_built_request` inspected is the one that is sent.

    Patches the guard to record the request object it was given, and
    compares it (by identity) with the one the transport actually
    receives, so a refactor that rebuilds the request after guarding it
    would be caught.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"ok": True})

    client, recorder = make_client(handler)
    guarded: list[httpx.Request] = []
    original_guard = client._guard_built_request

    def spy_guard(request: httpx.Request) -> None:
        guarded.append(request)
        original_guard(request)

    monkeypatch.setattr(client, "_guard_built_request", spy_guard)
    client.get_json("/v3/accounts")
    assert len(guarded) == 1
    assert len(recorder.requests) == 1
    assert guarded[0] is recorder.requests[0]


def test_a_3xx_response_is_treated_as_an_error_and_not_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://example.com"})

    client, recorder = make_client(handler)
    with pytest.raises(OandaHTTPError) as excinfo:
        client.get_json("/v3/accounts")
    assert excinfo.value.status == 302
    assert len(recorder.requests) == 1  # the redirect itself is not followed


# ---------------------------------------------------------------------------
# Retry and backoff
# ---------------------------------------------------------------------------


def test_429_honors_retry_after_then_succeeds(fake_clock, sleep_spy) -> None:
    responses = [
        json_response(429, {"errorMessage": "slow down"}, headers={"Retry-After": "2"}),
        json_response(200, {"ok": True}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client, recorder = make_client(handler, clock=fake_clock, sleep=sleep_spy)
    assert client.get_json("/v3/accounts") == {"ok": True}
    assert len(recorder.requests) == 2
    assert sleep_spy.calls[0] == pytest.approx(2.0)


def test_503_twice_then_200_succeeds_after_three_attempts(
    fake_clock, sleep_spy, fixtures_dir
) -> None:
    import numpy as np

    error_body = json.loads((fixtures_dir / "error_503.json").read_text())
    responses = [
        json_response(503, error_body),
        json_response(503, error_body),
        json_response(200, {"ok": True}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client, recorder = make_client(
        handler, clock=fake_clock, sleep=sleep_spy, rng=np.random.default_rng(0)
    )
    assert client.get_json("/v3/accounts") == {"ok": True}
    assert len(recorder.requests) == 3
    assert len(sleep_spy.calls) == 2


def test_five_failures_raise_oanda_http_error(fake_clock, sleep_spy) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(503, {"errorMessage": "down"})

    client, recorder = make_client(handler, clock=fake_clock, sleep=sleep_spy)
    with pytest.raises(OandaHTTPError) as excinfo:
        client.get_json("/v3/accounts")
    assert excinfo.value.status == 503
    assert len(recorder.requests) == 5
    assert len(sleep_spy.calls) == 4  # one fewer sleep than attempts


def test_connect_timeout_is_retried(fake_clock, sleep_spy) -> None:
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ConnectTimeout("boom")
        return json_response(200, {"ok": True})

    client, recorder = make_client(handler, clock=fake_clock, sleep=sleep_spy)
    assert client.get_json("/v3/accounts") == {"ok": True}
    assert len(recorder.requests) == 2
    assert len(sleep_spy.calls) == 1


def test_401_is_not_retried_and_gives_the_token_hint(fixtures_dir) -> None:
    body = json.loads((fixtures_dir / "error_401.json").read_text())

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(401, body)

    client, recorder = make_client(handler)
    with pytest.raises(OandaHTTPError, match="demo/practice token"):
        client.get_json("/v3/accounts")
    assert len(recorder.requests) == 1  # not retried


@pytest.mark.parametrize("status", [400, 403, 404])
def test_non_retried_statuses_fail_immediately(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(status, {"errorMessage": "nope"})

    client, recorder = make_client(handler)
    with pytest.raises(OandaHTTPError) as excinfo:
        client.get_json("/v3/accounts")
    assert excinfo.value.status == status
    assert len(recorder.requests) == 1


def test_oanda_http_error_message_includes_the_error_message_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(400, {"errorMessage": "bad request detail"})

    client, _ = make_client(handler)
    with pytest.raises(OandaHTTPError, match="bad request detail"):
        client.get_json("/v3/accounts")


# ---------------------------------------------------------------------------
# Token safety: the canary must never leak
# ---------------------------------------------------------------------------


def test_authorization_header_is_sent_exactly_as_bearer_token() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return json_response(200, {"ok": True})

    client, _ = make_client(handler, token=CANARY_TOKEN)
    client.get_json("/v3/accounts")
    assert seen["auth"] == f"Bearer {CANARY_TOKEN}"


def test_repr_never_shows_the_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return json_response(200, {})

    client, _ = make_client(handler, token=CANARY_TOKEN)
    assert CANARY_TOKEN not in repr(client)
    assert CANARY_TOKEN not in str(client)


def test_exception_message_scrubs_the_token_for_each_non_401_status() -> None:
    """R4: the OANDA errorMessage body is scrubbed for every status.

    401's fixed message never includes the body at all (see
    `test_401_is_not_retried_and_gives_the_token_hint`), so this is a
    vacuous check for 401; it is parametrized over the other statuses
    that *do* forward the body's errorMessage into the exception.
    """
    for status in (400, 403, 404):

        def handler(request: httpx.Request, _status: int = status) -> httpx.Response:
            return json_response(_status, {"errorMessage": f"token was {CANARY_TOKEN}"})

        client, _ = make_client(handler, token=CANARY_TOKEN)
        with pytest.raises(OandaHTTPError) as excinfo:
            client.get_json("/v3/accounts")
        assert excinfo.value.status == status
        assert CANARY_TOKEN not in str(excinfo.value)


def test_exception_message_scrubs_the_token_after_exhausted_503_retries(
    fake_clock, sleep_spy
) -> None:
    """R4: scrubbing also applies on the exhausted-retries 5xx path."""

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(503, {"errorMessage": f"token was {CANARY_TOKEN}"})

    client, _ = make_client(handler, token=CANARY_TOKEN, clock=fake_clock, sleep=sleep_spy)
    with pytest.raises(OandaHTTPError) as excinfo:
        client.get_json("/v3/accounts")
    assert excinfo.value.status == 503
    assert CANARY_TOKEN not in str(excinfo.value)


def test_debug_logging_never_shows_the_token(caplog: pytest.LogCaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"ok": True})

    client, _ = make_client(handler, token=CANARY_TOKEN)
    with caplog.at_level(logging.DEBUG, logger="fxbt"):
        client.get_json("/v3/accounts")
    assert CANARY_TOKEN not in caplog.text


@pytest.mark.parametrize("suffix", ["\r", "\n", " ", "\t"])
def test_token_with_trailing_whitespace_is_rejected_before_any_request(suffix: str) -> None:
    """R1 regression: a CRLF/space-suffixed canary is refused, not sent.

    This is the exact shape of token a CRLF-encoded `.env` or a careless
    copy/paste produces. Before the fix, this suffix survived into the
    `Authorization` header and caused a real `httpx.LocalProtocolError`
    whose text contained the full token.
    """

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    recorder = CallRecorder(handler)
    with pytest.raises(ValueError):
        OandaClient(CANARY_TOKEN + suffix, transport=httpx.MockTransport(recorder))
    assert recorder.requests == []


def test_real_transport_sends_the_exact_bearer_header_to_loopback(loopback_server) -> None:
    """R1: a clean token, driven through the real httpx/httpcore/h11 stack.

    Uses a real `httpx.HTTPTransport` (not `MockTransport`, which never
    runs h11's header validation) rewritten to a loopback server, per the
    T1 offline guard's explicit loopback allowance. Confirms the header
    that actually reaches the wire is exactly `Bearer <canary>` with 0
    leaked characters.
    """
    port = loopback_server.server_address[1]
    transport = _LoopbackRewriteTransport(port)
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        result = client.get_json("/v3/accounts")
    finally:
        client.close()
    assert result == {"ok": True}
    assert loopback_server.captured_headers is not None
    assert loopback_server.captured_headers.get("Authorization") == f"Bearer {CANARY_TOKEN}"


def test_transport_error_text_containing_the_canary_never_leaks(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R1: even if a transport error's own text contains the canary, it never
    reaches the final exception or any DEBUG log line from any logger."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"connection refused while talking to {CANARY_TOKEN}")

    client, _ = make_client(handler, token=CANARY_TOKEN)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(OandaHTTPError) as excinfo:
            client.get_json("/v3/accounts")
    assert CANARY_TOKEN not in str(excinfo.value)
    assert excinfo.value.__cause__ is None  # raised "from None": no chained text either
    assert CANARY_TOKEN not in caplog.text


def test_local_protocol_error_is_not_retried_and_does_not_leak_its_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R1: httpx.LocalProtocolError is deterministic, so it is never retried,
    and its own message text (which can contain a raw header value) is
    never put into the exception or any log line."""
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        raise httpx.LocalProtocolError(f"illegal header value b'Bearer {CANARY_TOKEN}\\r'")

    client, _ = make_client(handler, token=CANARY_TOKEN)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(OandaHTTPError) as excinfo:
            client.get_json("/v3/accounts")
    assert attempts["n"] == 1  # not retried
    assert CANARY_TOKEN not in str(excinfo.value)
    assert CANARY_TOKEN not in caplog.text


def test_missing_token_constructor_rejects_empty_string() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    recorder = CallRecorder(handler)
    with pytest.raises(ValueError):
        OandaClient("", transport=httpx.MockTransport(recorder))
    assert recorder.requests == []


def test_missing_token_error_is_importable_from_the_client_module() -> None:
    # fxbt.oanda.secrets.MissingToken re-exported for convenience.
    assert issubclass(MissingToken, RuntimeError)


# ---------------------------------------------------------------------------
# Throttle
# ---------------------------------------------------------------------------


def test_throttle_sleeps_when_requests_are_faster_than_the_rate_limit(
    fake_clock, sleep_spy
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"ok": True})

    client, _ = make_client(handler, clock=fake_clock, sleep=sleep_spy)
    client.get_json("/v3/accounts")
    client.get_json("/v3/accounts")
    # The second call happens at the same instant as the first (the fake
    # clock never advances on its own), so it must be throttled.
    assert any(s > 0 for s in sleep_spy.calls)


def test_throttle_does_not_sleep_when_enough_time_has_passed() -> None:
    clock = {"t": 0.0}

    def tick() -> float:
        return clock["t"]

    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, {"ok": True})

    client, _ = make_client(handler, clock=tick, sleep=sleeps.append)
    client.get_json("/v3/accounts")
    clock["t"] += 1.0  # plenty of time for the 20 req/s throttle
    client.get_json("/v3/accounts")
    assert sleeps == []
