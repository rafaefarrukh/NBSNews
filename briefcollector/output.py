"""Builds the candidates JSON that the Claude scheduled task reads, keeps it under a size budget,
and writes a human-readable run report (also shown in the GitHub Actions job summary)."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .models import Cluster, InputStatus


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="minutes").replace("+00:00", "Z") if d else None


def cluster_dict(c: Cluster, max_sources: int, lead_chars: int) -> dict:
    group_of = {i: gi for gi, g in enumerate(c.groups) for i in g}
    sources = []
    for i, a in enumerate(c.articles[:max_sources]):
        sources.append({
            "outlet": a.outlet, "domain": a.domain, "url": a.url, "title": a.title,
            "published": _iso(a.published), "quality": None if a.quality is None else round(a.quality, 2),
            "primary": a.primary, "group": group_of.get(i, i), "via": a.extra.get("vias", [a.via]),
            **({"country": a.country} if a.country else {}),
            **({k: v for k, v in a.extra.items() if k not in ("vias", "sections")} if a.input_type in
               ("cisa_kev", "arch_tracker", "github_search", "hackernews", "arxiv", "biorxiv") else {}),
        })
    lead_src = next((a for a in c.articles if a.lead), None)
    summary_src = next((a for a in c.articles if a.summary), None)
    dates = [a.published for a in c.articles if a.published]
    return {
        "id": c.cid,
        "headline": c.articles[0].title,
        "score": c.score,
        "independent_sources": c.independent,
        "articles": len(c.articles),
        "first_seen": _iso(min(dates)) if dates else None,
        "last_seen": _iso(max(dates)) if dates else None,
        "flags": c.flags,
        **({"also_matches": also} if (also := sorted({s for a in c.articles for s in a.extra.get("sections", [])} - {c.section})) else {}),
        **({"watch_hits": c.watch_hits} if c.watch_hits else {}),
        "lead": ({"text": lead_src.lead[:lead_chars], "from": lead_src.url, "kind": "article text"} if lead_src else
                 {"text": summary_src.summary[:lead_chars], "from": summary_src.url, "kind": "feed summary"}
                 if summary_src and len(summary_src.summary) > 300 else None),
        "teaser": summary_src.summary[:300] if summary_src else "",
        "sources": sources,
        **({"more_sources": len(c.articles) - max_sources} if len(c.articles) > max_sources else {}),
    }


def build(brief_key: str, now: datetime, local_date: str, since: datetime, selected: dict[str, list[Cluster]],
          labels: dict[str, str], statuses: list[InputStatus], dropped: dict, counts: dict,
          metrics: list[dict], embed_backend: str, max_bytes: int) -> dict:
    # progressively tighter limits until the JSON fits the budget
    for max_sources, lead_chars, keep_frac in ((12, 1200, 1.0), (10, 900, 1.0), (8, 700, 1.0),
                                               (6, 500, 1.0), (5, 400, 0.75), (4, 300, 0.5)):
        sections = {}
        for k, cl in selected.items():
            n = max(1, int(len(cl) * keep_frac)) if cl else 0
            sections[k] = {"label": labels[k], "clusters": [cluster_dict(c, max_sources, lead_chars) for c in cl[:n]]}
        n_ok = sum(s.ok for s in statuses)
        n_fail = sum(1 for s in statuses if not s.ok and not (s.error or "").startswith("skipped"))
        health = "failed" if n_ok == 0 else ("degraded" if n_fail > 0.4 * (n_ok + n_fail) else "ok")
        doc = {
            "schema": 1, "brief": brief_key, "date": local_date, "generated_at": _iso(now), "health": health,
            "window": {"from": _iso(since), "to": _iso(now)},
            "metrics": metrics, "sections": sections,
            "stats": {**counts, "dropped": dict(dropped), "embedding": embed_backend,
                      "inputs_ok": sum(s.ok for s in statuses),
                      "inputs_failed": [{"id": s.id, "error": s.error} for s in statuses if not s.ok and not (s.error or "").startswith("skipped")],
                      "inputs_skipped": [s.id for s in statuses if (s.error or "").startswith("skipped")]},
        }
        if len(json.dumps(doc, ensure_ascii=False).encode()) <= max_bytes:
            break
    return doc


def write(doc: dict, out_dir: Path) -> Path:
    d = out_dir / doc["brief"]
    d.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    (d / f"{doc['date']}.json").write_text(text)
    # A run where every input failed must not replace yesterday's good file: the Claude task
    # then sees a stale generated_at and falls back to web search instead of publishing nothing.
    if doc.get("health") != "failed":
        (d / "latest.json").write_text(text)
    return d / "latest.json"


def report_md(doc: dict, statuses: list[InputStatus]) -> str:
    st = doc["stats"]
    lines = [f"## {doc['brief']} brief, {doc['date']}",
             f"Fetched {st.get('fetched', 0)}, kept {st.get('kept', 0)}, unique {st.get('unique', 0)}, "
             f"clusters {st.get('clusters', 0)} (embedding: {st['embedding']}).",
             f"Dropped: {', '.join(f'{k} {v}' for k, v in st['dropped'].items()) or 'none'}.", "",
             "| Section | Stories | Top story | Sources |", "|---|---|---|---|"]
    for k, s in doc["sections"].items():
        top = s["clusters"][0] if s["clusters"] else None
        lines.append(f"| {s['label']} | {len(s['clusters'])} | {top['headline'][:80] if top else '(none)'} | "
                     f"{top['independent_sources'] if top else ''} |")
    bad = [s for s in statuses if not s.ok]
    if bad:
        lines += ["", "**Inputs not used**", ""] + [f"- `{s.id}`: {s.error}" for s in bad]
    return "\n".join(lines) + "\n"


def to_step_summary(md: str) -> None:
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(md + "\n")
