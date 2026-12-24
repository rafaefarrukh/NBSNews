#!/usr/bin/env python3
"""Gets the collector's files for today's briefs, and starts the collector when they are old.

GitHub starts scheduled workflows hours late (all 12 scheduled runs of 14-24 Dec 2026 came 5 to 19
hours late) but starts a workflow_dispatch within seconds. The Claude task does run on time, so it
starts the collector itself through this script and waits for the result.

  python3 claude/get_candidates.py            # news and security, plus research on Sundays in Lahore
  python3 claude/get_candidates.py news       # only the briefs named

Prints one line per brief:
  FRESH   collected in the last few hours: use the file
  RECENT  the collector could not run now, but the last file is less than a day old, so no earlier
          brief used it: use the file and say when it was collected
  NONE    no usable file: search the web
or RUN AGAIN while the collector is still working, because one call has to end before the 10 minute
limit of Claude's shell tool. Needs Python and the gh CLI (without gh access it only downloads).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = "rafaefarrukh/NBSNews"
WORKFLOW = "collect.yml"
PKT = timezone(timedelta(hours=5))   # Pakistan has no daylight saving

# Hours. USABLE stays under 24 for the daily briefs: the task runs every 24 hours, so a younger file
# was collected after yesterday's brief and cannot repeat it.
FRESH = {"news": 4, "security": 4, "research": 72}
USABLE = {"news": 23, "security": 23, "research": 120}

WAIT_SECONDS = 480          # per call; leaves room for slow requests under the 600 s limit
POLL_SECONDS = 15
APPEAR_SECONDS = 60         # a run that was just started can take a moment to show up in the list
RUN_LIMIT_MINUTES = 20      # runs take 3 to 12 minutes; the job itself is stopped at 20
MAX_STARTS = 2              # one retry when a run fails

sleep = time.sleep


def now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def gh(*args: str) -> str:
    """`gh api <args>`. Raises RuntimeError with GitHub's own message."""
    try:
        p = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(str(e)) from e
    if p.returncode:
        raise RuntimeError(" ".join((p.stderr or p.stdout).split())[:300])
    return p.stdout


def curl(url: str) -> str:
    try:
        return subprocess.run(["curl", "-sSfL", url], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def download(brief: str, ref: str) -> dict | None:
    path = f"candidates/{brief}/latest.json"
    try:  # the API serves the newest commit; raw.githubusercontent.com can be 5 minutes behind
        text = gh(f"repos/{REPO}/contents/{path}?ref={ref}", "-H", "Accept: application/vnd.github.raw+json")
    except RuntimeError:
        text = curl(f"https://raw.githubusercontent.com/{REPO}/{ref}/{path}")
    try:
        doc = json.loads(text)
        parse_time(doc["generated_at"])
        return doc
    except (ValueError, KeyError, TypeError):
        return None


def age_hours(doc: dict) -> float:
    return (now() - parse_time(doc["generated_at"])).total_seconds() / 3600


def status(brief: str, doc: dict | None) -> str:
    if doc is None or doc.get("health") == "failed":
        return "NONE"
    age = age_hours(doc)
    return "FRESH" if age <= FRESH[brief] else "RECENT" if age <= USABLE[brief] else "NONE"


def collector_runs(ref: str) -> list[dict]:
    """Runs that have not finished, and those started by hand or by this script in the last hour."""
    runs = json.loads(gh(f"repos/{REPO}/actions/workflows/{WORKFLOW}/runs?per_page=20&branch={ref}"))["workflow_runs"]
    return [r for r in runs if r["status"] != "completed" or
            (r["event"] == "workflow_dispatch" and now() - parse_time(r["created_at"]) < timedelta(hours=1))]


def start_collector(briefs: list[str], ref: str) -> None:
    gh("-X", "POST", f"repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
       "-f", f"ref={ref}", "-f", f"inputs[briefs]={' '.join(briefs)}")


def collect(briefs: list[str], ref: str, wait: float) -> tuple[dict, str, bool]:
    """Returns the newest file per brief, a note on what went wrong, and whether a run is still going."""
    deadline = now() + timedelta(seconds=wait)
    appears_by = now()
    docs = {b: download(b, ref) for b in briefs}
    while old := [b for b in briefs if status(b, docs[b]) != "FRESH"]:
        try:
            runs = collector_runs(ref)
            active = [r for r in runs if r["status"] != "completed"]
            if active and now() - parse_time(active[-1]["created_at"]) > timedelta(minutes=RUN_LIMIT_MINUTES):
                return docs, f"The collector run is stuck: {active[-1]['html_url']}", False
            if not active and now() >= appears_by:
                # nothing is running, so whatever the last run made is on the branch by now
                docs |= {b: download(b, ref) for b in old}
                old = [b for b in briefs if status(b, docs[b]) != "FRESH"]
                if not old:
                    break
                if len(runs) >= MAX_STARTS:
                    return docs, f"The collector ran {len(runs)} times without a new file: {runs[0]['html_url']}", False
                start_collector(old, ref)
                appears_by = now() + timedelta(seconds=APPEAR_SECONDS)
        except (RuntimeError, ValueError, KeyError) as e:
            return docs, f"The collector could not be started: {e}", False
        if now() + timedelta(seconds=POLL_SECONDS) > deadline:
            return docs, "", True
        sleep(POLL_SECONDS)
    return docs, "", False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("briefs", nargs="*", help=f"any of {', '.join(FRESH)}; default: the ones due today")
    ap.add_argument("--ref", default="main", help="branch to run the collector on and read from")
    ap.add_argument("--out", type=Path, default=Path("/tmp/briefs"))
    ap.add_argument("--wait", type=float, default=WAIT_SECONDS, help="seconds before giving control back")
    a = ap.parse_args(argv)
    if unknown := set(a.briefs) - set(FRESH):
        ap.error(f"unknown brief: {', '.join(sorted(unknown))}")
    today = now().astimezone(PKT)
    briefs = a.briefs or ["news", "security"] + ["research"] * (today.weekday() == 6)

    docs, note, running = collect(briefs, a.ref, a.wait)
    if running:
        print("RUN AGAIN: the collector is still working. Repeat the same command.")
        return 0
    a.out.mkdir(parents=True, exist_ok=True)
    print(f"Today is {today:%A %Y-%m-%d} in Lahore.")
    for b in briefs:
        s, doc = status(b, docs[b]), docs[b]
        when = f"{parse_time(doc['generated_at']).astimezone(PKT):%a %d %b, %I:%M %p} Lahore time" if doc else ""
        if s == "NONE":
            print(f"{b}: NONE. " + (f"The newest file is from {when}, too old to use." if doc else "No file could be downloaded."))
            continue
        f = a.out / f"{b}.json"
        f.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
        print(f"{b}: {s}. Collected {when}. File: {f}")
    if note:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
