// Checks the coins themselves on small made-up markets, against sums done by hand.
import test from 'node:test'; import assert from 'node:assert'; import { readFileSync } from 'node:fs'; import { pick } from './finder.mjs';
const L = (...x) => x.map(([pricePerUnit, amount]) => ({ pricePerUnit, amount, orders: 1 }));
const mk = (bids, asks, sold, bought) => ({ sell_summary: L(...bids), buy_summary: L(...asks), quick_status: { sellMovingWeek: sold * 168, buyMovingWeek: bought * 168 } });
const loose = { maxShareOfCoins: 1, maxLoss: 9, maxRisk: 1e9, maxLoads: 1e9, minExpected: 1, minProfitPerLoad: 0 };
const go = (products, crafts, o = {}, a = {}) => pick({ products, crafts: { crafts }, coins: 1e10, slots: 21, hoursAway: 8, options: { ...loose, ...o }, ...a });
const OUT = (a = {}) => mk([[1e6, 1e5]], [[a.ask ?? 1.3e6, 1e5]], a.sold ?? 50, a.bought ?? 50), one = { OUT: [{ makes: 1, in: { PART: 2 } }] };
const base = () => ({ PART: mk([[4e5, 1e6]], [[9e5, 1e6]], 5000, 5000), OUT: OUT() });
const f0 = (o, a) => go(base(), one, { direct: false, ...o }, a)[0];

test('cost, prices and sell price are what you would really place', () => {
  const f = f0(); assert.equal(f.parts[0].units, 2 * f.n); assert.equal(f.parts[0].price, 400000.1); assert.equal(f.sellAt, 1299999.9);
  assert.ok(Math.abs(f.coins - f.n * 2 * 400000.1) <= 1);
});
test('expected profit never beats selling everything after tax', () => {
  const f = f0(), most = f.n * (1.3e6 * (1 - .01125) - 8e5); assert.ok(f.expected > .05 * most && f.expected < most, f.expected / most);
});
test('tax is paid: a margin smaller than the tax is no flip', () => {
  const p = base(); p.OUT = mk([[7e5, 1e5]], [[8.08e5, 1e5]], 50, 50); assert.equal(go(p, one, { direct: false }).length, 0);
});
test('sales follow instant-buys, parts follow instant-sells', () => {
  const p = base(); p.OUT = OUT({ sold: 5000, bought: .01 }); const few = go(p, one, { direct: false })[0]; assert.ok(!few || few.n < f0().n / 5);
  const q = base(); q.PART = mk([[4e5, 1e6]], [[9e5, 1e6]], .01, 5000); const none = go(q, one, { direct: false, instant: false })[0]; assert.ok(!none || none.expected < f0().expected / 5);
});
test('longer away means more units', () => { assert.ok(f0({}, { hoursAway: 24 }).n > f0({}, { hoursAway: 3 }).n); });
test('batch recipes: parts are bought for whole batches', () => {
  const f = go(base(), { OUT: [{ makes: 4, in: { PART: 8 } }] }, { direct: false })[0]; assert.equal(f.n % 4, 0); assert.equal(f.parts[0].units, f.n * 2);
});
test('instant buys walk up the offers', () => {
  const p = base(); p.PART = mk([[1e5, 1]], [[3e5, 10], [4e5, 1e6]], .01, 5000); const f = go(p, one, { direct: false, orders: false })[0], u = f.parts[0].units;
  assert.equal(f.parts[0].how, 'instant'); assert.ok(u > 10); assert.ok(Math.abs(f.coins - (10 * 3e5 + (u - 10) * 4e5)) <= 1);
});
test('a big spread is not believed', () => { const p = { X: mk([[39e3, 1e4]], [[45e4, 1e4]], 400, 400) }; assert.equal(go(p, {}).length, 0); });
test('a pumped price counts as the usual price', () => {
  const p = base(), usual = { OUT: [6.5e5, 7e5], PART: [4e5, 9e5] }; assert.equal(go(p, one, { direct: false }, { usual }).length, 0);
});
test('losses are limited when nothing sells', () => {
  const tight = go(base(), one, { direct: false, maxLoss: .001 })[0]; assert.ok(tight.n < f0().n); assert.ok(tight.mayLose <= .001 * 1e10);
});
test('hauling is limited', () => { const f = f0({ maxLoads: .05 }); assert.ok(!f || f.n < f0().n); });
test('books: at most 256 in one order', () => {
  const p = { ENCHANTMENT_A_1: mk([[1e5, 1e6]], [[2e5, 1e6]], 1e5, 1e5) }; assert.ok(go(p, {})[0].n <= 256);
});
test('in-between crafts are named', () => {
  const p = base(); p.RAW = mk([[1e3, 1e7]], [[2e3, 1e7]], 1e6, 1e6); const f = go(p, { ...one, PART: [{ makes: 1, in: { RAW: 100 }, needs: 'X' }] }, { direct: false })[0];
  assert.equal(f.parts[0].item, 'RAW'); assert.equal(f.parts[0].units, f.n * 200); assert.deepEqual(f.make, [{ item: 'PART', needs: 'X' }]);
});
test('a fixed case keeps its value', () => { const f = f0(); assert.deepEqual([f.n, Math.round(f.expected / 1e5), f.parts[0].units], [728, 249, 1456]); });
test('direct flips keep only part of their modelled profit', () => {
  const p = { X: mk([[4e5, 1e6]], [[6e5, 1e6]], 50, 50) }, n = trust => go(p, {}, { trust })[0].expected, cut = go(p, {})[0].expected;
  assert.ok(cut < .35 * n([1, 1, 1, 1]));
});
test('a craft people buy but rarely sell is still listed', () => {
  const p = base(); p.OUT = OUT({ sold: .01, bought: 5000 }); assert.equal(go(p, one, { direct: false })[0]?.item, 'OUT');
});
test('no junk: least profit per item and biggest pile', () => {
  const each = 1.3e6 * (1 - .01125) - 2 * 400000.1; assert.ok(f0({ minEach: each * .9 })); assert.equal(f0({ minEach: each * 1.01 }), undefined);
  const f = f0({ maxPile: 200 }); assert.ok(f.n < f0().n && f.parts[0].units <= 200);
});
test('never more than your share of what really sells', () => {
  const f = f0({ maxShare: .25 }); assert.equal(f.demand, 50 * 8); assert.ok(f.n <= 100 && f0().n > 100);
  const p = base(); p.OUT = OUT({ bought: .2 }); assert.equal(go(p, one, { direct: false, maxShare: .25 }).length, 0); // not even one
});
test('least chance of profit', () => { const w = f0().chanceOfProfit; assert.ok(f0({ minWin: w - .1 })); assert.equal(f0({ minWin: .99 }), undefined); });
test('a step past the best price is paid for on both sides', () => {
  const f = f0({ step: .01 }), o = f0(); assert.equal(f.parts[0].price, 405000); assert.equal(f.sellAt, 1297000); assert.equal(f.undercut, 3000); // 1% of 500k and of 300k
  assert.equal(f.coins, f.parts[0].units * 405000); assert.ok(f.expected / f.n < o.expected / o.n);
  const p = base(); p.PART = mk([[4e5, 1e6]], [[4.2e5, 1e6]], 5000, 5000); const sell = step => go(p, one, { direct: false, orders: false, step })[0].expected; assert.ok(sell(.1) < sell(0)); // parts bought instantly, so only the sale differs
});
test('real data: recipes kept, no forge, usual prices make sense', () => {
  const read = f => JSON.parse(readFileSync(new URL(f, import.meta.url), 'utf8')), { crafts } = read('crafts.json'), { items } = read('usual.json');
  assert.ok(crafts.AMALGAMATED_CRIMSONITE_NEW.some(r => r.makes === 40)); assert.equal(crafts.NULL_OVOID[0].needs, 'Enderman Slayer 2');
  assert.ok(crafts.ENCHANTMENT_ULTIMATE_BOBBIN_TIME_3); assert.equal(crafts.REFINED_DIAMOND, undefined); // forge only
  assert.ok(Object.keys(items).length > 1500); for (const v of Object.values(items)) assert.ok(v.length === 4 && v.every(x => x >= 0) && (v[0] || v[1]));
});
