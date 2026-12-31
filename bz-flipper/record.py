"""Measures how much of each item's trading an order of yours would really get, for
crafts.mjs. Leave it running for a few hours, then stop it with Ctrl+C:
    python3 record.py

Once a minute it reads every bazaar item. Hypixel's weekly counters go up by exactly the
units traded, so imaginary orders can be followed through real trades: post at 0.1 better
than the best price, and get only what trades beyond the units in front. A tie counts as in
front, since whoever posted it was beating you. Replayed this way, 22 real orders came out
36% filled; 40% really was, and the average order was off by 6 points.

Orders usually get little or nothing, and now and then a lot. So what's kept is the middle
outcome, not the average: units filled, as a share of the item's usual weekly rate.

Writes rates.json as it goes: item -> [buy orders, sell offers, usual best order, usual best
offer]. The first two hold that share for an hour of relisting every 10 minutes, then for an
order left alone for 1, 3 and 8 hours."""

import json
import statistics
import time
import urllib.request
from pathlib import Path

URL = "https://api.hypixel.net/v2/skyblock/bazaar"
AFTER = (3600, 3600, 3 * 3600, 8 * 3600)  # seconds; the first is relisted every RELIST
RELIST = 600
EVERY = 900       # seconds between imaginary orders
GAP = 200         # seconds; a longer hole in the recording ends every order
LEAST = 6         # finished orders needed to trust a share
WORTH = .03       # only orders on flips with at least this margin after TAX count: people fight over those
TAX = .01125
FLATTERED = 1.12  # imaginary orders stay first this much longer than real new ones do


def in_front(levels, price, side):
    """Units an order at `price` waits behind. `side` is 1 for buy orders, -1 for sell offers."""
    return sum(amount for p, amount in levels if side * p >= side * price - .01)


class Meter:
    """Follows the imaginary orders. Books are (orders, offers, instant-sold, instant-bought):
    price levels best first, then the two weekly counters."""

    def __init__(self):
        self.last, self.time = {}, None
        self.open = {}    # (item, side) -> [[posted, price, units got, relisted, usual units an hour]]
        self.share = {}   # (item, side) -> four lists of shares, as in AFTER
        self.best = {}    # item -> [best orders], [best offers]
        self.next = 0

    def update(self, now, books):
        step = None if self.time is None else now - self.time
        if step is not None and step <= 0:
            return
        if step is None or step > GAP:
            self.last, self.open = {}, {}
        post = now >= self.next
        if post:
            self.next = now + EVERY
        for item, book in books.items():
            if not book[0] or not book[1]:
                continue
            before = self.last.get(item)
            for n, side in enumerate((1, -1)):
                orders = self.open.setdefault((item, side), [])
                if before and orders:
                    traded = max(0, book[2 + n] - before[2 + n])  # it also drops as old trades expire
                    self.follow((item, side), orders, now, traded, before[n], book[n], side)
                if post:
                    price = book[n][0][0]
                    self.best.setdefault(item, ([], []))[n].append(price)
                    if book[1][0][0] * (1 - TAX) > book[0][0][0] * (1 + WORTH) and book[2 + n] >= 168:
                        for relisted in (now, None):
                            orders.append([now, price + side * .1, 0, relisted, book[2 + n] / 168])
            self.last[item] = book
        self.time = now

    def follow(self, key, orders, now, traded, before, after, side):
        done = []
        for o in orders:
            if traded:
                o[2] += max(0, traded - max(in_front(before, o[1], side), in_front(after, o[1], side)))
            age = now - o[0]
            if o[3] is not None:
                if age >= AFTER[0]:
                    self.keep(key, 0, o)
                    done.append(o)
                elif now - o[3] >= RELIST:
                    o[1], o[3] = after[0][0] + side * .1, now
            else:
                for k in (1, 2, 3):
                    if age >= AFTER[k] > age - (now - self.time):
                        self.keep(key, k, o)
                if age >= AFTER[-1]:
                    done.append(o)
        if done:
            orders[:] = [o for o in orders if not any(o is d for d in done)]

    def keep(self, key, k, order):
        self.share.setdefault(key, [[] for _ in AFTER])[k].append(order[2] / (order[4] * AFTER[k] / 3600))

    def rates(self):
        out = {}
        for item, best in self.best.items():
            sides = [[round(min(1, statistics.median(x) / FLATTERED), 3) if len(x) >= LEAST else None
                      for x in self.share.get((item, side), [[]] * len(AFTER))] for side in (1, -1)]
            out[item] = sides + [round(statistics.median(b), 1) for b in best]
        return dict(sorted(out.items()))

    def typical(self):
        """The middle outcome over every item, for each side and time."""
        out = []
        for side in (1, -1):
            all_ = [[], [], [], []]
            for (_, s), lists in self.share.items():
                if s == side:
                    for k, x in enumerate(lists):
                        all_[k] += x
            out.append([round(statistics.median(x) / FLATTERED, 3) if x else None for x in all_])
        return out

    def write(self):
        found = self.rates()
        Path(__file__).with_name("rates.json").write_text(json.dumps(
            {"measured": round(self.time), "typical": self.typical(), "items": found}, separators=(",", ":")) + "\n")
        return len(found)


def read():
    with urllib.request.urlopen(URL, timeout=30) as reply:
        data = json.load(reply)
    levels = lambda side: [(x["pricePerUnit"], x["amount"]) for x in side]
    return data["lastUpdated"] / 1000, {
        i: (levels(p["sell_summary"]), levels(p["buy_summary"]), p["quick_status"]["sellMovingWeek"], p["quick_status"]["buyMovingWeek"])
        for i, p in data["products"].items()}


def main():
    meter, looks, start = Meter(), 0, time.time()
    try:
        while True:
            try:
                meter.update(*read())
                looks += 1
                if looks % 30 == 0:
                    print(f"{(time.time() - start) / 3600:.1f} hours recorded, {meter.write()} items measured", flush=True)
            except OSError as exc:
                print("Skipped a minute:", exc, flush=True)
            time.sleep(60)
    except KeyboardInterrupt:
        print(meter.write(), "items measured")


if __name__ == "__main__":
    main()
