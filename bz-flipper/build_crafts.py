"""Rebuild crafts.json (what finder.mjs reads) after a game update. Needs a copy of
https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO:
    python3 build_crafts.py path/to/items path/to/constants/sacks.json

Unlike recipes.json this keeps every recipe an item has (bulk ones too), slayer
requirements, in-game names and what fits in sacks. No forge recipes."""

import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

API = "https://api.hypixel.net/v2/"
GRID = [r + c for r in "ABC" for c in "123"]
SLAYERS = {"ZOMBIE": "Zombie", "SPIDER": "Spider", "WOLF": "Wolf", "EMAN": "Enderman", "BLAZE": "Blaze", "VAMP": "Vampire"}


def get(path):
    with urllib.request.urlopen(API + path, timeout=60) as reply:
        return json.load(reply)


def requirement(data):
    wants = [data.get("crafttext", "").replace("Requires: ", "")]
    kind, _, level = (data.get("slayer_req") or "").rpartition("_")
    if kind:
        wants.append(f"{SLAYERS.get(kind, kind.title())} Slayer {level}")
    return ", ".join(dict.fromkeys(filter(None, wants)))


def build(folder, sold):
    """item -> recipes. Books are NAME;4 there and ENCHANTMENT_NAME_4 on the bazaar."""
    def fix(item):
        book = re.sub(r"^(.+);(\d+)$", r"ENCHANTMENT_\1_\2", item)
        return book if book in sold else item.replace("-", ":")

    book = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text())
        for r in [data.get("recipe")] + data.get("recipes", []):
            if not r or r.get("type", "crafting") != "crafting":
                continue
            inputs = Counter()
            for stack in filter(None, (r.get(g, "") for g in GRID)):
                item, _, n = stack.partition(":")
                inputs[fix(item)] += int(float(n or 1))
            item = fix(r.get("overrideOutputId") or path.stem)
            recipe = {"makes": int(r.get("count") or 1), "in": dict(inputs)}
            if requirement(data):
                recipe["needs"] = requirement(data)
            if inputs and recipe not in book.setdefault(item, []):
                book[item].append(recipe)
    # Drop what can never be made from bazaar items, until nothing changes
    while True:
        keep = {i: [r for r in rs if all(p in sold or p in book for p in r["in"])] for i, rs in book.items()}
        keep = {i: rs for i, rs in keep.items() if rs}
        if keep == book:
            break
        book = keep
    wanted, queue = set(), [i for i in book if i in sold]
    while queue:
        item = queue.pop()
        if item in book and item not in wanted:
            wanted.add(item)
            queue += [p for r in book[item] for p in r["in"]]
    return {i: book[i] for i in sorted(wanted)}


if __name__ == "__main__":
    sold = set(get("skyblock/bazaar")["products"])
    crafts = build(Path(sys.argv[1]), sold)
    if len(crafts) < 300:
        sys.exit(f"only {len(crafts)} crafts found: wrong folder? crafts.json left alone")
    used = sold | set(crafts)
    names = {i["id"]: re.sub("§.", "", i["name"]) for i in get("resources/skyblock/items")["items"]}
    sacks = {x.replace("-", ":") for s in json.loads(Path(sys.argv[2]).read_text())["sacks"].values() for x in s["contents"]}
    plain = lambda i: i.lower().replace("_", " ").title()
    out = {"crafts": crafts, "sacks": sorted(sacks & used),
           "names": {i: names[i] for i in sorted(used) if i in names and names[i] != plain(i)}}
    Path(__file__).with_name("crafts.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n")
    print(len(crafts), "crafts,", len(out["sacks"]), "sack items,", len(out["names"]), "names")
