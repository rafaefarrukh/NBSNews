"""GDELT DOC 2.0 API, ArtList mode. Keyless; one request per 5 s (client paces at 6 s).

Query syntax supports phrases, OR, -exclusion, sourcecountry:, sourcelang:, domain:.
Response: {"articles": [{"url","url_mobile","title","seendate","socialimage","domain","language","sourcecountry"}]}
"""
from __future__ import annotations

import math

from ..models import Article
from ..normalize import canonical_url, parse_date, registrable_domain, strip_html

API = "https://api.gdeltproject.org/api/v2/doc/doc"


def parse(data: dict, via: str, section: str) -> list[Article]:
    out = []
    for r in (data or {}).get("articles", []) or []:
        url, title = r.get("url"), strip_html(r.get("title"))
        if not url or not title:
            continue
        url = canonical_url(url)
        dom = registrable_domain(r.get("domain") or url)
        out.append(Article(title=title, url=url, domain=dom, outlet=dom, published=parse_date(r.get("seendate")),
                           section=section, via=via, input_type="gdelt",
                           country=r.get("sourcecountry") or None, language=r.get("language") or None))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"query": "...", "max": 75, "lang": "english"}"""
    q = params["query"]
    lang = params.get("lang", "english")
    if lang and "sourcelang:" not in q:
        q = f"{q} sourcelang:{lang}"
    hours = max(1, math.ceil(ctx.lookback_hours))
    data = client.get_json(API, {"query": q, "mode": "ArtList", "format": "json",
                                 "maxrecords": int(params.get("max", 75)), "timespan": f"{hours}h",
                                 "sort": "DateDesc"})
    arts = parse(data, ctx.input_id, ctx.section)
    # GDELT titles are often English translations of non-English pages; keep only the requested language.
    if lang == "english":
        arts = [a for a in arts if (a.language or "English").lower() == "english"]
    return arts
