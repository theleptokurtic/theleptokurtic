"""Shared HTTP plumbing for discovery sources: polite rate limiting, retries, identification."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

_SAFE = ':,()+"|'
USER_AGENT ="theleptokurtic/0.1 (+https://theleptokurtic.com; research catalog)"


class HttpClient:
    """Minimal stdlib HTTP client with per-host spacing and exponential backoff.

    arXiv asks for >= 3 s between API calls; OpenAlex allows ~10 req/s. Callers pass
    `min_interval` per source so one client never hammers a host.
    """

    def __init__(self, min_interval: float = 1.0, retries: int = 4, timeout: float = 30.0):
        self.min_interval = min_interval
        self.retries = retries
        self.timeout = timeout
        self._last = 0.0

    def get(self, url: str, params: dict | None = None) -> bytes:
        if params:
            # keep arXiv query syntax readable; quote_plus turns spaces into '+'
            query = urllib.parse.urlencode(params, safe=_SAFE)
            url = f"{url}?{query}"
        mailto = os.getenv("LEPTO_CONTACT_EMAIL")
        headers = {"User-Agent": USER_AGENT + (f" mailto:{mailto}" if mailto else "")}
        delay = self.min_interval
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == self.retries:
                    raise
            time.sleep(delay)
            delay *= 2
        raise RuntimeError("unreachable")

    def get_json(self, url: str, params: dict | None = None) -> dict:
        return json.loads(self.get(url, params))
