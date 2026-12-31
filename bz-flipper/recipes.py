"""Recipe trees: the cheapest way to get an item, by order, instantly, or crafting.

Always takes the cheapest source left. When one runs out (your buy order only fills
so fast, a price level only holds so much) the next takes over, so an ingredient can
be part bought and part crafted.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Units you instant-buy or sell come out of standing orders, and only this share of
# them comes back per hour. Measured 0 to 0.5.
REFILL = 0.15
FORGE = ("forge", "")
NPC_CAP = 500e6  # most coins NPCs pay you per day


@dataclass
class Quote:
    buy: float               # price for your buy order
    sell: float              # price for your sell offer
    bought_per_hour: float   # what you'd be filled, competition included
    sold_per_hour: float
    orders: list = field(default_factory=list)  # price levels to instant-sell into
    offers: list = field(default_factory=list)  # price levels to instant-buy from
    npc: float = 0.0         # what an NPC pays, without tax or competition


def bazaar_id(item):
    return re.sub(r"^(.+);(\d+)$", r"ENCHANTMENT_\1_\2", item)


def load(folder=Path(__file__).parent):
    """item -> recipe, including shard fusions and two books combining into the next level."""
    # Recipes call a book NAME;4, the bazaar calls it ENCHANTMENT_NAME_4
    book = {bazaar_id(item): {**r, "inputs": {bazaar_id(i): n for i, n in r["inputs"].items()}}
            for item, r in json.loads((folder / "recipes.json").read_text()).items()}
    book.update(json.loads((folder / "fusions.json").read_text()))
    for enchant, top in json.loads((folder / "books.json").read_text()).items():
        for n in range(2, top + 1):
            book.setdefault(f"ENCHANTMENT_{enchant}_{n}", {
                "makes": 1, "inputs": {f"ENCHANTMENT_{enchant}_{n - 1}": 2}, "combine": True})
    return book


def npc_prices(folder=Path(__file__).parent):
    return json.loads((folder / "npc.json").read_text())


@dataclass
class Way:
    """Making `units` per hour. uses: ("order", item) or (level, item) -> units/hour."""
    units: float = 0
    profit: float = 0       # coins per hour if nothing had to wait
    cost: float = 0         # coins per hour spent
    uses: Counter = field(default_factory=Counter)
    crafts: Counter = field(default_factory=Counter)
    sales: Counter = field(default_factory=Counter)  # "offer" or "instant" -> units/hour
    limit: dict = field(default_factory=dict)        # what each source could supply
    depth: int = 0


class Trees:
    def __init__(self, recipes, quotes, tax=0.0125, max_depth=4, forge_slots=5):
        self.recipes, self.quotes, self.tax = recipes, quotes, tax
        self.max_depth, self.forge_slots = max_depth, forge_slots

    def capacity(self, source):
        how, item = source
        if source == FORGE:
            return self.forge_slots
        q = self.quotes[item]
        return q.bought_per_hour if how == "order" else q.offers[how][1] * REFILL

    def cheapest(self, item, used, depth, making=(), slot_hour=0.0):
        """(steering cost, sources, crafts, levels) for one more unit, or None.
        `making` stops loops like block -> ingot -> block."""
        best = None
        q = self.quotes.get(item)
        if q:
            left = lambda s: self.capacity(s) - used[s] > 1e-9
            if left(("order", item)):
                best = (q.buy, {("order", item): 1.0}, {}, 0)
            for n, (price, _) in enumerate(q.offers):
                if best and price >= best[0]:
                    break
                if left((n, item)):
                    best = (price, {(n, item): 1.0}, {}, 0)
                    break
        r = self.recipes.get(item)
        if not depth or not r or item in making:
            return best
        forge = r.get("forge_seconds", 0) / 3600 / r["makes"]
        if forge and self.forge_slots - used[FORGE] <= 1e-9:
            return best
        cost, uses, crafts, deep = slot_hour * forge, Counter(), Counter({item: 1 / r["makes"]}), 0
        if forge:
            uses[FORGE] = forge
        for part, amount in r["inputs"].items():
            sub = self.cheapest(part, used, depth - (not r.get("combine")), making + (item,), slot_hour)
            if sub is None:
                return best
            k = amount / r["makes"]
            cost += k * sub[0]
            for s, x in sub[1].items():
                uses[s] += k * x
            for s, x in sub[2].items():
                crafts[s] += k * x
            deep = max(deep, sub[3])
        return (cost, uses, crafts, deep + 1) if best is None or cost < best[0] else best

    def fill(self, item, slot_hour=0.0, rounds=60, npc=False):
        """Make and sell units while the next one still earns something. Fills your
        sell offer first; what it can't take is instant-sold down the buy orders."""
        q = self.quotes[item]
        buyers = [("offer", q.sell, q.sold_per_hour)]
        buyers += [("instant", price, units * REFILL) for price, units in q.orders]
        buyers = [[how, p * (1 - self.tax), n] for how, p, n in buyers if n > 1e-9]
        if npc:
            buyers = [["npc", q.npc, NPC_CAP / 24 / q.npc]]
        buyers.sort(key=lambda b: -b[1])
        way, used = Way(), Counter()
        for _ in range(rounds):
            if not buyers:
                break
            how, price, room = buyers[0]
            unit = self.cheapest(item, used, self.max_depth, (), slot_hour)
            if unit is None or unit[0] >= price:
                break
            steer, uses, crafts, depth = unit
            coins = steer - slot_hour * uses.get(FORGE, 0)
            n = min([room] + [(self.capacity(s) - used[s]) / k for s, k in uses.items()])
            for s, k in uses.items():
                used[s] += n * k
            for s, k in crafts.items():
                way.crafts[s] += n * k
            way.units += n
            way.cost += n * coins
            way.profit += n * (price - coins)
            way.sales[how] += n
            way.depth = max(way.depth, depth)
            buyers[0][2] -= n
            if buyers[0][2] <= 1e-9:
                buyers.pop(0)
        way.uses = used
        way.limit = {s: self.capacity(s) for s in used}
        return way

    def best(self, item):
        """If the forge is the bottleneck, also try valuing forge time, which steers
        it to where it earns most."""
        way = self.fill(item)
        if way.uses[FORGE] < self.forge_slots * .99:
            return way
        return max([way] + [self.fill(item, v) for v in (5e4, 1e5, 2e5, 4e5, 8e5)],
                   key=lambda w: w.profit)
