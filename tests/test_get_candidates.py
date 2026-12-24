"""claude/get_candidates.py against a fake GitHub with a fake clock."""
from __future__ import annotations

import importlib.util
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "get_candidates", Path(__file__).resolve().parent.parent / "claude/get_candidates.py")
FRIDAY_8AM = datetime(2026, 12, 25, 3, 8, tzinfo=timezone.utc)   # 08:08 in Lahore


class GitHub:
    """Answers the calls the script makes. A started run finishes after `run_minutes`."""

    def __init__(self, ages: dict[str, float], run_minutes=7.0, run_ok=True, refuse=None, start=FRIDAY_8AM):
        self.t = start
        self.files = {b: start - timedelta(hours=h) for b, h in ages.items()}
        self.run_minutes, self.run_ok, self.refuse = run_minutes, run_ok, refuse
        self.runs: list[dict] = []
        self.started: list[str] = []

    def add_run(self, event, briefs, minutes_ago=0.0):
        self.runs.insert(0, {"event": event, "briefs": briefs, "created": self.t - timedelta(minutes=minutes_ago)})

    def _finish_runs(self):
        for r in self.runs:
            done = r["created"] + timedelta(minutes=self.run_minutes)
            r["status"] = "completed" if self.t >= done else "in_progress"
            if r["status"] == "completed" and self.run_ok:
                for b in r["briefs"]:
                    self.files[b] = max(self.files.get(b, r["created"]), r["created"])

    def __call__(self, *args):
        self._finish_runs()
        url = next(a for a in args if a.startswith("repos/"))
        if self.refuse and "/actions/" in url:
            raise RuntimeError(self.refuse)
        if m := re.search(r"contents/candidates/(\w+)/latest\.json", url):
            if m[1] not in self.files:
                raise RuntimeError("HTTP 404")
            return json.dumps({"generated_at": self.files[m[1]].isoformat(timespec="minutes").replace("+00:00", "Z"),
                               "health": "ok"})
        if url.endswith("/dispatches"):
            briefs = next(a for a in args if a.startswith("inputs[briefs]=")).split("=", 1)[1]
            self.started.append(briefs)
            self.add_run("workflow_dispatch", briefs.split())
            return ""
        return json.dumps({"workflow_runs": [
            {"event": r["event"], "status": r["status"], "html_url": "https://github.com/run",
             "created_at": r["created"].strftime("%Y-%m-%dT%H:%M:%SZ")} for r in self.runs]})


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    mod = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(mod)

    def _run(github, *args):
        monkeypatch.setattr(mod, "gh", github)
        monkeypatch.setattr(mod, "curl", lambda url: "")
        monkeypatch.setattr(mod, "now", lambda: github.t)
        monkeypatch.setattr(mod, "sleep", lambda s: setattr(github, "t", github.t + timedelta(seconds=s)))
        assert mod.main([*args, "--out", str(tmp_path)]) == 0
        return capsys.readouterr().out
    return _run


def test_recent_files_are_used_without_starting_the_collector(run, tmp_path):
    g = GitHub({"news": 1.5, "security": 1.5})
    out = run(g)
    assert "news: FRESH" in out and "security: FRESH" in out and "research" not in out
    assert g.started == [] and (tmp_path / "news.json").exists()


def test_old_files_start_the_collector_once_and_wait_for_it(run):
    g = GitHub({"news": 19.3, "security": 1})
    out = run(g)
    assert g.started == ["news"]                       # security was recent enough
    assert "news: FRESH. Collected Fri 25 Dec, 08:08 AM Lahore time" in out


def test_a_run_already_going_is_waited_for_not_repeated(run):
    g = GitHub({"news": 19, "security": 19})
    g.add_run("schedule", ["news", "security"], minutes_ago=3)   # a late scheduled run
    out = run(g)
    assert g.started == [] and "news: FRESH" in out


def test_no_github_access_uses_a_file_no_earlier_brief_used(run):
    g = GitHub({"news": 19.3, "security": 24}, refuse="HTTP 403: not enabled for this session")
    out = run(g)
    assert "news: RECENT. Collected Thu 24 Dec, 12:50 PM Lahore time" in out
    assert "security: NONE" in out                     # 24 h old: yesterday's brief already had it
    assert "could not be started: HTTP 403" in out


def test_failed_runs_are_retried_once(run):
    g = GitHub({"news": 19, "security": 30}, run_minutes=2, run_ok=False)
    out = run(g)
    assert g.started == ["news security"] * 2
    assert "news: RECENT" in out and "security: NONE" in out and "ran 2 times without a new file" in out


def test_long_run_hands_back_control_and_continues_on_the_next_call(run):
    g = GitHub({"news": 19, "security": 19}, run_minutes=12)
    assert run(g).startswith("RUN AGAIN")
    out = run(g)
    assert g.started == ["news security"] and "news: FRESH" in out


def test_stuck_run_is_given_up(run):
    g = GitHub({"news": 19, "security": 19}, run_minutes=600)
    outs = [run(g) for _ in range(3)]
    assert outs[0].startswith("RUN AGAIN") and "stuck" in outs[2] and "news: RECENT" in outs[2]
    assert len(g.started) == 1


def test_sunday_adds_research_and_missing_file_is_none(run):
    sunday = GitHub({"news": 1, "security": 1, "research": 13}, start=FRIDAY_8AM + timedelta(days=2))
    assert "research: FRESH" in run(sunday) and sunday.started == []
    none = GitHub({}, refuse="HTTP 403")
    assert "news: NONE. No file could be downloaded." in run(none)
