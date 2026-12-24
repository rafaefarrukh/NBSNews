"""Offline tests. Run: python -m pytest -q"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from briefcollector import config, metrics
from briefcollector.adapters import gdelt, google_news
from briefcollector.cluster import entities, entity_similarity
from briefcollector.dedup import dedup_urls, syndication_groups
from briefcollector.fetch import FixtureClient
from briefcollector.models import Article
from briefcollector.normalize import canonical_url, parse_date, registrable_domain
from briefcollector.quality import Quality
from briefcollector.runner import run_brief

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests/fixtures"
NOW = datetime(2026, 12, 13, 1, 30, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def settings():
    return config.load(ROOT)


def art(title, url, summary="", **kw):
    return Article(title=title, url=canonical_url(url), domain=registrable_domain(url), outlet=kw.pop("outlet", ""),
                   published=kw.pop("published", NOW), summary=summary, section=kw.pop("section", "pkmoney"), **kw)


# ------------------------------------------------------------------ normalisation
def test_canonical_url_strips_tracking_and_amp():
    u = canonical_url("http://WWW.Dawn.com/news/1/x/amp?utm_source=rss&id=5#top")
    assert u == "https://www.dawn.com/news/1/x?id=5"


def test_google_links_keep_token_drop_params():
    assert canonical_url("https://news.google.com/rss/articles/CBMiABC?oc=5") == "https://news.google.com/rss/articles/CBMiABC"


def test_registrable_domain_handles_multi_part_suffix():
    assert registrable_domain("https://profit.pakistantoday.com.pk/2026/x") == "pakistantoday.com.pk"
    assert registrable_domain("https://www.bbc.co.uk/news") == "bbc.co.uk"


@pytest.mark.parametrize("raw", ["20261212T060000Z", "2026-12-12T06:00:00Z", "Sat, 12 Dec 2026 06:00:00 GMT",
                                 "Sat, 12 Dec 2026 11:00:00 +0500"])
def test_parse_date_formats(raw):
    assert parse_date(raw) == datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ adapters
def test_google_news_uses_source_element_and_related_items():
    domains: dict = {}
    arts = google_news.parse((FIX / "gnews_pkmoney.xml").read_bytes(), "gnews:t", "pkmoney", domains)
    reuters = next(a for a in arts if a.outlet == "Reuters")
    assert reuters.domain == "reuters.com"
    assert reuters.title == "Pakistan central bank cuts rate to 9% as inflation eases"  # " - Reuters" stripped
    assert reuters.google_url and reuters.url.startswith("https://news.google.com/")
    related = [a for a in arts if a.via.endswith(":related")]
    assert related and related[0].outlet == "Business Recorder"
    assert domains["Geo News"] == "geo.tv"


def test_gdelt_parse():
    data = json.loads((FIX / "gdelt_pk.json").read_text())
    arts = gdelt.parse(data, "gdelt:t", "politics")
    assert arts[0].domain == "thenews.com.pk"
    assert arts[0].published == datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)
    assert arts[0].country == "Pakistan"


# ------------------------------------------------------------------ quality and policy
def test_quality_overrides_and_floors(settings):
    q = Quality(settings.sources)
    assert q.score("reuters.com") == 1.0
    assert q.score("tribune.com.pk") >= 0.75        # allow-list floor (not in rating set)
    assert q.score("rt.com") < 0.35                  # rating set, below news min_quality
    assert q.score("outlet:unknown") is None
    assert q.is_primary("sbp.org.pk")


# ------------------------------------------------------------------ dedup and syndication
def test_dedup_merges_same_article_from_two_routes():
    a = art("SBP cuts policy rate", "https://www.dawn.com/news/1?utm_source=rss", "long summary", input_type="rss", via="rss:dawn")
    b = art("SBP cuts policy rate", "https://news.google.com/rss/articles/CBMiX", input_type="google_news",
            via="gnews:x", google_url="https://news.google.com/rss/articles/CBMiX")
    b.domain = "dawn.com"
    out = dedup_urls([a, b])
    assert len(out) == 1
    assert out[0].url.startswith("https://www.dawn.com")
    assert out[0].extra["vias"] == ["rss:dawn", "gnews:x"]


def test_wire_copies_count_as_one_source(settings):
    text = "ZENDA (Reuters) - Ruritania and Freedonia announced a truce on their disputed border on Saturday."
    arts = [art("Truce announced", "https://www.npr.org/a", text), art("Border truce", "https://www.aljazeera.com/b", text),
            art("Ceasefire agreed", "https://www.bbc.co.uk/c", "Officials said the two governments agreed a ceasefire.")]
    groups = syndication_groups(arts, settings.sources)
    assert len(groups) == 2


def test_same_newsroom_counts_once(settings):
    arts = [art("SBP cuts rate", "https://www.geo.tv/x"), art("SBP slashes rate", "https://www.thenews.com.pk/y")]
    assert len(syndication_groups(arts, settings.sources)) == 1


# ------------------------------------------------------------------ clustering signal
def test_entity_similarity_links_paraphrased_headlines():
    al = {"state bank of pakistan": "sbp", "pakistan central bank": "sbp"}
    sets = [entities(t, al) for t in ("SBP slashes policy rate to 9 percent",
                                      "Pakistan central bank cuts rate to 9% as inflation eases",
                                      "KSE-100 closes at record high as PSX gains 1,500 points")]
    sim = entity_similarity(sets)
    assert sim.get((0, 1), 0) >= 0.55
    assert (0, 2) not in sim and (1, 2) not in sim


# ------------------------------------------------------------------ end to end (offline)
@pytest.fixture(scope="module")
def news_doc(settings, tmp_path_factory):
    out, state = tmp_path_factory.mktemp("out"), tmp_path_factory.mktemp("state")
    doc, _ = run_brief(settings, "news", FixtureClient(FIX), NOW, state, out, do_enrich=False, use_model=False)
    return doc, out


def test_e2e_rate_cut_is_one_multi_source_story(news_doc):
    doc, _ = news_doc
    top = doc["sections"]["pkmoney"]["clusters"][0]
    domains = {s["domain"] for s in top["sources"]}
    assert {"dawn.com", "reuters.com", "brecorder.com", "thenews.com.pk", "geo.tv"} <= domains
    assert top["independent_sources"] >= 4      # geo.tv + thenews.com.pk share a newsroom


def test_e2e_politics_requires_two_independent_sources(news_doc):
    doc, _ = news_doc
    pol = doc["sections"]["politics"]["clusters"]
    assert len(pol) == 1 and pol[0]["independent_sources"] == 2
    assert "syndicated_copies_merged" in pol[0]["flags"]
    titles = " ".join(s["title"] for c in pol for s in c["sources"])
    assert "Senate committee" not in titles      # single-source politics item is held back


def test_e2e_filters(news_doc):
    doc, _ = news_doc
    d = doc["stats"]["dropped"]
    assert d["excluded_topic"] == 2              # cricket, celebrity premiere
    assert d["low_quality"] == 1                 # rt.com
    assert d["off_section"] == 2                 # textile exports (broad feed), GDELT transport policy (no keyword)
    assert d["outside_window"] == 1              # old rupee story
    all_titles = json.dumps(doc)
    assert "cricket" not in all_titles.lower()


def test_e2e_primary_source_and_metrics(news_doc):
    doc, _ = news_doc
    ai = doc["sections"]["ai"]["clusters"][0]
    assert "primary_source" in ai["flags"] and ai["independent_sources"] == 3
    labels = [m["label"] for m in doc["metrics"]]
    assert labels == ["BTC", "ETH", "PKR/USD"]


def test_e2e_output_files_and_size(news_doc, settings):
    doc, out = news_doc
    assert (out / "news" / "latest.json").exists() and (out / "news" / f"{doc['date']}.json").exists()
    assert len((out / "news" / "latest.json").read_bytes()) < settings.output["max_bytes"] * 1.2
    assert doc["stats"]["inputs_failed"]          # missing fixtures are reported, not fatal


def test_arch_tracker_seeds_then_reports_new(settings, tmp_path):
    out = tmp_path / "out"
    doc, _ = run_brief(settings, "security", FixtureClient(FIX), NOW, tmp_path, out, do_enrich=False, use_model=False)
    assert doc["sections"]["arch"]["clusters"] == []          # first run only seeds state
    (tmp_path / "arch_seen.json").write_text('["AVG-9002", "AVG-9001"]')
    doc, _ = run_brief(settings, "security", FixtureClient(FIX), NOW, tmp_path, out, do_enrich=False, use_model=False)
    arch = doc["sections"]["arch"]["clusters"]
    assert len(arch) == 1 and "openssh" in arch[0]["headline"]
    assert "watchlist" in arch[0]["flags"]                    # OpenSSH is on the watch list
    kev = doc["sections"]["kev"]["clusters"]
    assert [c["sources"][0]["cve"] for c in kev] == ["CVE-2026-99001"]   # old KEV entry filtered


def test_arch_ids_stay_listed_for_a_second_run_that_day_only(settings, tmp_path):
    (tmp_path / "arch_seen.json").write_text('["AVG-9002", "AVG-9001"]')
    listed = []
    for hours in (0, 6, 24):       # backup run in the evening, morning run, next morning
        doc, _ = run_brief(settings, "security", FixtureClient(FIX), NOW + timedelta(hours=hours), tmp_path,
                           tmp_path / "out", do_enrich=False, use_model=False)
        listed.append(len(doc["sections"]["arch"]["clusters"]))
    assert listed == [1, 1, 0]


@pytest.mark.parametrize("run_time, listed", [
    ("2026-12-16T22:00Z", True), ("2026-12-17T03:08Z", True),
    ("2026-12-17T07:43Z", True),       # the real late run that listed none of the 22 entries of the 16th
    ("2026-12-17T20:51Z", True), ("2026-12-18T03:08Z", False)])
def test_kev_entry_is_listed_whatever_time_the_collector_runs(settings, tmp_path, run_time, listed):
    class Client(FixtureClient):
        def get_json(self, url, params=None, headers=None):
            data = super().get_json(url, params, headers)
            if "known_exploited" in url:
                data["vulnerabilities"][0]["dateAdded"] = "2026-12-16"
            return data
    doc, _ = run_brief(settings, "security", Client(FIX), parse_date(run_time), tmp_path, tmp_path / "out",
                       do_enrich=False, use_model=False)
    assert bool(doc["sections"]["kev"]["clusters"]) == listed


def test_pkr_change_is_against_the_previous_daily_rate(tmp_path):
    (tmp_path / "metrics_prev.json").write_text('{"usdpkr": 280.0}')     # state written before this change
    day = {"rates": {"PKR": 281.5}, "time_last_update_utc": "Sat, 13 Dec 2026 00:02:31 +0000"}

    class Client:
        def get_json(self, url, params=None):
            return day
    changes = [metrics.collect(Client(), ["usdpkr"], tmp_path)[0][0]["change"] for _ in range(2)]
    day = {"rates": {"PKR": 281.0}, "time_last_update_utc": "Sun, 14 Dec 2026 00:02:31 +0000"}
    changes.append(metrics.collect(Client(), ["usdpkr"], tmp_path)[0][0]["change"])
    assert [c.split("; ")[1].split()[0] for c in changes] == ["+1.50", "+1.50", "-0.50"]


def test_run_survives_a_broken_brief_and_skips_recent_ones(tmp_path, monkeypatch):
    from briefcollector import cli, runner
    real = runner.run_brief

    def broken_news(settings, brief, *args, **kw):
        if brief == "news":
            raise RuntimeError("clustering blew up")
        return real(settings, brief, *args, **kw)
    monkeypatch.setattr(runner, "run_brief", broken_news)

    def run(now, *briefs):
        return cli.main(["run", *briefs, "--fixtures", str(FIX), "--now", now, "--no-model", "--max-age", "12",
                         "--out", str(tmp_path / "out"), "--state", str(tmp_path)])
    latest = tmp_path / "out/security/latest.json"
    assert run("2026-12-13T01:30Z", "news", "security") == 1 and latest.exists()   # reported, but security is there
    first = latest.read_text()
    assert run("2026-12-13T09:00Z", "security") == 0 and latest.read_text() == first
    assert run("2026-12-13T21:00Z", "security") == 0 and latest.read_text() != first


def test_research_cross_section_matches(settings, tmp_path):
    doc, _ = run_brief(settings, "research", FixtureClient(FIX), NOW, tmp_path, tmp_path / "out",
                       do_enrich=False, use_model=False)
    paper = doc["sections"]["sciml"]["clusters"][0]
    assert "contagion" in paper["also_matches"]
    tool = doc["sections"]["tools"]["clusters"][0]
    assert tool["sources"][0]["stars"] == 4200 and tool["sources"][0]["points"] == 512


# ------------------------------------------------------------------ enrichment (fakes, no network)
def test_decode_google_links_updates_domain_and_quality(settings, monkeypatch):
    import sys, types
    from briefcollector.enrich import decode_google_links
    from briefcollector.models import Cluster
    fake = types.ModuleType("googlenewsdecoder")
    fake.gnewsdecoder = lambda urls, interval=None, timeout=15: [
        {"success": True, "decoded_url": "https://www.brecorder.com/news/40400009/sbp-lowers?utm_source=x"}]
    monkeypatch.setitem(sys.modules, "googlenewsdecoder", fake)
    a = art("SBP lowers interest rate", "https://news.google.com/rss/articles/CBMiB")
    a.domain = "outlet:business-recorder"
    n = decode_google_links([Cluster("c", "pkmoney", [a])], Quality(settings.sources))
    assert n == 1 and a.url == "https://www.brecorder.com/news/40400009/sbp-lowers"
    assert a.domain == "brecorder.com" and a.quality >= 0.75


def test_add_leads_uses_trafilatura_on_fetched_html():
    from briefcollector.enrich import add_leads
    from briefcollector.models import Cluster
    body = " ".join(["The State Bank of Pakistan cut its policy rate by 100 basis points to 9 per cent."] * 8)
    html = f"<html><head><title>x</title></head><body><nav>menu</nav><article><h1>SBP</h1><p>{body}</p></article></body></html>"

    class R:  # minimal response
        text = html

    class C:
        def get(self, url, params=None, headers=None):
            return R()
    a = art("SBP cuts", "https://www.dawn.com/news/1")
    assert add_leads([Cluster("c", "pkmoney", [a])], C()) == 1
    assert "The State Bank of Pakistan cut" in a.lead and "menu" not in a.lead
