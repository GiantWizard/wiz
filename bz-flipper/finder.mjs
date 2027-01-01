// Bazaar flip finder for a player who places orders, leaves for hours, and comes back.
//
// Method: every order is a bet on ONE random number, the units that will reach an untouched order while you are away
// ("reach"). Its distribution was measured by replaying orders against recorded books (README.md). A flip is then a stocking
// problem under uncertainty: order too few and you leave profit, too many and leftovers are dumped into the buy
// orders. 64 fixed scenarios of all legs are replayed per flip, the size is chosen to maximise the average result, and a
// shadow price on coins and slots picks the set of flips that earns most per absence.
// Plain Node 22, no dependencies, deterministic, uses only `products` and (older) `history`.

const HS = [1, 3, 8, 24], RB = [1, 5, 30, 300, 3000, Infinity], NQ = 12, NS = 64, MAXU = 71680, TAX0 = .01125;
// REACH.w[side][without|with history]: log-linear model of (units reaching the order) / (hourly rate x hours); REACH.q[side][hours][units/h bucket]:
// how outcomes spread around it (12 quantiles, mean 1). side 0 buy order, 1 sell offer. Fitted on the December 2026 recording.
const REACH = {"w":[[[-1.2255,-0.4536,-0.1509,0.0451,-0.0094,-0.2753,-0.1146,0.089],[-1.225,-0.2081,-0.0657,0.0973,-0.0093,-0.2983,-0.2189,0.0803,-0.6044,1.4761,0.5585,-1.0995]],[[-1.6099,-0.4014,-0.0762,0.1328,-0.0208,-0.3446,-0.1392,0.0263],[-1.4777,-0.2551,-0.058,0.1703,-0.0285,-0.379,-0.1626,0.0235,-0.3263,1.7711,-1.0085,0.8302]]],"q":[[[[0,0,0,0,0,0,0,0,0,0.061,3.252,8.687],[0,0,0,0,0,0,0,0,0.035,0.932,2.179,8.854],[0,0,0,0,0.022,0.2,0.371,0.58,0.92,1.374,2.138,6.395],[0,0.002,0.039,0.11,0.23,0.37,0.594,0.893,1.168,1.578,2.208,4.808],[0,0.011,0.039,0.096,0.185,0.308,0.481,0.715,1.021,1.394,2.015,5.735],[0.004,0.042,0.124,0.25,0.41,0.604,0.803,0.994,1.217,1.535,2.023,3.992]],[[0,0,0,0,0,0,0,0,0.696,1.36,2.453,7.491],[0,0,0,0,0,0,0,0.003,0.299,0.779,2.072,8.848],[0,0,0,0.017,0.089,0.165,0.301,0.475,0.796,1.469,2.419,6.269],[0,0.002,0.024,0.076,0.183,0.357,0.575,0.856,1.241,1.674,2.358,4.655],[0,0.004,0.021,0.059,0.128,0.223,0.345,0.583,0.887,1.238,1.843,6.668],[0.003,0.031,0.096,0.205,0.361,0.566,0.821,1.096,1.378,1.694,2.148,3.601]],[[0,0,0,0.008,0.057,0.152,0.326,0.582,0.917,1.402,2.183,6.375],[0,0.009,0.043,0.104,0.176,0.266,0.401,0.607,0.884,1.297,2.086,6.127],[0.001,0.024,0.068,0.128,0.196,0.283,0.411,0.626,0.946,1.401,2.146,5.769],[0.027,0.101,0.166,0.23,0.306,0.407,0.564,0.783,1.075,1.485,2.117,4.74],[0.043,0.121,0.188,0.259,0.342,0.464,0.642,0.877,1.154,1.492,2.037,4.38],[0.059,0.134,0.201,0.295,0.44,0.622,0.815,1.028,1.275,1.565,1.998,3.569]],[[0,0.008,0.031,0.068,0.126,0.216,0.347,0.545,0.842,1.268,2.021,6.527],[0.007,0.036,0.077,0.118,0.171,0.245,0.351,0.54,0.836,1.275,2.003,6.342],[0.01,0.043,0.082,0.129,0.189,0.266,0.401,0.642,1.016,1.502,2.195,5.526],[0.037,0.09,0.137,0.187,0.25,0.339,0.484,0.748,1.108,1.571,2.221,4.828],[0.054,0.114,0.164,0.22,0.296,0.427,0.635,0.926,1.264,1.644,2.178,4.078],[0.054,0.102,0.165,0.26,0.407,0.602,0.839,1.082,1.337,1.627,2.016,3.507]]],[[[0,0,0,0,0,0,0,0,0,0,2.656,9.344],[0,0,0,0,0,0,0,0,0.031,1.186,3.03,7.754],[0,0,0,0,0.024,0.232,0.517,0.806,1.221,1.729,2.472,4.998],[0,0,0,0.014,0.077,0.233,0.468,0.779,1.18,1.703,2.48,5.068],[0,0,0.004,0.029,0.099,0.212,0.379,0.648,0.978,1.443,2.226,5.983],[0,0.013,0.068,0.193,0.377,0.569,0.742,0.938,1.198,1.526,2.085,4.293]],[[0,0,0,0,0,0,0,0.173,0.715,1.435,3.278,6.4],[0,0,0,0,0,0,0.003,0.432,1.042,1.603,2.686,6.234],[0,0,0,0.004,0.117,0.314,0.54,0.919,1.399,1.896,2.631,4.18],[0,0,0.003,0.035,0.129,0.3,0.558,0.907,1.334,1.838,2.499,4.395],[0,0,0.006,0.038,0.108,0.227,0.466,0.788,1.204,1.686,2.418,5.058],[0,0.017,0.088,0.223,0.402,0.599,0.784,1.012,1.254,1.621,2.155,3.845]],[[0,0,0.01,0.041,0.09,0.203,0.381,0.621,0.962,1.427,2.195,6.069],[0.002,0.039,0.096,0.158,0.232,0.34,0.51,0.764,1.073,1.482,2.101,5.202],[0.031,0.101,0.157,0.215,0.287,0.411,0.613,0.902,1.243,1.641,2.199,4.199],[0.031,0.104,0.16,0.219,0.295,0.409,0.603,0.879,1.221,1.632,2.205,4.244],[0.032,0.097,0.147,0.205,0.286,0.414,0.634,0.919,1.251,1.652,2.204,4.159],[0.036,0.112,0.176,0.268,0.411,0.593,0.815,1.051,1.304,1.593,2.015,3.626]],[[0.004,0.031,0.061,0.104,0.165,0.264,0.43,0.677,1.025,1.48,2.2,5.561],[0.026,0.076,0.118,0.158,0.211,0.297,0.445,0.691,1.075,1.562,2.158,5.184],[0.052,0.102,0.138,0.183,0.254,0.374,0.591,0.93,1.34,1.766,2.279,3.992],[0.052,0.104,0.141,0.185,0.248,0.364,0.581,0.906,1.307,1.754,2.277,4.082],[0.048,0.093,0.132,0.182,0.268,0.432,0.673,0.972,1.336,1.728,2.205,3.932],[0.048,0.098,0.151,0.248,0.403,0.599,0.836,1.085,1.358,1.663,2.033,3.478]]]]};
// Winner's curse: the best-looking flips disappoint most. Realised / modelled on all candidate flips of that recording: type offsets
// (direct, one ordered part, several parts, all instant), slope in ln(profit / 2M), slope in ln(hours / 3).
const CURSE = [-0.496,-0.237,-0.119,-0.165,-0.261,-0.041];
export const DEFAULTS = {
  reach: 1,              // scales every reach (0.7 = pessimistic)
  calib: 1,              // realised / modelled profit on the tuning part of the recording
  maxShareOfCoins: .2,   // most coins in one flip
  instantUnits: 2240,    // one inventory: instant buys per flip
  minProfitPerLoad: 500e3, // profit needed per inventory load moved (claims, instant buys, deposits)
  legCost: 120e3, loadCost: 60e3, stepCost: 100e3, // value of your clicking time, used for ranking only
  maxLoss: .06,          // most coins (share of all) a flip may lose if nothing sells and the buy orders halve
  maxRisk: 20,           // ...and at most this many times the expected profit
  minEach: 0,            // least profit per item sold, if it sells
  maxPile: Infinity,     // most of any one item to buy or make for a flip
  maxShare: Infinity,    // most to sell, as a share of what all players instant-buy while you're away
  minWin: 0,             // least chance of profit
  step: 0,               // how far past the best price to go, as a share of the gap between buy and sell price (at least 0.1)
  maxLoads: 12,          // most inventories to carry for one flip
  maxSpread: 3,          // sell offers this far above the buy orders (3 = four times) aren't believed
  pumped: 1.1,           // an offer this far above its usual price is counted at the usual price
  trust: [.3, 1, 1, .7], // expected profit kept: direct, one ordered part, several, all instant (audits, December)
  win: [.63, .85, .85, .85], // stated against real chance of profit (same audits)
  holdCost: .004,        // wanted return on coins per absence, for risk
  minExpected: 1e6, maxMargin: 6, minCoinFlow: 1e5, maxLegs: 6, instant: true, orders: true, crafts: true, direct: true, exclude: null,
};

const tops = l => (l || []).filter(x => x.pricePerUnit > 0 && x.amount > 0);
const med = a => { const b = a.filter(x => x > 0).sort((p, q) => p - q); return b.length ? b[b.length >> 1] : 0; };
/** big orders get beaten faster: reach by order size in hours of flow (measured on real orders) */
export const sizeEffect = h => Math.max(.6, Math.min(1.08, 1 - .15 * Math.log10(Math.max(h, 1e-3) / .1)));
const keepAt = (row, H) => { const [a, b, c] = row; if (H <= 3) return a; if (H >= 24) return c; return H <= 8 ? a + (b - a) * Math.log(H / 3) / Math.log(8 / 3) : b + (c - b) * Math.log(H / 8) / Math.log(3); };

// fixed scenario matrix: each leg gets its own stratified shuffle
const SC = (() => { let s = 12345; const rnd = () => (s = (s * 1103515245 + 12345) % 2147483648) / 2147483648; return Array.from({ length: 12 }, () => { const a = Array.from({ length: NS }, (_, i) => (i + .5) / NS); for (let i = NS - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }); })();

const clip = (x, a, b) => Math.max(a, Math.min(b, x));
function reachCurve(s, H, x) { // x: rate, pf (spread after tax x units/h), rs (relative spread), history: beat (times beaten per hour), rec (recent / weekly rate), dev (price / typical - 1)
  const h = clip(H, 1, 24), hist = x.beat != null, W = REACH.w[s][hist ? 1 : 0], a = clip(Math.log10(Math.max(x.pf, 1) / 3e6), -2, 2), b = Math.log10(Math.max(x.rate, .2) / 30), lh = Math.log10(h / 3);
  const f = [1, a, a * a, b, b * b, lh, Math.log10(clip(x.rs, .02, 6)), a * lh]; if (hist) f.push(Math.log10(1 + x.beat) - .6, clip(Math.log10(Math.max(.01, x.rec)), -2, .8), clip(x.dev, 0, 1), clip(-x.dev, 0, .5));
  const mean = Math.min(1.2, Math.exp(f.reduce((t, v, j) => t + v * W[j], 0))); let i = 0; while (i < 2 && h > HS[i + 1]) i++; const w = Math.log(h / HS[i]) / Math.log(HS[i + 1] / HS[i]), r = Math.max(0, RB.findIndex(c => x.rate <= c)), t = REACH.q[s];
  return t[i][r].map((v, q) => mean * (v * (1 - w) + t[i + 1][r][q] * w));
}
const quant = (c, u) => { const x = u * NQ - .5, i = Math.max(0, Math.min(NQ - 2, Math.floor(x))); return Math.max(0, c[i] + (c[i + 1] - c[i]) * (x - i)); };

/** Rates, typical prices and own reach record from earlier snapshots. */
function learn(history, id) {
  const r = { h: 0, t: [0, 0], ask: [], bid: [], beat: [0, 0], bh: 0 }; if (!history?.length) return r; let p0 = null, t0 = 0;
  for (const x of history) { const p = x.products?.[id], t = x.t > 1e11 ? x.t / 1000 : x.t; if (!p) { p0 = null; continue; } const q = p.quick_status, a = tops(p.buy_summary)[0]?.pricePerUnit, b = tops(p.sell_summary)[0]?.pricePerUnit; if (a) r.ask.push(a); if (b) r.bid.push(b);
    if (p0) { const dt = (t - t0) / 3600, d = [q.sellMovingWeek - p0.q.sellMovingWeek, q.buyMovingWeek - p0.q.buyMovingWeek]; if (dt > 0 && dt < .2 && d[0] >= 0 && d[1] >= 0) { r.h += dt; r.t[0] += d[0]; r.t[1] += d[1]; } if (dt > 0 && dt < .1) { r.bh += dt; if (b > p0.b + 1e-6) r.beat[0]++; if (a < p0.a - 1e-6) r.beat[1]++; } }
    p0 = { q, a, b }; t0 = t; }
  return r;
}

export function pick({ products, crafts, coins = 1.2e9, slots = 21, hoursAway = 8, tax = .01125, history = null, usual = null, options = {} }) {
  const o = { ...DEFAULTS, ...options }, H = Math.max(.5, hoursAway), recipes = crafts?.crafts ?? crafts ?? {}, sacks = new Set(crafts?.sacks ?? []), names = crafts?.names ?? {};
  const excl = o.exclude ? new Set(o.exclude) : new Set();
  // ---- markets
  const mk = new Map();
  const market = id => { if (mk.has(id)) return mk.get(id); const p = products[id]; let m = null; if (p?.quick_status) { const bids = tops(p.sell_summary), asks = tops(p.buy_summary), q = p.quick_status; if (bids[0] || asks[0]) { const L = learn(history, id);
      const rate = [q.sellMovingWeek / 168, q.buyMovingWeek / 168].map((w, s) => L.h >= 1 ? (w * 6 + L.t[s]) / (6 + L.h) : w);
      const bid = bids[0]?.pricePerUnit ?? 0, ask = asks[0]?.pricePerUnit ?? 0;
      const ma = L.ask.length >= 6 ? med(L.ask) : usual?.[id]?.[1] ?? 0, mb = L.bid.length >= 6 ? med(L.bid) : usual?.[id]?.[0] ?? 0, wk = [q.sellMovingWeek / 168, q.buyMovingWeek / 168], pf = Math.min(wk[0], wk[1]) * (ask * (1 - TAX0) - bid), rs = bid > 0 && ask > 0 ? (ask - bid) / bid : 1;
      const cur = [0, 1].map(s => { const c = reachCurve(s, H, { rate: wk[s], pf, rs, ...(L.h >= 1 && L.bh >= 1 && ma && mb ? { beat: L.beat[s] / L.bh, rec: rate[s] / Math.max(1e-9, wk[s]), dev: s ? ask / ma - 1 : bid / mb - 1 } : {}) }); return { c: c.map(x => x * wk[s] * H * o.reach), typ: c.reduce((a, x) => a + x, 0) / NQ * wk[s] * H * o.reach }; });
      // what the sell price is likely to be when you come back: a margin far above normal shrinks while you wait
      let keep = 1; const rel = bid > 0 ? (ask - bid) / bid : 9; if (rel > 3) keep = keepAt([.93, .86, .75], H); else if (rel > 1) keep = keepAt([.98, .95, .93], H); else if (rel > .4) keep = .98;
      if (ma > 0) { const d = ask / ma; if (d > 1.3) keep = Math.min(keep, keepAt([.86, .75, .55], H)); else if (d > 1.1) keep = Math.min(keep, keepAt([.97, .93, .88], H)); }
      // top offer far from the rest of the offers (one tiny bait offer does not matter to a sell offer, a gap above it does)
      const stack = id.startsWith('ENCHANTMENT_') || id.startsWith('ESSENCE_') ? (id.startsWith('ESSENCE_') ? 1e9 : 1) : 64;
      m = { id, most: stack === 1 ? 256 : MAXU, bids, asks, bid, ask, rate, cur, fake: rel > o.maxSpread, step: Math.max(.1, bid > 0 && ask > bid ? o.step * (ask - bid) : 0), sellAt: Math.min(bid + Math.max(0, ask - .1 - bid) * keep - Math.max(0, o.step * (ask - bid) - .1), ma > 0 && ask > o.pumped * ma ? ma : Infinity), spike: mb > 0 && bid > 1.5 * mb, load: 35 * stack, sack: sacks.has(id) }; } } mk.set(id, m); return m; };
  const walk = (lv, n) => { let c = 0, left = n; for (const l of lv) { const t = Math.min(left, l.amount); c += t * l.pricePerUnit; left -= t; if (left <= 0) return c; } return Infinity; };
  const dump = (m, n) => { let c = 0, left = n, last = 0; for (const l of m.bids) { const t = Math.min(left, l.amount); c += t * l.pricePerUnit; left -= t; last = l.pricePerUnit; if (left <= 0) break; } return (c + left * last * .8) * (1 - tax); };
  const fall = iv => 1 - .035 * Math.sqrt(H * iv / 8); // best buy orders fall on average while you are away
  // ---- recipe variants: buy each part, or make it when that is clearly cheaper
  const orderCost = m => m && m.bid > 0 ? m.bid : Infinity;
  const makeMemo = new Map();
  const cheapest = (id, depth, seen) => { const k = id + depth; if (makeMemo.has(k)) return makeMemo.get(k); const m = market(id); let best = { cost: orderCost(m), parts: { [id]: 1 }, steps: 0, make: [] }; if (depth > 0) for (const r of recipes[id] ?? []) { if (Object.keys(r.in).some(x => seen.includes(x))) continue; let c = 0, st = 1; const parts = {}, make = [{ item: id, needs: r.needs }]; for (const [x, n] of Object.entries(r.in)) { const s = cheapest(x, depth - 1, [...seen, id]); c += s.cost * n / r.makes; st += s.steps; make.unshift(...s.make); for (const y in s.parts) parts[y] = (parts[y] ?? 0) + s.parts[y] * n / r.makes; } if (c < best.cost * .96) best = { cost: c, parts, steps: st, make }; } if (seen.length < 2) makeMemo.set(k, best); return best; };
  const variants = [];
  for (const id in products) { if (excl.has(id)) continue; const m = market(id); if (!m || m.fake || !(m.ask > 0) || m.rate[1] * m.ask < o.minCoinFlow) continue;
    if (o.direct && m.bid > 0 && !m.spike) variants.push({ id, parts: { [id]: 1 }, steps: 0, direct: true });
    if (o.crafts) for (const r of recipes[id] ?? []) { const a = {}, b = {}, make = []; let sa = 1, diff = false; for (const [x, n] of Object.entries(r.in)) { a[x] = n / r.makes; const s = cheapest(x, 2, [id]); sa += s.steps; make.push(...s.make); if (s.steps) diff = true; for (const y in s.parts) b[y] = (b[y] ?? 0) + s.parts[y] * n / r.makes; } if (a[id]) continue; variants.push({ id, parts: a, steps: 1, makes: r.makes, needs: r.needs }); if (diff && !b[id]) variants.push({ id, parts: b, make, steps: sa, makes: r.makes, needs: r.needs }); } }
  // ---- value of one flip at every size
  const flips = [];
  for (const v of variants) { const out = market(v.id), ps = Object.entries(v.parts).map(([x, n]) => ({ m: market(x), n })); if (ps.length > o.maxLegs || ps.some(p => !p.m || excl.has(p.m.id))) continue;
    const net = out.sellAt * (1 - tax); const oc = ps.reduce((a, p) => a + p.n * (p.m.bid ? p.m.bid + p.m.step : Infinity), 0); const margin = net - oc; if (!(margin > 0) || margin / oc > o.maxMargin && !v.direct || margin / oc > 12) continue;
    // order mode: all orders, then move the parts with the smallest instant premium to instant buys
    const prem = ps.map((p, j) => [j, p.m.ask > 0 ? p.n * (p.m.ask - p.m.bid) : Infinity]).sort((a, b) => a[1] - b[1]); const modes = []; if (o.orders) modes.push(new Set()); if (!v.direct && o.instant) { const s = new Set(); for (const [j, c] of prem) { if (!(c < margin)) break; s.add(j); if (s.size === ps.length || o.orders) modes.push(new Set(s)); } }
    for (const inst of modes) { const all = inst.size === ps.length, legs = all ? 1 : ps.length - inst.size, intervals = all ? 1 : 2; const opts = [];
      const unitLoads = ps.reduce((a, p) => a + p.n / (p.m.sack ? 4 : 1) / p.m.load, 0) + (v.direct ? 1 : 1) / out.load;
      const typical = out.cur[1].typ / .35; let lastN = 0;
      for (const f of [.1, .2, .35, .5, .75, 1, 1.4, 2, 3, 4.5]) { let n = Math.floor(typical * f); for (const [j, p] of ps.entries()) n = Math.min(n, Math.floor((inst.has(j) ? o.instantUnits * Math.min(1, p.m.load / 2240) : p.m.most) / p.n)); n = Math.min(n, out.most, Math.floor(out.rate[1] * H * o.maxShare)); if (v.makes > 1) n -= n % v.makes; if (n < 1) n = typical * f >= .35 && out.rate[1] * H * o.maxShare >= (v.makes > 1 ? v.makes : 1) ? (v.makes > 1 ? v.makes : 1) : 0; if (n <= lastN) continue; lastN = n;
        let cost = 0, ok = true, carried = 0; const need = []; for (const [j, p] of ps.entries()) { const u = Math.ceil(p.n * n - 1e-9); if (inst.has(j) && u > o.instantUnits || u > p.m.most) ok = false; if (inst.has(j)) carried += u / Math.min(o.instantUnits, p.m.load); const c = inst.has(j) ? walk(p.m.asks, u) : u * (p.m.bid + p.m.step); cost += c; need.push({ u, c: c / u, i: inst.has(j), se: inst.has(j) ? 0 : sizeEffect(u / Math.max(.01, p.m.rate[0])) }); } if (n > o.maxPile || need.some(q => q.u > o.maxPile)) break; if (net - cost / n < o.minEach) continue; if (!ok || carried > 1.001 || !(cost < coins * o.maxShareOfCoins) || unitLoads * n > o.maxLoads) break;
        const risk = cost - .5 * dump(out, n); if (risk > o.maxLoss * coins) break;
        const so = sizeEffect(n / Math.max(.01, out.rate[1])), bidnet = dump(out, n) / n * fall(intervals); let e = 0, win = 0;
        for (let k = 0; k < NS; k++) { let sets = n, spent = 0; const got = ps.map((p, j) => { const q = need[j]; const g = q.i ? q.u : Math.min(q.u, Math.floor(quant(p.m.cur[0].c, SC[j + 1][k]) * q.se)); spent += g * q.c; sets = Math.min(sets, Math.floor(g / p.n + 1e-9)); return g; });
          if (v.makes > 1) sets -= sets % v.makes; const sold = Math.min(sets, Math.floor(quant(out.cur[1].c, SC[0][k]) * so)); let pr = sold * net + (sets - sold) * bidnet - spent; if (!v.direct) ps.forEach((p, j) => { const l = got[j] - sets * p.n; if (l > 0) pr += l * (p.m.bid || p.m.ask * .5) * (1 - tax) * fall(1); }); e += pr; if (pr > 0) win++; }
        e /= NS; const loads = unitLoads * n, effort = (legs + 1) * o.legCost + loads * o.loadCost + v.steps * o.stepCost; opts.push({ n, cost, e, win: win / NS, effort, need, loads, risk }); }
      const top = opts.reduce((a, q) => Math.max(a, q.e), 1e5), type = v.direct ? 0 : all ? 3 : ps.length > 1 ? 2 : 1, curse = o.calib * (o.curse === false ? 1 : Math.exp(CURSE[type] + CURSE[4] * Math.log(top / 2e6) + CURSE[5] * Math.log(H / 3)));
      for (let j = opts.length - 1; j >= 0; j--) { const q = opts[j]; q.e *= q.e > 0 ? curse * o.trust[type] : 1; q.win *= o.win[type]; q.value = (q.e - q.effort) / intervals - q.cost * o.holdCost; if (q.e < o.minExpected || q.win < o.minWin || q.risk > o.maxRisk * q.e || q.e < o.minProfitPerLoad * q.loads) opts.splice(j, 1); }
      if (opts.length) flips.push({ v, ps, inst, legs, intervals, opts, items: [v.id, ...ps.map(p => p.m.id)] }); } }
  if (o.all) return flips.map(f => { const q = f.opts.reduce((a, b) => b.value > a.value ? b : a); return { item: f.v.id, n: q.n, direct: !!f.v.direct, expected: q.e, coins: q.cost, x: { mar: (market(f.v.id).sellAt * (1 - tax)) * q.n / q.cost - 1, rs: market(f.v.id).ask / market(f.v.id).bid - 1, flow: market(f.v.id).rate[1] * market(f.v.id).ask, steps: f.v.steps, typ: q.n / market(f.v.id).cur[1].typ }, parts: f.ps.map((p, j) => ({ item: p.m.id, units: q.need[j].u, how: q.need[j].i ? 'instant' : 'order' })) }; });
  // ---- choose the set: shadow price on coins, slots filled by value per slot
  let best = null; const choose = lam => { const c = []; for (const f of flips) { let b = null; for (const q of f.opts) { const s = q.value - lam * q.cost; if (s > 0 && (!b || s > b.s)) b = { s, q, f }; } if (b) c.push(b); } c.sort((a, b) => b.s / b.f.legs - a.s / a.f.legs); const used = new Set(), out = []; let co = coins, sl = slots, tot = 0; for (const x of c) { if (sl <= 0) break; if (x.f.legs > sl || x.q.cost > co || x.f.items.some(i => used.has(i))) continue; x.f.items.forEach(i => used.add(i)); co -= x.q.cost; sl -= x.f.legs; tot += x.q.value; out.push(x); } return { out, tot }; };
  for (const lam of [0, .003, .006, .01, .015, .02, .03, .045, .07, .1, .15, .22, .33, .5]) { const r = choose(lam); if (!best || r.tot > best.tot) best = r; }
  return (best?.out ?? []).sort((a, b) => b.q.value - a.q.value).map(({ q, f }) => ({ item: f.v.id, name: names[f.v.id], n: q.n, direct: !!f.v.direct, coins: Math.round(q.cost), expected: Math.round(q.e),
    parts: f.ps.map((p, j) => ({ item: p.m.id, units: q.need[j].u, how: q.need[j].i ? 'instant' : 'order', price: +(q.need[j].i ? q.need[j].c : p.m.bid + p.m.step).toFixed(1) })), sellAt: +(market(f.v.id).ask - market(f.v.id).step).toFixed(1), undercut: +market(f.v.id).step.toFixed(1), steps: f.v.steps, make: f.v.make, needs: f.v.needs, mayLose: Math.round(q.risk), demand: Math.round(market(f.v.id).rate[1] * H), absences: f.intervals, perDay: Math.round(q.e / f.intervals * 24 / H), chanceOfProfit: +q.win.toFixed(2) }));
}
