"""Profit per hour, by replaying each flip over the past few days exactly the way you'd
run it: visit, collect, craft, list, order again, log off.

Nothing is estimated with a penalty formula. A deep tree waits for its slowest
ingredient, a price that falls while you're away costs you, and a spike that nobody
trades at earns nothing, because that's what happens in the replay.
"""

import math
from dataclasses import dataclass, field

import competition
from competition import REACTION, REACTION_EAGER, Footprint

MAX_ORDER = 71_680   # most units one bazaar order can hold
MOST_ITEMS = 36 * 64  # one inventory: most of any one item to buy, make or sell per visit
MOST_COMBINES = 40    # anvil combines or fusions per flip per visit
REFILL = 0.15        # share of price levels you eat that comes back per hour (measured 0-0.5)

CAUTION = 1.0
RUNS = 3

# Your time per visit, in seconds. Judgement calls, not measured.
PER_ORDER = 12       # collect and re-place one order
PER_CRAFT = 8        # open one recipe and craft it
PER_LOAD = 10        # move one inventory of 36 stacks
PER_FORGE_JOB = 6
PER_COMBINE = 3      # two books into the anvil, or one shard fusion


@dataclass
class Plan:
    item: str
    needs: dict              # item -> units to buy per unit made (itself, for a direct flip)
    crafts: dict             # item -> times crafted per unit made
    size: float              # units to aim for per visit
    buy: str = "order"       # "order" or "instant"
    sell: str = "offer"      # "offer", "instant" or "npc"
    npc: float = 0.0         # NPC price per unit
    npc_share: float = 0.0   # share of a visit's part of the daily NPC limit, per unit
    eager: bool = False      # go 5% of the spread past the best price, not just 0.1
    forge_jobs: float = 0.0  # per unit made
    forge: float = 0.0       # share of all your forge slots used per unit made
    forge_visits: int = 0    # visits before a forged unit is ready; 0 = done while you wait
    depth: int = 0
    bulk: float = 1.0        # most of any one item handled per unit made

    @property
    def most(self):
        """Biggest size without hauling over MOST_ITEMS of one item or MOST_COMBINES."""
        combines = sum(n for i, n in self.crafts.items() if by_hand(i))
        return min(MOST_ITEMS / self.bulk, MOST_COMBINES / max(combines, 1e-9)) / (1.5 if self.buy == "order" else 1)

    @property
    def batch(self):
        """Whole units to hold ingredients for. Orders rarely fill completely, so they ask
        for half as much again; instant buys always do."""
        return max(1, math.floor(self.size * (1.5 if self.buy == "order" else 1) + 1e-6))

    @property
    def crafted(self):
        """Most units to craft per visit. Forge slots don't stretch."""
        return max(1, math.floor(self.size + 1e-6)) if self.forge_jobs else self.batch


@dataclass
class Result:
    plan: Plan
    profit_per_hour: float
    coins: float             # most coins tied up at once
    slots: int
    seconds: float           # your time per visit
    units_per_hour: float
    profits: list = field(default_factory=list, repr=False)  # per visit, stock at instant-sell value
    runs: int = 1            # overlapping replays `profits` came from

    @property
    def expected(self):
        """Profit per hour we'd bet on. The best-looking of thousands of flips are partly
        just lucky, so take off CAUTION standard errors: steady flips lose little,
        ones that lived off a single good visit lose a lot."""
        n = len(self.profits)
        if n < 2:
            return self.profit_per_hour
        mean = sum(self.profits) / n
        error = math.sqrt(sum((x - mean) ** 2 for x in self.profits) / (n - 1) / (n / self.runs))
        return self.profit_per_hour * (1 - CAUTION * error / mean) if mean > 0 else mean


def ladder_trade(levels, best, units, floor=None, ceiling=None):
    """Instant trade down (or up) the price levels: (units, coins).
    `levels` are (price relative to the best, units available)."""
    got = coins = 0.0
    for ratio, room in levels:
        price = best * ratio
        if got >= units or (floor and price < floor) or (ceiling and price > ceiling):
            break
        n = min(room, units - got)
        got, coins = got + n, coins + n * price
    return got, coins


class Position:
    """One flip being run: what you hold, and what's standing on the bazaar."""

    def __init__(self, plan, items, ladders, hours, tax, footprint):
        self.plan, self.items, self.tax, self.mine = plan, items, tax, footprint
        self.steps = round(hours * 12)
        self.reaction = REACTION_EAGER if plan.eager else REACTION
        back = 1 - math.exp(-REFILL * hours)
        self.asks = {i: [(r, u * back) for r, u in ladders.get(i, ((), ()))[1]] for i in plan.needs}
        self.bids = [(r, u * back) for r, u in ladders.get(plan.item, ((), ()))[0]]
        self.parts = dict.fromkeys(plan.needs, 0.0)
        self.made = self.cash = self.sold = 0.0
        self.orders, self.offer = {}, None  # price in the recording, price you pay or get, units
        self.forge_room = math.inf
        self.visits, self.forging = 0, []   # [(visit it is ready, units)]

    def quote(self, x, i):
        """((recorded, real) buy order price, (recorded, real) sell offer price). Real
        prices include what your own trades did to the market, which only ever counts
        against you: you can't pump a price and then profit from it."""
        order, offer = competition.prices(self.items[x], i, self.plan.eager)
        up, down = self.mine.shift(x)
        return (order, order * up if up > 1 else order), (offer, offer * down if down < 1 else offer)

    def best(self, x, i):
        """Best (buy order, sell offer) right now, for instant trades."""
        up, down = self.mine.shift(x)
        order, offer = self.items[x].order[i], self.items[x].offer[i]
        return order * up if up < 1 else order, offer * down if down > 1 else offer

    def margin(self, i):
        """(profit, cost) per unit if everything filled at this moment's prices."""
        p, cost = self.plan, 0.0
        for x, k in p.needs.items():
            cost += k * (self.quote(x, i)[0][1] if p.buy == "order" else self.best(x, i)[1])
        if p.sell == "npc":
            return p.npc - cost, cost
        out = self.quote(p.item, i)[1][1] if p.sell == "offer" else self.best(p.item, i)[0]
        return out * (1 - self.tax) - cost, cost

    def craft(self):
        n = math.floor(min([self.parts[x] / k for x, k in self.plan.needs.items()]) + 1e-6)
        n = min(n, self.forge_room)
        self.forge_room -= n
        for x, k in self.plan.needs.items():
            self.parts[x] -= n * k
        self.forging.append((self.visits + self.plan.forge_visits, n))
        self.made += sum(n for ready, n in self.forging if ready <= self.visits)
        self.forging = [f for f in self.forging if f[0] > self.visits]

    def stock(self):
        return self.made + sum(n for _, n in self.forging)

    def visit(self, i, buying=True):
        p = self.plan
        self.visits += 1
        self.forge_room = p.crafted if p.forge_jobs else math.inf  # units, this visit
        self.craft()
        margin, cost = self.margin(i)
        buying = buying and margin > 0 and self.stock() < (2 + p.forge_visits) * p.size
        self.orders = {}
        if buying:
            for x, k in p.needs.items():
                want = math.ceil(p.batch * k - 1e-6) - self.parts[x]
                if want <= 0:
                    continue
                if p.buy == "order":
                    self.orders[x] = (*self.quote(x, i)[0], want)
                else:
                    best = self.best(x, i)[1]
                    n, coins = ladder_trade(self.asks[x], best, want, ceiling=best * (1 + margin / cost / 2))
                    self.parts[x] += n
                    self.cash -= coins
                    self.mine.trade(x, bought=n, instant=True)
            if p.buy == "instant":
                self.craft()
        if p.sell == "instant" and self.made:
            n, coins = ladder_trade(self.bids, self.best(p.item, i)[0], math.floor(self.made),
                                    floor=cost / (1 - self.tax))
            self.made, self.sold = self.made - n, self.sold + n
            self.cash += coins * (1 - self.tax)
            self.mine.trade(p.item, sold=n, instant=True)
        if p.sell == "npc":
            n = math.floor(self.made)
            self.made, self.sold, self.cash = self.made - n, self.sold + n, self.cash + n * p.npc
        self.offer = self.quote(p.item, i)[1]

    def away(self, i):
        """What fills between this visit and the next."""
        for x, (recorded, price, units) in self.orders.items():
            n = competition.bought(self.items[x], i, self.steps, recorded, units, self.reaction)
            self.parts[x] += n
            self.cash -= n * price
            self.mine.trade(x, bought=n)
        if self.plan.sell == "offer" and self.made >= 1:
            recorded, price = self.offer
            n = competition.sold(self.items[self.plan.item], i, self.steps, recorded,
                                 math.floor(self.made), self.reaction)
            self.made, self.sold = self.made - n, self.sold + n
            self.cash += n * price * (1 - self.tax)
            self.mine.trade(self.plan.item, sold=n)

    def worth(self, i):
        """Coins so far if you instant-sold everything you hold right now."""
        held = self.stock() * self.best(self.plan.item, i)[0]
        return self.cash + (1 - self.tax) * (held + sum(n * self.best(x, i)[0] for x, n in self.parts.items()))

    def tied(self, i):
        """Coins in orders and stock."""
        return (sum(price * n for _, price, n in self.orders.values())
                + self.stock() * self.margin(i)[1]
                + sum(n * self.best(x, i)[0] for x, n in self.parts.items()))


def is_book(item):
    return item.startswith("ENCHANTMENT_")


def by_hand(item):
    """Made one at a time: books in the anvil, shards in the fusion machine."""
    return is_book(item) or item.startswith("SHARD_")


def effort(plan):
    """(order slots, seconds of your time) per visit."""
    orders = [plan.size * k for k in plan.needs.values()] if plan.buy == "order" else []
    if plan.sell == "offer":
        orders.append(plan.size)
    slots = sum(math.ceil(n / MAX_ORDER) for n in orders)
    # Books don't stack, so they fill an inventory 64 times as fast.
    moved = plan.size * sum(n * (64 if is_book(i) else 1)
                            for i, n in [(plan.item, 1), *plan.needs.items()]) / (36 * 64)
    combines = plan.size * sum(n for i, n in plan.crafts.items() if by_hand(i))
    recipes = sum(not by_hand(i) for i in plan.crafts)
    jobs = plan.size * plan.forge_jobs
    clicks = slots + (len(plan.needs) if plan.buy == "instant" else 0) + (plan.sell != "offer")
    return slots, (clicks * PER_ORDER + recipes * PER_CRAFT + combines * PER_COMBINE + moved * PER_LOAD
                   + jobs * PER_FORGE_JOB)


def replay(plan, items, ladders, start, stop, hours, tax):
    """Runs the flip over the past, starting at several times of day, so one lucky
    moment counts for less."""
    profits, coins, sold, runs = [], 0.0, 0.0, 0
    steps = round(hours * 12)
    for i in range(start, start + steps, max(1, steps // RUNS)):
        pos, last = Position(plan, items, ladders, hours, tax, Footprint(items, start, stop)), 0.0
        while i + steps < stop:
            pos.visit(i)
            coins = max(coins, pos.tied(i))
            pos.away(i)
            i += steps
            worth = pos.worth(i)
            profits.append(worth - last)
            last = worth
        sold += pos.sold
        runs += 1
    if not profits:
        return None
    slots, seconds = effort(plan)
    spent = len(profits) * hours
    return Result(plan, sum(profits) / spent, coins, slots, seconds, sold / spent, profits, runs)


def choose(results, coins, slots, seconds):
    """The best set that fits your coins, order slots, time per visit and forge. Ranks by
    profit per share of the first three used, tries several balances, keeps the best total.
    Two flips never share an item, because they'd compete for the same fills."""
    best, total = [], 0.0
    grid = [(a, b, c) for a in (0, .2, .5, 1) for b in (0, .2, .5, 1) for c in (0, .2, .5, 1) if a + b + c]
    for a, b, c in grid:
        price = lambda r: a * r.coins / coins + b * r.slots / slots + c * r.seconds / seconds + 1e-3
        picked, busy, left = [], set(), [coins, slots, seconds, 1.001, 1.001]
        for r in sorted(results, key=lambda r: -r.expected / price(r)):
            uses = set(r.plan.needs) | {r.plan.item}
            cost = (r.coins, r.slots, r.seconds, r.plan.size * r.plan.forge, r.plan.size * r.plan.npc_share)
            if r.expected > 0 and not uses & busy and all(x <= y for x, y in zip(cost, left)):
                picked.append(r)
                busy |= uses
                left = [y - x for x, y in zip(cost, left)]
        profit = sum(r.expected for r in picked)
        if profit > total:
            best, total = picked, profit
    return sorted(best, key=lambda r: -r.expected)
