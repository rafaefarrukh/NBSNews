"""Regression tests built from headlines in the first live run (2026-12-13)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from briefcollector import config, output, replay
from briefcollector.cluster import Embedder, cluster_articles, entities, entity_similarity, figures, figures_conflict
from briefcollector.models import Article, Cluster
from briefcollector.rank import score
from tests.test_pipeline import ROOT, art

NOW = datetime(2026, 12, 13, 1, 30, tzinfo=timezone.utc)

PAD = [  # unrelated pkmoney headlines so that word frequencies look like a real section
    "PSX gains 900 points as banks rally", "KSE-100 ends flat amid thin trading", "SBP reserves rise by $120 million",
    "Remittances climb in November", "Rupee steady against dollar in interbank", "Cement despatches fall in November",
    "Textile exports edge higher", "Auto sales slump on high financing costs", "FBR misses revenue target",
    "Pakistan current account posts surplus", "T-bill yields ease at auction", "Car financing drops again",
    "Pakistan Eurobond prices recover", "Power tariff hike approved by Nepra", "Gas prices raised for industry",
    "Tax amnesty scheme under review", "IT exports hit record", "Wheat support price debated",
    "Sukuk auction draws strong bids", "PIA privatisation bids opened",
]


def _cluster(titles, section="pkmoney", pad=PAD):
    arts = [art(t, f"https://example{i}.com/a", section=section) for i, t in enumerate(list(titles) + pad)]
    cl = cluster_articles(arts, Embedder("tfidf"), 0.32, [section])
    return [sorted(a.title for a in c.articles if a.title in titles) for c in cl if any(a.title in titles for a in c.articles)]


def test_figures_parse_money_and_percent():
    assert figures("IMF clears $1.2 billion for Pakistan") == figures("IMF approves $1.2bn disbursement") == {1.2e9}
    assert figures("CDWP clears Rs268.1bn") and not figures_conflict(figures("CDWP clears Rs268.1bn"), figures("CDWP clears Rs268b"))
    assert figures("Ahmedabad man loses Rs 11.70 lakh") == {1.17e6}
    assert figures("SBP cuts rate to 9%") == {-9.0}


def test_conflicting_figures_split_etf_flow_reports():
    titles = ["Bitcoin ETFs snap six-week outflow streak with $571 million weekly inflow, despite Friday losses",
              "US Spot Ethereum ETFs See $3 Million in Net Outflows",
              "US Spot Bitcoin ETFs Record $197.2M Outflows on Friday",
              "Bitcoin ETFs recorded $571 million in weekly inflows"]
    groups = _cluster(titles, "crypto", pad=[])
    assert sorted(titles[i] for i in (0, 3)) in groups
    assert [titles[1]] in groups and [titles[2]] in groups


def test_frequent_company_names_are_not_an_entity_anchor():
    titles = ["Ex-OpenAI and Anthropic safety insiders turn to lawmakers to rein in former employers",
              "OpenAI launches new model amid growing calls to slow AI race",
              "Former Anthropic researcher says Claude's share of the company's AI R&D hit 26%",
              "Math war erupts as OpenAI undercuts Anthropic proof claims"]
    # many OpenAI/Anthropic stories in a run make those names a topic, not an event
    filler = [f"OpenAI and Anthropic story number {i} about {w}" for i, w in
              enumerate("chips hiring pricing lawsuit devices robots agents memory ads cloud".split())]
    sets = [entities(t, {}) for t in titles + filler]
    sim = entity_similarity(sets)
    assert not any(i < 4 and j < 4 for i, j in sim)
    groups = _cluster(titles, "ai", pad=filler)
    assert all(len(g) == 1 for g in groups)


def test_same_event_in_different_words_is_merged():
    a = ["Petrol and Diesel Prices Reduced Across Pakistan", "Pakistan cuts petrol and diesel prices",
         "Pakistan reduces petrol and diesel prices until December 14, 2026"]
    b = ["Govt lowers petrol rate by Rs2 per litre, diesel price by Rs4 per litre",
         "Diesel gets Rs4 cut, petrol cheaper by Rs2 per litre"]
    gold = ["Gold price gains Rs6,400 per tola in Pakistan", "Gold rate in Pakistan today, Saturday 12 December: Rs395,536 per tola"]
    groups = _cluster(a + b + gold)
    assert sorted(a + b) in groups
    assert not any(set(g) & set(gold) and set(g) & set(a) for g in groups)


def _scored(domains_quality, settings):
    arts = []
    for i, (d, q) in enumerate(domains_quality):
        x = art(f"Story text variant {i} about the same event", f"https://{d}/s{i}", summary=f"Unique summary {i} " * 3)
        x.quality = q
        arts.append(x)
    return score(Cluster("c", "pkmoney", arts), settings.sources, NOW)


def test_aggregators_and_unrated_outlets_weigh_less():
    settings = config.load(ROOT)
    c = _scored([("dawn.com", 0.83), ("digg.com", 0.84), ("tradingview.com", None), ("investify.pk", None),
                 ("247news.com.pk", None)], settings)
    assert c.rated == 1                      # Dawn
    assert c.weighted == 2.0                 # Dawn + 0.5 * two unrated; aggregators 0
    assert c.independent == 3
    d = output.cluster_dict(c, 10, 300)
    assert d["rated_sources"] == 1 and sum(1 for s in d["sources"] if s.get("aggregator")) == 2


def test_security_news_keeps_security_only():
    from briefcollector.filters import apply
    from briefcollector.quality import Quality
    settings = config.load(ROOT)
    brief = settings.briefs["security"]
    titles = {"Deloitte hacked, payroll records exposed in breach": True,
              "Standard Chartered PLC (STAN.L) Stock Price, News, Quote & History": False,
              "WhatsApp adds a new media quality option that goes beyond HD": False,
              "Ahmedabad Man Loses Rs 11.70 Lakh After Opening Fake Pension Card APK Sent On WhatsApp": False,
              "Ahmedabad Pension APK Scam: Fake WhatsApp File Leads to ₹11.70 Lakh Cyber Fraud Against 73-Year-Old": False,
              "WhatsApp Is Launching a Scam Alert Tool. Here's How It Works": True}
    arts = [art(t, f"https://www.wired.com/{i}", section="news") for i, t in enumerate(titles)]
    kept, _ = apply(arts, brief, settings.sources, Quality(settings.sources), NOW - timedelta(hours=30), NOW)
    assert {a.title for a in kept} == {t for t, keep in titles.items() if keep}


def test_budget_shrinks_sources_before_dropping_stories():
    settings = config.load(ROOT)
    clusters = []
    for k in range(40):
        arts = [art(f"Story {k} source {i} " + "word " * 12, f"https://site{i}.com/{k}", summary="x" * 900) for i in range(10)]
        for a in arts:
            a.quality = 0.8
        clusters.append(score(Cluster(f"c{k}", "pkmoney", arts), settings.sources, NOW))
    selected = {"pkmoney": clusters}
    doc = output.build("news", NOW, "2026-12-13", NOW, selected, {"pkmoney": "PK"}, [], {}, {}, [], "tfidf", 80000)
    assert len(doc["sections"]["pkmoney"]["clusters"]) == 40
    assert doc["stats"]["limits"]["sources_per_story"] < 10
    assert len(output._dumps(doc).encode()) <= 80000


def test_replay_roundtrip(tmp_path):
    a = art("SBP cuts rate to 9%", "https://www.dawn.com/news/1", summary="Policy rate cut.", via="rss:dawn", input_type="rss")
    a.quality, a.extra = 0.83, {"vias": ["rss:dawn"], "sections": ["pkmoney"]}
    replay.save([a], "news", NOW, tmp_path)
    now, arts = replay.load(tmp_path / "replay" / "news.json.gz")
    assert now == NOW and arts[0].title == a.title and arts[0].quality == 0.83 and arts[0].published == a.published


def test_throttled_host_cools_down_once_then_fails_fast(monkeypatch):
    from briefcollector import fetch

    class R:
        status_code, headers = 503, {}

    calls, sleeps = [], []
    c = fetch.HttpClient(retries=2)
    monkeypatch.setattr(c.s, "get", lambda *a, **k: calls.append(1) or R())
    monkeypatch.setattr(fetch.time, "sleep", lambda s: sleeps.append(s))
    for _ in range(6):
        with pytest.raises(fetch.FetchError):
            c.get("https://news.google.com/rss/search?q=x")
    assert sleeps.count(fetch.COOLDOWN_SECONDS) == 1
    n = len(calls)
    with pytest.raises(fetch.FetchError):
        c.get("https://news.google.com/rss/search?q=y")
    assert len(calls) == n          # no request once the host is given up on
