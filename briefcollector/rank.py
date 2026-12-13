"""Cluster scoring and per-section selection.

score = 1.0*log2(1 + weighted sources)      # how many unrelated outlets reported it (main signal)
      + 1.5*mean quality of the best 3       # unrated domains count as 0.5
      + 0.6*recency (half-life 12 h)
      + 0.5 if a primary source is present   # official blog, regulator, advisory
      + 0.2*min(3, distinct input routes)    # found via RSS and GDELT and Google News, etc.
      + 0.8 if it matches the brief's watch_terms
Independent sources = syndication groups (see dedup.syndication_groups), not raw article count.
Weighted sources: a group counts 1 if a rated outlet (quality >= RATED), a trusted (allow-listed)
or a primary source is in it, 0.5 if all its outlets are unrated or weak, and 0 if it only holds
aggregators (Digg, TradingView, MarketScreener...) that repost other outlets' reporting.
"""
from __future__ import annotations

import math
from datetime import datetime

from .config import Brief, SourcePolicy
from .dedup import syndication_groups
from .models import Cluster

W = {"indep": 1.0, "quality": 1.5, "recency": 0.6, "primary": 0.5, "routes": 0.2, "watch": 0.8}
UNRATED = 0.5
RATED = 0.6


def _q(a) -> float:
    return a.quality if a.quality is not None else UNRATED


def score(c: Cluster, policy: SourcePolicy, now: datetime, watch_terms=()) -> Cluster:
    # order: primary first, then quality, then earliest
    c.articles.sort(key=lambda a: (not a.primary, -_q(a), a.published.timestamp() if a.published else 0))
    groups = syndication_groups(c.articles, policy)
    agg = [policy.is_aggregator(a.domain) for a in c.articles]
    # aggregator-only groups are not independent sources; keep their articles for the source list
    c.groups = [g for g in groups if not all(agg[i] for i in g)] or groups
    c.rated, weak = 0, 0
    for g in c.groups:
        if all(agg[i] for i in g):
            continue
        if any(c.articles[i].primary or (c.articles[i].quality or 0) >= RATED for i in g if not agg[i]):
            c.rated += 1
        else:
            weak += 1
    c.weighted = c.rated + 0.5 * weak
    indep = c.independent
    top = sorted((_q(a) for a in c.articles), reverse=True)[:3]
    q = sum(top) / len(top)
    dates = [a.published for a in c.articles if a.published]
    age_h = (now - max(dates)).total_seconds() / 3600 if dates else 24.0
    recency = 0.5 ** (max(age_h, 0) / 12)
    primary = any(a.primary for a in c.articles)
    routes = len({a.input_type for a in c.articles})
    text = " ".join(f"{a.title} {a.summary}" for a in c.articles[:6])
    watched = [p.pattern for p in watch_terms if p.search(text)]
    c.score = round(W["indep"] * math.log2(1 + c.weighted) + W["quality"] * q + W["recency"] * recency
                    + W["primary"] * primary + W["routes"] * min(routes, 3) + W["watch"] * bool(watched), 4)
    flags = []
    if indep == 1:
        flags.append("single_source")
    if c.rated == 0 and not primary:
        flags.append("unrated_sources_only")
    if primary:
        flags.append("primary_source")
    if q < 0.45:
        flags.append("low_quality")
    if len({a.country for a in c.articles if a.country}) >= 2:
        flags.append("multi_country")
    if any(len(g) > 1 for g in c.groups):
        flags.append("syndicated_copies_merged")
    if watched:
        flags.append("watchlist")
        c.watch_hits = watched
    c.flags = flags
    return c


def select(clusters: list[Cluster], brief: Brief, slack: float = 1.0) -> dict[str, list[Cluster]]:
    out: dict[str, list[Cluster]] = {k: [] for k in brief.sections}
    for c in sorted(clusters, key=lambda c: -c.score):
        sec = brief.sections[c.section]
        if c.weighted < sec.min_independent and "primary_source" not in c.flags:
            continue
        if len(out[c.section]) < math.ceil(sec.max_clusters * slack):
            out[c.section].append(c)
    return out
