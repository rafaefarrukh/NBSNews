"""CISA Known Exploited Vulnerabilities catalogue (JSON). Emits entries added inside the window."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..models import Article

URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
# dateAdded has no time of day. CISA adds entries in US working hours, so count them from 18:00 UTC.
# Counted from midnight, a run after 06:00 UTC found the day before outside its 30 hour window: every
# run of 14-24 Dec 2026 listed nothing, although CISA added 22 entries on the 16th.
ADDED_AT = timedelta(hours=18)


def parse(data: dict, since: datetime, now: datetime, via: str, section: str) -> list[Article]:
    out = []
    for v in data.get("vulnerabilities", []):
        try:
            added = datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        published = min(added + ADDED_AT, now)
        if published < since:
            continue
        cve = v.get("cveID", "")
        title = f"{cve}: {v.get('vendorProject', '')} {v.get('product', '')}: {v.get('vulnerabilityName', '')}".strip()
        out.append(Article(
            title=title, url=f"https://nvd.nist.gov/vuln/detail/{cve}", domain="cisa.gov", outlet="CISA KEV",
            published=published, summary=v.get("shortDescription", "")[:600], section=section, via=via,
            input_type="cisa_kev", primary=True,
            extra={"cve": cve, "vendor": v.get("vendorProject"), "product": v.get("product"),
                   "required_action": v.get("requiredAction"), "due_date": v.get("dueDate"),
                   "ransomware": v.get("knownRansomwareCampaignUse"), "cwes": v.get("cwes")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    return parse(client.get_json(URL), ctx.since, ctx.now, ctx.input_id, ctx.section)
