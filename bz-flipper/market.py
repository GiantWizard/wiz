"""What's on the bazaar right now, from Hypixel's API (free, no key)."""

import json
import urllib.request

from recipes import Quote, Trees

URL = "https://api.hypixel.net/v2/skyblock/bazaar"


def fetch(everything=False):
    """item -> live data. The API names things by YOUR instant action, so
    sell_summary = players' buy orders and buy_summary = players' sell offers."""
    with urllib.request.urlopen(URL, timeout=20) as resp:
        products = json.load(resp)["products"]
    return {i: p for i, p in products.items() if everything or p["sell_summary"] and p["buy_summary"]}


def ladders(products):
    """item -> (buy orders, sell offers) as [(price relative to the best, units)]."""
    side = lambda s: [(x["pricePerUnit"] / s[0]["pricePerUnit"], x["amount"]) for x in s]
    return {i: (side(p["sell_summary"]), side(p["buy_summary"])) for i, p in products.items()}


def shortlist(products, recipes, tax, limit):
    """The items worth downloading history for: those that look good right now as a
    direct flip or a craft, plus their ingredients. Deliberately generous."""
    quotes = {}
    for i, p in products.items():
        week = p["quick_status"]
        quotes[i] = Quote(p["sell_summary"][0]["pricePerUnit"], p["buy_summary"][0]["pricePerUnit"],
                          .3 * week["sellMovingWeek"] / 168, .3 * week["buyMovingWeek"] / 168)
    trees, value = Trees(recipes, quotes, tax), {}
    for i, q in quotes.items():
        way = trees.best(i)
        direct = max(0, q.sell * (1 - tax) - q.buy) * min(q.bought_per_hour, q.sold_per_hour)
        value[i] = max(value.get(i, 0), direct, way.profit)
        for _, part in way.uses:
            if part:
                value[part] = max(value.get(part, 0), way.profit)
    return sorted((i for i in value if value[i] > 0), key=value.get, reverse=True)[:limit]
