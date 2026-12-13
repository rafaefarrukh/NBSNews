"""HTTP client: polite user agent, per-host pacing, retries with backoff.

FixtureClient serves files from disk instead, for offline tests.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests
import yaml

log = logging.getLogger(__name__)

USER_AGENT = "briefs-collector/0.1 (personal news digest; +https://github.com/rafaefarrukh)"

# Minimum seconds between requests to the same host. GDELT asks for one request per 5 s;
# arXiv asks for 3 s. Everything else gets a gentle default.
HOST_INTERVAL = {
    "api.gdeltproject.org": 6.0,
    "export.arxiv.org": 3.5,
    "news.google.com": 3.0,     # 1.5 s drew 503/429 on a GitHub runner
    "api.coingecko.com": 2.0,
}
DEFAULT_INTERVAL = 0.5
# A host that keeps answering 429/5xx gets one long cool-down; if it still fails after that,
# its remaining requests fail at once instead of each burning a minute of retries.
COOLDOWN_AFTER = 3          # consecutive throttled responses
COOLDOWN_SECONDS = 90.0


class FetchError(RuntimeError):
    pass


class HttpClient:
    def __init__(self, timeout: float = 20.0, retries: int = 2):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        self.timeout = timeout
        self.retries = retries
        self._last: dict[str, float] = {}
        self._fails: dict[str, int] = {}
        self._cooled: set[str] = set()

    def _pace(self, host: str) -> None:
        wait = HOST_INTERVAL.get(host, DEFAULT_INTERVAL) - (time.monotonic() - self._last.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
        host = urlsplit(url).hostname or ""
        last_err: Exception | None = None
        if host in self._cooled and self._fails.get(host, 0) >= COOLDOWN_AFTER:
            raise FetchError(f"{host} still throttling after a {COOLDOWN_SECONDS:.0f} s cool-down; skipped")
        for attempt in range(self.retries):
            self._pace(host)
            try:
                r = self.s.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                last_err = e
                time.sleep(2 ** attempt * 2)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                self._fails[host] = self._fails.get(host, 0) + 1
                last_err = FetchError(f"HTTP {r.status_code} from {host}")
                if self._fails[host] >= COOLDOWN_AFTER:
                    if host in self._cooled:
                        break
                    self._cooled.add(host)
                    time.sleep(COOLDOWN_SECONDS)
                    self._fails[host] = 0
                    continue
                ra = r.headers.get("Retry-After")
                delay = float(ra) if ra and ra.isdigit() else 2 ** attempt * 5
                time.sleep(min(delay, 60))
                continue
            self._fails[host] = 0
            if r.status_code >= 400:
                raise FetchError(f"HTTP {r.status_code} for {url}")
            return r
        raise FetchError(str(last_err) if last_err else f"failed: {url}")

    def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        return self.get(url, params).content

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        r = self.get(url, params, headers)
        try:
            return r.json()
        except ValueError as e:  # GDELT answers malformed queries with plain text
            raise FetchError(f"non-JSON response from {urlsplit(url).hostname}: {r.text[:200]!r}") from e


class FixtureClient:
    """Maps URL prefixes to local files (tests/fixtures/index.yaml). No network."""

    def __init__(self, fixture_dir: str | Path):
        self.dir = Path(fixture_dir)
        idx = yaml.safe_load((self.dir / "index.yaml").read_text())
        # longest prefix first
        self.map = sorted(idx.items(), key=lambda kv: -len(kv[0]))
        self.requested: list[str] = []

    def _file(self, url: str, params: dict | None) -> Path:
        full = url + ("?" + urlencode(params) if params else "")
        self.requested.append(full)
        for prefix, fname in self.map:
            if full.startswith(prefix):
                return self.dir / fname
        raise FetchError(f"no fixture for {full}")

    def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        return self._file(url, params).read_bytes()

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        return json.loads(self._file(url, params).read_text())

    def get(self, url: str, params: dict | None = None, headers: dict | None = None):
        raise FetchError("FixtureClient: raw get() not supported (enrichment is disabled offline)")
