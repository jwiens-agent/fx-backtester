"""OANDA v20 HTTP client: demo host only, guarded, with retry (docs/PLAN.md §3.8).

`OandaClient` is the only thing in fx-backtester that touches the network.
It refuses everything except GET requests to the demo host on a small path
allowlist, never follows redirects, retries transient failures with
backoff, and never lets the API token leak into logs, exceptions or
`repr()`.
"""

from __future__ import annotations

import logging
import math
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx
import numpy as np

from fxbt import instruments
from fxbt.oanda.secrets import MissingToken, Secret, register_secret, scrub_secrets

__all__ = [
    "DEMO_BASE_URL",
    "LiveHostRefused",
    "MissingToken",
    "OandaClient",
    "OandaError",
    "OandaHTTPError",
    "RequestRefused",
    "UnsupportedHost",
    "resolve_base_url",
    "validate_base_url",
]

logger = logging.getLogger("fxbt")

DEMO_BASE_URL = "https://api-fxpractice.oanda.com"
_DEMO_HOST = "api-fxpractice.oanda.com"
_LIVE_HOSTS = frozenset({"api-fxtrade.oanda.com", "stream-fxtrade.oanda.com"})

_CANDLES_PATH_RE = re.compile(r"^/v3/instruments/(?P<instrument>[^/]+)/candles$")
_ACCOUNTS_PATH_RE = re.compile(r"^/v3/accounts$")
# OANDA v20 account id form: NNN-NNN-N+-NNN (e.g. "001-002-0030-001").
_ACCOUNT_ID_PATTERN = r"[0-9]{3}-[0-9]{3}-[0-9]+-[0-9]{3}"
_ACCOUNT_INSTRUMENTS_PATH_RE = re.compile(
    rf"^/v3/accounts/(?P<account_id>{_ACCOUNT_ID_PATTERN})/instruments$"
)

# Characters that must never appear in a caller-supplied path: each one lets
# a crafted path reach the wire as something other than what it looks like
# (query injection, fragment injection, percent-encoding tricks, or a
# dot-segment escape). Refused eagerly, before the request is even built.
_FORBIDDEN_PATH_CHARS = ("?", "#", "%", ";", "\\")

CONNECT_TIMEOUT_S = 10.0
READ_TIMEOUT_S = 30.0
MAX_REQUESTS_PER_SECOND = 20
MAX_ATTEMPTS = 5
BACKOFF_BASE_S = 0.5
BACKOFF_MAX_S = 8.0
RETRY_AFTER_CAP_S = 60.0
_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


class OandaError(Exception):
    """Base class for every error this module raises."""


class LiveHostRefused(OandaError):
    """Raised when a live (non-demo) OANDA host is configured."""


class UnsupportedHost(OandaError):
    """Raised when a base URL is neither the demo host nor a known live host."""


class RequestRefused(OandaError):
    """Raised when a request fails the request-time safety guard."""


class OandaHTTPError(OandaError):
    """Raised for a non-retryable (or retry-exhausted) HTTP failure.

    Built only from the method, path and status, plus OANDA's own
    `errorMessage` from the response body when present; response headers
    are never part of the message (docs/PLAN.md §3.8).
    """

    def __init__(self, status: int, path: str, error_message: str | None, *, method: str = "GET"):
        self.status = status
        self.path = path
        self.error_message = error_message
        text = f"OANDA {method} {path} failed with status {status}"
        if error_message:
            text += f": {error_message}"
        super().__init__(text)


def validate_base_url(base_url: str) -> str:
    """Validate `base_url` per §3.8, returning the canonical demo URL.

    Only `https://api-fxpractice.oanda.com` (no path, no query) is
    accepted. The two documented live hosts raise `LiveHostRefused` with
    the exact message from the spec; anything else raises
    `UnsupportedHost`. No request is ever sent to find this out.
    """
    if not isinstance(base_url, str):
        raise UnsupportedHost(f"unsupported OANDA base URL {base_url!r}; expected a string")

    parts = urlsplit(base_url)
    host = parts.hostname or ""

    if (
        parts.scheme == "https"
        and host == _DEMO_HOST
        and parts.path in ("", "/")
        and not parts.query
        and not parts.fragment
        and parts.port is None
    ):
        return DEMO_BASE_URL

    if host in _LIVE_HOSTS:
        raise LiveHostRefused(
            "fx-backtester only supports the OANDA demo (fxpractice) API; "
            f"the live host {base_url!r} is refused"
        )

    raise UnsupportedHost(
        f"unsupported OANDA base URL {base_url!r}; only {DEMO_BASE_URL!r} is supported"
    )


def resolve_base_url(base_url: str | None, *, env: dict[str, str] | None = None) -> str:
    """Resolve the effective base URL: explicit value, else `OANDA_API_URL`.

    Both sources go through `validate_base_url`, so a bad value - live
    host or otherwise - is refused loudly and no setting enables it.
    """
    if base_url is not None:
        return validate_base_url(base_url)

    import os

    environ = os.environ if env is None else env
    env_value = environ.get("OANDA_API_URL")
    if env_value:
        return validate_base_url(env_value)
    return DEMO_BASE_URL


class OandaClient:
    """A guarded, read-only OANDA v20 client that only talks to the demo host."""

    def __init__(
        self,
        token: Secret | str,
        *,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rng: np.random.Generator | None = None,
    ) -> None:
        if isinstance(token, Secret):
            self._token = token
        elif isinstance(token, str):
            self._token = Secret(token)
        else:
            raise TypeError(f"token must be a Secret or str, got {type(token).__name__}")
        register_secret(self._token)

        # Validate the host *before* creating any transport-backed client,
        # so a refused host never makes (or even prepares to make) a
        # request: the transport call count stays exactly 0.
        self._base_url = resolve_base_url(base_url)

        self._clock = clock
        self._sleep = sleep
        self._rng = rng if rng is not None else np.random.default_rng()
        self._min_interval_s = 1.0 / MAX_REQUESTS_PER_SECOND
        self._last_request_at: float | None = None

        self._client = httpx.Client(
            base_url=self._base_url,
            transport=transport,
            timeout=httpx.Timeout(CONNECT_TIMEOUT_S, read=READ_TIMEOUT_S),
            follow_redirects=False,
        )

    def __repr__(self) -> str:
        return f"OandaClient(base_url={self._base_url!r})"

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> OandaClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _guard_request(self, method: str, path: str) -> None:
        """Refuse anything outside the GET/allowlisted-path contract.

        This is the early gate on the *caller's* string, run before a
        request is even built: it refuses the characters that let a path
        be smuggled onto the wire as something other than what it reads
        as (`?`, `#`, `%`, `;`, `\\`) and any `..` dot-segment, then checks
        the string against the path allowlist. `_guard_built_request` is
        the authoritative check, run on the request httpx actually built;
        this one exists so the common cases fail fast with a clear message
        before any URL normalization happens at all.
        """
        if method != "GET":
            raise RequestRefused(f"method {method!r} is not allowed; only GET is permitted")

        if not isinstance(path, str):
            raise RequestRefused(f"path {path!r} is not on the allowlist")

        for ch in _FORBIDDEN_PATH_CHARS:
            if ch in path:
                raise RequestRefused(f"path {path!r} contains the forbidden character {ch!r}")
        if ".." in path:
            raise RequestRefused(f"path {path!r} contains a '..' dot-segment")

        match = _CANDLES_PATH_RE.fullmatch(path)
        if match is not None:
            instrument = match.group("instrument")
            try:
                instruments.validate_instrument_name(instrument)
            except ValueError as exc:
                raise RequestRefused(f"path {path!r} is not on the allowlist: {exc}") from None
            return

        if _ACCOUNTS_PATH_RE.fullmatch(path) is not None:
            return
        if _ACCOUNT_INSTRUMENTS_PATH_RE.fullmatch(path) is not None:
            return

        raise RequestRefused(f"path {path!r} is not on the allowlist")

    def _guard_built_request(self, request: httpx.Request) -> None:
        """Authoritative guard: re-check the request httpx actually built.

        `_guard_request` checks the caller's string, but httpx normalizes
        the merged URL (dot-segments, percent-encoding) before the request
        is sent, so a string that looked safe can still produce a request
        that is not. This checks the built `httpx.Request` itself: scheme,
        host, port, method, no fragment, and `url.raw_path` (the path as
        it will actually go on the wire, before the query string) against
        the same path allowlist.
        """
        url = request.url
        if url.scheme != "https":
            raise RequestRefused(f"built request scheme {url.scheme!r} is not allowed")
        if url.host != _DEMO_HOST:
            raise RequestRefused(f"built request host {url.host!r} is not the demo host")
        if url.port is not None and url.port != 443:
            raise RequestRefused(f"built request port {url.port!r} is not allowed")
        if request.method != "GET":
            raise RequestRefused(f"built request method {request.method!r} is not allowed")
        if url.fragment:
            raise RequestRefused("built request URL must not have a fragment")

        raw_path = url.raw_path.split(b"?", 1)[0]
        try:
            path = raw_path.decode("ascii")
        except UnicodeDecodeError:
            raise RequestRefused("built request path is not plain ASCII") from None

        match = _CANDLES_PATH_RE.fullmatch(path)
        if match is not None:
            try:
                instruments.validate_instrument_name(match.group("instrument"))
            except ValueError as exc:
                raise RequestRefused(
                    f"built request path {path!r} is not on the allowlist: {exc}"
                ) from None
            return
        if _ACCOUNTS_PATH_RE.fullmatch(path) is not None:
            return
        if _ACCOUNT_INSTRUMENTS_PATH_RE.fullmatch(path) is not None:
            return

        raise RequestRefused(f"built request path {path!r} is not on the allowlist")

    def _throttle(self) -> None:
        now = self._clock()
        if self._last_request_at is not None:
            wait = self._min_interval_s - (now - self._last_request_at)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_request_at = now

    def _backoff_sleep(self, attempt: int) -> None:
        """Sleep an exponential, jittered backoff before retry `attempt`+1."""
        base = min(BACKOFF_BASE_S * (2 ** (attempt - 1)), BACKOFF_MAX_S)
        jitter = float(self._rng.uniform(0.5, 1.5))
        self._sleep(base * jitter)

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        header = response.headers.get("Retry-After")
        if header is None:
            return None
        try:
            seconds = float(header)
        except ValueError:
            return None
        if not math.isfinite(seconds) or seconds < 0:
            return None
        return min(seconds, RETRY_AFTER_CAP_S)

    @staticmethod
    def _error_message(response: httpx.Response) -> str | None:
        """OANDA's own `errorMessage`, with every registered secret scrubbed.

        Applied for every status (docs/PLAN.md §3.8 R4): the API could in
        principle echo a bad token or other registered secret back in its
        error body for any 4xx/5xx, not only 401 (which never reaches this
        method - it has its own fixed message).
        """
        try:
            body = response.json()
        except ValueError:
            return None
        if isinstance(body, dict):
            message = body.get("errorMessage")
            if isinstance(message, str) and message:
                return scrub_secrets(message)
        return None

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> dict:
        """GET `path` (allowlisted only) and return the parsed JSON body.

        Retries 429/500/502/503/504 and transport errors with capped
        exponential backoff plus jitter, up to `MAX_ATTEMPTS` attempts
        total. A 429's `Retry-After` header (capped at 60 s) is honored
        in place of the computed backoff. 3xx, 400, 401, 403 and 404 are
        never retried; 401 raises with a token hint.

        Each attempt builds the request via `httpx.Client.build_request`
        and re-checks the *built* request with `_guard_built_request`
        before sending it - the authoritative guard, since httpx may
        normalize the merged URL in ways the caller's string did not
        show (docs/PLAN.md §3.8 R2). The exact request object that was
        guarded is the one sent; nothing is rebuilt afterward.

        No httpx/httpcore exception text (`str(exc)`/`repr(exc)`) is ever
        put into a log line or into `OandaHTTPError`: only `type(exc).__name__`
        is used, because a token with a stray CR/LF/space would otherwise
        appear verbatim in `httpx.LocalProtocolError`'s own message. For
        the same reason, `httpx.LocalProtocolError` - a deterministic,
        local failure - is never retried.
        """
        self._guard_request("GET", path)

        headers = {
            "Authorization": f"Bearer {self._token.reveal()}",
            "Accept-Datetime-Format": "RFC3339",
            "User-Agent": "fxbt/" + _fxbt_version(),
        }

        last_transport_error_type: str | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._throttle()
            request = self._client.build_request("GET", path, params=params, headers=headers)
            self._guard_built_request(request)
            try:
                response = self._client.send(request)
            except httpx.LocalProtocolError as exc:
                # Deterministic (e.g. an illegal header value): retrying
                # would just fail identically every time. Never include
                # str(exc)/repr(exc) - httpx embeds the raw header value
                # (which may be the Authorization header) in its message.
                logger.debug(
                    "OANDA GET %s local protocol error (attempt %d): %s",
                    path,
                    attempt,
                    type(exc).__name__,
                )
                raise OandaHTTPError(
                    0, path, f"local protocol error: {type(exc).__name__}"
                ) from None
            except httpx.TransportError as exc:
                last_transport_error_type = type(exc).__name__
                logger.debug(
                    "OANDA GET %s transport error (attempt %d): %s",
                    path,
                    attempt,
                    last_transport_error_type,
                )
                if attempt == MAX_ATTEMPTS:
                    raise OandaHTTPError(
                        0,
                        path,
                        f"transport error after {attempt} attempts: {last_transport_error_type}",
                    ) from None
                self._backoff_sleep(attempt)
                continue

            logger.debug("OANDA GET %s -> %d (attempt %d)", path, response.status_code, attempt)

            if 300 <= response.status_code < 400:
                raise OandaHTTPError(
                    response.status_code, path, "redirect responses are not followed"
                )

            if response.status_code == 200:
                return response.json()

            if response.status_code == 401:
                raise OandaHTTPError(
                    401, path, "OANDA rejected the token (is it a demo/practice token?)"
                )

            if response.status_code in _RETRYABLE_STATUSES:
                if attempt == MAX_ATTEMPTS:
                    raise OandaHTTPError(response.status_code, path, self._error_message(response))
                retry_after = self._retry_after_seconds(response)
                if retry_after is not None:
                    self._sleep(retry_after)
                else:
                    self._backoff_sleep(attempt)
                continue

            raise OandaHTTPError(response.status_code, path, self._error_message(response))

        # Unreachable: the loop above always returns or raises before
        # exhausting MAX_ATTEMPTS iterations.
        raise OandaHTTPError(  # pragma: no cover
            0, path, f"exhausted retries: {last_transport_error_type}"
        )


def _fxbt_version() -> str:
    from fxbt import __version__

    return __version__
