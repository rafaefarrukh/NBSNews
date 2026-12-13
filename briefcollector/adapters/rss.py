"""Plain RSS/Atom feeds listed in config/feeds.yaml."""
from __future__ import annotations

import feedparser

from ..models import Article
from ..normalize import canonical_url, parse_date, registrable_domain, strip_html


def parse_feed(raw: bytes, label: str, via: str, section: str, broad: bool = False,
               country: str | None = None, input_type: str = "rss") -> list[Article]:
    parsed = feedparser.parse(raw)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"unparseable feed: {parsed.bozo_exception}")
    out = []
    for e in parsed.entries:
        link = e.get("link") or ""
        title = strip_html(e.get("title"))
        if not link or not title:
            continue
        published = parse_date(e.get("published_parsed") or e.get("updated_parsed")
                               or e.get("published") or e.get("updated"))
        summary = strip_html(e.get("summary") or e.get("description"))[:600]
        url = canonical_url(link)
        out.append(Article(title=title, url=url, domain=registrable_domain(url), outlet=label,
                           published=published, summary=summary, section=section, via=via,
                           input_type=input_type, broad=broad, country=country,
                           extra={"authors": [a.get("name") for a in e.get("authors", []) if a.get("name")]}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"feed": "<feed id>"}; the runner expands an rss input into one call per feed,
    so each feed gets its own status line and one dead feed never sinks the section."""
    feed = ctx.feeds[params["feed"]]
    raw = client.get_bytes(feed.url)
    return parse_feed(raw, feed.label, ctx.input_id, ctx.section, feed.broad, feed.country)
