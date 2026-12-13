"""Google News RSS search feeds (undocumented but long-stable).

URL: https://news.google.com/rss/search?q=<query>+when:<N>d&hl=..&gl=..&ceid=..
Each <item> has <source url="https://publisher.example">Outlet</source>, which gives the outlet
and domain without decoding the opaque news.google.com/rss/articles/CBMi... link. Links are only
decoded later, for articles that end up in the output.
"""
from __future__ import annotations

import math
import re

import feedparser

from ..models import Article
from ..normalize import canonical_url, parse_date, registrable_domain, slug, strip_html

EDITIONS = {
    "US": {"hl": "en-US", "gl": "US", "ceid": "US:en"},
    "PK": {"hl": "en-PK", "gl": "PK", "ceid": "PK:en"},
    "GB": {"hl": "en-GB", "gl": "GB", "ceid": "GB:en"},
    "IN": {"hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
}
SEARCH = "https://news.google.com/rss/search"

_LI = re.compile(r"<li>(.*?)</li>", re.S | re.I)
_A = re.compile(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_FONT = re.compile(r"<font[^>]*>(.*?)</font>", re.S | re.I)


def _strip_outlet(title: str, outlet: str) -> str:
    for sep in (" - ", " | ", " – "):
        if outlet and title.endswith(sep + outlet):
            return title[: -len(sep + outlet)].strip()
    return title


def parse(raw: bytes, via: str, section: str, outlet_domains: dict[str, str]) -> list[Article]:
    """outlet_domains is shared across calls: outlet name -> domain learned from <source url>."""
    parsed = feedparser.parse(raw)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"unparseable feed: {parsed.bozo_exception}")
    out = []
    for e in parsed.entries:
        src = e.get("source") or {}
        outlet = strip_html(src.get("title")) or ""
        src_href = src.get("href") or ""
        domain = registrable_domain(src_href) if src_href else ""
        if outlet and domain:
            outlet_domains.setdefault(outlet, domain)
        title = _strip_outlet(strip_html(e.get("title")), outlet)
        link = e.get("link") or ""
        if not title or not link:
            continue
        published = parse_date(e.get("published_parsed") or e.get("published"))
        gurl = canonical_url(link)
        a = Article(title=title, url=gurl, domain=domain or f"outlet:{slug(outlet)}", outlet=outlet or domain,
                    published=published, section=section, via=via, input_type="google_news",
                    google_url=gurl)
        out.append(a)
        # Story-cluster items list related coverage as <ol><li><a>title</a> <font>Outlet</font></li>...
        desc = e.get("summary") or e.get("description") or ""
        lis = _LI.findall(desc)
        for li in lis[1:]:  # the first <li> is the item itself
            am, fm = _A.search(li), _FONT.search(li)
            if not am:
                continue
            r_outlet = strip_html(fm.group(1)) if fm else ""
            r_title = _strip_outlet(strip_html(am.group(2)), r_outlet)
            r_url = canonical_url(am.group(1))
            out.append(Article(title=r_title, url=r_url, domain=f"outlet:{slug(r_outlet)}",
                               outlet=r_outlet, published=published, section=section, via=via + ":related",
                               input_type="google_news", google_url=r_url))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"query": "...", "edition": "US"} (runner expands `queries` into one call each)."""
    days = max(1, math.ceil(ctx.lookback_hours / 24))
    ed = EDITIONS.get(params.get("edition", "US"), EDITIONS["US"])
    q = f"{params['query']} when:{days}d"
    raw = client.get_bytes(SEARCH, {"q": q, **ed})
    domains = ctx.shared.setdefault("gn_outlet_domains", {})
    arts = parse(raw, ctx.input_id, ctx.section, domains)
    # resolve "outlet:<slug>" placeholders where another item taught us the domain
    for a in arts:
        if a.domain.startswith("outlet:") and a.outlet in domains:
            a.domain = domains[a.outlet]
    return arts
