"""What the web page asks for. Used by web.py and, in the browser, by the Cloudflare site."""

import time

import flipper
import history

LIMITS = {"hours": (.5, 24), "sleep": (0, 24), "minutes": (1, 60), "coins": (1e6, 1e12), "slots": (2, 28),
          "forge_slots": (0, 7), "min_price": (0, 1e9), "min_profit": (0, 1e9), "tax": (0, .1), "max_depth": (0, 6)}



def settings(data):
    """Settings from the page, with every number checked."""
    values = {}
    for name, (low, high) in LIMITS.items():
        if name in data:
            x = float(data[name])
            if not low <= x <= high:
                raise ValueError(f"{name.replace('_', ' ')} must be between {low:g} and {high:g}")
            values[name] = int(x) if name in ("slots", "forge_slots", "max_depth") else x
    return flipper.Settings(**values, skip=[str(i).upper() for i in data.get("skip", [])])


def summary(r, steps=()):
    p = r.plan
    return dict(item=p.item, craft=p.depth, buy=p.buy, sell=p.sell, profit=r.expected, coins=r.coins,
                slots=r.slots, seconds=r.seconds, up=sum(x > 0 for x in r.profits), visits=len(r.profits),
                steps=steps)


def orders(data):
    """The orders you said you placed, as the page remembers them."""
    return [[str(i), side, float(price)] for i, side, price in data.get("orders", [])
            if side in ("sell_summary", "buy_summary")]


def search(data, live, part=0, parts=1):
    return flipper.search(settings(data), None, live, orders(data), part, parts)


def answer(data, live, found):
    chosen, singles, steps = flipper.pick(settings(data), None, live, orders(data), found)
    return dict(set=[summary(r, s) for r, s in zip(chosen, steps)], singles=[summary(r) for r in singles[:25]],
                orders=[o for s in steps for o in flipper.placed(s)], age=time.time() - history.newest())
