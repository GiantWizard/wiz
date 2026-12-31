#!/usr/bin/env python3
"""Run this when you log in. It prints a to-do list for the next few minutes, chosen so
nothing needs touching until you're back. web.py shows the same thing in a browser."""

import argparse
import copy
import json
import math
import time
from dataclasses import dataclass, field, replace

import competition
import flips
import history
import market
import recipes
from profit import MAX_ORDER, choose, effort

DAYS = 3  # of history to replay
YOURS = history.FOLDER / "your_orders.json"  # what the last to-do list told you to place


@dataclass
class Settings:
    hours: float = 3          # between check-ins
    sleep: float = 0          # going to sleep: hours until the next check-in, if longer
    minutes: float = 5        # you want to spend now
    coins: float = 1e9
    slots: int = 14           # bazaar order slots
    forge_slots: int = 0      # 0: no forge flips
    min_price: float = 100_000   # skip items that sell for less each
    min_profit: float = 700_000  # skip flips that make less an hour
    max_share: float = 1 / 3     # most of your coins in one flip
    tax: float = .0125
    max_depth: int = 4        # deepest recipe tree
    skip: list = field(default_factory=list)  # items you can't or won't flip


def yours():
    return json.loads(YOURS.read_text()) if YOURS.exists() else []


def remember(placed):
    YOURS.parent.mkdir(exist_ok=True)
    YOURS.write_text(json.dumps(placed))


def without_yours(live, yours):
    """Changes `live`: takes the orders you placed last time out of the book, or you'd be told to
    outbid yourself. Returns {(item, side): price} for those still first in line."""
    first = {}
    for item, side, price in yours:
        levels = live.get(item, {}).get(side, [])
        at = [n for n, x in enumerate(levels) if abs(x["pricePerUnit"] - price) < .05]
        if not at or levels[at[0]]["orders"] > 1:
            continue  # gone, or shared with someone else's order at the same price
        if at[0] == 0:
            first[item, side] = price
        if len(levels) > 1:
            del levels[at[0]]
    return first


def coins(x):
    return f"{x:,.1f}" if x < 1e6 else f"{x / 1e6:,.2f}M"


def table(results, limit):
    rows = [("Item", "How", "Profit/hr", "Coins", "Slots", "Your time", "Visits up")]
    for r in results[:limit]:
        p = r.plan
        how = ((f"craft x{p.depth}" if p.crafts else "direct") + (", instant-buy" if p.buy == "instant" else "")
               + {"offer": "", "instant": ", instant-sell", "npc": ", sell to NPC"}[p.sell])
        rows.append((p.item, how, coins(r.expected), coins(r.coins), str(r.slots), f"{r.seconds:.0f}s",
                     f"{sum(x > 0 for x in r.profits)}/{len(r.profits)}"))
    widths = [max(map(len, c)) for c in zip(*rows)]
    return "\n".join("  ".join(c.ljust(w) if i < 2 else c.rjust(w) for i, (c, w) in enumerate(zip(row, widths)))
                     for row in rows)


def quote(product, eager):
    """(your buy order, your sell offer) at live prices."""
    now = history.Item()
    now.order, now.offer = [product["sell_summary"][0]["pricePerUnit"]], [product["buy_summary"][0]["pricePerUnit"]]
    return competition.prices(now, 0, eager)


def margin_now(plan, live, tax, usual=math.inf):
    """Share of the cost you'd make at live prices. `usual` is the item's normal asking price."""
    cost = sum(k * (quote(live[x], plan.eager)[0] if plan.buy == "order"
                    else live[x]["buy_summary"][0]["pricePerUnit"]) for x, k in plan.needs.items())
    if plan.sell == "npc":
        return plan.npc / cost - 1
    out = (competition.likely_offer(quote(live[plan.item], plan.eager)[1], usual) if plan.sell == "offer"
           else live[plan.item]["sell_summary"][0]["pricePerUnit"])
    return out * (1 - tax) / cost - 1


def todo(r, live, book, tax, first):
    """One flip's steps, in the order you'd click them: [{do, item, amount, price, note}]."""
    p = r.plan

    def step(do, item, amount=None, price=None, note=""):
        return dict(do=do, item=item, amount=amount and max(1, round(amount)),
                    price=price and round(price, 1), note=note)

    def order(do, item, side, price, amount=None, note=""):
        if (item, side) in first:
            return step("keep " + do, item, amount, first[item, side], "yours is still first; re-place only to add more")
        return step(do, item, amount, price, note)

    buys, crafts = [], []
    for item, k in p.needs.items():
        want = math.ceil(p.batch * k - 1e-6)  # always whole crafts
        if p.buy == "order":
            split = f"as {math.ceil(want / MAX_ORDER)} orders" if want > MAX_ORDER else ""
            buys.append(order("buy order", item, "sell_summary", quote(live[item], p.eager)[0], want, split))
        else:
            buys.append(step("instant-buy", item, want, live[item]["buy_summary"][0]["pricePerUnit"], "price of the best offer"))
    anvil = [i for i in p.crafts if book[i].get("combine")]
    if anvil:  # one step, however many levels it goes through
        made = p.item if p.item in anvil else anvil[0]
        each = sum(p.crafts[i] for i in anvil) / p.crafts[made]
        crafts.append(step("combine", made, p.crafts[made] * p.crafted, note=f"about {each:.0f} anvil combines each"))
    for item in reversed(list(p.crafts)):  # ingredients before what they go into
        if item in anvil:
            continue
        need = book[item].get("requires", "").replace("Requires: ", "")
        do = "forge" if "forge_seconds" in book[item] else "fuse" if "fuse" in book[item] else "craft"
        note = need and f"needs {need}"
        if do == "fuse":
            parts = " + ".join(f"{n} {i[6:].replace('_', ' ').title()}" for i, n in book[item]["inputs"].items())
            note = f"{parts}; old recipe, so check the machine's preview before buying"
        crafts.append(step(do, item, p.crafts[item] * p.crafted * book[item]["makes"], note=note))
    if p.sell == "offer":
        sell = order("sell offer", p.item, "buy_summary", quote(live[p.item], p.eager)[1])
    elif p.sell == "npc":
        sell = step("npc-sell", p.item, price=p.npc, note="any NPC shop")
    else:
        sell = step("instant-sell", p.item, price=live[p.item]["sell_summary"][0]["pricePerUnit"], note="best buy order")
    if p.buy == "instant":  # bought now, so usable now
        return [step("collect", p.item), *buys, *crafts, sell]
    return [step("collect", p.item), *crafts, sell, *buys]


def placed(steps):
    """The orders a to-do list asks for, as `without_yours` wants them next time."""
    sides = {"buy order": "sell_summary", "sell offer": "buy_summary"}
    return [[s["item"], sides[s["do"].removeprefix("keep ")], s["price"]]
            for s in steps if s["do"].removeprefix("keep ") in sides]


def prepare(s, names, live, orders):
    """What's left to work with after your skips and your own orders are taken out."""
    skip = set(s.skip)
    book = {i: r for i, r in recipes.load().items()
            if i not in skip and (s.forge_slots or "forge_seconds" not in r)}
    live = {i: copy.deepcopy(p) for i, p in live.items() if i not in skip}  # changed below
    first = without_yours(live, orders)
    return [i for i in names or live if i in live], book, live, first


def search(s, names, live, orders, part=0, parts=1):
    """Replay every flip on the history we have. `part` of `parts` shares the work."""
    names, book, live, _ = prepare(s, names, live, orders)
    #  If the history is old, replay up to where it ends; live prices still decide the rest.
    end = min(time.time(), history.newest()) // history.STEP * history.STEP
    items = history.load(names, end - DAYS * 86400 + 3600, end)
    if not items:
        raise RuntimeError("No price history yet. Give the download a while.")
    found = flips.find(items, book, market.ladders(live), 0, len(next(iter(items.values())).offer) - 1,
                       s.hours, s.tax, max(1, s.forge_slots), s.minutes, s.max_depth, part=part, parts=parts)
    usual = {i: competition.usual_offer(x, 0, len(x.offer)) for i, x in items.items()}
    return [r for r in found if worth_it(r, s, live) and margin_now(r.plan, live, s.tax, usual[r.plan.item]) > 0]


def worth_it(r, s, live):
    """Big enough to bother with, and not too many eggs in one basket. Over 25-28 December
    these limits together cost no profit and halved the share of flips that lost money."""
    each = r.plan.npc if r.plan.sell == "npc" else live[r.plan.item]["buy_summary"][0]["pricePerUnit"]
    return each >= s.min_price and r.expected >= s.min_profit and r.coins <= s.coins * s.max_share


def overnight(chosen, s):
    """The same flips with bigger orders for a longer gap, as far as your coins and order
    slots go. Forge slots are full either way."""
    spare = s.coins - sum(r.coins for r in chosen)
    slots = s.slots - sum(r.slots for r in chosen)
    out = []
    for r in chosen:  # best first
        k = min(max(1, s.sleep / s.hours), 1 + spare / max(r.coins, 1),
                max(1, r.plan.most / r.plan.size), max(1, s.coins * s.max_share / max(r.coins, 1)))
        plan = replace(r.plan, size=r.plan.size * k)
        used, seconds = effort(plan)
        if k > 1 and not plan.forge_jobs and used - r.slots <= slots:
            spare, slots = spare - r.coins * (k - 1), slots - (used - r.slots)
            r = replace(r, plan=plan, coins=r.coins * k, slots=used, seconds=seconds)
        out.append(r)
    return out


def pick(s, names, live, orders, found):
    """(your set, best single flips, steps per flip in the set)"""
    _, book, live, first = prepare(s, names, live, orders)
    singles = {}
    for r in sorted(found, key=lambda r: -r.expected):
        if r.coins <= s.coins and r.slots <= s.slots and r.seconds <= s.minutes * 60:
            singles.setdefault(r.plan.item, r)
    chosen = overnight(choose(found, s.coins, s.slots, s.minutes * 60), s)
    return chosen, list(singles.values()), [todo(r, live, book, s.tax, first) for r in chosen]


def text(n, s):
    out = f"  {n}. {s['do']}"
    out += f" {s['amount']:,}" if s["amount"] else ""
    out += f" {s['item']}" + (f" at {s['price']:,.1f}" if s["price"] else "")
    return out + (f"  ({s['note']})" if s["note"] else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hours", type=float, default=3, help="hours between check-ins")
    ap.add_argument("--sleep", type=float, default=0, help="going to sleep: hours until your next check-in")
    ap.add_argument("--minutes", type=float, default=5, help="minutes you want to spend now")
    ap.add_argument("--coins", type=float, default=1000, help="coins you have, in millions")
    ap.add_argument("--slots", type=int, default=14, help="bazaar order slots (14, 21 or 28)")
    ap.add_argument("--min-price", type=float, default=100, help="skip items selling for under this many thousand")
    ap.add_argument("--forge-slots", type=int, default=0, help="0 for no forge flips")
    ap.add_argument("--tax", type=float, default=1.25, help="sell tax in percent (1.25, 1.125 or 1)")
    ap.add_argument("--max-depth", type=int, default=4, help="deepest recipe tree")
    ap.add_argument("--items", type=int, default=400, help="how many items to download history for")
    ap.add_argument("--skip", nargs="*", default=[], help="items you can't or won't flip")
    ap.add_argument("--limit", type=int, default=15, help="rows in the list of single flips")
    args = ap.parse_args()
    s = Settings(hours=args.hours, sleep=args.sleep, minutes=args.minutes, coins=args.coins * 1e6, slots=args.slots,
                 forge_slots=args.forge_slots, min_price=args.min_price * 1e3, tax=args.tax / 100,
                 max_depth=args.max_depth, skip=[i.upper() for i in args.skip])

    names = market.shortlist(market.fetch(), recipes.load(), s.tax, args.items)
    print(f"Updating {DAYS} days of prices for {len(names)} items (the first run is slow)...", flush=True)
    history.download(names, DAYS, progress=lambda line: print("  " + line, flush=True))
    age = (time.time() - history.newest()) / 3600
    if 3 < age < 1e5:
        print(f"Warning: price history is {age:.0f} hours old, so trust these less.")
    print("Replaying flips...", flush=True)
    try:
        live = market.fetch()
        chosen, singles, steps = pick(s, names, live, yours(), search(s, names, live, yours()))
    except RuntimeError as exc:
        raise SystemExit(exc)

    print("\nBEST SINGLE FLIPS that fit your limits\n" + table(singles, args.limit))
    print(f"\nYOUR SET: {coins(sum(r.expected for r in chosen))}/hr expected, "
          f"{coins(sum(r.coins for r in chosen))} coins, {sum(r.slots for r in chosen)} slots, "
          f"{sum(r.seconds for r in chosen) / 60:.1f} minutes, next visit in {max(s.hours, s.sleep):g}h\n" + table(chosen, 99))
    for r, todos in zip(chosen, steps):
        print(f"\n{r.plan.item}  (about {coins(r.expected)}/hr)")
        print("\n".join(text(n, x) for n, x in enumerate(todos, 1)))
    remember([o for todos in steps for o in placed(todos)])


if __name__ == "__main__":
    main()
