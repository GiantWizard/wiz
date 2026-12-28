"""Rebuild recipes.json after a game update. Needs the items folder of
https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO:
    python3 build_recipes.py path/to/NotEnoughUpdates-REPO/items"""

import json
import sys
from collections import Counter
from pathlib import Path

GRID = [r + c for r in "ABC" for c in "123"]


def parse(stacks):
    inputs = Counter()
    for stack in filter(None, stacks):
        item, _, n = stack.partition(":")  # no number means 1
        inputs[item.replace("-", ":")] += int(float(n or 1))  # bazaar writes LOG:1, not LOG-1
    return dict(inputs)


out = {}
for path in sorted(Path(sys.argv[1]).glob("*.json")):
    data = json.loads(path.read_text())
    for r in [data.get("recipe")] + data.get("recipes", []):
        if not r or r.get("type", "crafting") not in ("crafting", "forge"):
            continue
        forge = r.get("type") == "forge"
        inputs = parse(r["inputs"] if forge else [r.get(g, "") for g in GRID])
        item = (r.get("overrideOutputId") or path.stem).replace("-", ":")
        if inputs and item not in out:
            out[item] = {"makes": int(r.get("count") or 1), "inputs": inputs}
            if forge:
                out[item]["forge_seconds"] = r["duration"]
            if data.get("crafttext"):
                out[item]["requires"] = data["crafttext"]
if len(out) < 1000:
    sys.exit(f"only {len(out)} recipes found: wrong folder? recipes.json left alone")
Path(__file__).with_name("recipes.json").write_text(
    "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(out.items())) + "\n}\n")
print(len(out), "recipes")
