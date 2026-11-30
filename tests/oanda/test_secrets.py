"""Tests for fxbt.oanda.secrets (docs/PLAN.md §3.8)."""

from __future__ import annotations

import logging
import uuid

import pytest

from fxbt.oanda.secrets import (
    MalformedToken,
    MissingToken,
    Secret,
    load_account_id,
    load_dotenv,
    load_token,
    logger,
    register_secret,
    scrub_secrets,
)

# The exact canary from docs/PLAN.md §4. Never a real token.
CANARY_TOKEN = "fxbt-test-CANARY-0123456789abcdef"

# ---------------------------------------------------------------------------
# Secret
# ---------------------------------------------------------------------------


def test_secret_repr_and_str_never_show_the_value() -> None:
    secret = Secret(CANARY_TOKEN)
    assert repr(secret) == "Secret('***')"
    assert str(secret) == "Secret('***')"
    assert CANARY_TOKEN not in repr(secret)
    assert CANARY_TOKEN not in str(secret)


def test_secret_reveal_returns_the_raw_value() -> None:
    assert Secret(CANARY_TOKEN).reveal() == CANARY_TOKEN


def test_secret_equality_and_hash_are_value_based() -> None:
    a = Secret("x")
    b = Secret("x")
    c = Secret("y")
    assert a == b
    assert hash(a) == hash(b)
    assert a != c
    assert a != "x"  # not equal to a plain str


def test_secret_rejects_non_string() -> None:
    with pytest.raises(TypeError):
        Secret(123)  # type: ignore[arg-type]


def test_secret_rejects_empty_string() -> None:
    with pytest.raises(ValueError):
        Secret("")


@pytest.mark.parametrize("suffix", ["\r", "\n", " ", "\t"])
def test_secret_rejects_trailing_whitespace(suffix: str) -> None:
    """R1: Secret itself validates, independent of load_token's stripping."""
    with pytest.raises(ValueError, match="malformed"):
        Secret(CANARY_TOKEN + suffix)


def test_secret_rejects_a_control_character_in_the_middle() -> None:
    with pytest.raises(ValueError, match="malformed"):
        Secret("abc\x01def")


def test_secret_error_message_never_echoes_the_value() -> None:
    try:
        Secret(CANARY_TOKEN + "\r")
    except ValueError as exc:
        assert CANARY_TOKEN not in str(exc)
    else:
        pytest.fail("expected ValueError")


# ---------------------------------------------------------------------------
# .env parsing
# ---------------------------------------------------------------------------


def test_load_dotenv_missing_file_returns_empty_dict(tmp_path) -> None:
    assert load_dotenv(tmp_path / "nope.env") == {}


def test_load_dotenv_parses_plain_lines(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("OANDA_API_TOKEN=abc123\nOANDA_ACCOUNT_ID=001-002-0030-001\n")
    assert load_dotenv(path) == {
        "OANDA_API_TOKEN": "abc123",
        "OANDA_ACCOUNT_ID": "001-002-0030-001",
    }


def test_load_dotenv_handles_export_prefix_and_quotes(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text(
        "export OANDA_API_TOKEN='abc123'\n" 'export OANDA_ACCOUNT_ID="001-002-0030-001"\n'
    )
    assert load_dotenv(path) == {
        "OANDA_API_TOKEN": "abc123",
        "OANDA_ACCOUNT_ID": "001-002-0030-001",
    }


def test_load_dotenv_skips_comments_and_blank_lines(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("# a comment\n\nOANDA_API_TOKEN=abc123\n   \n# another\n")
    assert load_dotenv(path) == {"OANDA_API_TOKEN": "abc123"}


def test_load_dotenv_ignores_unrelated_keys(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("SOME_OTHER_KEY=secret\nOANDA_API_TOKEN=abc123\n")
    result = load_dotenv(path)
    assert result == {"OANDA_API_TOKEN": "abc123"}
    assert "SOME_OTHER_KEY" not in result


def test_load_dotenv_ignores_lines_without_equals(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("not a valid line\nOANDA_API_TOKEN=abc123\n")
    assert load_dotenv(path) == {"OANDA_API_TOKEN": "abc123"}


# ---------------------------------------------------------------------------
# load_token / load_account_id
# ---------------------------------------------------------------------------


def test_load_token_from_env() -> None:
    token = load_token(env={"OANDA_API_TOKEN": CANARY_TOKEN})
    assert isinstance(token, Secret)
    assert token.reveal() == CANARY_TOKEN


def test_load_token_falls_back_to_dotenv(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text(f"OANDA_API_TOKEN={CANARY_TOKEN}\n")
    token = load_token(env={}, dotenv_path=path)
    assert token.reveal() == CANARY_TOKEN


def test_load_token_env_beats_dotenv(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("OANDA_API_TOKEN=from-dotenv\n")
    token = load_token(env={"OANDA_API_TOKEN": "from-env"}, dotenv_path=path)
    assert token.reveal() == "from-env"


def test_load_token_missing_everywhere_raises_missing_token(tmp_path) -> None:
    with pytest.raises(MissingToken, match="OANDA_API_TOKEN is not set"):
        load_token(env={}, dotenv_path=tmp_path / "nope.env")


def test_load_token_empty_env_value_falls_back_to_dotenv(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text(f"OANDA_API_TOKEN={CANARY_TOKEN}\n")
    token = load_token(env={"OANDA_API_TOKEN": ""}, dotenv_path=path)
    assert token.reveal() == CANARY_TOKEN


@pytest.mark.parametrize("suffix", ["\r", "\n", " ", "\t", "  \r\n"])
def test_load_token_strips_surrounding_whitespace_from_env(suffix: str) -> None:
    """R1: the common CRLF-`.env`/copy-paste trailing-whitespace case is
    cleaned up transparently, so a token that is otherwise valid still
    works - this is what actually fixes the real-world B1 bug, rather
    than merely detecting it."""
    token = load_token(env={"OANDA_API_TOKEN": CANARY_TOKEN + suffix})
    assert token.reveal() == CANARY_TOKEN


def test_load_token_strips_surrounding_whitespace_from_dotenv(tmp_path) -> None:
    path = tmp_path / ".env"
    # A CRLF-saved .env file: the parsed value carries a trailing \r.
    path.write_bytes(f"OANDA_API_TOKEN={CANARY_TOKEN}\r\n".encode("ascii"))
    token = load_token(env={}, dotenv_path=path)
    assert token.reveal() == CANARY_TOKEN


def test_load_token_rejects_an_internal_control_character() -> None:
    """A token that is not merely whitespace-padded but genuinely
    malformed (a control character in the middle) cannot be fixed by
    stripping, and is refused with the fixed §3.8 message."""
    with pytest.raises(MalformedToken, match="malformed"):
        load_token(env={"OANDA_API_TOKEN": "abc\x01def"})


def test_load_token_malformed_error_message_never_echoes_the_value() -> None:
    try:
        load_token(env={"OANDA_API_TOKEN": "abc\x01def"})
    except MalformedToken as exc:
        assert "abc" not in str(exc) or "def" not in str(exc)  # the raw value is never embedded
        assert str(exc) == (
            "OANDA_API_TOKEN is malformed (must be printable ASCII without whitespace)"
        )
    else:
        pytest.fail("expected MalformedToken")


def test_malformed_token_is_a_missing_token_subclass() -> None:
    """So a CLI that maps MissingToken to exit code 2 also catches this."""
    assert issubclass(MalformedToken, MissingToken)


def test_load_token_whitespace_only_value_raises_malformed_token() -> None:
    with pytest.raises(MalformedToken):
        load_token(env={"OANDA_API_TOKEN": "   "})


def test_load_account_id_from_env() -> None:
    assert load_account_id(env={"OANDA_ACCOUNT_ID": "001-002-0030-001"}) == "001-002-0030-001"


def test_load_account_id_falls_back_to_dotenv(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text("OANDA_ACCOUNT_ID=001-002-0030-001\n")
    assert load_account_id(env={}, dotenv_path=path) == "001-002-0030-001"


def test_load_account_id_missing_returns_none(tmp_path) -> None:
    assert load_account_id(env={}, dotenv_path=tmp_path / "nope.env") is None


# ---------------------------------------------------------------------------
# Logging redaction
# ---------------------------------------------------------------------------


def test_register_secret_redacts_it_from_fxbt_logger(caplog: pytest.LogCaptureFixture) -> None:
    # A fresh, unique value per test run: if register_secret ever became a
    # no-op, this exact string (never registered before) would leak
    # through unredacted, so the assertion actually depends on it.
    secret_value = f"unit-test-secret-{uuid.uuid4().hex}"
    register_secret(secret_value)

    with caplog.at_level(logging.DEBUG, logger="fxbt"):
        logger.debug("the token is %s", secret_value)

    assert secret_value not in caplog.text
    assert "***" in caplog.text


def test_register_secret_accepts_a_secret_object(caplog: pytest.LogCaptureFixture) -> None:
    secret_value = f"unit-test-secret-{uuid.uuid4().hex}"
    register_secret(Secret(secret_value))

    with caplog.at_level(logging.DEBUG, logger="fxbt"):
        logger.debug("the token is %s", secret_value)

    assert secret_value not in caplog.text


def test_unregistered_value_is_not_redacted(caplog: pytest.LogCaptureFixture) -> None:
    # Sanity check that the filter doesn't blanket-redact everything: an
    # unrelated value that was never registered must pass through intact.
    untouched = f"plain-value-{uuid.uuid4().hex}"
    with caplog.at_level(logging.DEBUG, logger="fxbt"):
        logger.debug("unrelated value: %s", untouched)
    assert untouched in caplog.text


def test_redaction_covers_fxbt_child_loggers_in_msg_and_args(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R3: `fxbt.*` child loggers are redacted too, not just `fxbt` itself.

    A logger-level `Filter` on the `fxbt` logger object never runs for a
    child logger's own `callHandlers` pass when the child has its own
    handler, or when the record is inspected before propagation; this
    exercises two different child loggers to show the record-factory
    based redaction does not depend on logger identity.
    """
    secret_value = f"unit-test-secret-{uuid.uuid4().hex}"
    register_secret(secret_value)
    fetcher_logger = logging.getLogger("fxbt.oanda.fetcher")
    deep_child_logger = logging.getLogger("fxbt.x.y")

    with caplog.at_level(logging.DEBUG):
        fetcher_logger.debug("token in message: %s", secret_value)  # secret in args
        deep_child_logger.debug(f"token inline: {secret_value}")  # secret in msg directly

    assert secret_value not in caplog.text
    assert caplog.text.count("***") >= 2


def test_malformed_percent_format_never_raises_into_the_caller(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R3: a bad %-style call must not raise once a secret is registered.

    Without the try/except in the redaction path, `record.getMessage()`
    (called to render-then-scrub) would itself raise the `TypeError` that
    `%d` formatting against a non-numeric arg produces, and that would
    propagate out of the `logging.debug(...)` call into the caller.
    """
    register_secret(f"unit-test-secret-{uuid.uuid4().hex}")
    with caplog.at_level(logging.DEBUG):
        logger.debug("%d", "x")  # malformed: %d against a non-numeric arg
    # No exception escaped the `with` block above; that is the assertion.


def test_record_factory_installation_is_idempotent() -> None:
    """R3: installing the record factory twice must not double-wrap it."""
    from fxbt.oanda import secrets as secrets_module

    before = logging.getLogRecordFactory()
    secrets_module._install_record_factory()
    after = logging.getLogRecordFactory()
    assert before is after


def test_scrub_secrets_replaces_every_registered_value() -> None:
    value_a = f"unit-test-secret-{uuid.uuid4().hex}"
    value_b = f"unit-test-secret-{uuid.uuid4().hex}"
    register_secret(value_a)
    register_secret(value_b)
    text = f"error contained {value_a} and also {value_b} twice"
    scrubbed = scrub_secrets(text)
    assert value_a not in scrubbed
    assert value_b not in scrubbed
    assert "error contained" in scrubbed  # unrelated text is left alone
