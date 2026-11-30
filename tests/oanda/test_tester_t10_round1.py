"""Tester's independent verification for T10 correction round 1 (card t_3a9eb401).

These tests reproduce the architect's B1/B2 probes and the R1-R5
requirements from the architect decision
(https://github.com/jwiens-agent/fx-backtester/pull/6#issuecomment-7276296237)
directly, from scratch, instead of trusting the developer's own test
file (`tests/oanda/test_client.py` / `test_secrets.py`). Each test below
builds its own transport/recorder and only imports shared fixtures from
`tests/oanda/conftest.py` and `tests/conftest.py` (both frozen files
that neither this round nor the prior one touched).
"""

from __future__ import annotations

import logging

import httpx
import pytest

from fxbt.oanda.client import OandaClient, RequestRefused
from fxbt.oanda.secrets import (
    MalformedToken,
    load_token,
    register_secret,
    scrub_secrets,
)

from .conftest import CANARY_TOKEN


def _recording_transport(status: int = 200, json_body: dict | None = None):
    """A MockTransport that records every request it actually receives."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=json_body if json_body is not None else {"ok": True})

    return httpx.MockTransport(handler), calls


# --------------------------------------------------------------------------
# R1 (B1): token validation and no exception text in messages
# --------------------------------------------------------------------------


@pytest.mark.parametrize("suffix", ["\r", "\n", " ", "\t"])
def test_b1_canary_with_bad_suffix_is_rejected_before_any_transport_call(suffix: str) -> None:
    """The architect's B1 probe: a canary with a trailing CR/LF/space/tab.

    Pre-fix, this reached the real transport and leaked the full token
    in the exception and in DEBUG logs. Post-fix it must be refused at
    construction time, with zero transport calls.
    """
    transport, calls = _recording_transport()
    with pytest.raises(ValueError) as excinfo:
        OandaClient(CANARY_TOKEN + suffix, transport=transport)
    assert calls == []
    assert CANARY_TOKEN not in str(excinfo.value)


def test_b1_real_transport_sends_exact_bearer_header_to_loopback(loopback_server) -> None:
    """Drive the real httpx/httpcore/h11 stack (not MockTransport) end to end.

    A MockTransport test cannot reproduce B1, because MockTransport skips
    h11's header validation entirely (this is the architect's own point).
    """
    host, port = loopback_server.server_address

    class _RewriteToLoopback(httpx.HTTPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            request.url = request.url.copy_with(scheme="http", host=host, port=port)
            return super().handle_request(request)

    client = OandaClient(CANARY_TOKEN, transport=_RewriteToLoopback())
    try:
        result = client.get_json("/v3/accounts")
    finally:
        client.close()

    assert result == {"ok": True}
    assert loopback_server.captured_headers["Authorization"] == f"Bearer {CANARY_TOKEN}"


def test_b1_transport_error_text_with_canary_never_leaks(caplog: pytest.LogCaptureFixture) -> None:
    """A transport error whose own text embeds the canary must not leak it."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"connection reset while sending token {CANARY_TOKEN}")

    transport = httpx.MockTransport(handler)
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        with caplog.at_level(logging.DEBUG):
            with pytest.raises(Exception) as excinfo:
                client.get_json("/v3/accounts")
    finally:
        client.close()

    assert CANARY_TOKEN not in str(excinfo.value)
    assert CANARY_TOKEN not in caplog.text


def test_b1_local_protocol_error_is_not_retried_and_does_not_leak(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """httpx.LocalProtocolError is deterministic and must not be retried."""
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.LocalProtocolError(f"Illegal header value b'Bearer {CANARY_TOKEN}\\r'")

    transport = httpx.MockTransport(handler)
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        with caplog.at_level(logging.DEBUG):
            with pytest.raises(Exception) as excinfo:
                client.get_json("/v3/accounts")
    finally:
        client.close()

    assert len(attempts) == 1
    assert CANARY_TOKEN not in str(excinfo.value)
    assert CANARY_TOKEN not in caplog.text


def test_b1_malformed_token_message_is_fixed_and_is_missing_token_subclass() -> None:
    with pytest.raises(MalformedToken) as excinfo:
        load_token(env={"OANDA_API_TOKEN": "   "})
    assert str(excinfo.value) == (
        "OANDA_API_TOKEN is malformed (must be printable ASCII without whitespace)"
    )


# --------------------------------------------------------------------------
# R2 (B2): validate the built request, not just the caller's string
# --------------------------------------------------------------------------

# Exact probes from the architect's review report (issuecomment-7276230055):
# what reached the wire pre-fix, vs. what must now be refused with 0 calls.
B2_PROBES = [
    "/v3/accounts/../instruments",
    "/v3/accounts/./instruments",
    "/v3/accounts/1#/instruments",
    "/v3/accounts/1?x=/instruments",
    "/v3/accounts/%2e%2e/instruments",
    "/v3/accounts/1;x/instruments",
    "/v3/accounts/1%2Forders/instruments",
]


@pytest.mark.parametrize("bad_path", B2_PROBES)
def test_b2_each_architect_probe_is_refused_with_zero_transport_calls(bad_path: str) -> None:
    transport, calls = _recording_transport()
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        with pytest.raises(RequestRefused):
            client.get_json(bad_path)
    finally:
        client.close()
    assert calls == []


@pytest.mark.parametrize(
    "bad_account_id",
    ["1", "abc", "001-002-0030", "001-002-0030-0011", "001_002_0030_001"],
)
def test_b2_malformed_account_id_is_refused(bad_account_id: str) -> None:
    transport, calls = _recording_transport()
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        with pytest.raises(RequestRefused):
            client.get_json(f"/v3/accounts/{bad_account_id}/instruments")
    finally:
        client.close()
    assert calls == []


def test_b2_valid_account_id_is_accepted() -> None:
    """Control case: the one real, well-formed path must still work."""
    transport, calls = _recording_transport()
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        result = client.get_json("/v3/accounts/001-002-0030-001/instruments")
    finally:
        client.close()
    assert result == {"ok": True}
    assert len(calls) == 1


def test_b2_non_default_port_in_built_request_is_refused() -> None:
    transport, _calls = _recording_transport()
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        bad_request = client._client.build_request(
            "GET", "https://api-fxpractice.oanda.com:8443/v3/accounts"
        )
        with pytest.raises(RequestRefused):
            client._guard_built_request(bad_request)
    finally:
        client.close()


# --------------------------------------------------------------------------
# R3: redaction covers fxbt and all fxbt.* child loggers, never raises
# --------------------------------------------------------------------------


def test_r3_redaction_covers_a_fresh_child_logger_not_used_elsewhere(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Use a logger name no other test in this suite logs through, so this
    test cannot pass merely by coincidence of ordering/shared state."""
    fresh_canary = "fxbt-test-CANARY-tester-round1-child-logger"
    register_secret(fresh_canary)
    child = logging.getLogger("fxbt.tester_round1_probe")
    with caplog.at_level(logging.DEBUG):
        child.debug("token is %s", fresh_canary)
        child.debug(f"inline token {fresh_canary}")
    assert fresh_canary not in caplog.text
    assert caplog.text.count("***") >= 2


def test_r3_malformed_percent_format_never_raises_into_caller() -> None:
    fresh_canary = "fxbt-test-CANARY-tester-round1-percent"
    register_secret(fresh_canary)
    logger = logging.getLogger("fxbt.tester_round1_percent")
    # %d against a non-numeric arg: a classic malformed logging call.
    logger.debug("%d", "not-a-number")  # must not raise


# --------------------------------------------------------------------------
# R4: scrub registered secrets from OANDA's errorMessage, every status
# --------------------------------------------------------------------------


@pytest.mark.parametrize("status", [400, 403, 404])
def test_r4_error_message_scrubs_the_token_for_each_non_401_status(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"errorMessage": f"token was {CANARY_TOKEN}"})

    transport = httpx.MockTransport(handler)
    client = OandaClient(CANARY_TOKEN, transport=transport)
    try:
        with pytest.raises(Exception) as excinfo:
            client.get_json("/v3/accounts")
    finally:
        client.close()
    assert CANARY_TOKEN not in str(excinfo.value)


def test_r4_scrub_secrets_helper_directly() -> None:
    register_secret(CANARY_TOKEN)
    assert CANARY_TOKEN not in scrub_secrets(f"error: saw token {CANARY_TOKEN} in body")


# --------------------------------------------------------------------------
# R5: OWNER_GUIDE step 4 must be independent of a real ./.env
# --------------------------------------------------------------------------


def test_r5_missing_token_check_is_independent_of_a_real_dotenv_in_cwd(
    tmp_path, monkeypatch
) -> None:
    """Simulate exactly the owner's situation: a real .env with a token sits
    in the current directory, but the documented step-4 command must still
    raise MissingToken because it points dotenv_path elsewhere."""
    real_dotenv = tmp_path / ".env"
    real_dotenv.write_text("OANDA_API_TOKEN=some-real-looking-token\n")
    monkeypatch.chdir(tmp_path)

    from fxbt.oanda.secrets import MissingToken

    with pytest.raises(MissingToken):
        load_token(env={}, dotenv_path=tmp_path / "nonexistent.env")
