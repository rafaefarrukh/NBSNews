"""Exact de-duplication and syndication detection.

* dedup_urls: the same article reached through several inputs (RSS + Google News + GDELT)
  becomes one record that remembers every route ("vias").
* syndication_groups: inside a story cluster, copies of the same text on different sites
  (wire copy, partner republishing, same-owner sites) are grouped, so that the count of
  independent sources is not inflated by syndication.
"""
from __future__ import annotations

import re

from .config import SourcePolicy
from .models import Article
from .normalize import norm_title

_ROUTE_RANK = {"rss": 0, "guardian": 0, "cisa_kev": 0, "arch_tracker": 0, "arxiv": 0,
               "github_search": 0, "hackernews": 1, "gdelt": 2, "google_news": 3}


def _better(a: Article, b: Article) -> Article:
    """Prefer direct publisher URLs over Google redirects, then richer summaries."""
    ka = (_ROUTE_RANK.get(a.input_type, 5), a.url.startswith("https://news.google.com"), -len(a.summary))
    kb = (_ROUTE_RANK.get(b.input_type, 5), b.url.startswith("https://news.google.com"), -len(b.summary))
    return a if ka <= kb else b


def dedup_urls(arts: list[Article]) -> list[Article]:
    """Same URL, or same normalised title on the same domain, is one article."""
    parent = list(range(len(arts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[tuple, int] = {}
    for i, a in enumerate(arts):
        for k in (("u", a.url), ("t", a.domain, norm_title(a.title))):
            if k in first:
                parent[find(i)] = find(first[k])
            else:
                first[k] = i
    groups: dict[int, list[int]] = {}
    for i in range(len(arts)):
        groups.setdefault(find(i), []).append(i)

    out = []
    for idx in sorted(groups.values(), key=lambda g: g[0]):
        members = [arts[i] for i in idx]
        best = members[0]
        for m in members[1:]:
            best = _better(best, m)
        vias: list[str] = []
        for m in members:
            if m.via not in vias:
                vias.append(m.via)
        for m in members:  # keep metadata from every route (e.g. HN points + GitHub stars)
            if m is not best:
                for k, v in m.extra.items():
                    best.extra.setdefault(k, v)
        best.extra["vias"] = vias
        best.extra["sections"] = sorted({m.section for m in members})
        best.google_url = best.google_url or next((m.google_url for m in members if m.google_url), None)
        dates = [m.published for m in members if m.published]
        if dates:
            best.published = min(dates)
        best.summary = best.summary or next((m.summary for m in members if m.summary), "")
        best.lead = best.lead or next((m.lead for m in members if m.lead), "")
        best.country = best.country or next((m.country for m in members if m.country), None)
        out.append(best)
    return out


_WIRE = re.compile(r"\((Reuters|AP|AFP|APP|Bloomberg|PTI|ANI|Xinhua|dpa)\)|^(Reuters|AP|AFP|APP)\s*[-:—]", re.I)


def _shingles(text: str, k: int = 4) -> set[tuple]:
    w = norm_title(text).split()
    return {tuple(w[i:i + k]) for i in range(max(0, len(w) - k + 1))}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def wire_tag(a: Article) -> str | None:
    m = _WIRE.search(a.lead or "") or _WIRE.search(a.summary or "")
    if not m:
        return None
    return (m.group(1) or m.group(2)).upper()


def syndication_groups(arts: list[Article], policy: SourcePolicy,
                       title_jacc: float = 0.8, text_jacc: float = 0.6) -> list[list[int]]:
    n = len(arts)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    tset = [set(norm_title(a.title).split()) for a in arts]
    sh = [_shingles(a.lead or a.summary) for a in arts]
    owners = [policy.owner(a.domain) for a in arts]
    wires = [wire_tag(a) for a in arts]
    for i in range(n):
        for j in range(i + 1, n):
            if owners[i] == owners[j]:
                union(i, j)
            elif wires[i] and wires[i] == wires[j]:
                union(i, j)
            elif _jaccard(tset[i], tset[j]) >= title_jacc and len(tset[i]) >= 5:
                union(i, j)
            elif len(sh[i]) >= 8 and _jaccard(sh[i], sh[j]) >= text_jacc:
                union(i, j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())
