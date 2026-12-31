import assert from "node:assert";
import { readFileSync } from "node:fs";
import test from "node:test";
import { Finder, fills, shares, walk } from "./crafts.mjs";

const level = (pricePerUnit, amount) => ({ pricePerUnit, amount, orders: 1 });
const product = (bids, offers, sells = 168000, buys = 168000) => ({
	sell_summary: bids, buy_summary: offers, quick_status: { sellMovingWeek: sells, buyMovingWeek: buys },
});
const O = { coins: 1e9, slots: 21, online: 1, away: 0, trips: 4, tax: 0.01, minEach: 0, minTotal: -Infinity, risk: null, most: 8, skip: [], now: 0 };
const book = {
	SWORD: product([level(900e3, 100)], [level(1e6, 100)], 1680, 1680),
	PART: product([level(100e3, 9)], [level(110e3, 4), level(200e3, 4)], 0, 0), // nobody sells into orders
};
const data = { crafts: { SWORD: [{ makes: 1, in: { PART: 4 } }] }, sacks: [], names: {} };
const finder = (o = {}, products = book, d = data, rates = {}) => new Finder(products, d, rates, { ...O, ...o });

test("instant buys walk up the book and stop where it ends", () => {
	assert.deepEqual(walk([level(1, 2), level(3, 2)], 3), { coins: 5, last: 3 });
	assert.equal(walk([level(1, 2)], 3), null);
	assert.equal(finder().flip("SWORD", 1).coins, 440e3);
	assert.equal(finder().flip("SWORD", 2).coins, 1240e3); // the second one's parts cost more
	assert.equal(finder().flip("SWORD", 3), null);         // only 8 parts for sale
});

test("fills: an untouched order gets less and less, relisting keeps you in front", () => {
	const share = [0.5, 0.3, 0.2, 0.1];
	assert.ok(Math.abs(fills(100, share, 0, 3) - 60) < 1e-6);
	assert.ok(Math.abs(fills(100, share, 1, 0) - 50) < 1e-6);
	assert.ok(fills(100, share, 0, 24) <= 80); // nothing measured past 8 hours, so nothing promised
	assert.ok(shares(undefined, share)[0] < 0.5);
});

test("realistic profit: every extra order can go wrong", () => {
	const products = { ...book, A: product([level(9e4, 9)], [level(5e5, 9)]), B: product([level(9e4, 9)], [level(5e5, 9)]) };
	const make = (parts) => finder({}, products, { ...data, crafts: { SWORD: [{ makes: 1, in: parts }] } }).flip("SWORD", 1);
	const one = make({ A: 1 }), two = make({ A: 1, B: 1 });
	assert.ok(one.real < one.profit && two.real / two.profit < one.real / one.profit);
});

test("profit is after tax, and dumping walks down the buy orders", () => {
	const f = finder().flip("SWORD", 1);
	assert.ok(Math.abs(f.profit - ((1e6 - 0.1) * 0.99 - 440e3)) < 1);
	assert.ok(Math.abs(f.dump - (900e3 * 0.99 - 440e3)) < 1);
});

test("bulk recipes are bought whole, and cheaper ways of making a part are found", () => {
	const products = { ...book, ORE: product([level(9e3, 1)], [level(10e3, 1000)], 0, 0) };
	const d = { ...data, crafts: { ...data.crafts, PART: [{ makes: 1, in: { ORE: 50 } }, { makes: 8, in: { ORE: 10 } }] } };
	const f = finder({}, products, d).flip("SWORD", 1);
	assert.deepEqual(f.parts.map((p) => [p.item, p.units]), [["ORE", 10]]);
	assert.deepEqual(f.crafts, [{ item: "PART", units: 8 }]);
});

test("a deep tree isn't worth it to save a few coins", () => {
	const products = { ...book, A: product([level(1, 1)], [level(54e3, 99)], 0, 0), B: product([level(1, 1)], [level(54e3, 99)], 0, 0) };
	const d = { ...data, crafts: { ...data.crafts, PART: [{ makes: 1, in: { A: 1, B: 1 } }] } };
	assert.deepEqual(finder({}, products, d).flip("SWORD", 1).parts.map((p) => p.item), ["PART"]);
});

test("a pumped price isn't believed", () => {
	const f = finder({}, book, data, { measured: 0, items: { SWORD: [null, null, 700e3, 800e3] } }).flip("SWORD", 1);
	assert.ok(f.pumped && f.profit < 800e3 - 440e3);
});

test("flips you couldn't get out of are left out when you play safe", () => {
	const products = { ...book, SWORD: product([level(500e3, 1)], [level(1e6, 100)], 1680, 1680) };
	assert.ok(finder({}, products).size("SWORD", false));
	assert.equal(finder({ risk: 0 }, { ...products, SWORD: product([level(400e3, 1)], [level(1e6, 100)], 1680, 1680) }).size("SWORD", false), null);
});

test("a set doesn't count the same cheap parts twice, and stays within limits", () => {
	const products = { ...book, BOW: book.SWORD };
	const d = { ...data, crafts: { ...data.crafts, BOW: data.crafts.SWORD } };
	const f = finder({}, products, d), set = f.set(f.all().filter((x) => !x.direct));
	assert.ok(set.reduce((s, x) => s + x.parts[0].units, 0) <= 8);
	assert.ok(set.length === 1 || set[1].coins + set[0].coins >= 1240e3);
	assert.ok(finder({ coins: 5e5 }, products, d).all().every((x) => x.coins <= 5e5));
});

test("the real data: every part exists, bulk recipes and slayer needs are kept, nothing needs a forge", () => {
	const read = (f) => JSON.parse(readFileSync(new URL(f, import.meta.url), "utf8")), { crafts } = read("crafts.json");
	assert.ok(crafts.AMALGAMATED_CRIMSONITE_NEW.some((r) => r.makes === 40));
	assert.equal(crafts.NULL_OVOID[0].needs, "Enderman Slayer 2");
	assert.ok(crafts.ENCHANTMENT_ULTIMATE_BOBBIN_TIME_3);
	assert.equal(crafts.REFINED_DIAMOND, undefined); // forge only
	const rates = read("rates.json");
	for (const [item, [buy, sell, bid, offer]] of Object.entries(rates.items)) assert.ok([...buy, ...sell].every((x) => x === null || (x >= 0 && x <= 1)) && bid > 0 && offer > 0, item);
});
