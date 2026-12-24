"""Builds the candidates JSON that the Claude scheduled task reads, keeps it under a size budget,
and writes a human-readable run report (also shown in the GitHub Actions job summary)."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .models import Cluster, InputStatus
from .normalize import parse_date


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="minutes").replace("+00:00", "Z") if d else None


_RICH = ("cisa_kev", "arch_tracker", "github_search", "hackernews", "arxiv", "biorxiv")


def cluster_dict(c: Cluster, max_sources: int, lead_chars: int) -> dict:
    group_of = {i: gi for gi, g in enumerate(c.groups) for i in g}
    group_size = {gi: len(g) for gi, g in enumerate(c.groups)}
    sources = []
    for i, a in enumerate(c.articles[:max_sources]):
        g = group_of.get(i)
        src = {"outlet": a.outlet, "domain": a.domain, "url": a.url, "title": a.title, "published": _iso(a.published),
               "quality": None if a.quality is None else round(a.quality, 2)}
        if a.primary:
            src["primary"] = True
        if g is None:
            src["aggregator"] = True
        elif group_size.get(g, 1) > 1:
            src["copy_group"] = g          # same text / same newsroom as other sources with this number
        if a.country:
            src["country"] = a.country
        if a.input_type in _RICH:
            src.update({k: v for k, v in a.extra.items() if k not in ("vias", "sections")})
        sources.append(src)
    lead_src = next((a for a in c.articles if a.lead), None)
    summary_src = next((a for a in c.articles if a.summary), None)
    dates = [a.published for a in c.articles if a.published]
    lead = ({"text": lead_src.lead[:lead_chars], "from": lead_src.url, "kind": "article text"} if lead_src else
            {"text": summary_src.summary[:lead_chars], "from": summary_src.url, "kind": "feed summary"}
            if summary_src and len(summary_src.summary) > 300 else None)
    # the teaser only adds information when the lead is article text or missing
    teaser = summary_src.summary[:300] if summary_src and (lead is None or lead["kind"] == "article text") else ""
    return {
        "id": c.cid,
        "headline": c.articles[0].title,
        "score": c.score,
        "independent_sources": c.independent,
        "rated_sources": c.rated,
        "articles": len(c.articles),
        "first_seen": _iso(min(dates)) if dates else None,
        "last_seen": _iso(max(dates)) if dates else None,
        "flags": c.flags,
        **({"also_matches": also} if (also := sorted({s for a in c.articles for s in a.extra.get("sections", [])} - {c.section})) else {}),
        **({"watch_hits": c.watch_hits} if c.watch_hits else {}),
        "lead": lead,
        **({"teaser": teaser} if teaser else {}),
        "sources": sources,
        **({"more_sources": len(c.articles) - max_sources} if len(c.articles) > max_sources else {}),
    }


def _dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))


def build(brief_key: str, now: datetime, local_date: str, since: datetime, selected: dict[str, list[Cluster]],
          labels: dict[str, str], statuses: list[InputStatus], dropped: dict, counts: dict,
          metrics: list[dict], embed_backend: str, max_bytes: int) -> dict:
    # Progressively tighter limits until the JSON fits the budget. Sources and lead text shrink
    # first; the number of stories per section is cut only as a last resort.
    for max_sources, lead_chars, keep_frac in ((10, 1000, 1.0), (8, 800, 1.0), (6, 600, 1.0), (5, 500, 1.0),
                                               (4, 400, 1.0), (3, 300, 1.0), (3, 250, 0.75), (2, 200, 0.5)):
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
                      "inputs_skipped": [s.id for s in statuses if (s.error or "").startswith("skipped")],
                      "limits": {"sources_per_story": max_sources, "lead_chars": lead_chars, "stories_kept": keep_frac}},
        }
        if len(_dumps(doc).encode()) <= max_bytes:
            break
    return doc


def write(doc: dict, out_dir: Path) -> Path:
    d = out_dir / doc["brief"]
    d.mkdir(parents=True, exist_ok=True)
    text = _dumps(doc)
    (d / f"{doc['date']}.json").write_text(text)
    # A run where every input failed must not replace the last good file, which the Claude task
    # can still use while it is less than a day old.
    if doc.get("health") != "failed":
        (d / "latest.json").write_text(text)
    return d / "latest.json"


def age_hours(out_dir: Path, brief: str, now: datetime) -> float | None:
    """Hours since the brief's latest.json was collected, None if there is no readable file."""
    try:
        doc = json.loads((out_dir / brief / "latest.json").read_text())
        return (now - parse_date(doc["generated_at"])).total_seconds() / 3600
    except (OSError, ValueError, KeyError, TypeError):
        return None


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
