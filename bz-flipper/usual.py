"""Measures each item's usual prices, so the finder can spot pumped ones. Leave it running
for half a day, then stop it with Ctrl+C:
    python3 usual.py

Writes usual.json: item -> [usual best buy order, usual best sell offer], the middle of one
look a minute. The page ignores it once it's 2 weeks old."""

import json
import statistics
import time
import urllib.request
from pathlib import Path

URL = "https://api.hypixel.net/v2/skyblock/bazaar"


def look(products, seen):
    for item, p in products.items():
        for side, kept in zip(("sell_summary", "buy_summary"), seen.setdefault(item, ([], []))):
            if p[side]:
                kept.append(p[side][0]["pricePerUnit"])


def usual(seen, looks):
    """Sides seen in under half of the looks count as unknown (0)."""
    out = {i: [float(f"{statistics.median(s):.6g}") if len(s) * 2 > looks else 0 for s in sides]
           for i, sides in sorted(seen.items())}
    return {i: v for i, v in out.items() if any(v)}


def main():
    seen, looks, latest = {}, 0, 0

    def write():
        Path(__file__).with_name("usual.json").write_text(
            json.dumps({"measured": latest, "items": usual(seen, looks)}, separators=(",", ":")) + "\n")
        print(f"{looks} looks, {len(seen)} items", flush=True)
    try:
        while True:
            try:
                with urllib.request.urlopen(URL, timeout=30) as reply:
                    data = json.load(reply)
                look(data["products"], seen)
                looks, latest = looks + 1, data["lastUpdated"] // 1000
                if looks % 30 == 0:
                    write()
            except OSError as exc:
                print("Skipped a minute:", exc, flush=True)
            time.sleep(60)
    except KeyboardInterrupt:
        if looks:
            write()


if __name__ == "__main__":
    main()
