"""Past bazaar prices from Coflnet (sky.coflnet.com), kept on disk so each visit only
downloads what's new.

Checked against our own recording of Hypixel's API: prices are the real best order and
offer, and lows/highs cover the 5 minutes after each row.
"""

import bisect
import datetime
import gzip
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from competition import matched

URL = "https://sky.coflnet.com/api/bazaar/"
FOLDER = Path(__file__).with_name("history")
STEP = 300        # seconds between rows
WINDOW = 22       # hours per request; above 23 the detail drops from 5 minutes to 2 hours
PER_MINUTE = 50   # their limit is 100; running at 90 for an hour got us blocked
FIELDS = ("buy", "sell", "minBuy", "maxBuy", "minSell", "maxSell",
          "sellVolume", "buyVolume", "buyMovingWeek", "sellMovingWeek")


class Item:
    """One item's past, one entry per 5 minutes."""
    __slots__ = ("offer", "offer_low", "offer_high", "order", "order_low", "order_high",
                 "bought", "sold")  # bought/sold: units instant-bought / instant-sold


def path(item):
    return FOLDER / (urllib.parse.quote(item, safe="") + ".json.gz")


MATCHED = 0.2   # ignore matched trades above this share; 95% of items are below 0.14
FEED = {}       # item -> {time: row}, when rows come from the Cloudflare site instead of disk
feed_time = 0   # when the feed was last updated


def feed(item, numbers):
    """Add rows from a flat list: time, then FIELDS, repeated."""
    rows, n = FEED.setdefault(item, {}), len(FIELDS) + 1
    for i in range(0, len(numbers), n):
        rows[numbers[i]] = numbers[i:i + n]


def read(item):
    if FEED:
        return [r for _, r in sorted(FEED.get(item, {}).items())]
    try:
        return json.loads(gzip.decompress(path(item).read_bytes()))
    except FileNotFoundError:
        return []


class Coflnet:
    def __init__(self):
        self.lock, self.next = threading.Lock(), 0.0
        self.blocked = False  # set at the first refusal; nothing is sent after that

    def get(self, item, start, end):
        """Rows between two times, or None if it keeps failing."""
        stamp = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        url = f"{URL}{urllib.parse.quote(item, safe=':')}/history?start={stamp(start)}&end={stamp(end)}"
        for _ in range(4):
            if self.blocked:
                return None
            with self.lock:
                wait = max(0.0, self.next - time.time())
                self.next = max(self.next, time.time()) + 60 / PER_MINUTE
            time.sleep(wait)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "bz-flipper/1.0"})
                with urllib.request.urlopen(req, timeout=40) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 404):
                    return []
                if exc.code in (401, 403):
                    self.blocked = True
                    return None
                with self.lock:  # too fast, or their server is struggling
                    self.next = time.time() + 60
            except (OSError, ValueError):
                time.sleep(3)
        return None

    def update(self, item, days, now):
        """Download whatever is missing from the last `days`. True if it's complete."""
        rows = {r[0]: r for r in read(item) if r[0] > now - 30 * 86400}
        oldest = now - days * 86400
        spans = [(max(rows), now)] if rows else [(oldest, now)]
        if rows and min(rows) > oldest + 7200:
            spans.append((oldest, min(rows)))
        for start, end in spans:
            while end - start > STEP:
                stop = min(end, start + WINDOW * 3600)
                got = self.get(item, start, stop)
                if got is None:
                    return False
                for x in got:
                    t = datetime.datetime.fromisoformat(x["timestamp"][:19])
                    t = t.replace(tzinfo=datetime.timezone.utc).timestamp()
                    rows[t] = [t] + [x.get(f, 0) for f in FIELDS]
                start = stop
        FOLDER.mkdir(exist_ok=True)
        path(item).write_bytes(gzip.compress(json.dumps([rows[t] for t in sorted(rows)]).encode()))
        return True


def download(items, days, now=None, progress=print):
    """Update every item. False if Coflnet refused us."""
    now, api, done = now or time.time(), Coflnet(), 0
    with ThreadPoolExecutor(6) as pool:
        for ok in pool.map(lambda i: api.update(i, days, now), items):
            done += 1
            if done % 25 == 0 or done == len(items):
                progress(f"history: {done}/{len(items)} items")
    if api.blocked:
        progress("Coflnet refused us, so I stopped asking. Using the history already on disk.")
    return not api.blocked


def newest():
    """When the history on disk was last updated (0 if there is none)."""
    if FEED:
        return feed_time
    return max((p.stat().st_mtime for p in FOLDER.glob("*.json.gz")), default=0)


def flow(totals):
    """Units traded per step, from 7-day totals. A total also drops when week-old trades
    expire, which hides that step's trades; it gets the average of the steps around it."""
    steps = [b - a for a, b in zip(totals, totals[1:])] + [-1]
    out = []
    for i, d in enumerate(steps):
        if d < 0:
            near = [x for x in steps[max(0, i - 6):i + 7] if x >= 0]
            d = sum(near) / len(near) if near else 0.0
        out.append(float(d))
    return out


def on_grid(rows, start, end):
    """An Item with one entry per STEP from start to end, or None if there are big holes."""
    rows = [r for r in rows if all(r[1:7])]
    times = [r[0] for r in rows]
    picked, stale = [], 0
    for k in range(int((end - start) / STEP) + 1):
        t = start + k * STEP
        i = bisect.bisect_right(times, t) - 1
        if i < 0:
            return None
        stale += t - times[i] > 3 * STEP
        picked.append(rows[i])
    if stale > len(picked) * .1:
        return None
    item = Item()
    item.offer, item.order = [r[1] for r in picked], [r[2] for r in picked]
    item.offer_low = [min(r[3], r[1]) for r in picked]
    item.offer_high = [max(r[4], r[1]) for r in picked]
    item.order_low = [min(r[5], r[2]) for r in picked]
    item.order_high = [max(r[6], r[2]) for r in picked]
    item.bought, item.sold = flow([r[9] for r in picked]), flow([r[10] for r in picked])
    fake = matched(item.bought, item.sold)
    if fake > MATCHED:
        item.bought, item.sold = ([x * (1 - fake) for x in v] for v in (item.bought, item.sold))
    return item


def load(items, start, end):
    out = {}
    for name in items:
        item = on_grid(read(name), start, end)
        if item:
            out[name] = item
    return out
