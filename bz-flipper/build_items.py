"""Choose which items the Cloudflare site collects history for, from today's bazaar:
    python3 build_items.py
Rerun it now and then, because good flips change. New items go on the end, so the history
already collected stays usable. Once the list is full it starts afresh, which takes a
couple of hours to collect."""

import hashlib
import json
from pathlib import Path

import market
import recipes

MOST = 570  # 19 batches of 30, which is what the free plan's daily writes allow

path = Path(__file__).with_name("cloudflare") / "items.json"
old = json.loads(path.read_text())
good = market.shortlist(market.fetch(), recipes.load(), .0125, 450)
items = old["items"] + [i for i in good if i not in set(old["items"])]
name = old["id"]
if len(items) > MOST:
    items, name = good, hashlib.sha256(json.dumps(good).encode()).hexdigest()[:8]
path.write_text(json.dumps({"id": name, "items": items}, indent=1) + "\n")
print(len(items), "items", "(kept the old ones)" if name == old["id"] else "(started afresh)")
