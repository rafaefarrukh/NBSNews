"""Group articles about the same event.

Two similarity signals, combined as S = max(embedding cosine, mapped entity similarity):

1. Embeddings: model2vec static embeddings (numpy only, fast on CPU; default
   minishlab/potion-base-8M). Falls back to TF-IDF on word 1-2 grams when the model cannot be
   loaded. Each backend has its own threshold (profile.yaml -> embedding.threshold).
2. Entities: rare capitalised names, acronyms and normalised numbers ("9%", "100bp",
   CVE ids) shared by two articles, IDF-weighted Dice overlap. This catches paraphrased
   headlines ("SBP cuts rate to 9pc" / "Pakistan central bank lowers rate to 9%") that
   embeddings of short titles miss, and it does not depend on the embedding backend.
   Entity similarity is mapped onto the embedding scale so that entity_threshold lands
   exactly on the embedding threshold.

Clustering: average-linkage agglomerative on 1 - S, then a time guard splits members more
than max_gap_hours apart.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter, defaultdict

import numpy as np

from .models import Article, Cluster

log = logging.getLogger(__name__)


class Embedder:
    def __init__(self, backend: str = "model2vec", model: str = "minishlab/potion-base-8M"):
        self.backend = "tfidf"
        self._m2v = None
        if backend == "model2vec":
            try:
                from model2vec import StaticModel
                self._m2v = StaticModel.from_pretrained(model)
                self.backend = "model2vec"
            except Exception as e:  # offline, blocked, or package missing
                log.warning("model2vec unavailable (%s); falling back to TF-IDF", str(e)[:120])

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._m2v is not None:
            X = np.asarray(self._m2v.encode(texts), dtype=np.float32)
        else:
            from sklearn.feature_extraction.text import TfidfVectorizer
            try:
                X = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1,
                                    stop_words="english").fit_transform(texts).toarray().astype(np.float32)
            except ValueError:  # empty vocabulary (e.g. one stop-word-only title)
                X = np.zeros((len(texts), 1), dtype=np.float32)
        norms = np.linalg.norm(X, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return X / norms


# ---------------------------------------------------------------- entity signal
_STOP_CAPS = set("""a an the and or but of in on at to for from by with as is are was were be been it its this that these those
he she they we you i his her their our new says said after before over under into about amid as why how what when who where which
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october
november december today yesterday week month year live update updates breaking exclusive analysis opinion video watch report
reports latest more news""".split())
_NUM_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|pc\b|per\s?cent\b|percent\b)", re.I)
_NUM_BP = re.compile(r"(\d+)\s*(?:bps?\b|basis\s+points?\b)", re.I)
_NUM_BIG = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{4,})\b")
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)
_CAPWORD = re.compile(r"\b([A-Z][a-zA-Z\-]{2,}|[A-Z]{2,6}\d*)\b")


def entities(text: str, aliases: dict[str, str]) -> set[str]:
    ents: set[str] = set()
    low = text.lower()
    for phrase, target in aliases.items():
        if phrase in low:
            ents.add(target)
            # drop the phrase so its words ("State", "Bank") do not dilute the set
            text = re.sub(re.escape(phrase), " ", text, flags=re.I)
    ents |= {f"{float(m):g}%" for m in _NUM_PCT.findall(text)}
    ents |= {f"{int(m)}bp" for m in _NUM_BP.findall(text)}
    ents |= {m.replace(",", "") for m in _NUM_BIG.findall(text) if not (len(m) == 4 and m.startswith(("19", "20")))}
    ents |= {m.upper() for m in _CVE.findall(text)}
    for w in _CAPWORD.findall(text):
        lw = w.lower()
        if lw not in _STOP_CAPS:
            ents.add(aliases.get(lw, lw))
    return ents


def entity_similarity(sets: list[set[str]], max_df_frac: float = 0.15) -> dict[tuple[int, int], float]:
    """IDF-weighted Dice overlap for pairs sharing >= 2 entities, at least one of them rare.
    Uses an inverted index over rare entities, so cost scales with real overlaps, not n^2."""
    n = len(sets)
    df = Counter(e for s in sets for e in s)
    idf = {e: math.log((n + 1) / (c + 1)) + 1.0 for e, c in df.items()}
    rare_cap = max(12, int(max_df_frac * n))  # a big story makes its own entities frequent; keep a floor
    postings: dict[str, list[int]] = defaultdict(list)
    for i, s in enumerate(sets):
        for e in s:
            if df[e] <= rare_cap:
                postings[e].append(i)
    cand: set[tuple[int, int]] = set()
    for ids in postings.values():
        if len(ids) > 200:
            continue
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                cand.add((ids[x], ids[y]))
    mass = [sum(idf[e] for e in s) for s in sets]
    out = {}
    for i, j in cand:
        shared = sets[i] & sets[j]
        if len(shared) < 2:
            continue
        w = sum(idf[e] for e in shared)
        out[(i, j)] = 2 * w / (mass[i] + mass[j]) if mass[i] + mass[j] else 0.0
    return out


def _combined(X: np.ndarray, ent: dict, t_emb: float, t_ent: float) -> np.ndarray:
    S = np.clip(X @ X.T, -1.0, 1.0)
    for (i, j), e in ent.items():
        # map entity score onto the embedding scale: t_ent -> t_emb, 1 -> 1, below t_ent stays below t_emb
        m = t_emb + (1 - t_emb) * (e - t_ent) / (1 - t_ent) if e >= t_ent else 0.9 * t_emb * e / t_ent
        if m > S[i, j]:
            S[i, j] = S[j, i] = m
    np.fill_diagonal(S, 1.0)
    return S


def _agglomerative(S: np.ndarray, threshold: float) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering
    if len(S) == 1:
        return np.zeros(1, dtype=int)
    D = np.clip(1.0 - S, 0.0, 2.0)
    model = AgglomerativeClustering(n_clusters=None, metric="precomputed", linkage="average",
                                    distance_threshold=1.0 - threshold)
    return model.fit_predict(D)


def _attach_stragglers(groups: dict[int, list[int]], S: np.ndarray, thr: float,
                       mean_frac: float = 0.8) -> dict[int, list[int]]:
    """Average linkage is conservative: a paraphrased headline can end up alone next to its story.
    Attach a singleton to a larger cluster when it is clearly similar to at least one member
    (max >= thr) and reasonably similar to the cluster as a whole (mean >= mean_frac * thr)."""
    big = {k: v for k, v in groups.items() if len(v) >= 2}
    if not big:
        return groups
    out = {k: list(v) for k, v in groups.items()}
    for k, v in groups.items():
        if len(v) != 1:
            continue
        i = v[0]
        best, best_mean = None, 0.0
        for bk, members in big.items():
            row = S[i, members]
            if row.max() >= thr and row.mean() >= mean_frac * thr and row.mean() > best_mean:
                best, best_mean = bk, float(row.mean())
        if best is not None:
            out[best].append(i)
            del out[k]
    return out


def _split_by_time(idx: list[int], arts: list[Article], max_gap_h: float) -> list[list[int]]:
    dated = sorted(idx, key=lambda i: arts[i].published.timestamp() if arts[i].published else 0)
    parts, cur = [], [dated[0]]
    for i in dated[1:]:
        a, b = arts[cur[-1]].published, arts[i].published
        if a and b and (b - a).total_seconds() / 3600 > max_gap_h:
            parts.append(cur)
            cur = []
        cur.append(i)
    parts.append(cur)
    return parts


# Section votes: inputs written for a section count more than broad or keyword-search inputs.
_VOTE = {"rss": 1.0, "guardian": 1.0, "google_news": 0.8, "gdelt": 0.5}


def _section(members: list[Article], section_order: list[str]) -> str:
    votes: Counter = Counter()
    for a in members:
        w = _VOTE.get(a.input_type, 1.0) * (0.6 if a.broad else 1.0)
        for s in a.extra.get("sections", [a.section]):
            votes[s] += w
    top = max(votes.values())
    return next((s for s in section_order if abs(votes.get(s, 0) - top) < 1e-9), members[0].section)


def cluster_articles(arts: list[Article], embedder: Embedder, threshold: float, section_order: list[str],
                     max_gap_h: float = 36.0, entity_threshold: float = 0.55,
                     aliases: dict[str, str] | None = None) -> list[Cluster]:
    if not arts:
        return []
    X = embedder.encode([a.text_for_embedding for a in arts])
    ent_sets = [entities(f"{a.title}. {a.summary[:250]}", aliases or {}) for a in arts]
    ent = entity_similarity(ent_sets) if entity_threshold < 1 else {}
    S = _combined(X, ent, threshold, entity_threshold)
    labels = _agglomerative(S, threshold)
    by_label: dict[int, list[int]] = {}
    for i, lab in enumerate(labels):
        by_label.setdefault(int(lab), []).append(i)
    by_label = _attach_stragglers(by_label, S, threshold)

    clusters = []
    for idx in by_label.values():
        for part in _split_by_time(idx, arts, max_gap_h):
            members = [arts[i] for i in part]
            section = _section(members, section_order)
            key = "|".join(sorted(a.url for a in members))
            cid = f"{section}-{hashlib.sha1(key.encode()).hexdigest()[:8]}"
            clusters.append(Cluster(cid=cid, section=section, articles=members))
    return clusters


def singletons(arts: list[Article]) -> list[Cluster]:
    """For sections where clustering is off (CVE lists, papers): one article per cluster."""
    out = []
    for a in arts:
        cid = f"{a.section}-{hashlib.sha1(a.url.encode()).hexdigest()[:8]}"
        out.append(Cluster(cid=cid, section=a.section, articles=[a]))
    return out
