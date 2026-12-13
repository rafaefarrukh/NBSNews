"""arXiv API (Atom). Polite use: one request per 3 s, which the client enforces."""
from __future__ import annotations

import re

import feedparser

from ..models import Article
from ..normalize import parse_date, strip_html

API = "https://export.arxiv.org/api/query"


def parse(raw: bytes, since, via: str, section: str) -> list[Article]:
    out = []
    for e in feedparser.parse(raw).entries:
        pub = parse_date(e.get("published_parsed") or e.get("published"))
        if pub and pub < since:
            continue
        abs_url = re.sub(r"v\d+$", "", (e.get("id") or e.get("link") or "").replace("http://", "https://"))
        authors = [a.get("name") for a in e.get("authors", []) if a.get("name")]
        out.append(Article(title=strip_html(e.get("title")), url=abs_url, domain="arxiv.org", outlet="arXiv",
                           published=pub, summary=strip_html(e.get("summary"))[:900], section=section, via=via,
                           input_type="arxiv", primary=True,
                           extra={"authors": authors[:8], "n_authors": len(authors),
                                  "category": (e.get("arxiv_primary_category") or {}).get("term")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"query": 'cat:cs.LG AND abs:"neural ODE"', "max": 50}"""
    raw = client.get_bytes(API, {"search_query": params["query"], "sortBy": "submittedDate",
                                 "sortOrder": "descending", "max_results": int(params.get("max", 50))})
    return parse(raw, ctx.since, ctx.input_id, ctx.section)
