"""Enrichment for the clusters that made the cut (bounded, so it stays cheap):
1. decode Google News redirect links to publisher URLs (googlenewsdecoder);
2. extract lead text from the best article of each cluster (trafilatura), so Claude summarises
   from the article itself rather than a headline.
Everything here is best-effort: failures leave the article as it was."""
from __future__ import annotations

import logging

from .models import Article, Cluster
from .normalize import canonical_url, is_google_news, registrable_domain

log = logging.getLogger(__name__)


def decode_google_links(clusters: list[Cluster], quality, max_n: int = 60) -> int:
    todo = [a for c in clusters for a in c.articles if is_google_news(a.url)][:max_n]
    if not todo:
        return 0
    try:
        from googlenewsdecoder import gnewsdecoder
        results = gnewsdecoder([a.url for a in todo], interval=None, timeout=15)
    except Exception as e:
        log.warning("Google News decoding failed: %s", str(e)[:200])
        return 0
    n = 0
    for a, r in zip(todo, results):
        if isinstance(r, dict) and r.get("success") and r.get("decoded_url"):
            a.url = canonical_url(r["decoded_url"])
            if a.domain.startswith("outlet:"):
                a.domain = registrable_domain(a.url)
                a.quality = quality.score(a.domain)
                a.primary = a.primary or quality.is_primary(a.domain)
            n += 1
    return n


def _extract(client, url: str) -> str:
    import trafilatura
    r = client.get(url)
    text = trafilatura.extract(r.text, include_comments=False, include_tables=False,
                               favor_precision=True, url=url) or ""
    return " ".join(text.split())


def add_leads(clusters: list[Cluster], client, max_fetch: int = 45, chars: int = 1200) -> int:
    fetched = ok = 0
    for c in clusters:
        if any(a.lead for a in c.articles):
            continue
        candidates: list[Article] = [a for a in c.articles if not is_google_news(a.url)][:3]
        for a in candidates:
            if fetched >= max_fetch:
                return ok
            fetched += 1
            try:
                text = _extract(client, a.url)
            except Exception as e:
                log.info("lead fetch failed for %s: %s", a.url, str(e)[:120])
                continue
            if len(text) >= 200:
                a.lead = text[:chars]
                ok += 1
                break
    return ok
