"""Hacker News stories above a points threshold, via the Algolia HN API."""
from __future__ import annotations

from ..models import Article
from ..normalize import canonical_url, parse_date, registrable_domain, strip_html

API = "https://hn.algolia.com/api/v1/search"


def parse(data: dict, via: str, section: str) -> list[Article]:
    out = []
    for h in data.get("hits", []):
        hn = f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        url = canonical_url(h["url"]) if h.get("url") else hn
        out.append(Article(title=strip_html(h.get("title")), url=url,
                           domain=registrable_domain(url), outlet=registrable_domain(url),
                           published=parse_date(h.get("created_at")), section=section, via=via,
                           input_type="hackernews",
                           extra={"hn_url": hn, "points": h.get("points"), "comments": h.get("num_comments")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"min_points": 150, "query": ""}"""
    ts = int(ctx.since.timestamp())
    data = client.get_json(API, {"query": params.get("query", ""), "tags": "story", "hitsPerPage": 50,
                                 "numericFilters": f"created_at_i>{ts},points>{int(params.get('min_points', 150))}"})
    return parse(data, ctx.input_id, ctx.section)
