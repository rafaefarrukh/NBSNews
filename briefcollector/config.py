"""Loads config/profile.yaml, config/feeds.yaml and config/sources.yaml into plain objects."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class InputSpec:
    type: str           # rss | google_news | gdelt | guardian | cisa_kev | arch_tracker | arxiv | hackernews | github_search
    params: dict
    index: int


@dataclass
class Section:
    key: str
    label: str
    inputs: list[InputSpec]
    include_any: list[re.Pattern] = field(default_factory=list)  # applied to articles from broad feeds
    require_any: list[re.Pattern] = field(default_factory=list)  # applied to every article of the section
    exclude: list[re.Pattern] = field(default_factory=list)
    min_independent: int = 1
    max_clusters: int = 8
    allow_undated: bool = False
    cluster: bool = True          # False: every article stands alone (CVEs, papers)


@dataclass
class Brief:
    key: str
    lookback_hours: float
    min_quality: float
    max_clusters_per_section: int
    sections: dict[str, Section]
    exclude: list[re.Pattern]
    metrics: list[str]
    enrich: bool
    cluster: bool
    watch_terms: list[re.Pattern] = field(default_factory=list)


@dataclass
class Feed:
    id: str
    url: str
    label: str
    broad: bool = False
    country: str | None = None


@dataclass
class SourcePolicy:
    block: list[str]
    allow: dict[str, float]          # domain -> quality floor
    quality: dict[str, float]        # explicit overrides
    primary: set[str]
    owner_of: dict[str, str]         # domain -> canonical owner domain
    names: dict[str, str]            # domain -> outlet display name
    aggregators: set[str] = field(default_factory=set)  # repost others' reporting: never an independent source

    def is_aggregator(self, domain: str) -> bool:
        return any(domain == d or domain.endswith("." + d) for d in self.aggregators)

    def owner(self, domain: str) -> str:
        return self.owner_of.get(domain, domain)

    def is_blocked(self, domain: str) -> bool:
        return any(domain == b or domain.endswith("." + b) for b in self.block)


@dataclass
class Settings:
    timezone: str
    embedding: dict
    output: dict
    briefs: dict[str, Brief]
    feeds: dict[str, Feed]
    sources: SourcePolicy


def _patterns(words: list[str] | None) -> list[re.Pattern]:
    out = []
    for w in words or []:
        # plain words/phrases match on word boundaries; anything wrapped in /.../ is a raw regex
        if len(w) > 2 and w.startswith("/") and w.endswith("/"):
            out.append(re.compile(w[1:-1], re.I))
        else:
            out.append(re.compile(r"\b" + re.escape(w) + r"\b", re.I))
    return out


def _inputs(raw: list[dict]) -> list[InputSpec]:
    specs = []
    for i, item in enumerate(raw or []):
        if not isinstance(item, dict) or len(item) != 1:
            raise ValueError(f"each input must be a one-key mapping, got {item!r}")
        (typ, params), = item.items()
        if typ == "rss" and isinstance(params, list):
            params = {"feeds": params}
        specs.append(InputSpec(type=typ, params=params or {}, index=i))
    return specs


def load(root: Path | str = ROOT) -> Settings:
    root = Path(root)
    prof = yaml.safe_load((root / "config/profile.yaml").read_text())
    feeds_raw = yaml.safe_load((root / "config/feeds.yaml").read_text()) or {}
    src = yaml.safe_load((root / "config/sources.yaml").read_text()) or {}

    feeds = {k: Feed(id=k, url=v["url"], label=v.get("label", k), broad=bool(v.get("broad", False)),
                     country=v.get("country")) for k, v in feeds_raw.items()}

    briefs = {}
    for bkey, b in (prof.get("briefs") or {}).items():
        mcs = int(b.get("max_clusters_per_section", 8))
        sections = {}
        for skey, s in (b.get("sections") or {}).items():
            sections[skey] = Section(
                key=skey, label=s.get("label", skey), inputs=_inputs(s.get("inputs")),
                include_any=_patterns(s.get("include_any")), exclude=_patterns(s.get("exclude")),
                require_any=_patterns(s.get("require_any")),
                min_independent=int(s.get("min_independent", 1)),
                max_clusters=int(s.get("max_clusters", mcs)),
                allow_undated=bool(s.get("allow_undated", False)),
                cluster=bool(s.get("cluster", True)),
            )
        briefs[bkey] = Brief(
            key=bkey, lookback_hours=float(b.get("lookback_hours", 30)),
            min_quality=float(b.get("min_quality", 0.0)), max_clusters_per_section=mcs,
            sections=sections, exclude=_patterns(b.get("exclude")), metrics=b.get("metrics") or [],
            enrich=bool(b.get("enrich", True)), cluster=bool(b.get("cluster", True)),
            watch_terms=_patterns(b.get("watch_terms")),
        )

    owner_of: dict[str, str] = {}
    for group in src.get("same_owner") or []:
        for d in group:
            owner_of[d] = group[0]
    allow = {}
    for e in src.get("allow") or []:
        allow[e["domain"]] = float(e.get("quality", 0.75))
    policy = SourcePolicy(
        block=[e["domain"] if isinstance(e, dict) else e for e in src.get("block") or []],
        allow=allow,
        quality={k: float(v) for k, v in (src.get("quality") or {}).items()},
        primary=set(src.get("primary") or []),
        owner_of=owner_of,
        names=src.get("names") or {},
        aggregators={e["domain"] if isinstance(e, dict) else e for e in src.get("aggregators") or []},
    )
    # unknown feed ids referenced in the profile are a config error
    for b in briefs.values():
        for s in b.sections.values():
            for inp in s.inputs:
                if inp.type == "rss":
                    missing = [f for f in inp.params.get("feeds", []) if f not in feeds]
                    if missing:
                        raise ValueError(f"{b.key}.{s.key}: unknown feed ids {missing} (add them to config/feeds.yaml)")
    return Settings(timezone=prof.get("timezone", "UTC"), embedding=prof.get("embedding") or {},
                    output=prof.get("output") or {}, briefs=briefs, feeds=feeds, sources=policy)
