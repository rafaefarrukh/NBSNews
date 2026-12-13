"""Core data types shared by every stage of the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Article:
    title: str
    url: str                      # canonical URL (may still be a Google News redirect)
    domain: str                   # registrable domain, e.g. "dawn.com"; "outlet:<slug>" if unknown
    outlet: str                   # human-readable outlet name
    published: datetime | None    # timezone-aware UTC
    summary: str = ""             # plain-text teaser from the feed/API
    section: str = ""             # section key this article was collected for
    via: str = ""                 # input id, e.g. "rss:bbc_world", "gnews:ai#0", "gdelt:pkmoney#1"
    input_type: str = ""          # rss | google_news | gdelt | guardian | cisa_kev | ...
    broad: bool = False           # came from a broad feed: section keywords must match
    country: str | None = None
    language: str | None = None
    quality: float | None = None  # 0..1 domain quality (None = unrated)
    primary: bool = False         # official / primary source
    google_url: str | None = None # undecoded Google News link, if any
    lead: str = ""                # extracted article text (enrichment step)
    extra: dict = field(default_factory=dict)

    @property
    def text_for_embedding(self) -> str:
        s = self.summary[:300] if self.summary and self.summary.lower() != self.title.lower() else ""
        return f"{self.title}. {s}".strip()


@dataclass
class Cluster:
    cid: str
    section: str
    articles: list[Article]
    groups: list[list[int]] = field(default_factory=list)  # syndication groups (indices into articles)
    score: float = 0.0
    flags: list[str] = field(default_factory=list)
    watch_hits: list[str] = field(default_factory=list)
    rated: int = 0                # independent groups led by a rated (quality >= 0.6), trusted or primary outlet
    weighted: float = 0.0         # rated + 0.5 * other independent groups; aggregators count 0

    @property
    def independent(self) -> int:
        return len(self.groups) if self.groups else len({a.domain for a in self.articles})


@dataclass
class InputStatus:
    id: str
    type: str
    ok: bool
    n: int = 0
    error: str | None = None
    seconds: float = 0.0
