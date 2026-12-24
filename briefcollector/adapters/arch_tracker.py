"""Arch Linux security tracker (security.archlinux.org/issues/all.json).

The JSON has no dates, so "new" means "AVG id first seen less than NEW_HOURS ago". It is not just "not
seen by an earlier run", because then a second run on the same day would drop the ids that the first
one found. State lives in state/arch_seen.json (all ids) and state/arch_new.json (when recent ids were
first seen), committed by the workflow. The first run only seeds the state.
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..models import Article
from ..normalize import parse_date

URL = "https://security.archlinux.org/issues/all.json"
NEW_HOURS = 20      # under 24, so the next morning's run does not list an id again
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
    new_file = ctx.state_dir / "arch_new.json"
    first_seen = json.loads(new_file.read_text()) if new_file.exists() else {}
    first_seen = {n: t for n, t in first_seen.items() if ctx.now - parse_date(t) < timedelta(hours=NEW_HOURS)}
    first_seen |= {n: ctx.now.isoformat() for n in sorted(names - seen)}
    picked = select(data, seen - set(first_seen), set(params.get("watch") or []), params.get("min_severity", "High"))
    state_file.write_text(json.dumps(sorted(seen | names)))
    new_file.write_text(json.dumps(first_seen))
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
