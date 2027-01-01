import assert from "node:assert";
import test from "node:test";
import list from "./items.json" with { type: "json" };
import { blocks, choose } from "./schedule.js";
import worker from "./worker.js";

const batches = Math.ceil(list.items.length / 30);
const H = 3600, T = 1_798_416_000 + 5 * H; // 5 hours into a block

function setup(reply) {
	const store = new Map(), asked = [];
	const env = { PAUSE: 0, COFLNET: "https://history.test", HISTORY: {
		get: async (k) => store.get(k)?.value ?? null,
		put: async (k, value) => void store.set(k, { value }),
	} };
	globalThis.fetch = async (url) => (asked.push(url), reply(url));
	return { env, store, asked, run: (time) => worker.scheduled({ scheduledTime: time * 1000 }, env) };
}

test("fetches the newest block first, then fills in older ones", () => {
	const all = blocks(T), done = {};
	assert.equal(all.length, 7);
	assert.equal(choose(T, done), all[0]);
	done[all[0]] = T;
	assert.equal(choose(T, done), all[1]);
	for (const b of all.slice(1)) done[b] = (b + 1) * 12 * H;
	assert.equal(choose(T, done), null);
	assert.equal(choose(T + 2 * H, done), all[0]); // two hours later it needs refreshing
	done[all[1]] -= 60; // an older block that was cut short gets finished
	assert.equal(choose(T, done), all[1]);
});

test("everything is collected within two and a half hours, without bursts", async () => {
	const { store, asked, run } = setup(() => new Response("[]"));
	for (let m = 0; m < 155; m++) {
		const before = asked.length;
		await run(T + m * 60);
		assert.ok(asked.length - before <= 30);
	}
	assert.equal([...store.keys()].filter((k) => !k.endsWith("index")).length, batches * 7);
	const [entry] = [...store].filter(([k]) => k.startsWith(`${list.id}/0/`)).map(([, v]) => v.value);
	assert.equal(JSON.parse(new TextDecoder().decode(entry)).length, 30);
});

test("one refusal stops everything", async () => {
	const { store, asked, run } = setup(() => new Response("blocked", { status: 403 }));
	for (let m = 0; m < 30; m++) await run(T + m * 60);
	assert.equal(asked.length, 1);
	assert.deepEqual([...store.keys()], ["refused"]);
});

test("serves the page and its files, and nothing else", async () => {
	const { env } = setup(() => new Response("[]"));
	const get = (path) => worker.fetch(new Request(`https://site.test${path}`), env);
	assert.match(await (await get("/")).text(), /finder\.mjs/);
	assert.match(await (await get("/replay")).text(), /planner\.js/);
	for (const path of ["/math", "/finder.mjs", "/crafts.json", "/usual.json"]) assert.equal((await get(path)).status, 200);
	assert.equal((await get("/python/profit.py")).status, 200);
	for (const path of ["/worker.js", "/constructor", "/api/history/0/1"]) assert.equal((await get(path)).status, 404);
});

test("a half-finished batch is never stored", async () => {
	let n = 0;
	const { store, run } = setup(() => new Response("[]", { status: ++n > 5 ? 429 : 200 }));
	await run(T);
	assert.equal(store.size, 0);
});
