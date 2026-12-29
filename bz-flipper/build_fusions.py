"""Pick the best shard fusion per shard at today's prices, from the recipes in
fusion_dashboard/:    python3 build_fusions.py path/to/attribute_shards.json

That file is constants/attribute_shards.json from
https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO. The recipes are from 2025 and
shards have been renumbered since, so any whose name or number changed is left out, and
the to-do list says to check the machine's preview before buying."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import market

here = Path(__file__).parent
now = {(s["shardId"], s["displayName"].lower()): s["bazaarName"]
       for s in json.loads(Path(sys.argv[1]).read_text())["attributes"]}
old = json.loads((here.parent / "fusion_dashboard/fusion_recipes_with_prices.json").read_text())
live, best = market.fetch(), {}
for target, data in old.items():
    name, number = re.fullmatch(r"(.+) \((\w+)\)", target).groups()
    made = now.get((number, name.lower()))
    for r in data["recipes"]:
        inputs, makes = Counter(), r["produces"]["quantity"]
        for part in r["recipe_components"]:
            inputs[now.get((part["id"], part["name"].lower()))] += part["quantity"]
        if made not in live or made in inputs or any(i not in live for i in inputs):
            continue
        cost = sum(n * live[i]["sell_summary"][0]["pricePerUnit"] for i, n in inputs.items()) / makes
        supply = min(live[i]["quick_status"]["sellMovingWeek"] / n for i, n in inputs.items()) * makes
        demand = live[made]["quick_status"]["buyMovingWeek"]
        profit = (live[made]["buy_summary"][0]["pricePerUnit"] * .9875 - cost) * min(supply, demand)
        if profit > best.get(made, (0,))[0]:
            best[made] = profit, {"makes": makes, "inputs": dict(inputs), "fuse": True}
(here / "fusions.json").write_text(
    "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v[1])}" for k, v in sorted(best.items())) + "\n}\n")
print(len(best), "fusions")
