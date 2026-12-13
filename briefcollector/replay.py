"""Saves each run's de-duplicated articles so clustering and ranking can be re-run offline.

state/replay/<brief>.json.gz is overwritten every run; git history keeps earlier days
(`git show <commit>:state/replay/news.json.gz > day.json.gz`). Replay with:

  python -m briefcollector replay news                       # latest saved run
  python -m briefcollector replay news --file day.json.gz --no-model
"""
from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path

from .models import Article
from .normalize import parse_date

FIELDS = ("title", "url", "domain", "outlet", "section", "via", "input_type", "broad", "country",
          "language", "quality", "primary", "google_url")


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="minutes").replace("+00:00", "Z") if d else None


def save(arts: list[Article], brief: str, now: datetime, state_dir: Path) -> Path:
    d = Path(state_dir) / "replay"
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for a in arts:
        r = {k: getattr(a, k) for k in FIELDS}
        r["published"] = _iso(a.published)
        r["summary"] = a.summary[:400]
        r["extra"] = {k: v for k, v in a.extra.items() if isinstance(v, (str, int, float, bool, list, type(None)))}
        rows.append(r)
    p = d / f"{brief}.json.gz"
    payload = json.dumps({"brief": brief, "now": _iso(now), "articles": rows}, ensure_ascii=False,
                         separators=(",", ":")).encode()
    # mtime=0 keeps the gzip bytes stable for identical content
    with open(p, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
        gz.write(payload)
    return p


def load(path: Path) -> tuple[datetime, list[Article]]:
    data = json.loads(gzip.decompress(Path(path).read_bytes()))
    arts = []
    for r in data["articles"]:
        a = Article(**{k: r.get(k) for k in FIELDS if k in r}, published=parse_date(r["published"]) if r.get("published") else None,
                    summary=r.get("summary", ""), extra=r.get("extra") or {})
        arts.append(a)
    return parse_date(data["now"]), arts
