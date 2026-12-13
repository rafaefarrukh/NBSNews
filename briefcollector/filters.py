"""Filtering: window, block list, exclusions, section keywords for broad feeds, quality floor.
Every drop is counted by reason so the run report shows what was removed and why."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from .config import Brief, SourcePolicy
from .models import Article
from .quality import Quality


def apply(arts: list[Article], brief: Brief, policy: SourcePolicy, quality: Quality,
          since: datetime, now: datetime) -> tuple[list[Article], Counter]:
    dropped: Counter = Counter()
    keep = []
    future_slack = now + timedelta(hours=2)
    for a in arts:
        sec = brief.sections[a.section]
        if a.published is None and not sec.allow_undated:
            dropped["undated"] += 1
            continue
        if a.published is not None and not (since <= a.published <= future_slack):
            dropped["outside_window"] += 1
            continue
        if policy.is_blocked(a.domain):
            dropped["blocked_source"] += 1
            continue
        text = f"{a.title} {a.summary}"
        if any(p.search(text) for p in brief.exclude) or any(p.search(text) for p in sec.exclude):
            dropped["excluded_topic"] += 1
            continue
        if a.broad and sec.include_any and not any(p.search(text) for p in sec.include_any):
            dropped["off_section"] += 1
            continue
        # GDELT matches full article text, so a title can be off-topic for the query's section.
        # Keep it if it fits this section's keywords, else move it to the first section it fits.
        if a.input_type == "gdelt" and sec.include_any and not any(p.search(text) for p in sec.include_any):
            home = next((k for k, s2 in brief.sections.items()
                         if s2.include_any and any(p.search(text) for p in s2.include_any)), None)
            if home is None:
                dropped["off_section"] += 1
                continue
            a.section, sec = home, brief.sections[home]
        if sec.require_any and not any(p.search(text) for p in sec.require_any):
            dropped["off_section"] += 1
            continue
        a.quality = quality.score(a.domain)
        a.primary = a.primary or quality.is_primary(a.domain)
        if a.quality is not None and a.quality < brief.min_quality and not a.primary:
            dropped["low_quality"] += 1
            continue
        keep.append(a)
    return keep, dropped
