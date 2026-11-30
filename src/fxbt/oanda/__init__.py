"""OANDA v20 access: demo-host-only client and secret handling.

See docs/PLAN.md §3.8. This package currently provides:

- `fxbt.oanda.secrets`: `Secret`, the `.env` loader and the logging
  redaction filter (T10).
- `fxbt.oanda.client`: `OandaClient`, the guarded, read-only HTTP
  client (T10).

`fxbt.oanda.fetcher` (candle pagination) is added by T12.
"""

from __future__ import annotations
