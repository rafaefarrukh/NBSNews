"""CISA Known Exploited Vulnerabilities catalogue (JSON). Emits entries added inside the window."""
from __future__ import annotations

from datetime import datetime, timezone

from ..models import Article

URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"


def parse(data: dict, since: datetime, via: str, section: str) -> list[Article]:
    out = []
    for v in data.get("vulnerabilities", []):
        try:
            added = datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        if added.date() < since.date():
            continue
        cve = v.get("cveID", "")
        title = f"{cve}: {v.get('vendorProject', '')} {v.get('product', '')}: {v.get('vulnerabilityName', '')}".strip()
        out.append(Article(
            title=title, url=f"https://nvd.nist.gov/vuln/detail/{cve}", domain="cisa.gov", outlet="CISA KEV",
            published=added, summary=v.get("shortDescription", "")[:600], section=section, via=via,
            input_type="cisa_kev", primary=True,
            extra={"cve": cve, "vendor": v.get("vendorProject"), "product": v.get("product"),
                   "required_action": v.get("requiredAction"), "due_date": v.get("dueDate"),
                   "ransomware": v.get("knownRansomwareCampaignUse"), "cwes": v.get("cwes")}))
    return out


def fetch(client, params: dict, ctx) -> list[Article]:
    return parse(client.get_json(URL), ctx.since, ctx.input_id, ctx.section)
