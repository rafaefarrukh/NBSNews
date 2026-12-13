"""The Guardian Open Platform content API. Needs a free developer key in GUARDIAN_API_KEY;
the input is skipped (not failed) when the key is absent."""
from __future__ import annotations

import os

from ..models import Article
from ..normalize import canonical_url, parse_date, strip_html

API = "https://content.guardianapis.com/search"


class Skipped(Exception):
    pass


def parse(data: dict, via: str, section: str) -> list[Article]:
    out = []
    for r in (data or {}).get("response", {}).get("results", []):
        f = r.get("fields") or {}
        out.append(Article(title=strip_html(r.get("webTitle")), url=canonical_url(r["webUrl"]),
                           domain="theguardian.com", outlet="The Guardian",
                           published=parse_date(r.get("webPublicationDate")),
                           summary=strip_html(f.get("trailText"))[:600], section=section, via=via,
                           input_type="guardian", country="United Kingdom",
                           lead=strip_html(f.get("bodyText"))[:900] if f.get("bodyText") else "",
                           extra={"guardian_section": r.get("sectionName")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"query": "...", "section": "world"?}"""
    key = os.environ.get("GUARDIAN_API_KEY")
    if not key:
        raise Skipped("GUARDIAN_API_KEY not set")
    p = {"q": params["query"], "from-date": ctx.since.date().isoformat(), "order-by": "newest",
         "page-size": int(params.get("max", 30)), "show-fields": "trailText,bodyText", "api-key": key}
    if params.get("section"):
        p["section"] = params["section"]
    return parse(client.get_json(API, p), ctx.input_id, ctx.section)
