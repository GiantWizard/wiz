// Finds bazaar crafts worth doing right now, from the live order book alone.
//
// Three questions decide everything:
//  1. Depth: what do n of them really cost? Instant buys walk up the actual sell offers,
//     and a craft is dropped when the book we can see (30 price levels) runs out.
//  2. Competition: how much of an item's trading does an order of yours really get? That is
//     measured by record.py, by following imaginary orders through real trades.
//  3. Hauling: what do you have to carry that sacks don't?

export const ORDER = 71680;      // most units in one bazaar order
const DEEP = 3;                  // crafting steps to look down
const HOURS = [1, 3, 8];         // how long record.py leaves orders alone
const TYPICAL = [0.4, 0.17, 0.15, 0.13]; // share of the weekly rate if nothing was measured
// How much of an order sized by its item's usual share filled later on, on data it wasn't
// measured on: [buy orders, sell offers], left alone and relisted. Paper profit shrinks by these.
const HIT = { alone: [0.69, 0.64], relisted: [0.86, 0.81] };
const SACK = 20160, STACKS = 36; // what one sack or one inventory holds
const STALE = 7 * 86400;         // usual prices older than this say nothing
const HASSLE = [3e5, 3e6, 3e7];  // coins each extra part or crafting step has to save to be worth it
const PUMPED = 1.15;             // a sale price this far above usual isn't believed

export const best = (p, side) => p?.[side]?.[0]?.pricePerUnit;
const offers = (p) => p?.buy_summary ?? [], orders = (p) => p?.sell_summary ?? [];

/** Trade n units down a list of price levels: {coins, last price}, or null if it runs out. */
export function walk(levels, n) {
	let coins = 0, last = 0;
	for (const l of levels) {
		if (n <= 1e-9) break;
		const t = Math.min(n, l.amount);
		coins += t * l.pricePerUnit; n -= t; last = l.pricePerUnit;
	}
	return n > 1e-9 ? null : { coins, last };
}

/** Usual fill as a share of the weekly rate: [an hour of relisting, then left alone for each of HOURS]. */
export function shares(own, typical) {
	return TYPICAL.map((t, k) => own?.[k] ?? 0.8 * (typical?.[k] ?? t)); // never measured: be careful
}

/** Units that usually fill per round: `online` hours of relisting, then `away` hours untouched. */
export function fills(perHour, share, online, away) {
	let time = 0, last = 0, left = away, from = 0;
	for (const [k, h] of HOURS.entries()) {
		if (left <= 0) break;
		const got = Math.max(last, share[k + 1] * h);
		time += (got - last) * Math.min(1, left / (h - from));
		left -= h - from; from = h; last = got;
	}
	return perHour * (online * share[0] + time);
}

export class Finder {
	/** o: {coins, slots, online, away, trips, tax, minEach, minTotal, risk, most, skip, now}
	 * risk: most you'd lose by instant-selling the lot, as a share of the profit (null: any) */
	constructor(products, data, rates, o) {
		Object.assign(this, { products, data, rates: rates.items ?? {}, typical: rates.typical, o });
		this.fresh = o.now - (rates.measured ?? 0) < STALE;
		this.sacks = new Set(data.sacks);
		this.skip = new Set(o.skip);
		this.hassle = HASSLE[0];
		this.taken = {}; // units other crafts in the set already instant-buy
	}

	share(item, side) { return shares(this.rates[item]?.[side], this.typical?.[side]); }

	/** Units one buy order gets per round. */
	bought(item) {
		const week = this.products[item].quick_status.sellMovingWeek;
		return fills(week / 168, this.share(item, 0), this.o.online, this.o.away);
	}

	/** Units one sell offer sells per round. */
	sold(item) {
		const week = this.products[item].quick_status.buyMovingWeek;
		return fills(week / 168, this.share(item, 1), this.o.online, this.o.away);
	}

	/** What you'd list at, and whether today's price looks pumped. */
	price(item) {
		const live = best(this.products[item], "buy_summary") - 0.1, usual = this.rates[item]?.[3];
		return this.fresh && usual && live > usual * PUMPED ? { price: usual, usual, live } : { price: live, usual, live };
	}

	/** The cheapest way to buy n units outright, or null. */
	buy(item, n) {
		const p = this.products[item];
		if (!p) return null;
		const ways = [], bid = best(p, "sell_summary"), used = this.taken[item] ?? 0;
		const before = walk(offers(p), used), after = before && walk(offers(p), used + n);
		if (after) ways.push({ how: "instant", coins: after.coins - before.coins, price: after.last });
		if (bid && n <= Math.min(this.bought(item), 2 * ORDER)) ways.push({ how: "order", coins: n * (bid + 0.1), price: bid + 0.1 });
		const cost = (w) => w.coins + (w.how === "order" ? 2 : 1) * this.hassle; // orders also take a slot and a wait
		return ways.sort((a, b) => cost(a) - cost(b))[0] ?? null;
	}

	/** Cheapest way to get n units, crafting down the tree where that's cheaper.
	 * Deep trees pay for every extra part and step (HASSLE). Returns {cost, parts: {item: units}, crafts: {item: units}, needs} or null. */
	source(item, n, deep = DEEP, making = [], top = false) {
		let found = null;
		if (!top) {
			const b = this.buy(item, n);
			if (b) found = { cost: b.coins + (b.how === "order" ? 2 : 1) * this.hassle, parts: { [item]: n }, crafts: {}, needs: [] };
		}
		if (!deep || making.includes(item) || this.skip.has(item)) return found;
		for (const r of this.data.crafts[item] ?? []) {
			// Bulk recipes make 40 at a time: buy parts for whole crafts
			const times = Math.ceil(n / r.makes - 1e-9);
			const way = { cost: this.hassle, parts: {}, crafts: { [item]: times * r.makes }, needs: r.needs ? [r.needs] : [] };
			let ok = true;
			for (const [part, k] of Object.entries(r.in)) {
				const s = this.source(part, k * times, deep - 1, [...making, item]);
				if (!s) { ok = false; break; }
				way.cost += s.cost;
				for (const [i, x] of Object.entries(s.parts)) way.parts[i] = (way.parts[i] ?? 0) + x;
				for (const [i, x] of Object.entries(s.crafts)) way.crafts[i] = (way.crafts[i] ?? 0) + x;
				way.needs.push(...s.needs);
			}
			if (ok && (!found || way.cost < found.cost)) found = way;
		}
		return found;
	}

	/** Everything about making (or just flipping) n of an item, or null if it can't be done. */
	flip(item, n, direct = false) {
		const p = this.products[item], out = this.price(item);
		let way;
		if (direct) {
			if (n > Math.min(this.bought(item), 2 * ORDER)) return null;
			way = { parts: { [item]: n }, crafts: {}, needs: [] };
		} else way = this.source(item, n, DEEP, [], true);
		if (!way) return null;
		// The same part can turn up in several places in the tree: price it once, in full
		const parts = [];
		let coins = 0;
		for (const [i, x] of Object.entries(way.parts)) {
			const b = direct ? { how: "order", price: best(p, "sell_summary") + 0.1, coins: n * (best(p, "sell_summary") + 0.1) } : this.buy(i, x);
			if (!b) return null;
			coins += b.coins;
			parts.push({ item: i, units: x, ...b });
		}
		parts.sort((a, b) => b.coins - a.coins);
		const keep = 1 - this.o.tax, dump = walk(orders(p), n);
		const load = (i, x) => this.sacks.has(i) ? x / SACK : x / 64 / STACKS;
		// Every order has to fill, so each one takes its cut
		const hit = this.o.online ? HIT.relisted : HIT.alone, profit = n * out.price * keep - coins;
		const real = profit * hit[1] * hit[0] ** parts.filter((x) => x.how === "order").length;
		return {
			item, n, direct, parts, coins, price: out.live, usual: out.usual, pumped: out.price < out.live,
			crafts: Object.entries(way.crafts).filter(([i]) => i !== item).map(([i, x]) => ({ item: i, units: x })).reverse(),
			needs: [...new Set(way.needs)],
			profit,
			dump: dump ? dump.coins * keep - coins : null, // if you gave up and instant-sold them all
			sold: this.sold(item), perDay: p.quick_status.buyMovingWeek / 7,
			slots: 1 + parts.filter((x) => x.how === "order").reduce((s, x) => s + Math.ceil(x.units / ORDER), 0),
			real,
			// What's left after paying yourself for every part, order and crafting step: the deep-tree penalty
			worth: real - HASSLE[0] * (direct ? 0 : 1 + parts.reduce((s, x) => s + (x.how === "order" ? 2 : 1), 0) + Object.keys(way.crafts).length),
			trips: parts.reduce((s, x) => s + load(x.item, x.units), 0) + load(item, n),
		};
	}

	/** The size of this flip that makes most within every limit. */
	size(item, direct, coins = this.o.coins, slots = this.o.slots) {
		const most = Math.floor(this.sold(item) + 1e-6);
		let top = null;
		for (let n = most, last = 0; n >= 1 && n !== last; last = n, n = Math.floor(n * 0.75)) {
			for (this.hassle of direct ? [0] : HASSLE) {
				const f = this.flip(item, n, direct);
				if (!f || f.coins > coins || f.slots > slots || f.trips > this.o.trips || !this.safe(f)) continue;
				// A smaller batch that makes nearly as much ties up less and risks less
				if (!top || f.worth > top.worth || (f.worth > top.worth * 0.95 && f.coins < top.coins * 0.8)) top = f;
			}
		}
		return top && top.worth >= this.o.minTotal && top.profit / top.n >= this.o.minEach ? top : null;
	}

	/** Can you get out? A flip you can't instant-sell at a bearable loss is a gamble. */
	safe(f) {
		return this.o.risk == null || (f.dump != null && -f.dump <= this.o.risk * f.profit);
	}

	sane(item) {
		const p = this.products[item], bid = best(p, "sell_summary"), offer = best(p, "buy_summary");
		// Nobody bids near the asking price: that price is a wish, not a market
		return bid && offer && bid > offer * 0.5 && p.quick_status.buyMovingWeek >= 70 && !this.skip.has(item);
	}

	/** Every flip worth doing on its own, best first. */
	all() {
		const found = [];
		for (const item of Object.keys(this.products)) {
			if (!this.sane(item)) continue;
			// A wide spread nobody is known to trade in looks great on paper, so a plain flip needs measuring first
			const ways = [this.data.crafts[item] && this.size(item, false), this.rates[item] && this.size(item, true)].filter(Boolean);
			// Costing under a third of its price means a dead price or a missing part
			const good = ways.filter((f) => f.coins > f.n * f.price * 0.35).sort((a, b) => b.worth - a.worth)[0];
			if (good) found.push(good);
		}
		return found.sort((a, b) => b.worth - a.worth);
	}

	/** A set to run together: shares coins, slots and the depth of parts they have in common. */
	set(found) {
		let { coins, slots } = this.o;
		const chosen = [], busy = new Set();
		// Most left over per share of coins and slots used, so one huge flip doesn't crowd out better ones
		const worth = (f) => f.worth / (f.coins / this.o.coins + f.slots / this.o.slots);
		for (const f of [...found].sort((a, b) => worth(b) - worth(a))) {
			if (chosen.length >= this.o.most || slots < 2) break;
			if (busy.has(f.item)) continue; // it's already an ingredient of something chosen
			const again = this.size(f.item, f.direct, Math.min(coins, this.o.coins / 3), slots);
			if (!again || again.coins <= again.n * again.price * 0.35 || again.parts.some((x) => x.how === "order" && busy.has(x.item))) continue;
			chosen.push(again);
			coins -= again.coins; slots -= again.slots;
			busy.add(again.item);
			for (const x of again.parts) {
				if (x.how === "order") busy.add(x.item);
				else this.taken[x.item] = (this.taken[x.item] ?? 0) + x.units;
			}
		}
		this.taken = {};
		return chosen.sort((a, b) => b.profit - a.profit);
	}
}
