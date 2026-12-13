"""URL canonicalisation, domain extraction, HTML stripping and date parsing."""
from __future__ import annotations

import calendar
import html
import re
import unicodedata
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import tldextract

# Offline extractor: uses the public-suffix snapshot bundled with tldextract (no network call).
_TLD = tldextract.TLDExtract(suffix_list_urls=())

_TRACKING = re.compile(
    r"^(utm_\w+|fbclid|gclid|dclid|mc_cid|mc_eid|ocid|cmpid|cmp|ref|ref_src|src|smid|"
    r"at_medium|at_campaign|guccounter|guce_\w+|__twitter_impression|taid)$",
    re.I,
)


def canonical_url(url: str) -> str:
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    if p.hostname and p.hostname.endswith("news.google.com"):
        # keep Google redirect links intact (the token is the identity) but drop ?oc=5 etc.
        return urlunsplit(("https", p.hostname, p.path, "", ""))
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not _TRACKING.match(k)]
    host = (p.hostname or "").lower()
    path = re.sub(r"/+$", "", p.path) or "/"
    for amp in ("/amp", ".amp"):
        if path.endswith(amp):
            path = path[: -len(amp)] or "/"
    return urlunsplit(("https", host, path, urlencode(q), ""))


def registrable_domain(url_or_host: str) -> str:
    host = url_or_host
    if "://" in url_or_host:
        host = urlsplit(url_or_host).hostname or ""
    ext = _TLD(host.lower())
    if ext.domain and ext.suffix:
        return f"{ext.domain}.{ext.suffix}"
    return host.lower()


def is_google_news(url: str) -> bool:
    return (urlsplit(url).hostname or "").endswith("news.google.com")


_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = _TAGS.sub(" ", s)
    s = html.unescape(s)
    s = unicodedata.normalize("NFKC", s)
    return _WS.sub(" ", s).strip()


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def parse_date(value) -> datetime | None:
    """Accepts feedparser struct_time, RFC 822, ISO 8601, GDELT 'YYYYMMDDTHHMMSSZ', or YYYY-MM-DD."""
    if value is None or value == "":
        return None
    if hasattr(value, "tm_year"):  # time.struct_time from feedparser (always UTC)
        return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    s = str(value).strip()
    m = re.fullmatch(r"(\d{8})T(\d{6})Z", s)
    if m:
        return datetime.strptime(s, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        d = parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower()
    t = re.sub(r"[‘’“”'\"]", "", t)
    return _WS.sub(" ", re.sub(r"[^\w\s]", " ", t)).strip()
