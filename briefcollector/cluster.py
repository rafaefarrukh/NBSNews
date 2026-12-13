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

Guards against topic-level merges (many different OpenAI stories, several ETF-flow reports):
* Conflicting figures: two headlines that both state amounts or percentages, none of which
  match ("$571M inflow" vs "$197.2M outflow"), are never linked.
* Lexical guard: an embedding link with almost no shared rare words and no shared anchor is
  demoted. Static embeddings of short headlines score "same companies" as near-duplicates.
* Entity links need a shared anchor: a figure or a name that is rare in this run, so frequent
  topic names (OpenAI, Bitcoin, WhatsApp) alone cannot join two articles.
* Coherence pruning removes members that are not similar to the rest of their cluster.

Clustering: average-linkage agglomerative on 1 - S, straggler attachment, pruning, then a
cluster-level merge pass for the same event split by different wording ("prices reduced" vs
"petrol down Rs2"), and a time guard that splits members more than max_gap_hours apart.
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
# Money: "$1.2 billion", "$1.2bn", "Rs268.1bn", "Rs 11.70 lakh", "₹11.70 Lakh", "$571M", "USD 3 million"
_AMT = re.compile(r"(?:(?<![A-Za-z])(?:rs\.?|pkr|inr|usd|us\$|\$|€|£|₹)\s?)(\d+(?:,\d{3})*(?:\.\d+)?)"
                  r"(?:\s?(trillion|tn|billion|bn|b|million|mn|m|crore|cr|lakh|k)\b)?", re.I)
_AMT_WORD = re.compile(r"\b(\d+(?:\.\d+)?)\s?(trillion|billion|million|crore|lakh|bn|mn)\b", re.I)
_MULT = {"k": 1e3, "lakh": 1e5, "m": 1e6, "mn": 1e6, "million": 1e6, "cr": 1e7, "crore": 1e7,
         "b": 1e9, "bn": 1e9, "billion": 1e9, "tn": 1e12, "trillion": 1e12}


def figures(text: str) -> set[float]:
    """Money amounts and percentages in a headline, as comparable numbers (percent as -value
    so a 9% never matches a $9)."""
    out: set[float] = set()
    for num, unit in _AMT.findall(text):
        out.add(float(num.replace(",", "")) * _MULT.get(unit.lower(), 1.0))
    for num, unit in _AMT_WORD.findall(text):
        out.add(float(num) * _MULT[unit.lower()])
    for num in _NUM_PCT.findall(text):
        out.add(-float(num))
    return out


def _same_figure(a: float, b: float, tol: float = 0.03) -> bool:
    return (a < 0) == (b < 0) and abs(a - b) <= tol * max(abs(a), abs(b), 1e-9)


def figures_conflict(f1: set[float], f2: set[float]) -> bool:
    """Both state figures and none of them agree: different events (or different days)."""
    return bool(f1) and bool(f2) and not any(_same_figure(a, b) for a in f1 for b in f2)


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
    ents |= {f"amt:{v:.3g}" for v in figures(text) if v >= 0}
    for w in _CAPWORD.findall(text):
        lw = w.lower()
        if lw not in _STOP_CAPS:
            ents.add(aliases.get(lw, lw))
    return ents


def _is_figure(e: str) -> bool:
    return e.startswith(("amt:", "CVE-")) or e.endswith(("%", "bp")) or e.isdigit()


def entity_similarity(sets: list[set[str]], max_df_frac: float = 0.15,
                      anchor_df_frac: float = 0.03) -> dict[tuple[int, int], float]:
    """IDF-weighted Dice overlap for pairs sharing >= 2 entities, at least one of them an anchor:
    a figure, or a name rare in this run (df <= max(6, anchor_df_frac * n)). Names that are
    frequent in the run (OpenAI, Bitcoin, WhatsApp) describe a topic, not an event.
    Uses an inverted index over rare entities, so cost scales with real overlaps, not n^2."""
    n = len(sets)
    df = Counter(e for s in sets for e in s)
    anchor_cap = max(6, int(anchor_df_frac * n))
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
        if len(shared) < 2 or not any(_is_figure(e) or df[e] <= anchor_cap for e in shared):
            continue
        w = sum(idf[e] for e in shared)
        out[(i, j)] = 2 * w / (mass[i] + mass[j]) if mass[i] + mass[j] else 0.0
    return out


def lexical_similarity(texts: list[str]) -> np.ndarray:
    """TF-IDF cosine on words, fitted on this run, so shared rare words count and topic words do not."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    try:
        V = TfidfVectorizer(sublinear_tf=True, stop_words="english", token_pattern=r"(?u)\b\w\w+\b").fit_transform(texts)
    except ValueError:
        return np.zeros((len(texts), len(texts)), dtype=np.float32)
    return (V @ V.T).toarray().astype(np.float32)


def _combined(X: np.ndarray, ent: dict, t_emb: float, t_ent: float, L: np.ndarray | None = None,
              figs: list[set[float]] | None = None, lex_min: float = 0.05) -> np.ndarray:
    S = np.clip(X @ X.T, -1.0, 1.0)
    if L is not None:
        # an embedding link with (almost) no shared rare words is a topic match, not an event match
        weak = (S >= 0.9 * t_emb) & (L < lex_min)
        S = np.where(weak, np.minimum(S, t_emb - 0.1), S)
    for (i, j), e in ent.items():
        # map entity score onto the embedding scale: t_ent -> t_emb, 1 -> 1, below t_ent stays below t_emb
        m = t_emb + (1 - t_emb) * (e - t_ent) / (1 - t_ent) if e >= t_ent else 0.9 * t_emb * e / t_ent
        if m > S[i, j]:
            S[i, j] = S[j, i] = m
    if figs is not None:
        idx = [i for i, f in enumerate(figs) if f]
        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                i, j = idx[x], idx[y]
                if figures_conflict(figs[i], figs[j]):
                    S[i, j] = S[j, i] = 0.0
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


def _prune(groups: dict[int, list[int]], S: np.ndarray, thr: float, frac: float = 0.75) -> dict[int, list[int]]:
    """Drop members whose mean similarity to the rest of their cluster is below frac * thr
    (chaining through one bridging headline), weakest first; dropped members stand alone."""
    out: dict[int, list[int]] = {}
    nxt = max(groups) + 1 if groups else 0
    for k, members in groups.items():
        m = list(members)
        while len(m) >= 3:
            sub = S[np.ix_(m, m)]
            means = (sub.sum(axis=1) - 1.0) / (len(m) - 1)
            w = int(np.argmin(means))
            if means[w] >= frac * thr:
                break
            out[nxt] = [m.pop(w)]
            nxt += 1
        if len(m) == 2 and S[m[0], m[1]] < frac * thr:
            out[nxt] = [m.pop()]
            nxt += 1
        out[k] = m
    return out


_DATE_WORDS = _STOP_CAPS | {"today", "latest", "check", "new", "rates", "rate", "price", "prices", "update",
                            "know", "details", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept",
                            "oct", "nov", "dec"}


def _key_terms(V, members: list[int], vocab: np.ndarray, generic: np.ndarray, k: int = 6) -> set[str]:
    """The cluster's most distinctive words: summed TF-IDF, ignoring section-generic words and
    date/filler words."""
    v = np.asarray(V[members].sum(axis=0)).ravel()
    v[generic] = 0.0
    v[[i for i, w in enumerate(vocab) if w in _DATE_WORDS]] = 0.0
    top = np.argsort(-v)[:k]
    return {vocab[t] for t in top if v[t] > 0}


def _merge_same_event(groups: dict[int, list[int]], arts: list[Article], X: np.ndarray,
                      figs: list[set[float]], thr: float, max_gap_h: float,
                      generic_frac: float = 0.2, min_shared: int = 2) -> dict[int, list[int]]:
    """Join clusters of the same section that report one event in different words: their
    distinctive terms overlap (>= min_shared of each cluster's top terms, ignoring words in more
    than generic_frac of the section), their centroids are reasonably close, their figures do
    not conflict, and they overlap in time."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    if len(groups) < 2:
        return groups
    texts = [a.text_for_embedding for a in arts]
    try:
        vec = TfidfVectorizer(sublinear_tf=True, stop_words="english", token_pattern=r"(?u)\b[^\W\d_][\w]+\b")
        V = vec.fit_transform(texts)
    except ValueError:
        return groups
    vocab = vec.get_feature_names_out()
    sec_of = {i: arts[i].section for i in range(len(arts))}
    # "generic" is relative to each section: words in many of that section's articles
    by_sec: dict[str, list[int]] = defaultdict(list)
    for i, sname in sec_of.items():
        by_sec[sname].append(i)
    generic_by_sec = {}
    for sname, idx in by_sec.items():
        dfv = np.asarray((V[idx] > 0).sum(axis=0)).ravel()
        generic_by_sec[sname] = dfv > max(3, generic_frac * len(idx))

    keys = list(groups)
    info = {}
    for k in keys:
        m = groups[k]
        sname = Counter(sec_of[i] for i in m).most_common(1)[0][0]
        c = X[m].mean(axis=0)
        c = c / (np.linalg.norm(c) or 1.0)
        dates = [arts[i].published for i in m if arts[i].published]
        f = set().union(*(figs[i] for i in m))
        info[k] = (sname, c, _key_terms(V, m, vocab, generic_by_sec[sname]), f,
                   min(dates) if dates else None, max(dates) if dates else None)

    parent = {k: k for k in keys}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for x in range(len(keys)):
        for y in range(x + 1, len(keys)):
            a, b = info[keys[x]], info[keys[y]]
            if a[0] != b[0] or len(a[2] & b[2]) < min_shared or figures_conflict(a[3], b[3]):
                continue
            single = len(groups[keys[x]]) == 1 or len(groups[keys[y]]) == 1
            if float(a[1] @ b[1]) < (0.85 if single else 0.4) * thr:
                continue
            if a[4] and b[4] and ((b[4] - a[5]).total_seconds() / 3600 > max_gap_h
                                  or (a[4] - b[5]).total_seconds() / 3600 > max_gap_h):
                continue
            parent[find(keys[x])] = find(keys[y])
    out: dict[int, list[int]] = {}
    for k in keys:
        out.setdefault(find(k), []).extend(groups[k])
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
    figs = [figures(a.title) for a in arts]
    L = lexical_similarity([a.text_for_embedding for a in arts])
    S = _combined(X, ent, threshold, entity_threshold, L, figs)
    labels = _agglomerative(S, threshold)
    by_label: dict[int, list[int]] = {}
    for i, lab in enumerate(labels):
        by_label.setdefault(int(lab), []).append(i)
    by_label = _attach_stragglers(by_label, S, threshold)
    by_label = _prune(by_label, S, threshold)
    by_label = _merge_same_event(by_label, arts, X, figs, threshold, max_gap_h)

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
