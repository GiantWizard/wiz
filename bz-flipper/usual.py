"""Measures each item's usual prices, so the finder can spot pumped ones, and how often its
best price gets beaten, which the page shows. Leave it running
for half a day, then stop it with Ctrl+C:
    python3 usual.py

Writes usual.json: item -> [usual best buy order, usual best sell offer, times an hour the
best buy order is beaten, and the best sell offer, separate buyers in 3 hours]. It looks once a
minute, so it misses some. Buyers are counted as (sum of x)^2 / sum of x^2 over the units x
instant-bought each minute: 300 units in one burst count as 1, in 300 even minutes as 300. The page ignores it once it's 2 weeks old."""

import json
import statistics
import time
import urllib.request
from pathlib import Path

URL = "https://api.hypixel.net/v2/skyblock/bazaar"


def look(products, seen):
    for item, p in products.items():
        *prices, week = seen.setdefault(item, ([], [], []))
        week.append(p["quick_status"]["buyMovingWeek"])
        for side, kept in zip(("sell_summary", "buy_summary"), prices):
            kept.append(p[side][0]["pricePerUnit"] if p[side] else None)


def buyers(bought):
    """Average over whole 3-hour blocks; 0 if there isn't one yet."""
    blocks = [bought[i:i + 180] for i in range(0, len(bought) - 179, 180)]
    return round(sum(sum(b) ** 2 / sum(x * x for x in b) if any(b) else 0 for b in blocks) / max(1, len(blocks)), 1)


def usual(seen, looks):
    """Sides seen in under half of the looks count as unknown (0)."""
    out = {}
    for item, (*sides, week) in sorted(seen.items()):
        known = [[p for p in s if p] for s in sides]
        price = [float(f"{statistics.median(k):.6g}") if len(k) * 2 > looks else 0 for k in known]
        beaten = [sum(1 for a, b in zip(s, s[1:]) if a and b and (b > a if buy else b < a))
                  for s, buy in zip(sides, (True, False))]
        if any(price):
            out[item] = price + [round(b / looks * 60, 1) for b in beaten] + [
                buyers([max(0, b - a) for a, b in zip(week, week[1:])])]  # it drops as old trades expire
    return out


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
