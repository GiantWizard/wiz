# bz-flipper

A Hypixel SkyBlock bazaar flipper for people who log in every few hours, not every few
seconds. It gives you a to-do list for the next few minutes, chosen so nothing needs
touching until you're back. Needs Python 3.9 or newer and nothing else.

    python3 web.py                                      # opens http://localhost:8000

Leave that running: it keeps prices fresh in the background (about 30 minutes the first
time), so a new list takes under half a minute. Set your hours, minutes, coins and slots,
tick off steps as you go, and press "I placed these orders" at the end so the next list
won't tell you to outbid yourself. To use it from your phone at home, start it with
`--host 0.0.0.0` and open `http://<your computer's IP>:8000`. There's no login, so don't
put it on the open internet.

To put it on the internet instead, see [On Cloudflare](#on-cloudflare).

Or in the terminal:

    python3 flipper.py                                  # back in 3 hours, 5 minutes, 1B coins
    python3 flipper.py --hours 6 --coins 3000 --slots 28
    python3 flipper.py --hours 7 --sleep 10             # last visit before bed
    python3 flipper.py --skip MARSHROOM TUNGSTEN_KEY    # things you can't or won't flip
    python3 -m unittest

That updates prices first: about 30 minutes the first time, about 8 after that. Both
use Coflnet's history at half its rate limit and stop if refused. `--items 200` halves
the work.

## The craft finder

The front page: `finder.mjs`, run in your browser on live prices. Made for a few short visits
a day: place orders, leave, come back.

| What | Where in `finder.mjs` |
|---|---|
| **Competition** | `reachCurve`: how many units reach an order nobody touches while you're away, from nothing to a lot |
| **Batch size** | each size is tried against 64 such outcomes for every order; leftovers are instant-sold |
| **Depth**, both ways | `walk` climbs the sell offers, `dump` goes down the buy orders |
| **Recipe trees and the deep-tree penalty** | `cheapest`: making a part must save 4%, and each extra step costs `stepCost` |
| **Buy order or instant-buy**, per part | `modes` |
| **Pumped prices** | `pumped`: 10% above usual counts as the usual price; `maxSpread` drops unbelievable spreads |
| **Losses** | `maxLoss`: a flip may lose at most 6% of your coins if nothing sells and buy orders halve |
| **No junk** | `minEach`, `maxPile`: by default the page wants 30k profit per item and no more than 10,000 of anything |
| **Only what sells** | `maxShare`: at most a quarter of what all players instant-buy while you're away; `minWin`: at least a 50% chance of profit |
| **What to run together** | `choose`: shares coins and slots |

### Does it work?

In replays, yes. With real orders it hasn't been tested. It was finished and locked first, then
run on a new recording: 12.5 hours of every item, the night of 31 December 2026. One round is
buy, leave, sell, leave, so it takes twice the hours shown. Average profit a round over 8
starts, 1.2B coins, 21 slots:

| | 1 hour | 3 hours | 4 hours | 3 hours, half the fills |
|---|---|---|---|---|
| **This**, no limits | 38M | 72M | 81M | 43M |
| **This**, as the page starts | not run | 47M | not run | 30M |
| [BazaarLens](https://github.com/Brickiyy/bazaarlens)'s ranking | 7M | 22M | 28M | 12M |
| [FlipFlop](https://github.com/whatsaxis/flipflop)'s ranking | 8M | 11M | 8M | 8M |
| Random flips that look profitable | 4M | 4M | 5M | 0M |

The worst 3-hour round made 25M with the page's limits, 30M without. Rounds made 0-21% more
than predicted here (with half the fills, about 26% less without limits), but 28-38% less for an earlier version on another day, so don't count on the
predictions. The 8 starts
overlap, so this is closer to one or two tests than eight, all on one holiday night. Only the
ranking rules of those tools were tested, not the whole apps. Half the fills is the fairer guess if others keep
outbidding you.

The page's limits were chosen after seeing this recording, so their row isn't a clean test.

On the 9 hours after that (day of 1 January, 3 hours away), this made 56M without limits and 39M
with them, or 29M and 24M with half the fills. BazaarLens's ranking made 27M and 15M. The
formulas are at `/math` (`math.html`), with what was tried and left out: Poisson fills, mean
reversion, trends, and sizing by units per outbid (wiz's C10M and
[Minos](https://minos.bz/math)). Feeding measured outbid rates into `reachCurve` helped by day
(68M) but not at night, so it waits for more data; for now the page only shows them.

Recorded rivals can't react to you. Real new best prices are beaten in 2-3 minutes (median), and
replayed that way, with the page's limits, rounds made 28M at night and 24M by day: plan on that. So
`step` goes 1% of the gap past the best price instead of 0.1, which real rivals took 6-13 minutes
to beat (few orders, so not certain). At 6 minutes that makes 33M and 26M; if it buys no time it costs
up to 7%. Bayesian updating, a Hawkes-style burst model, survival
analysis and Kelly sizing were tested too, and made no clear difference.

Not covered: forge recipes, parts only sold on the auction house, and what you already hold or
have on order. After a game update run `build_crafts.py`. Run `usual.py` for half a day every
two weeks, or pumped prices go unnoticed. Tests: `node --test finder.test.mjs`.

## The older planner

At `/replay`. The rest of this file is about it.

## Where everything is

| What | Where |
|---|---|
| **Competition** while you're away | `competition.py`: `share`, `bought`, `sold` |
| **What your own trades do to prices** | `competition.py`: `Footprint` |
| **Direct flips and recipe trees** | `recipes.py`: `Trees`; `flips.py`: `find` |
| **Deep-tree cost** | `profit.py`: `Position.craft` (waits for the slowest ingredient) |
| **Profit per hour** | `profit.py`: `replay`, `Result.expected` |
| Instant buys and sells, depth | `profit.py`: `ladder_trade` |
| Your time per visit | `profit.py`: `effort` |
| Which flips to run together | `profit.py`: `choose` |
| Price history | `history.py` |
| Web page | `replay.html`, `service.py`, `web.py` |
| Cloudflare site | `cloudflare/` |
| Which books combine | `build_books.py` |
| Would it have worked? | `backtest.py` |

## On Cloudflare

The same page and the same Python, but the replaying happens in the visitor's browser,
because a free Worker only gets 10 ms of computing time. The Worker just collects price
history: about 550 items, one request a second for half of each minute. If Coflnet refuses, it
stops for a day.

1. In the Cloudflare dashboard, open Workers & Pages, create a Worker by importing this
   GitHub repository, and name it `bz-flipper`.
2. Set the root directory to `bz-flipper/cloudflare` and the production branch to the one
   this is on. Leave the deploy command as `npx wrangler deploy`.
3. Deploy, then wait about 2.5 hours for the first 3 days of prices.

Your settings and orders stay in your browser. Anyone with the link can use the page.
Run `python3 build_items.py` now and then to refresh which items it follows.

To try it locally: `cd cloudflare && npm install && npm run dev`.

## How it works

1. **Trees.** For each item, find the cheapest mix of buying and crafting its ingredients.
   Crafting includes the forge, combining books in an anvil and, as a side option, shard
   fusion. It can also sell to NPCs, within their 500M a day.
2. **Replay.** Run that flip over the past 3 days exactly as you would: visit, collect,
   craft, list, order again, log off. Your order only fills while nobody has a better
   price. Slow ingredients, prices that fall while you're away and spikes nobody trades
   at all cost you in the replay, so they need no penalty formulas.
3. **Rivals.** A replay can't show others answering your order, so fills are cut to what
   real players got after taking the top spot (x0.75, or x0.6 when paying extra).
4. **You.** What you buy, other buyers miss, so they bid higher; what you sell pushes
   offers down. Taking an hour of an item's usual trades moves its price 0.2% (2%
   spread) to 1.2% (60% spread), and it hadn't faded two days later, so it adds up. The
   flipper also remembers the orders it gave you, so it never tells you to outbid
   yourself.
5. **Fake demand.** Some items' trades are the same units bought and sold in matching
   bursts while the listed offers sit untouched. Those buyers were never going to reach
   you, so such trades are ignored (`competition.py`: `matched`).
   **Pumped prices.** An asking price 65-170% above its 3-day norm was down 26% a day
   later, so jumps are only partly believed (`likely_offer`).
6. **Paying extra.** It also tries going 5% of the spread past the best price. Real
   orders that did filled 37-50% more than ones 0.1 past it.
7. **Luck.** Out of thousands of flips the best-looking are partly lucky, so erratic
   ones are marked down (`Result.expected`).
8. **No junk.** Nothing that sells for under 100k each (you can change that), makes under
   700k an hour, needs over a third of your coins, over an inventory (2,304) of any one
   item or over 40 anvil combines. The forge is off unless you pass `--forge-slots`.
9. **Your set.** The best mix for your coins, order slots and minutes.

## Backtest

Settings were tuned on 20-24 December 2026 and tested on 25-27 December. Coins per day,
visiting around the clock (margin x volume, the usual ranking, made 119M in the first row):

| Visit every | Minutes per visit | 1B coins, 14 slots | 3B coins, 28 slots |
|---|---|---|---|
| 3 hours | 5 | 318M (predicted 262M) | 394M (predicted 352M) |
| 3 hours | 10 | 368M (predicted 313M) | 562M (predicted 493M) |
| 3 hours | 20 | 433M (predicted 396M) | 653M (predicted 587M) |
| 6 hours | 15 | 282M (predicted 245M) | not run |

Only a few combinable books had history then, and fusions weren't included.

The tables here are from before the "No junk" rules, with the forge. With 1B coins, 21
slots, no forge and at most an inventory of each item, plans made at 32 moments on 25-28
December, buying for 12 hours and selling for 24, made the same profit with the price, size
and one-third rules as without them. Flips that lost money went from 1.1% to 0.6%.

With fewer check-ins, on 24-29 December (20 minutes each, coins per day):

| Check-ins a day | 1B coins, 14 slots | 3B coins, 28 slots |
|---|---|---|
| 1 | 40M | 69M |
| 2, every 12 hours | 185M | 252M |
| 3, 7 hours apart and 10 asleep | 223M | 360M |

Order slots matter most: 3 check-ins with 3B coins but only 14 slots made 207M. The sleep
option (`--sleep 10`) enlarges the last orders of the day as far as your coins allow, which
added about 1%. Bidding deeper into the spread, a week of history instead of three days
and searching more flips didn't help with 2 check-ins.

The first, unseen test made 510M at 3 hours with 1B coins, but ignored how your own
trades move prices. Adding that, forge limits and the fake demand check gave this table.
Ice Cold II, the best earner before that check, turned out to be 86% matched trades. The
price effect was measured on the tuning days only, but the test days had been seen by then.

What this can't show:

- **Real rivals.** In the first test, if your orders filled half as often as assumed,
  3-hour visits made 277M instead of 510M.
- **Your real effect on prices.** It's an average over all items; yours may move more.
- **Other weeks.** It's three days around Christmas.
- **Every item.** 840 were tested, picked by how good they looked on 28 December, which
  flatters the result somewhat. Price depth also came from that day.
- **Your time.** Seconds per click and per inventory are guesses (top of `profit.py`).

## Limits

- Doesn't know what you've unlocked: needed collections are printed, use `--skip`.
- The terminal version assumes you placed the orders it listed last time.
- Doesn't know what you hold: "top up to" means including what you already have.
- No auction house.
- Shard fusions come from 2025 recipes and are unconfirmed: check the machine's preview.
- Combining a book is assumed to take 3 seconds (`PER_COMBINE` in `profit.py`).
- Recipes, books, fusions and NPC prices are from December 2026. Refresh them with
  `build_recipes.py`, `build_books.py`, `build_fusions.py` and `build_npc.py`.
