import random
import threading
import unittest
from dataclasses import replace
import urllib.error
import urllib.request
from unittest import mock

import backtest
import build_books
import competition
import flipper
import flips
import history
import recipes
import record
import service
import web
from history import Item, flow, on_grid
from profit import PER_COMBINE, Plan, Position, Result, choose, effort, ladder_trade, replay
from recipes import Quote, Trees


def item(order, offer, sold=0, bought=0, n=400):
    """An item whose prices and trade speeds are constants or per-step lists."""
    many = lambda x: list(x) if isinstance(x, (list, tuple)) else [x] * n
    it = Item()
    it.order, it.offer = many(order), many(offer)
    it.order_low = it.order_high = it.order
    it.offer_low = it.offer_high = it.offer
    it.sold, it.bought = many(sold), many(bought)
    return it


def q(buy, sell, bought=100, sold=100):
    return Quote(buy, sell, bought, sold)


def way(recipes, quotes, name, **kw):
    return Trees(recipes, quotes, tax=0, **kw).best(name)


class History(unittest.TestCase):
    def test_expiring_week_is_filled_from_neighbours(self):
        self.assertEqual(flow([0, 10, 20, 5, 15]), [10, 10, 10, 10, 10])

    def test_grid_uses_the_latest_row_and_rejects_holes(self):
        row = lambda t, p: [t, p + 1, p, p + 1, p + 1, p, p, 0, 0, 0, 0]
        it = on_grid([row(0, 5), row(290, 6), row(610, 7)], 0, 600)
        self.assertEqual(it.order, [5, 6, 6])
        self.assertIsNone(on_grid([row(0, 5)], 0, 36000))


    def test_a_refusal_stops_every_later_request(self):
        refuse = mock.Mock(side_effect=urllib.error.HTTPError("", 403, "blocked", None, None))
        with mock.patch("urllib.request.urlopen", refuse), mock.patch("time.sleep"):
            api = history.Coflnet()
            self.assertIsNone(api.get("A", 0, 1))
            self.assertIsNone(api.get("B", 0, 1))
        self.assertEqual(refuse.call_count, 1)


class Competition(unittest.TestCase):
    def test_only_filled_while_nobody_is_better(self):
        it = item([10, 10, 12, 12, 10, 10], 20, sold=100, n=6)
        it.order_high = [10, 12, 12, 12, 10, 10]
        got = competition.bought(it, 0, 4, 10.1, 1e9)
        #  first step whole, second half, then buried
        self.assertAlmostEqual(got, competition.REACTION * 150)
        self.assertEqual(competition.bought(it, 0, 4, 12.1, 1e9), competition.REACTION * 400)
        self.assertEqual(competition.bought(it, 0, 4, 12.1, 7), 7)

    def test_selling_mirrors_buying(self):
        it = item(5, [20, 20, 18, 18], bought=100, n=4)
        it.offer_low = [20, 18, 18, 18]
        self.assertAlmostEqual(competition.sold(it, 0, 3, 19.9, 1e9), competition.REACTION * 150)


    def test_your_trades_move_prices_against_you_and_add_up(self):
        mine = competition.Footprint({"X": item(10, 20, 100, 100)}, 0, 24)
        mine.trade("X", bought=1200)
        once = mine.shift("X")
        self.assertGreater(once[0], 1.005)
        self.assertGreater(once[0], once[1])
        mine.trade("X", bought=1200)
        self.assertAlmostEqual(mine.shift("X")[0], once[0] ** 2)
        mine.trade("X", sold=5000)
        self.assertLess(mine.shift("X")[1], 1)


    def test_trading_what_nobody_trades_is_hopeless_not_a_crash(self):
        mine = competition.Footprint({"X": item(10, 20)}, 0, 24)
        mine.trade("X", bought=1e6, instant=True)
        self.assertGreater(mine.shift("X")[1], 10)

    def test_your_own_trades_never_help_you(self):
        items = {"X": item(10, 20, 100, 100)}
        for bought, sold in ((5000, 0), (0, 5000)):
            mine = competition.Footprint(items, 0, 24)
            mine.trade("X", bought=bought, sold=sold)
            pos = Position(Plan("X", {"X": 1}, {}, 5), items, {}, 1, 0, mine)
            order, offer = pos.quote("X", 0)
            self.assertGreaterEqual(order[1], order[0])
            self.assertLessEqual(offer[1], offer[0])
            self.assertLessEqual(pos.best("X", 0)[0], 10)
            self.assertGreaterEqual(pos.best("X", 0)[1], 20)


class RecipeTrees(unittest.TestCase):
    def test_direct_flip(self):
        w = way({}, {"X": q(10, 20, 30, 50)}, "X")
        self.assertEqual((w.units, w.profit, w.depth), (30, 300, 0))

    def test_shared_ingredient_is_not_counted_twice(self):
        recipes = {"TOP": {"makes": 1, "inputs": {"MID": 1, "RAW": 10}},
                   "MID": {"makes": 1, "inputs": {"RAW": 10}}}
        w = way(recipes, {"RAW": q(1, 1.1), "TOP": q(900, 1000, 0)}, "TOP")
        self.assertAlmostEqual(w.units, 5)
        self.assertEqual(w.depth, 2)

    def test_splits_between_crafting_and_buying(self):
        recipes = {"X": {"makes": 1, "inputs": {"R": 1}}}
        w = way(recipes, {"X": q(10, 20, 30, 100), "R": q(5, 6, 40)}, "X")
        self.assertAlmostEqual(w.units, 70)
        self.assertAlmostEqual(w.profit, 40 * 15 + 30 * 10)

    def test_crafted_books_use_bazaar_names(self):
        r = recipes.load()["ENCHANTMENT_ULTIMATE_HABANERO_TACTICS_4"]
        self.assertEqual(r["inputs"]["STUFFED_CHILI_PEPPER"], 4)

    def test_loops_end(self):
        recipes = {"A": {"makes": 9, "inputs": {"B": 1}}, "B": {"makes": 1, "inputs": {"A": 9}}}
        way(recipes, {"A": q(1, 2), "B": q(9, 18)}, "B")


class Profit(unittest.TestCase):
    def flat(self, plan, items, ladders=None, visits=10):
        pos = Position(plan, items, ladders or {}, 1, 0, competition.Footprint(items, 0, 12))
        for v in range(visits):
            pos.visit(v * 12)
            pos.away(v * 12)
        return pos

    def test_direct_flip_buys_then_sells_next_visit(self):
        items = {"X": item(10, 20, 100, 100)}
        pos = self.flat(Plan("X", {"X": 1}, {}, 5), items, visits=1)
        self.assertEqual(pos.sold, 0)
        pos = self.flat(Plan("X", {"X": 1}, {}, 5), items)
        self.assertGreater(pos.sold, 30)
        #  never better than the prices before your own trades moved them
        self.assertLess(pos.cash, pos.sold * 19.9 - (pos.sold + pos.made + pos.parts["X"]) * 10.1)

    def test_craft_waits_for_its_slowest_ingredient(self):
        items = {"A": item(1, 2, 100), "B": item(1, 2, 0.1), "X": item(50, 99, 0, 100)}
        pos = self.flat(Plan("X", {"A": 1, "B": 1}, {"X": 1}, 5), items)
        self.assertLessEqual(pos.sold + pos.made, 12)

    def test_long_forge_jobs_are_not_ready_until_later(self):
        items = {"A": item(1, 2, 100), "X": item(50, 99, 0, 100)}
        plan = Plan("X", {"A": 1}, {"X": 1}, 5, forge_visits=3)
        self.assertEqual(self.flat(plan, items, visits=4).sold, 0)
        self.assertGreater(self.flat(plan, items, visits=6).sold, 0)

    def test_set_shares_one_forge(self):
        r = lambda i: Result(Plan(i, {i: 1}, {}, 1, forge=.6), 5, 1, 1, 1, 1)
        self.assertEqual(len(choose([r("A"), r("B")], 99, 99, 99)), 1)

    def test_never_instant_buys_the_item_it_sells(self):
        p = flips.without_own_item(Plan("X", {"X": .5, "A": 1}, {"X": .5}, 4))
        self.assertEqual((p.needs, p.crafts), ({"A": 2}, {"X": 1}))
        self.assertIsNone(flips.without_own_item(Plan("X", {"X": 1}, {}, 4)))

    def test_stops_buying_when_the_spread_closes(self):
        items = {"X": item([10] * 24 + [30] * 376, [20] * 24 + [31] * 376, 100, 0)}
        pos = Position(Plan("X", {"X": 1}, {}, 5), items, {}, 1, .0125, competition.Footprint(items, 0, 12))
        pos.visit(0)
        self.assertTrue(pos.orders)
        items["X"].offer[24] = 30.1
        pos.visit(24)
        self.assertFalse(pos.orders)

    def test_a_spike_nobody_trades_at_earns_nothing(self):
        r = replay(Plan("X", {"X": 1}, {}, 5), {"X": item(10, 1e6, 100, 0)}, {}, 0, 300, 1, 0)
        self.assertLessEqual(r.profit_per_hour, 0)

    def test_instant_trades_walk_the_levels(self):
        levels = [(1, 10), (.9, 10), (.1, 1000)]
        self.assertEqual(ladder_trade(levels, 100, 15), (15, 1450))
        self.assertEqual(ladder_trade(levels, 100, 500, floor=50), (20, 1900))

    def test_set_fits_every_limit_and_shares_no_items(self):
        r = lambda i, p, c, s, t, **needs: Result(Plan(i, needs or {i: 1}, {}, 1), p, c, s, t, 1)
        flips_ = [r("A", 9, 60, 2, 10), r("B", 8, 60, 2, 10), r("C", 5, 40, 2, 10, A=1), r("D", 4, 40, 2, 10)]
        self.assertEqual([x.plan.item for x in choose(flips_, 100, 4, 99)], ["A", "D"])
        self.assertEqual(len(choose(flips_, 1e9, 99, 10)), 1)


class YourOrders(unittest.TestCase):
    def test_does_not_outbid_you(self):
        level = lambda price, orders=1: {"pricePerUnit": price, "amount": 5, "orders": orders}
        live = {"X": {"sell_summary": [level(10.1), level(9)], "buy_summary": [level(20), level(20.5), level(21)]},
                "Y": {"sell_summary": [level(5, 2), level(4)], "buy_summary": [level(8)]}}
        first = flipper.without_yours(live, [["X", "sell_summary", 10.1], ["X", "buy_summary", 20.5],
                                             ["Y", "sell_summary", 5], ["GONE", "buy_summary", 1]])
        self.assertEqual(first, {("X", "sell_summary"): 10.1})
        self.assertEqual([x["pricePerUnit"] for x in live["X"]["sell_summary"]], [9])
        self.assertEqual([x["pricePerUnit"] for x in live["X"]["buy_summary"]], [20, 21])
        self.assertEqual(len(live["Y"]["sell_summary"]), 2)


    def test_to_do_list_names_the_orders_to_remember(self):
        level = lambda price: {"pricePerUnit": price, "amount": 5, "orders": 1}
        live = {i: {"sell_summary": [level(10)], "buy_summary": [level(20)]} for i in "AX"}
        r = Result(Plan("X", {"A": 2}, {"X": 1}, 4), 1, 1, 1, 1, 1)
        steps = flipper.todo(r, live, {"X": {"makes": 1}}, 0, {("X", "buy_summary"): 19})
        self.assertEqual([s["do"] for s in steps], ["collect", "craft", "keep sell offer", "buy order"])
        self.assertEqual(flipper.placed(steps), [["X", "buy_summary", 19], ["A", "sell_summary", 10.1]])


class Record(unittest.TestCase):
    def test_follows_an_order_through_real_trades(self):
        book = lambda best, sold: {"X": ([(best, 50), (90, 9)], [(120, 5)], sold, 168)}
        m = record.Meter()
        m.update(0, book(100, 1000))        # ours goes in at 100.1
        got = lambda: m.open["X", 1][1][2]  # the one left alone
        m.update(60, book(100, 1030))
        self.assertEqual(got(), 30)         # first in line: gets all 30
        m.update(120, book(100.1, 1070))    # a tie: 50 are in front now
        m.update(180, book(100.1, 1130))    # 60 sold, 10 of them reach us
        self.assertEqual(got(), 40)
        m.update(240, book(100.1, 900))     # old trades expiring aren't sales
        self.assertEqual(got(), 40)
        m.update(900, book(100, 900))       # too long without looking: start again
        self.assertEqual(got(), 0)

    def test_keeps_the_share_of_the_usual_rate(self):
        m = record.Meter()
        for n in range(61):
            m.update(n * 60, {"X": ([(100, 5)], [(120, 5)], 1680 + n, 168)})  # usually 10 an hour, now 60
        self.assertEqual([len(x) for x in m.share["X", 1]], [1, 1, 0, 0])
        self.assertAlmostEqual(m.share["X", 1][1][0], 6)


class Web(unittest.TestCase):
    def test_old_history_still_gives_a_plan(self):
        start = 1_000_000_200
        rows = [[start + k * 300, 200, 100, 200, 200, 100, 100, 9, 9, 50 * k, 50 * k] for k in range(3 * 288 + 1)]
        level = lambda price: {"pricePerUnit": price, "amount": 5, "orders": 1}
        week = {"sellMovingWeek": 1e5, "buyMovingWeek": 1e5}
        live = {"X": {"sell_summary": [level(100)], "buy_summary": [level(200)], "quick_status": week}}
        with mock.patch("history.read", return_value=rows), \
                mock.patch("history.newest", return_value=rows[-1][0]):
            ask = {"min_price": 0, "min_profit": 0}
            found = service.search(ask, live)
            split = [r for part in range(3) for r in service.search(ask, live, part, 3)]
            plan = service.answer(ask, live, found)
        self.assertEqual([f["item"] for f in plan["set"]], ["X"])
        self.assertEqual(plan["set"][0]["steps"][0]["do"], "collect")
        self.assertEqual(len(split), len(found))

    def test_a_pumped_price_is_not_believed(self):
        self.assertEqual(competition.likely_offer(100, 100), 100)
        self.assertEqual(competition.likely_offer(80, 100), 80)
        self.assertLess(competition.likely_offer(300, 100), 190)
        level = lambda price: {"pricePerUnit": price, "amount": 5, "orders": 1}
        live = {"X": {"sell_summary": [level(190)], "buy_summary": [level(300)]}}
        plan = Plan("X", {"X": 1}, {}, 1)
        self.assertGreater(flipper.margin_now(plan, live, 0), 0)
        self.assertLess(flipper.margin_now(plan, live, 0, usual=100), 0)

    def test_books_combine_where_supply_matches_demand(self):
        wise = [(80309, 13771), (28914, 3796), (345, 152), (135, 198), (2522, 9896)]
        self.assertAlmostEqual(build_books.balance(wise), 1, places=1)
        self.assertEqual(build_books.balance([(0, 0)] * 5 + [(1200, 1500), (10, 464)]), 0)

    def test_combining_is_one_step_and_costs_time(self):
        book, live = recipes.load(), {}
        level = lambda price: {"pricePerUnit": price, "amount": 5, "orders": 1}
        for n in (1, 5):
            live[f"ENCHANTMENT_ULTIMATE_WISE_{n}"] = {"sell_summary": [level(100)], "buy_summary": [level(9000)]}
        name = "ENCHANTMENT_ULTIMATE_WISE_{}".format
        plan = Plan(name(5), {name(1): 16}, {name(5): 1, name(4): 2, name(3): 4, name(2): 8}, 2, depth=4)
        steps = flipper.todo(Result(plan, 1, 1, 2, 1, 1), live, book, 0, {})
        self.assertEqual([s["do"] for s in steps], ["collect", "combine", "sell offer", "buy order"])
        self.assertIn("15 anvil", steps[1]["note"])
        self.assertGreater(effort(plan)[1], 2 * 15 * PER_COMBINE)

    def test_npc_sales_need_no_buyer(self):
        n = 3 * 288 + 1
        flat = Item()
        flat.order = flat.order_low = flat.order_high = [90.0] * n
        flat.offer = flat.offer_low = flat.offer_high = [120.0] * n
        flat.bought, flat.sold = [0.0] * n, [100.0] * n
        r = replay(Plan("X", {"X": 1}, {}, 50, sell="npc", npc=100), {"X": flat}, {}, 0, n - 1, 3, .0125)
        self.assertEqual(r.slots, 1)
        self.assertGreater(r.profit_per_hour, 0)

    def test_bedtime_orders_grow_only_as_far_as_coins_allow(self):
        flip = lambda name, **k: Result(Plan(name, {name: 1}, {}, 100, **k), 10, 200e6, 2, 24, 1)
        s = flipper.Settings(hours=4, sleep=8, coins=500e6, slots=8, max_share=1)
        a, b, forge = flipper.overnight([flip("A"), flip("B"), flip("C", forge_jobs=1)], replace(s, coins=900e6))
        self.assertEqual((a.plan.size, b.plan.size, forge.plan.size), (200, 150, 100))
        self.assertLessEqual(a.coins + b.coins + forge.coins, 900e6)
        self.assertEqual(flipper.overnight([flip("A")], replace(s, sleep=0))[0].plan.size, 100)
        self.assertEqual(flipper.overnight([flip("A")], replace(s, coins=900e6, max_share=1 / 3))[0].plan.size, 150)

    def test_small_cheap_or_risky_flips_are_left_out(self):
        live = {"X": {"buy_summary": [{"pricePerUnit": 5e6}]}, "BAIT": {"buy_summary": [{"pricePerUnit": 300}]}}
        r = lambda item, hour, coins: Result(Plan(item, {item: 1}, {}, 1), hour, coins, 2, 24, 1)
        ok = lambda *a: flipper.worth_it(r(*a), flipper.Settings(coins=900e6), live)
        self.assertTrue(ok("X", 2e6, 200e6))
        self.assertFalse(ok("BAIT", 2e6, 200e6))   # cheap
        self.assertFalse(ok("X", 60e3, 200e6))     # not worth the clicks
        self.assertFalse(ok("X", 2e6, 400e6))      # too much of your purse

    def test_no_forge_flips_unless_asked(self):
        _, book, _, _ = flipper.prepare(flipper.Settings(), [], {}, [])
        self.assertFalse([i for i, r in book.items() if "forge_seconds" in r])

    def test_lists_ask_for_whole_crafts(self):
        order = Plan("X", {"A": 4, "B": 64}, {"X": 1}, 23.17)
        self.assertEqual((order.batch, order.crafted), (34, 34))
        forge = Plan("X", {"A": 4}, {"X": 1}, 5, buy="instant", forge_jobs=1)
        self.assertEqual((forge.batch, forge.crafted), (5, 5))

    def test_matched_trades_are_not_customers(self):
        bursts = [50.0 if k % 97 == 5 else 0.0 for k in range(864)]
        self.assertGreater(competition.matched(bursts, bursts), .8)
        self.assertLess(competition.matched([3.0] * 864, [2.0] * 864), .01)
        later = [50.0 if k % 89 == 40 else 0.0 for k in range(864)]
        self.assertLess(competition.matched(bursts, later), .2)

    def test_history_from_the_site(self):
        with mock.patch.dict(history.FEED, {}, clear=True):
            history.feed("X", [600.0] + [2.0] * 10 + [300.0] + [1.0] * 10)
            history.feed("X", [600.0] + [3.0] * 10)
            self.assertEqual([r[:2] for r in history.read("X")], [[300, 1], [600, 3]])

    def test_settings_are_checked(self):
        self.assertEqual(service.settings({"hours": "6", "slots": "28", "skip": ["x"]}),
                         flipper.Settings(hours=6, slots=28, skip=["X"]))
        for bad in ({"hours": 0}, {"coins": "nan"}, {"slots": "lots"}):
            self.assertRaises(ValueError, service.settings, bad)

    def test_serves_the_page_and_refuses_other_sites(self):
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        try:
            self.assertIn(b"Find flips", urllib.request.urlopen(url).read())
            self.assertIn(b"Plan my visit", urllib.request.urlopen(url + "/replay").read())
            self.assertIn(b"class Finder", urllib.request.urlopen(url + "/crafts.mjs").read())
            form = urllib.request.Request(url + "/api/plan", b"{}", {"Content-Type": "text/plain"})
            self.assertRaises(urllib.error.HTTPError, urllib.request.urlopen, form)
        finally:
            server.shutdown()
            server.server_close()

    def test_never_more_than_an_inventory_of_one_item(self):
        plan = Plan("BAIT", {"ASH": 1 / 16}, {"BAIT": 1 / 16}, 1, buy="instant", bulk=1)
        self.assertEqual(plan.most, 36 * 64)
        self.assertEqual(replace(plan, buy="order", bulk=64).most, 24)  # orders ask for half as much again
        book = Plan("ENCHANTMENT_X_5", {"A": 16}, {"ENCHANTMENT_X_5": 10}, 1, buy="instant")
        self.assertEqual(book.most, 4)  # 40 anvil combines


class Backtest(unittest.TestCase):
    def market(self, seed, future=None):
        rnd, items = random.Random(seed), {}
        for name in "ABCDEF":
            price = [1000 * rnd.uniform(1, 50)]
            for _ in range(799):
                price.append(price[-1] * rnd.uniform(.995, 1.005))
            items[name] = item(price, [p * 1.1 for p in price], rnd.uniform(1, 20), rnd.uniform(1, 20), 800)
        if future:
            for it in items.values():
                for f in ("order", "offer", "sold", "bought"):
                    x = getattr(it, f)
                    x[600:] = [v * future for v in x[600:]]
        return items

    def test_picking_cannot_see_the_future(self):
        s = backtest.Setup(coins=1e7)
        pick = lambda items: [(r.plan, r.profit_per_hour)
                              for r in backtest.by_replay(items, {}, {}, 0, 600, s)]
        self.assertTrue(pick(self.market(1)))
        self.assertEqual(pick(self.market(1)), pick(self.market(1, future=7)))

    def test_run_adds_up(self):
        s = backtest.Setup(coins=1e7)
        _, visits, made, _ = backtest.run(self.market(2), {}, {}, 300, 799, s, backtest.by_replay)
        self.assertGreater(sum(visits), 0)
        self.assertAlmostEqual(sum(visits), sum(made.values()), 3)


if __name__ == "__main__":
    unittest.main()
