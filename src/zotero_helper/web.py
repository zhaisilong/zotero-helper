"""HTTP for metadata services: per-host pacing, retries, and a clear line between
"does not exist" and "could not ask"."""

from __future__ import annotations

import os
import time
from urllib.parse import urlsplit

import requests

from . import HelperError, __version__

MIN_INTERVAL = {"api.crossref.org": 1.0, "export.arxiv.org": 3.0, "doi.org": 0.5}
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
ATTEMPTS = 4


class NotFound(HelperError):
    """The service answered, and it has no such record."""

    def __init__(self, message: str, host: str = ""):
        super().__init__(message)
        self.host = host


class Unavailable(HelperError):
    """The service did not give a usable answer; trying again later may work."""


class Web:
    def __init__(self, email: str | None = None, sleep=time.sleep):
        self.email = email or os.environ.get("ZOTERO_HELPER_EMAIL")
        self.session = requests.Session()
        contact = f"; mailto:{self.email}" if self.email else ""
        self.session.headers["User-Agent"] = f"zotero-helper/{__version__} (https://github.com/zhaisilong/zotero-helper{contact})"
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def get(self, url: str, *, params: dict | None = None, accept: str | None = None, interval: float | None = None) -> requests.Response:
        host = urlsplit(url).netloc
        interval = MIN_INTERVAL.get(host, 0.1) if interval is None else interval
        reason = ""
        for attempt in range(ATTEMPTS):
            wait = self._last.get(host, 0) + interval - time.monotonic()
            if wait > 0:
                self._sleep(wait)
            delay = 2.0 * 2**attempt
            try:
                response = self.session.get(url, params=params, headers={"Accept": accept} if accept else None, timeout=30)
            except requests.RequestException as error:
                reason = type(error).__name__
            else:
                if response.status_code in (404, 410):
                    final = urlsplit(response.url).netloc
                    raise NotFound(f"{final}: no record", final)
                if response.ok:
                    return response
                reason = f"HTTP {response.status_code}"
                if response.status_code not in RETRY_STATUS:
                    break
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    delay = min(max(delay, int(retry_after)), 60)
            finally:
                self._last[host] = time.monotonic()
            if attempt < ATTEMPTS - 1:
                self._sleep(delay)
        raise Unavailable(f"{host}: {reason}")

    def json(self, url: str, **kwargs):
        response = self.get(url, **kwargs)
        try:
            return response.json()
        except ValueError as error:
            raise Unavailable(f"{urlsplit(url).netloc}: answer is not JSON") from error
