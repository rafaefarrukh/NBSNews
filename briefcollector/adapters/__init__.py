"""Source adapters. Each one turns an input spec into a list of Articles.

Signature: fetch(client, params: dict, ctx: Context) -> list[Article]
Adapters raise on failure; the runner records the error and carries on with the other inputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Context:
    brief: str
    section: str
    input_id: str
    since: datetime          # UTC lower bound of the window
    now: datetime            # UTC
    lookback_hours: float
    feeds: dict              # feed id -> config.Feed
    state_dir: Path
    shared: dict = field(default_factory=dict)   # per-run scratch shared by all adapters


def registry():
    from . import (arch_tracker, arxiv, biorxiv, cisa_kev, gdelt, github_search, google_news,
                   guardian, hackernews, rss)
    return {
        "rss": rss.fetch,
        "google_news": google_news.fetch,
        "gdelt": gdelt.fetch,
        "guardian": guardian.fetch,
        "cisa_kev": cisa_kev.fetch,
        "arch_tracker": arch_tracker.fetch,
        "arxiv": arxiv.fetch,
        "biorxiv": biorxiv.fetch,
        "hackernews": hackernews.fetch,
        "github_search": github_search.fetch,
    }
