"""Tests for fxbt.oanda.secrets (docs/PLAN.md §3.8)."""

from __future__ import annotations

import logging
import uuid

import pytest

from fxbt.oanda.secrets import (
    MissingToken,
    Secret,
    load_account_id,
    load_dotenv,
    load_token,
    logger,
    register_secret,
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
