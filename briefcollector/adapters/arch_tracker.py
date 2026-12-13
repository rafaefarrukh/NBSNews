"""Arch Linux security tracker (security.archlinux.org/issues/all.json).

The JSON has no dates, so "new" means "AVG id not seen on a previous run". State lives in
state/arch_seen.json, committed by the workflow. The first run only seeds the state.
"""
from __future__ import annotations

import json

from ..models import Article

URL = "https://security.archlinux.org/issues/all.json"
SEVERITY_ORDER = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1, "Unknown": 0}


def select(data: list[dict], seen: set[str], watch: set[str], min_severity: str) -> list[dict]:
    floor = SEVERITY_ORDER.get(min_severity, 0)
    out = []
    for g in data:
        name = g.get("name")
        if not name or name in seen:
            continue
        pkgs = set(g.get("packages") or [])
        watched = bool(watch & pkgs)
        if watched or SEVERITY_ORDER.get(g.get("severity", "Unknown"), 0) >= floor > 0:
            out.append({**g, "_watched": watched})
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    """params = {"watch": [pkg, ...], "min_severity": "High"}"""
    state_file = ctx.state_dir / "arch_seen.json"
    data = client.get_json(URL)
    names = {g["name"] for g in data if g.get("name")}
    if not state_file.exists():
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(sorted(names)))
        return []
    seen = set(json.loads(state_file.read_text()))
    picked = select(data, seen, set(params.get("watch") or []), params.get("min_severity", "High"))
    state_file.write_text(json.dumps(sorted(seen | names)))
    out = []
    for g in picked:
        pk = ", ".join(g.get("packages") or [])
        out.append(Article(
            title=f"{g['name']}: {pk} ({g.get('severity', 'Unknown')}, {g.get('type', 'unknown')})",
            url=f"https://security.archlinux.org/{g['name']}", domain="archlinux.org",
            outlet="Arch Linux security tracker", published=ctx.now,
            summary=f"Affected {g.get('affected')}; fixed {g.get('fixed') or 'not yet'}; status {g.get('status')}; "
                    f"issues {', '.join((g.get('issues') or [])[:6])}",
            section=ctx.section, via=ctx.input_id, input_type="arch_tracker", primary=True,
            extra={"packages": g.get("packages"), "affected": g.get("affected"), "fixed": g.get("fixed"),
                   "severity": g.get("severity"), "status": g.get("status"), "issues": g.get("issues"),
                   "watched": g["_watched"]}))
    return out
