"""Small numeric metrics for the news brief header.

btc, eth: CoinGecko public API (keyless, rate-limited).
usdpkr:   ExchangeRate-API open endpoint (keyless, updated daily). This is a market reference rate,
          NOT the SBP interbank rate; the label says so.
Change for usdpkr is computed against the previous daily rate (state/metrics_prev.json), however many
times the collector ran since.
"""
from __future__ import annotations

import json
from pathlib import Path

COINGECKO = "https://api.coingecko.com/api/v3/simple/price"
ER_API = "https://open.er-api.com/v6/latest/USD"


def collect(client, wanted: list[str], state_dir: Path) -> tuple[list[dict], list[str]]:
    out, errors = [], []
    prev_file = state_dir / "metrics_prev.json"
    prev = json.loads(prev_file.read_text()) if prev_file.exists() else {}
    coins = {"btc": ("bitcoin", "BTC"), "eth": ("ethereum", "ETH")}
    want_coins = [c for c in wanted if c in coins]
    if want_coins:
        try:
            ids = ",".join(coins[c][0] for c in want_coins)
            d = client.get_json(COINGECKO, {"ids": ids, "vs_currencies": "usd", "include_24hr_change": "true"})
            for c in want_coins:
                cid, label = coins[c]
                row = d.get(cid) or {}
                if "usd" in row:
                    ch = row.get("usd_24h_change")
                    out.append({"label": label, "value": f"${row['usd']:,.0f}",
                                "change": f"{ch:+.1f}% 24h" if ch is not None else "",
                                "source": "CoinGecko", "url": f"https://www.coingecko.com/en/coins/{cid}"})
        except Exception as e:
            errors.append(f"coingecko: {e}")
    if "usdpkr" in wanted:
        try:
            d = client.get_json(ER_API)
            rate = float(d["rates"]["PKR"])
            as_of = d.get("time_last_update_utc")
            if as_of is None or as_of != prev.get("as_of"):     # a new daily rate
                prev["before"] = prev.get("usdpkr")
            old = prev.get("before")
            change = f"{rate - old:+.2f} vs previous daily rate" if old else ""
            out.append({"label": "PKR/USD", "value": f"{rate:.2f}",
                        "change": ("reference rate, not SBP interbank; " + change).strip("; "),
                        "source": "ExchangeRate-API", "url": "https://www.exchangerate-api.com",
                        "as_of": as_of})
            prev |= {"usdpkr": rate, "as_of": as_of}
        except Exception as e:
            errors.append(f"er-api: {e}")
    state_dir.mkdir(parents=True, exist_ok=True)
    prev_file.write_text(json.dumps(prev))
    return out, errors
