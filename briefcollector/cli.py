"""Command line.

  python -m briefcollector run news security        # collect and write candidates/<brief>/latest.json
  python -m briefcollector run news --fixtures tests/fixtures --now 2026-12-13T01:30:00Z --no-enrich
  python -m briefcollector explain news             # show the concrete calls the profile expands to
  python -m briefcollector check-feeds              # fetch every feed in config/feeds.yaml once
  python -m briefcollector prune                    # delete dated candidate files older than keep_days
  python -m briefcollector replay news              # re-cluster and re-rank the last run's saved articles
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, output
from .fetch import FixtureClient, HttpClient
from .normalize import parse_date


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="briefcollector")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("briefs", nargs="+")
    r.add_argument("--fixtures", help="serve HTTP from this fixture dir (offline test)")
    r.add_argument("--now", help="ISO time to treat as now (tests)")
    r.add_argument("--max-age", type=float, default=0,
                   help="skip a brief collected less than this many hours ago (late scheduled runs)")
    r.add_argument("--no-enrich", action="store_true")
    r.add_argument("--no-model", action="store_true", help="use TF-IDF instead of model2vec")
    r.add_argument("--out", default="candidates")
    r.add_argument("--state", default="state")
    r.add_argument("--root", default=str(config.ROOT))
    e = sub.add_parser("explain")
    e.add_argument("brief")
    sub.add_parser("check-feeds")
    rp = sub.add_parser("replay")
    rp.add_argument("brief")
    rp.add_argument("--file", help="saved articles (default state/replay/<brief>.json.gz)")
    rp.add_argument("--no-model", action="store_true", help="use TF-IDF instead of model2vec")
    rp.add_argument("--out", default="/tmp/briefcollector-replay")
    rp.add_argument("--show", type=int, default=6, help="sources to print per story")
    p = sub.add_parser("prune")
    p.add_argument("--out", default="candidates")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if a.cmd == "run":
        settings = config.load(a.root)
        client = FixtureClient(a.fixtures) if a.fixtures else HttpClient()
        now = parse_date(a.now) if a.now else datetime.now(timezone.utc)
        from .runner import run_brief
        if unknown := [b for b in a.briefs if b not in settings.briefs]:
            print(f"unknown briefs {unknown}; profile has {list(settings.briefs)}", file=sys.stderr)
            return 2
        failed = False
        for b in a.briefs:
            age = output.age_hours(Path(a.out), b, now)
            if age is not None and age < a.max_age:
                md = f"## {b} brief: skipped, collected {age:.1f} hours ago\n"
            else:
                try:
                    doc, md = run_brief(settings, b, client, now, Path(a.state), Path(a.out),
                                        do_enrich=not (a.no_enrich or a.fixtures), use_model=not a.no_model)
                    failed |= doc["stats"]["inputs_ok"] == 0
                except Exception as ex:  # one broken brief must not cost the others
                    logging.getLogger(__name__).exception("%s brief failed", b)
                    md, failed = f"## {b} brief: failed, {type(ex).__name__}: {ex}\n", True
            print(md)
            output.to_step_summary(md)
        return 1 if failed else 0

    if a.cmd == "explain":
        from .runner import expand
        settings = config.load()
        for skey, sec in settings.briefs[a.brief].sections.items():
            print(f"[{skey}] {sec.label}  (min_independent={sec.min_independent}, max={sec.max_clusters})")
            for spec in sec.inputs:
                for iid, typ, params in expand(skey, spec):
                    detail = settings.feeds[params["feed"]].url if typ == "rss" else params.get("query", "")
                    print(f"  {iid:28s} {detail}")
        return 0

    if a.cmd == "check-feeds":
        settings = config.load()
        client = HttpClient(retries=1)
        from .adapters.rss import parse_feed
        bad = 0
        for fid, f in settings.feeds.items():
            try:
                arts = parse_feed(client.get_bytes(f.url), f.label, fid, "")
                newest = max((x.published for x in arts if x.published), default=None)
                print(f"ok   {fid:24s} {len(arts):3d} items, newest {newest}")
            except Exception as ex:
                bad += 1
                print(f"FAIL {fid:24s} {ex}")
        return 1 if bad else 0

    if a.cmd == "replay":
        from . import replay
        from .rank import select
        from .runner import cluster_and_score
        settings = config.load()
        brief = settings.briefs[a.brief]
        now, arts = replay.load(Path(a.file or f"state/replay/{a.brief}.json.gz"))
        clusters, backend = cluster_and_score(settings, a.brief, arts, now, use_model=not a.no_model)
        selected = select(clusters, brief)
        print(f"{len(arts)} articles -> {len(clusters)} clusters ({backend})")
        for k, cl in selected.items():
            print(f"\n== {brief.sections[k].label}")
            for c in cl:
                print(f"  [{c.score:.2f}] {c.rated} rated / {c.weighted:g} weighted / {len(c.articles)} articles  "
                      f"{c.articles[0].title[:90]}")
                for x in c.articles[1:a.show]:
                    print(f"        - {x.outlet[:22]:22s} {x.title[:80]}")
        return 0

    if a.cmd == "prune":
        settings = config.load()
        keep = int(settings.output.get("keep_days", 60))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=keep)).date().isoformat()
        n = 0
        for f in Path(a.out).glob("*/20??-??-??.json"):
            if f.stem < cutoff:
                f.unlink()
                n += 1
        print(f"pruned {n} files older than {cutoff}")
        return 0
    return 0
