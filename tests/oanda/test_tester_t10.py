"""Tester-added cases for T10 (card t_4c99d2a4): edge paths flagged in
TEST_HANDOFF.md as "checked indirectly" by the developer's suite, plus a
couple of extra non-vacuous checks on the request-time guard and retry
semantics that the acceptance criteria call out explicitly.

These are additive; nothing here duplicates an existing assertion made in
tests/oanda/test_client.py or tests/oanda/test_secrets.py.
"""

from __future__ import annotations

import httpx
import pytest

from fxbt.oanda.client import OandaClient, OandaHTTPError, RequestRefused

CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"


class CallRecorder:
    def __init__(self, handler):
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


def make_client(handler, *, clock=None, sleep=None, rng=None, token=CANARY_TOKEN):
    recorder = CallRecorder(handler)
    client = OandaClient(
        token,
        transport=httpx.MockTransport(recorder),
        clock=clock if clock is not None else lambda: 0.0,
        sleep=sleep if sleep is not None else (lambda s: None),
        rng=rng,
    )
    return client, recorder


def test_non_json_error_body_does_not_crash_the_client() -> None:
    """TEST_HANDOFF.md §"Edge cases": a malformed (non-JSON) error body
    must still surface as OandaHTTPError, not a raw json.JSONDecodeError.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="not json")

    client, recorder = make_client(handler)
    with pytest.raises(OandaHTTPError) as excinfo:
        client.get_json("/v3/accounts")
    assert excinfo.value.status == 400
    assert len(recorder.requests) == 1


def test_error_body_with_no_error_message_key_does_not_crash() -> None:
    """A well-formed JSON body lacking `errorMessage` must still produce a
    clean OandaHTTPError whose message names the status, not a KeyError.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"somethingElse": "nope"})

    client, _ = make_client(handler)
    with pytest.raises(OandaHTTPError, match="status 404"):
        client.get_json("/v3/accounts")


@pytest.mark.parametrize(
    "path",
    [
        "/v3/instruments/EUR_USD/candles/../../accounts",
        "/v3/instruments//candles",
        "/v3/accounts/",
    ],
)
def test_malformed_candles_or_accounts_paths_are_refused(path: str) -> None:
    """Mutant-style regression: these look superficially close to an
    allowlisted path but must not fullmatch it (no trailing slash
    laxness, no path-traversal segments tolerated in the instrument slot).
    """

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json(path)
    assert recorder.requests == []


def test_get_json_never_sends_query_params_for_the_disallowed_path_guard() -> None:
    """The guard runs strictly before any request construction: passing
    params for a refused path must not leak them anywhere (no transport
    call happens at all).
    """

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should ever reach the transport")

    client, recorder = make_client(handler)
    with pytest.raises(RequestRefused):
        client.get_json("/v3/orders", params={"token_leak": CANARY_TOKEN})
    assert recorder.requests == []


def test_retry_after_header_caps_at_sixty_seconds(fake_clock, sleep_spy) -> None:
    """docs/PLAN.md §3.8: Retry-After is honored but capped at 60s."""
    responses = [
        httpx.Response(429, json={"errorMessage": "slow"}, headers={"Retry-After": "600"}),
        httpx.Response(200, json={"ok": True}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client, recorder = make_client(handler, clock=fake_clock, sleep=sleep_spy)
    assert client.get_json("/v3/accounts") == {"ok": True}
    assert len(recorder.requests) == 2
    assert sleep_spy.calls[0] == pytest.approx(60.0)
