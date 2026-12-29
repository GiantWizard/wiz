"""How competition is measured.

You place an order, log off, and come back hours later. While you're gone you're only
filled while nobody has a better price, so for every moment in the past we ask: had
your order been there, how many units would have reached it?

    units you'd get = units traded while the best price was no better than yours

Other players' undercutting, and prices drifting back to you, are already in that
history. What isn't is rivals reacting to YOU, which REACTION covers.
"""

import math
from statistics import median

STEP_PRICE = 0.1   # smallest price step

# A replay can't show rivals answering YOUR order, so its fills are cut to what real
# players got after taking the top spot on the same items (4 days, ~420 items):
REACTION = 0.75        # going 0.1 past the best price (measured 0.75-0.93)
REACTION_EAGER = 0.6   # going EAGER of the spread past it (0.55 buying, 0.76 selling).
PUMP_KEPT = 0.55       # share of a jump in the asking price (in log terms) left a day later
EAGER = 0.05           # Fills ~30-50% more than 0.1 past, for 5% of the spread per side.


def prices(item, i, eager):
    """(your buy order, your sell offer) placed at step i."""
    extra = STEP_PRICE + (EAGER * max(0.0, item.offer[i] - item.order[i]) if eager else 0)
    return item.order[i] + extra, item.offer[i] - extra


def usual_offer(item, start, stop):
    return median(item.offer[start:stop:6])


def likely_offer(offer, usual):
    """What an asking price is worth to you once your goods are ready. One that jumped
    above its 3-day norm, by manipulation or not, falls back: 65-170% above, it was down
    26% a day later, and further above, 48% (840 items, 23-27 December). High buy orders
    mostly held, and low prices didn't bounce much, so only this case counts."""
    return offer if offer <= usual else usual * (offer / usual) ** PUMP_KEPT


def matched(bought, sold, window=3):
    """Share of trades that look like the same units going straight through: bought and
    sold in equal amounts within 15 minutes, beyond what chance explains. Nearly all of
    Duplex IV's are (92%), while its offers sit untouched at 8M; a normal item has 6%.
    We can't see what price those trades were at, so they don't count as customers."""
    n = len(bought) // window
    b, s = ([sum(x[i * window:(i + 1) * window]) for i in range(n)] for x in (bought, sold))
    total = min(sum(b), sum(s))
    if n < 72 or not total:
        return 0.0
    overlap = lambda shift: sum(min(b[i], s[(i + shift) % n]) for i in range(n)) / total
    shifts = range(24, n - 24, max(1, n // 8))  # hours apart, so any overlap is chance
    return max(0.0, overlap(0) - sum(map(overlap, shifts)) / len(shifts))


def share(ours, now, later, low, high):
    """Share of one 5-minute step you're first. Prices are 'higher = better' here."""
    if high <= ours:
        return 1.0
    if low > ours:
        return 0.0
    return min(.75, max(.25, ((now <= ours) + (later <= ours)) / 2))


def bought(item, start, steps, price, units, reaction=REACTION):
    """Units your buy order at `price` gets in `steps` steps, up to `units`."""
    got, p = 0.0, price + STEP_PRICE / 2
    for i in range(start, start + steps):
        if item.sold[i] and item.order_low[i] <= p:
            got += reaction * item.sold[i] * share(
                p, item.order[i], item.order[i + 1], item.order_low[i], item.order_high[i])
            if got >= units:
                return units
    return got


def sold(item, start, steps, price, units, reaction=REACTION):
    """Units your sell offer at `price` sells in `steps` steps, up to `units`."""
    got, p = 0.0, price - STEP_PRICE / 2
    for i in range(start, start + steps):
        if item.bought[i] and item.offer_high[i] >= p:
            got += reaction * item.bought[i] * share(
                -p, -item.offer[i], -item.offer[i + 1], -item.offer_high[i], -item.offer_low[i])
            if got >= units:
                return units
    return got


def typical_fills(item, start, stop, steps):
    """Average units a big order would get between two visits: (buying, selling)."""
    visits = range(start, stop - steps, max(1, steps // 2))
    if not visits:
        return 0.0, 0.0
    inf = float("inf")
    return (sum(bought(item, i, steps, item.order[i] + STEP_PRICE, inf) for i in visits) / len(visits),
            sum(sold(item, i, steps, item.offer[i] - STEP_PRICE, inf) for i in visits) / len(visits))


class Footprint:
    """How your own trades move the market.

    Units that fill you are units other buyers miss, so they bid higher; what you sell
    pushes sell offers down. Measured on 4 days of prices: taking an hour of an item's
    usual trades moves its price by about IMPACT x spread^0.55 (0.2% for a 2% spread,
    1.2% for 60%), the other side by a third of that, and it hadn't faded 48 hours
    later. So it adds up for as long as you keep trading the item.
    """
    IMPACT = 0.016
    OTHER_SIDE = 1 / 3

    def __init__(self, items, start, stop):
        self.items, self.start, self.stop = items, start, stop
        self.usual, self.moved, self.shifts = {}, {}, {}

    def shift(self, name):
        """What to multiply (order prices, offer prices) by."""
        return self.shifts.get(name, (1.0, 1.0))

    def trade(self, name, bought=0.0, sold=0.0, instant=False):
        """Record units you bought or sold, by order or instantly."""
        if name not in self.usual:
            it, a, b = self.items[name], self.start, self.stop
            hours = (b - a) / 12
            spread = sum(math.log(max(1.001, y / x)) for x, y in zip(it.order[a:b:12], it.offer[a:b:12]))
            k = self.IMPACT * (spread / len(range(a, b, 12))) ** .55
            self.usual[name] = (k, max(sum(it.sold[a:b]) / hours, 1e-9), max(sum(it.bought[a:b]) / hours, 1e-9))
        k, into_orders, into_offers = self.usual[name]
        orders, offers = self.moved.get(name, (0.0, 0.0))
        if bought:  # by order you take instant-sells; instantly you take sell offers
            near = k * bought / (into_offers if instant else into_orders)
            orders, offers = ((orders + near * self.OTHER_SIDE, offers + near) if instant
                              else (orders + near, offers + near * self.OTHER_SIDE))
        if sold:
            near = k * sold / (into_orders if instant else into_offers)
            orders, offers = ((orders - near, offers - near * self.OTHER_SIDE) if instant
                              else (orders - near * self.OTHER_SIDE, offers - near))
        cap = lambda x: max(-3.0, min(3.0, x))  # 20x either way: that flip is dead anyway
        self.moved[name] = orders, offers = cap(orders), cap(offers)
        self.shifts[name] = math.exp(orders), math.exp(offers)
