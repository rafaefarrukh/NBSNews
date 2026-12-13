"""bioRxiv / medRxiv details API: every preprint posted in a date range, 100 per page.
Filtered locally by category and keyword regex, since the API has no search."""
from __future__ import annotations

import re

from ..models import Article
from ..normalize import parse_date, strip_html

API = "https://api.biorxiv.org/details/{server}/{start}/{end}/{cursor}"


def parse(data: dict, categories: set[str], pattern: re.Pattern, via: str, section: str, server: str) -> list[Article]:
    out = []
    for r in data.get("collection", []):
        if categories and (r.get("category") or "").strip().lower() not in categories:
            continue
        text = f"{r.get('title', '')} {r.get('abstract', '')}"
        if not pattern.search(text):
            continue
        doi = r.get("doi", "")
        authors = [x.strip() for x in (r.get("authors") or "").split(";") if x.strip()]
        out.append(Article(title=strip_html(r.get("title")), url=f"https://www.{server}.org/content/{doi}v{r.get('version', 1)}",
                           domain=f"{server}.org", outlet=server.replace("rxiv", "Rxiv"),
                           published=parse_date(r.get("date")), summary=strip_html(r.get("abstract"))[:900],
                           section=section, via=via, input_type="biorxiv", primary=True,
                           extra={"authors": authors[:8], "n_authors": len(authors), "doi": doi,
                                  "category": r.get("category")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"server": "biorxiv", "categories": [...], "keywords": [...], "max_pages": 60}"""
    server = params.get("server", "biorxiv")
    cats = {c.lower() for c in params.get("categories", [])}
    pattern = re.compile("|".join(params["keywords"]), re.I)
    start, end = ctx.since.date().isoformat(), ctx.now.date().isoformat()
    out, cursor = [], 0
    for _ in range(int(params.get("max_pages", 60))):
        data = client.get_json(API.format(server=server, start=start, end=end, cursor=cursor))
        out += parse(data, cats, pattern, ctx.input_id, ctx.section, server)
        msg = (data.get("messages") or [{}])[0]
        total, count = int(msg.get("total", 0) or 0), int(msg.get("count", 0) or 0)
        cursor += count
        if count == 0 or cursor >= total:
            break
    return out
