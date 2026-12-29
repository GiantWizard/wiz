"""Refresh npc.json, what NPCs pay for each bazaar item:    python3 build_npc.py"""

import json
import urllib.request
from pathlib import Path

import market

URL = "https://api.hypixel.net/v2/resources/skyblock/items"
with urllib.request.urlopen(URL, timeout=20) as resp:
    items = json.load(resp)["items"]
traded = market.fetch(everything=True)
prices = {i["id"]: i["npc_sell_price"] for i in items if i.get("npc_sell_price") and i["id"] in traded}
if len(prices) < 300:
    raise SystemExit(f"only {len(prices)} prices found, npc.json left alone")
Path(__file__).with_name("npc.json").write_text(json.dumps(dict(sorted(prices.items())), indent=0) + "\n")
print(len(prices), "prices")
