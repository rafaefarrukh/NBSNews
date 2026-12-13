"""Recently created GitHub repositories that gathered stars quickly (a proxy for 'gaining traction').
Uses GITHUB_TOKEN when present (GitHub Actions provides one) for a higher rate limit."""
from __future__ import annotations

import os

from ..models import Article
from ..normalize import parse_date

API = "https://api.github.com/search/repositories"


def parse(data: dict, via: str, section: str) -> list[Article]:
    out = []
    for r in data.get("items", []):
        out.append(Article(title=f"{r['full_name']}: {r.get('description') or ''}".strip(": "),
                           url=r["html_url"], domain="github.com", outlet=f"GitHub · {r['full_name']}",
                           published=parse_date(r.get("created_at")), summary=(r.get("description") or "")[:400],
                           section=section, via=via, input_type="github_search", primary=True,
                           extra={"stars": r.get("stargazers_count"), "language": r.get("language"),
                                  "topics": r.get("topics", [])[:8], "pushed_at": r.get("pushed_at")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"min_stars": 200, "query": "topic:llm"}"""
    q = f"created:>{ctx.since.date().isoformat()} stars:>{int(params.get('min_stars', 200))} {params.get('query', '')}"
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    data = client.get_json(API, {"q": q.strip(), "sort": "stars", "order": "desc", "per_page": 30}, headers)
    return parse(data, ctx.input_id, ctx.section)
