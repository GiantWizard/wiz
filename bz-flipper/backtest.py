#!/usr/bin/env python3
"""Would this have worked? Walks through past days: at each re-pick it chooses flips
using only what was known then, and runs them visit by visit on what happened next.
What you still hold at the end counts at its instant-sell price."""

from dataclasses import dataclass

import flips
from competition import Footprint
from profit import Position, Result, choose, effort


@dataclass
class Setup:
    hours: float = 3          # between visits
    minutes: float = 5        # per visit
    coins: float = 1e9
    slots: int = 14
    tax: float = .0125
    forge_slots: int = 5
    max_depth: int = 4
    lookback: float = 72      # hours of history to replay when picking
    repick: float = 24        # hours between choosing again


def by_replay(items, recipes, ladders, start, stop, s):
    return flips.find(items, recipes, ladders, start, stop, s.hours, s.tax, s.forge_slots,
                      s.minutes, s.max_depth)


def by_formula(items, recipes, ladders, start, stop, s):
    """Average margin x fill speed for whole recipe trees, with no replay."""
    prices = flips.quotes(items, start, stop, s.hours)
    out = []
    for plan, profit in flips.plans(prices, recipes, s.hours, s.tax, s.forge_slots, s.minutes, s.max_depth):
        cost = sum(k * prices[i].buy for i, k in plan.needs.items())
        slots, seconds = effort(plan)
        out.append(Result(plan, profit, 2 * plan.size * cost, slots, seconds, plan.size / s.hours))
    return out


def by_volume(items, recipes, ladders, start, stop, s):
    """Margin now x units traded: the usual bazaar-flip ranking."""
    out, i = [], stop - 1
    for name, it in items.items():
        margin = it.offer[i] * (1 - s.tax) - it.order[i]
        units = min(sum(it.bought[start:stop]), sum(it.sold[start:stop])) / (stop - start) * 12
        if margin > 0 and units > 0:
            plan = flips.Plan(name, {name: 1}, {}, max(1, units * s.hours))
            slots, seconds = effort(plan)
            out.append(Result(plan, margin * units, 2 * plan.size * it.order[i], slots, seconds, units))
    return out


def fit(results, s):
    """Shrink flips that are too big for the budget, instead of losing them."""
    out = []
    for r in results:
        k = min(1, s.coins / 3 / max(r.coins, 1), s.minutes * 20 / max(r.seconds, 1))
        plan = flips.replace(r.plan, size=max(1, r.plan.size * k))
        slots, seconds = effort(plan)
        k = plan.size / r.plan.size
        out.append(Result(plan, r.profit_per_hour * k, r.coins * k, slots, seconds, r.units_per_hour * k))
    return out


def run(items, recipes, ladders, first, last, s, pick):
    """Returns (profit per hour predicted, [actual profit per visit], {item: coins made},
    most coins tied up). `first`/`last` index the 5-minute grid."""
    steps, live, retired = round(s.hours * 12), {}, []
    mine = Footprint(items, max(0, first - round(s.lookback * 12)), first)  # one market, all your flips
    predicted, count, visits, last_worth, peak = 0.0, 0, [], 0.0, 0.0
    for n, i in enumerate(range(first, last - steps, steps)):
        if n % round(s.repick / s.hours) == 0:
            start = max(0, i - round(s.lookback * 12))
            chosen = choose(pick(items, recipes, ladders, start, i, s), s.coins, s.slots, s.minutes * 60)
            predicted, count = predicted + sum(r.expected for r in chosen), count + 1
            keep = {}
            for r in chosen:
                key = (r.plan.item, r.plan.buy, r.plan.sell, r.plan.eager, tuple(r.plan.needs))
                if key in live:  # same flip again: carry on with what you hold
                    keep[key] = live.pop(key)
                    keep[key].plan = r.plan
                    keep[key].parts = {x: keep[key].parts.get(x, 0.0) for x in r.plan.needs}
                else:
                    keep[key] = Position(r.plan, items, ladders, s.hours, s.tax, mine)
            retired += live.values()  # stop buying, keep selling
            live = keep
        for p in live.values():
            p.visit(i)
        for p in retired:
            p.visit(i, buying=False)
        everyone = [*live.values(), *retired]
        peak = max(peak, sum(p.tied(i) for p in everyone))
        for p in everyone:
            p.away(i)
        worth = sum(p.worth(i + steps) for p in everyone)
        visits.append(worth - last_worth)
        last_worth = worth
    made = {}
    for p in everyone:
        made[p.plan.item] = made.get(p.plan.item, 0) + p.worth(i + steps)
    return predicted / count, visits, made, peak
