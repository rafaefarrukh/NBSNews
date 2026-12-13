"""Domain quality scores.

Base: Lin et al. (2023) aggregate ratings, PNAS Nexus 2(9) pgad286, doi:10.1093/pnasnexus/pgad286,
data from github.com/hauselin/domain-quality-ratings (CC BY 4.0), 11,520 domains scored 0..1 (pc1).
Overrides from config/sources.yaml win: `quality:` sets a score, `allow:` sets a floor.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .config import ROOT, SourcePolicy


class Quality:
    def __init__(self, policy: SourcePolicy, csv_path: Path | str = ROOT / "data/domain_pc1.csv"):
        self.policy = policy
        self.base: dict[str, float] = {}
        with open(csv_path, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    self.base[row["domain"].lower()] = float(row["pc1"])
                except (KeyError, ValueError):
                    continue

    def score(self, domain: str) -> float | None:
        if domain.startswith("outlet:"):
            return None
        d = domain.lower()
        if d in self.policy.quality:
            return self.policy.quality[d]
        q = self.base.get(d)
        if q is None:
            owner = self.policy.owner(d)
            q = self.policy.quality.get(owner, self.base.get(owner))
        floor = self.policy.allow.get(d) or self.policy.allow.get(self.policy.owner(d))
        if floor is not None:
            q = max(q or 0.0, floor)
        return q

    def is_primary(self, domain: str) -> bool:
        d = domain.lower()
        return d in self.policy.primary or self.policy.owner(d) in self.policy.primary
