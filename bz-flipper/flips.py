"""Finds flips: builds the cheapest way to make each item, then replays it at several
sizes, buying and selling by order or instantly."""

import math
from dataclasses import replace

import competition
from profit import Plan, replay
from recipes import NPC_CAP, Quote, Trees, npc_prices

SIZES = (.1, .2, .35, .7, 1.4, 2.8)
STYLES = (("order", "offer"), ("order", "instant"), ("instant", "offer"))
NPC_STYLES = (("order", "npc"), ("instant", "npc"))


def quotes(items, start, stop, hours):
    """Average prices and fills per item over the past."""
    out, steps, npc = {}, round(hours * 12), npc_prices()
    for name, item in items.items():
        buying, selling = competition.typical_fills(item, start, stop, steps)
        n = stop - start
        out[name] = Quote(sum(item.order[start:stop]) / n, sum(item.offer[start:stop]) / n,
                          buying / hours, selling / hours, npc=npc.get(name, 0.0))
    return out


def plans(prices, recipes, hours, tax, forge_slots, minutes, max_depth):
    """The best tree per item, before replaying it."""
    # Per visit, a forge slot does one job that runs while you're away, plus quick ones
    # that finish while you're there.
    book = {}
    for item, r in recipes.items():
        if "forge_seconds" in r:
            long = r["forge_seconds"] / 3600
            jobs = min(1, hours / long) + (minutes * 60 // r["forge_seconds"])
            r = dict(r, forge_seconds=3600 * hours / jobs)
        book[item] = r
    trees = Trees(book, prices, tax, max_depth, forge_slots)
    ways = [(item, trees.best(item), 0.0) for item in prices]
    ways += [(item, trees.fill(item, npc=True), q.npc) for item, q in prices.items() if q.npc]
    for item, way, npc in ways:
        if way.profit <= 0:
            continue
        needs = {i: n / way.units for (_, i), n in way.uses.items() if i}
        crafts = {i: n / way.units for i, n in way.crafts.items()}
        jobs = sum(n for i, n in crafts.items() if "forge_seconds" in recipes[i])
        load = sum(n * book[i]["forge_seconds"] for i, n in crafts.items() if "forge_seconds" in recipes[i])
        slow = [recipes[i]["forge_seconds"] / 3600 for i in crafts
                if recipes[i].get("forge_seconds", 0) > minutes * 60]
        yield Plan(item, needs, crafts, way.units * hours, forge_jobs=jobs,
                   forge=load / (3600 * hours * forge_slots),
                   forge_visits=sum(math.ceil(h / hours) for h in slow), depth=way.depth,
                   npc=npc, npc_share=npc / (NPC_CAP * hours / 24)), way.profit


def without_own_item(plan):
    """A tree can part-buy the item it makes. That's fine by order, but instant-buying
    it to list it again is a loss, so then craft every unit."""
    own = plan.needs.get(plan.item, 0)
    if not own:
        return plan
    if own > .999:
        return None
    rest = {i: n / (1 - own) for i, n in plan.needs.items() if i != plan.item}
    return replace(plan, needs=rest, crafts={i: n / (1 - own) for i, n in plan.crafts.items()},
                   forge_jobs=plan.forge_jobs / (1 - own), forge=plan.forge / (1 - own))


def still_pays(plan, items, now, i, buy, sell, tax):
    """Does it make money at the latest prices, once any pumped asking price has fallen back?"""
    if sell == "npc":
        return True
    cost = sum(k * (now[x].buy if buy == "order" else items[x].offer[i]) for x, k in plan.needs.items())
    return (now[plan.item].sell if sell == "offer" else now[plan.item].buy) * (1 - tax) > cost


def find(items, recipes, ladders, start, stop, hours, tax=.0125, forge_slots=5, minutes=5,
         max_depth=4, keep=400, part=0, parts=1):
    """Every option worth considering, as replayed Results. `parts` splits the work."""
    ranked = sorted(plans(quotes(items, start, stop, hours), recipes, hours, tax, forge_slots,
                          minutes, max_depth), key=lambda x: -x[1])
    out = []
    now = {i: Quote(x.order[stop - 1], competition.likely_offer(x.offer[stop - 1], competition.usual_offer(x, start, stop)), 0, 0)
           for i, x in items.items()}
    for plan, _ in ranked[:keep][part::parts]:
        for buy, sell in NPC_STYLES if plan.npc else STYLES:
            base = without_own_item(plan) if buy == "instant" and not plan.npc else plan
            if not base or not still_pays(base, items, now, stop - 1, buy, sell, tax):
                continue
            base = replace(base, buy=buy, sell=sell, bulk=max(
                1, *base.needs.values(), *(n * recipes[i].get("makes", 1) for i, n in base.crafts.items())))
            if base.most < 1:
                continue  # even one takes more than an inventory of something
            most = min(base.most, 1 / max(base.forge, base.npc_share, 1e-12))
            for eager in (False, True):
                for k in SIZES:
                    size = min(most, max(1.0, plan.size * k))
                    p = replace(base, size=size, eager=eager)
                    r = replay(p, items, ladders, start, stop, hours, tax)
                    if not r or r.profit_per_hour <= 0:
                        break  # a loss at this size only gets worse at bigger ones
                    if r.expected > 0:
                        out.append(r)
    return out
