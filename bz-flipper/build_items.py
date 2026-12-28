"""Choose which items the Cloudflare site collects history for, from today's bazaar:
    python3 build_items.py
Rerun it now and then, because good flips change. A changed list starts collecting afresh."""

import hashlib
import json
from pathlib import Path

import market
import recipes

items = market.shortlist(market.fetch(), recipes.load(), .0125, 420)
Path(__file__).with_name("cloudflare").joinpath("items.json").write_text(
    json.dumps({"id": hashlib.sha256(json.dumps(items).encode()).hexdigest()[:8], "items": items}, indent=1) + "\n")
print(len(items), "items")
