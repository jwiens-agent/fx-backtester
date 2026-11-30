"""OANDA secrets: token/account-id loading and log redaction (docs/PLAN.md §3.8).

- `Secret` holds a sensitive string; `repr`/`str` always show `Secret('***')`.
  `.reveal()` is the only way to get the raw value, and is used only to build
  the `Authorization` header. It accepts only non-empty printable ASCII with
  no whitespace or control characters (each char in `0x21`-`0x7E`); anything
  else is a malformed secret and is refused without ever being echoed.
- `load_token()` / `load_account_id()` read `OANDA_API_TOKEN` /
  `OANDA_ACCOUNT_ID` from the environment, falling back to a git-ignored
  `.env` file. The environment always wins over `.env`. `load_token` strips
  surrounding whitespace from the raw value it finds (the common CRLF-`.env`
  or copy/paste trailing-space case) before validating what remains.
- Every record from the `fxbt` logger *and every `fxbt.*` child logger* is
  redacted: a process-wide `logging.LogRecordFactory` wrapper, installed
  once (idempotently), replaces every value registered with
  `register_secret()` with `***` before any handler sees the record. A
  per-logger `Filter` cannot do this because filters never run for
  propagated records from child loggers or from third-party loggers such
  as `httpx`/`httpcore`.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

__all__ = [
    "MalformedToken",
    "MissingToken",
    "Secret",
    "load_account_id",
    "load_dotenv",
    "load_token",
    "logger",
    "register_secret",
    "scrub_secrets",
]

logger = logging.getLogger("fxbt")

# Keys read from .env; nothing else is ever read from that file.
_DOTENV_KEYS = ("OANDA_API_TOKEN", "OANDA_ACCOUNT_ID")

# Non-empty, printable ASCII, no whitespace or control characters.
_PRINTABLE_ASCII_RE = re.compile(r"^[\x21-\x7e]+$")

# Fixed message for a malformed token: never echoes the value.
_MALFORMED_TOKEN_MESSAGE = (
    "OANDA_API_TOKEN is malformed (must be printable ASCII without whitespace)"
)
_MALFORMED_SECRET_MESSAGE = "Secret value is malformed (must be printable ASCII without whitespace)"


def _is_valid_secret_text(value: str) -> bool:
    """True iff `value` is non-empty printable ASCII with no whitespace/control chars."""
    return bool(_PRINTABLE_ASCII_RE.fullmatch(value))


class MissingToken(RuntimeError):
    """Raised when OANDA_API_TOKEN is not set (environment or .env)."""


class MalformedToken(MissingToken):
    """Raised when OANDA_API_TOKEN is set but is not valid printable ASCII.

    A subclass of `MissingToken` so callers (T12's CLI) that map
    `MissingToken` to exit code 2 handle this the same way, without having
    to know about this more specific case.
    """


class Secret:
    """A string that never reveals its value through str/repr/equality-in-logs.

    `.reveal()` returns the raw value; use it only to build the
    `Authorization` header. Every other representation is redacted. The
    value must already be non-empty printable ASCII with no whitespace or
    control characters: `Secret` does not strip or otherwise clean its
    input, so a value loaded straight from the environment with a stray
    CR/LF/space/tab is rejected here rather than silently used. Callers
    reading from `.env`/the environment should go through `load_token`,
    which strips surrounding whitespace before validating.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError(f"Secret value must be a str, got {type(value).__name__}")
        if not value:
            raise ValueError("Secret value must not be empty")
        if not _is_valid_secret_text(value):
            raise ValueError(_MALFORMED_SECRET_MESSAGE)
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
    a non-empty value. Making no network call either way. Surrounding
    whitespace is stripped from whatever value is found (the common
    CRLF-`.env`/copy-paste case) before validating it; if what remains is
    not non-empty printable ASCII, raises `MalformedToken` (a `MissingToken`
    subclass) with a fixed message that never echoes the value.
    """
    environ = os.environ if env is None else env
    value = environ.get("OANDA_API_TOKEN") or load_dotenv(dotenv_path).get("OANDA_API_TOKEN")
    if not value:
        raise MissingToken("OANDA_API_TOKEN is not set (environment or .env)")
    stripped = value.strip()
    if not stripped or not _is_valid_secret_text(stripped):
        raise MalformedToken(_MALFORMED_TOKEN_MESSAGE)
    return Secret(stripped)


def load_account_id(
    *, env: dict[str, str] | None = None, dotenv_path: str | Path = ".env"
) -> str | None:
    """Load `OANDA_ACCOUNT_ID`: environment first, then `.env`. None if unset."""
    environ = os.environ if env is None else env
    value = environ.get("OANDA_ACCOUNT_ID") or load_dotenv(dotenv_path).get("OANDA_ACCOUNT_ID")
    return value or None


class _SecretRegistry:
    """The set of values the record-factory redaction scrubs as `***`."""

    def __init__(self) -> None:
        self._secrets: set[str] = set()

    def register(self, value: str) -> None:
        if value:
            self._secrets.add(value)

    def scrub(self, text: str) -> str:
        redacted = text
        for value in self._secrets:
            redacted = redacted.replace(value, "***")
        return redacted

    def __bool__(self) -> bool:
        return bool(self._secrets)


_registry = _SecretRegistry()

_UNRENDERABLE_MESSAGE = "<redacted: log message could not be rendered>"


def _redact_record(record: logging.LogRecord) -> None:
    """Scrub every registered secret from `record` in place.

    Applies to the `fxbt` logger and every `fxbt.*` child logger (matched
    by `record.name`, not by logger-object identity, so it also covers
    records that only reach a handler via propagation). Never raises:
    a record whose message cannot be rendered (bad %-args, a raising
    `__str__`) is replaced with a fixed safe message instead of letting
    the error escape into the caller or into `Handler.handleError`.
    """
    name = record.name
    if name != "fxbt" and not name.startswith("fxbt."):
        return
    if not _registry:
        return
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001 - must never raise into the caller
        record.msg = _UNRENDERABLE_MESSAGE
        record.args = ()
        return
    try:
        redacted = _registry.scrub(message)
    except Exception:  # noqa: BLE001 - must never raise into the caller
        record.msg = _UNRENDERABLE_MESSAGE
        record.args = ()
        return
    if redacted != message:
        record.msg = redacted
        record.args = ()


def _install_record_factory() -> None:
    """Wrap the active `LogRecordFactory` once with `_redact_record`.

    Idempotent: calling this more than once (e.g. if the module is
    reloaded) never double-wraps, because it checks a module-level flag
    before installing.
    """
    if _install_record_factory._installed:  # type: ignore[attr-defined]
        return
    previous_factory = logging.getLogRecordFactory()

    def factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = previous_factory(*args, **kwargs)
        try:
            _redact_record(record)
        except Exception:  # noqa: BLE001 - redaction must never raise
            pass
        return record

    logging.setLogRecordFactory(factory)
    _install_record_factory._installed = True  # type: ignore[attr-defined]


_install_record_factory._installed = False  # type: ignore[attr-defined]
_install_record_factory()


def register_secret(secret: Secret | str) -> None:
    """Register a value so the `fxbt` logger tree redacts it as `***`.

    Accepts a `Secret` (its `.reveal()`d value is registered, never the
    `Secret` object's `repr`) or a plain string. Every logger named
    `fxbt` or `fxbt.*` - including third-party-free child loggers added
    by later tasks - has records scrubbed via the process-wide record
    factory installed above.
    """
    value = secret.reveal() if isinstance(secret, Secret) else secret
    _registry.register(value)


def scrub_secrets(text: str) -> str:
    """Replace every value registered with `register_secret` in `text` with `***`.

    Used outside of logging too (docs/PLAN.md §3.8 R4): to scrub OANDA's
    own `errorMessage` text before it goes into an `OandaHTTPError`.
    """
    return _registry.scrub(text)
