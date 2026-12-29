"""Which enchanted books combine in an anvil (two of a level make the next), read off the
bazaar itself:    python3 build_books.py

Dungeon and slayer players instant-sell low levels, others instant-buy the top one, and
the gap can only be filled by combining. So where books do combine, the two match:

    low levels sold, counted in top-level books  /  top-level books bought  =  about 1

Ultimate Wise is 1.00, Rejuvenate 1.11, Wisdom 1.13; Sharpness, Growth and Thunderlord,
whose top levels can't be combined, are 0.00."""

import json
import re
from collections import defaultdict
from pathlib import Path

import market

MATCH = (.3, 1.7)
MIN_BOUGHT = 30  # top-level books a week


def ladders(products):
    """enchant -> [weekly (instant-sold, instant-bought) at level 1, 2, ...]"""
    found = defaultdict(dict)
    for item, p in products.items():
        m = re.fullmatch(r"ENCHANTMENT_(.+)_(\d+)", item)
        if m:
            week = p["quick_status"]
            found[m[1]][int(m[2])] = week["sellMovingWeek"], week["buyMovingWeek"]
    return {e: [v[k] for k in sorted(v)] for e, v in found.items() if sorted(v) == list(range(1, len(v) + 1))}


def balance(levels):
    """The ratio above, or 0 if there's nothing to measure."""
    sold, bought = levels[-1]
    need, top = bought - sold, len(levels)
    if top < 2 or need < MIN_BOUGHT or levels[0][0] <= levels[0][1]:
        return 0.0
    return sum(max(0, s - b) * 2.0 ** (n - top) for n, (s, b) in enumerate(levels[:-1], 1)) / need


if __name__ == "__main__":
    found = {e: levels for e, levels in ladders(market.fetch(everything=True)).items()
             if MATCH[0] < balance(levels) < MATCH[1]
             # Every ultimate book goes up to V the same way, also where trade is too thin to tell.
             or e.startswith("ULTIMATE_") and len(levels) == 5}
    if len(found) < 30:
        raise SystemExit(f"only {len(found)} found, books.json left alone")
    Path(__file__).with_name("books.json").write_text(
        json.dumps({e: len(v) for e, v in sorted(found.items())}, indent=1) + "\n")
    print(len(found), "enchants combine")
