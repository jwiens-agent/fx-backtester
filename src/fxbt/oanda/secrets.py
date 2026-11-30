"""OANDA secrets: token/account-id loading and log redaction (docs/PLAN.md §3.8).

- `Secret` holds a sensitive string; `repr`/`str` always show `Secret('***')`.
  `.reveal()` is the only way to get the raw value, and is used only to build
  the `Authorization` header.
- `load_token()` / `load_account_id()` read `OANDA_API_TOKEN` /
  `OANDA_ACCOUNT_ID` from the environment, falling back to a git-ignored
  `.env` file. The environment always wins over `.env`.
- The `fxbt` logger carries a redaction filter: any value registered with
  `register_secret()` is replaced with `***` in every record emitted
  directly through that logger object.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

__all__ = [
    "MissingToken",
    "Secret",
    "load_account_id",
    "load_dotenv",
    "load_token",
    "logger",
    "register_secret",
]

logger = logging.getLogger("fxbt")

# Keys read from .env; nothing else is ever read from that file.
_DOTENV_KEYS = ("OANDA_API_TOKEN", "OANDA_ACCOUNT_ID")


class MissingToken(RuntimeError):
    """Raised when OANDA_API_TOKEN is not set (environment or .env)."""


class Secret:
    """A string that never reveals its value through str/repr/equality-in-logs.

    `.reveal()` returns the raw value; use it only to build the
    `Authorization` header. Every other representation is redacted.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError(f"Secret value must be a str, got {type(value).__name__}")
        if not value:
            raise ValueError("Secret value must not be empty")
        self._value = value

    def reveal(self) -> str:
        """Return the raw secret value. Use only to build request headers."""
        return self._value

    def __str__(self) -> str:
        return "Secret('***')"

    def __repr__(self) -> str:
        return "Secret('***')"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Secret):
            return self._value == other._value
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._value)


def _parse_dotenv_line(line: str) -> tuple[str, str] | None:
    """Parse one `.env` line into (key, value), or None if it carries none.

    Supports an optional `export ` prefix, optional single or double quotes
    around the value, and `#` comment lines. Lines without `=` are ignored.
    """
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    if text.startswith("export "):
        text = text[len("export ") :].strip()
    if "=" not in text:
        return None
    key, _, value = text.partition("=")
    key = key.strip()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return key, value


def load_dotenv(path: str | Path = ".env") -> dict[str, str]:
    """Parse `path` and return only `OANDA_API_TOKEN`/`OANDA_ACCOUNT_ID`.

    A missing file, an unreadable file, or a file with no matching key
    all give `{}`; `.env` parsing never raises.
    """
    result: dict[str, str] = {}
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return result
    for raw_line in text.splitlines():
        parsed = _parse_dotenv_line(raw_line)
        if parsed is None:
            continue
        key, value = parsed
        if key in _DOTENV_KEYS:
            result[key] = value
    return result


def load_token(*, env: dict[str, str] | None = None, dotenv_path: str | Path = ".env") -> Secret:
    """Load the OANDA API token: environment first, then `.env`.

    Raises `MissingToken` with the exact §3.8 message if neither source has
    a non-empty value. Making no network call either way.
    """
    environ = os.environ if env is None else env
    value = environ.get("OANDA_API_TOKEN") or load_dotenv(dotenv_path).get("OANDA_API_TOKEN")
    if not value:
        raise MissingToken("OANDA_API_TOKEN is not set (environment or .env)")
    return Secret(value)


def load_account_id(
    *, env: dict[str, str] | None = None, dotenv_path: str | Path = ".env"
) -> str | None:
    """Load `OANDA_ACCOUNT_ID`: environment first, then `.env`. None if unset."""
    environ = os.environ if env is None else env
    value = environ.get("OANDA_ACCOUNT_ID") or load_dotenv(dotenv_path).get("OANDA_ACCOUNT_ID")
    return value or None


class _RedactionFilter(logging.Filter):
    """Logging filter replacing every registered secret value with `***`."""

    def __init__(self) -> None:
        super().__init__()
        self._secrets: set[str] = set()

    def register(self, value: str) -> None:
        if value:
            self._secrets.add(value)

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secrets:
            return True
        # Render with %-args applied first (record.args may contain the
        # secret too), then scrub, then collapse to a plain message so the
        # redacted text is what every handler ultimately sees.
        message = record.getMessage()
        redacted = message
        for value in self._secrets:
            redacted = redacted.replace(value, "***")
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


_redaction_filter = _RedactionFilter()
logger.addFilter(_redaction_filter)


def register_secret(secret: Secret | str) -> None:
    """Register a value so the `fxbt` logger redacts it as `***`.

    Accepts a `Secret` (its `.reveal()`d value is registered, never the
    `Secret` object's `repr`) or a plain string.
    """
    value = secret.reveal() if isinstance(secret, Secret) else secret
    _redaction_filter.register(value)
