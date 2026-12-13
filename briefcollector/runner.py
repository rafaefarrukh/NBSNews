"""Runs one brief end to end: collect -> filter -> dedup -> cluster -> score -> enrich -> write."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import metrics as metrics_mod
from . import output, replay
from .adapters import Context, registry
from .adapters.guardian import Skipped
from .cluster import Embedder, cluster_articles, singletons
from .config import Settings
from .dedup import dedup_urls
from .enrich import add_leads, decode_google_links
from .filters import apply as apply_filters
from .models import Article, InputStatus
from .quality import Quality
from .rank import score, select

log = logging.getLogger(__name__)

MULTI = {"google_news": "gnews", "gdelt": "gdelt", "guardian": "guardian", "arxiv": "arxiv"}


class CachingClient:
    """Same URL requested by two sections in one run is fetched once."""

    def __init__(self, inner):
        self.inner, self._c = inner, {}

    def _k(self, kind, url, params):
        return (kind, url, tuple(sorted((params or {}).items())))

    def get_bytes(self, url, params=None):
        k = self._k("b", url, params)
        if k not in self._c:
            self._c[k] = self.inner.get_bytes(url, params)
        return self._c[k]

    def get_json(self, url, params=None, headers=None):
        k = self._k("j", url, params)
        if k not in self._c:
            self._c[k] = self.inner.get_json(url, params, headers)
        return self._c[k]

    def get(self, url, params=None, headers=None):
        return self.inner.get(url, params, headers)


def expand(section, spec) -> list[tuple[str, str, dict]]:
    """Turns one profile input into concrete calls: (input_id, adapter_type, params)."""
    t, p = spec.type, spec.params
    if t == "rss":
        return [(f"rss:{fid}", "rss", {"feed": fid}) for fid in p.get("feeds", [])]
    if t in MULTI:
        editions = p.get("editions") or [p.get("edition", "US")] if t == "google_news" else [None]
        calls = []
        for qi, q in enumerate(p.get("queries", [])):
            for ed in editions:
                params = {k: v for k, v in p.items() if k not in ("queries", "editions")}
                params["query"] = q
                if ed:
                    params["edition"] = ed
                suffix = f"{spec.index}.{qi}" + (f"@{ed}" if ed and len(editions) > 1 else "")
                calls.append((f"{MULTI[t]}:{section}:{suffix}", t, params))
        return calls
    return [(f"{t}:{section}:{spec.index}", t, p)]


def run_brief(settings: Settings, brief_key: str, client, now: datetime | None = None,
              state_dir: Path = Path("state"), out_dir: Path = Path("candidates"),
              do_enrich: bool = True, use_model: bool = True) -> tuple[dict, str]:
    brief = settings.briefs[brief_key]
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=brief.lookback_hours)
    local_date = now.astimezone(ZoneInfo(settings.timezone)).date().isoformat()
    adapters = registry()
    cclient = CachingClient(client)
    shared: dict = {}
    statuses: list[InputStatus] = []
    collected: list[Article] = []

    for skey, sec in brief.sections.items():
        for spec in sec.inputs:
            for input_id, typ, params in expand(skey, spec):
                ctx = Context(brief=brief_key, section=skey, input_id=input_id, since=since, now=now,
                              lookback_hours=brief.lookback_hours, feeds=settings.feeds,
                              state_dir=state_dir, shared=shared)
                t0 = time.monotonic()
                try:
                    arts = adapters[typ](cclient, params, ctx)
                    for a in arts:
                        a.section = skey
                    collected += arts
                    statuses.append(InputStatus(input_id, typ, True, len(arts), None, time.monotonic() - t0))
                except Skipped as e:
                    statuses.append(InputStatus(input_id, typ, False, 0, f"skipped: {e}", 0.0))
                except Exception as e:
                    log.warning("%s failed: %s", input_id, e)
                    statuses.append(InputStatus(input_id, typ, False, 0, str(e)[:300], time.monotonic() - t0))

    # Google News "related coverage" items only carry an outlet name. Resolve "outlet:<slug>"
    # placeholders from what this run learned: GN <source url> first, then RSS feed labels.
    outlet_domains = dict(shared.get("gn_outlet_domains", {}))
    for a in collected:
        if not a.domain.startswith("outlet:") and a.input_type == "rss":
            outlet_domains.setdefault(a.outlet, a.domain)
    for a in collected:
        if a.domain.startswith("outlet:") and a.outlet in outlet_domains:
            a.domain = outlet_domains[a.outlet]

    quality = Quality(settings.sources)
    kept, dropped = apply_filters(collected, brief, settings.sources, quality, since, now)
    unique = dedup_urls(kept)
    replay.save(unique, brief_key, now, state_dir)
    clusters, backend_used = cluster_and_score(settings, brief_key, unique, now, use_model)
    selected = select(clusters, brief, slack=1.5 if do_enrich else 1.0)

    if do_enrich and brief.enrich:
        flat = [c for cl in selected.values() for c in cl]
        decoded = decode_google_links(flat, quality)
        leads = add_leads(flat, cclient)
        log.info("decoded %d Google links, extracted %d leads", decoded, leads)
        for c in flat:  # decoding can reveal real domains and merge syndication groups: rescore
            score(c, settings.sources, now, brief.watch_terms)
        selected = select(flat, brief, slack=1.0)

    mets, merr = (metrics_mod.collect(cclient, brief.metrics, state_dir) if brief.metrics else ([], []))
    for e in merr:
        statuses.append(InputStatus(f"metric:{e.split(':')[0]}", "metric", False, 0, e))

    counts = {"fetched": len(collected), "kept": len(kept), "unique": len(unique), "clusters": len(clusters)}
    doc = output.build(brief_key, now, local_date, since, selected,
                       {k: s.label for k, s in brief.sections.items()}, statuses, dropped, counts, mets,
                       backend_used, int(settings.output.get("max_bytes", 60000)))
    output.write(doc, out_dir)
    return doc, output.report_md(doc, statuses)


def cluster_and_score(settings: Settings, brief_key: str, unique: list[Article], now: datetime,
                      use_model: bool = True) -> tuple[list, str]:
    """Clusters (or keeps as singletons) the de-duplicated articles and scores every cluster."""
    brief = settings.briefs[brief_key]
    emb_cfg = settings.embedding
    to_cluster = [a for a in unique if brief.cluster and brief.sections[a.section].cluster]
    alone = [a for a in unique if not (brief.cluster and brief.sections[a.section].cluster)]
    clusters, backend_used = singletons(alone), "none"
    if to_cluster:
        backend = emb_cfg.get("backend", "model2vec") if use_model else "tfidf"
        embedder = Embedder(backend, emb_cfg.get("model", "minishlab/potion-base-8M"))
        thr = float((emb_cfg.get("threshold") or {}).get(embedder.backend, 0.72 if embedder.backend == "model2vec" else 0.35))
        clusters += cluster_articles(to_cluster, embedder, thr,
                                     [k for k, s in brief.sections.items() if s.cluster],
                                     float(emb_cfg.get("max_gap_hours", 36)),
                                     float(emb_cfg.get("entity_threshold", 0.55)),
                                     {k.lower(): v.lower() for k, v in (emb_cfg.get("entity_aliases") or {}).items()})
        backend_used = f"{embedder.backend}@{thr}"

    for c in clusters:
        score(c, settings.sources, now, brief.watch_terms)
    return clusters, backend_used
