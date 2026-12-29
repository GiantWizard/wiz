// Collects price history from Coflnet and hands it to the page, which does the thinking
// (planner.js). A free Worker gets too little computing time to replay flips itself.
//
// Items are split into batches and time into 12-hour blocks. Each stored entry is one
// batch in one block: a JSON list of Coflnet's replies, in item order. One more entry, the
// index, says how far each has got. Every minute one batch
// gets a turn, and does the most useful thing it can: refresh the newest block, or fill
// in a missing older one.
import list from "./items.json" with { type: "json" };
import site from "./site.js"; // made by build.mjs
import { BLOCK, DAYS, blocks, choose } from "./schedule.js";

const BATCH = 30;                // items, so 30 requests a minute; Coflnet allows 100
const KEEP = (DAYS + 2) * 86400; // storage cleans itself up
const REFUSED = "refused";

const batches = Math.ceil(list.items.length / BATCH);
const now = () => Math.floor(Date.now() / 1000);
const key = (batch, block) => `${list.id}/${batch}/${block}`;
const INDEX = `${list.id}/index`; // {block: {batch: fetched until}}
const readIndex = async (env) => JSON.parse((await env.HISTORY.get(INDEX)) ?? "{}");

async function collect(env, time) {
	if (await env.HISTORY.get(REFUSED)) return "waiting after a refusal";
	const batch = Math.floor(time / 60) % batches, index = await readIndex(env);
	const block = choose(time, Object.fromEntries(blocks(time).map((b) => [b, index[b]?.[batch] ?? 0])));
	if (block === null) return "nothing to do";

	const end = Math.min(time, (block + 1) * BLOCK);
	const iso = (t) => new Date(t * 1000).toISOString().slice(0, 19) + "Z";
	const parts = ["["]; // joined as they come: a free Worker has little time for parsing
	for (const item of list.items.slice(batch * BATCH, (batch + 1) * BATCH)) {
		const url = `${env.COFLNET}/api/bazaar/${encodeURIComponent(item).replaceAll("%3A", ":")}` +
			`/history?start=${iso(block * BLOCK)}&end=${iso(end)}`;
		const reply = await fetch(url, { headers: { "User-Agent": "bz-flipper/1.0" } });
		if (reply.status === 401 || reply.status === 403) {
			await env.HISTORY.put(REFUSED, "1", { expirationTtl: 86400 }); // leave them alone for a day
			return "refused";
		}
		if (reply.status === 400 || reply.status === 404) parts.push("[]", ",");
		else if (reply.ok) parts.push(await reply.arrayBuffer(), ",");
		else return `stopped at HTTP ${reply.status}`; // too fast or down: try again next turn
		await new Promise((r) => setTimeout(r, env.PAUSE));
	}
	parts[parts.length - 1] = "]";
	await env.HISTORY.put(key(batch, block), await new Blob(parts).arrayBuffer(), { expirationTtl: KEEP });
	const latest = await readIndex(env), kept = {};
	for (const b of blocks(time)) kept[b] = latest[b] ?? {};
	kept[block][batch] = end;
	await env.HISTORY.put(INDEX, JSON.stringify(kept));
	return `stored batch ${batch}, block ${block}`;
}

async function status(env) {
	const segments = [], time = now(), index = await readIndex(env);
	for (const block of blocks(time))
		for (const [batch, t] of Object.entries(index[block] ?? {}))
			segments.push({ url: `/api/history/${batch}/${block}?until=${t}`, batch: +batch, until: t });
	const newest = Array.from({ length: batches }, (_, b) =>
		Math.max(0, ...segments.filter((s) => s.batch === b).map((s) => s.until)));
	const refused = !!(await env.HISTORY.get(REFUSED));
	const total = batches * blocks(time).length;
	return {
		refused, segments,
		updated: Math.min(...newest.filter(Boolean), time) * (segments.length ? 1 : 0),
		items: newest.filter(Boolean).length === batches ? list.items.length : newest.filter(Boolean).length * BATCH,
		message: refused ? "Coflnet refused the download. Trying again within a day"
			: segments.length < total ? `Collecting price history, ${Math.floor(100 * segments.length / total)}% done`
			: "Prices update about every 75 minutes",
	};
}

export default {
	async fetch(request, env) {
		const { pathname } = new URL(request.url);
		if (pathname === "/api/status")
			return Response.json(await status(env), { headers: { "Cache-Control": "public, max-age=60" } });
		if (Object.hasOwn(site, pathname)) {
			const [type, body] = site[pathname];
			return new Response(body, { headers: { "Content-Type": `${type}; charset=utf-8`, "Cache-Control": "public, max-age=300" } });
		}
		const [, batch, block] = pathname.match(/^\/api\/history\/(\d{1,4})\/(\d{1,8})$/) ?? [];
		const body = batch && await env.HISTORY.get(key(batch, block), { type: "stream" });
		if (!body) return Response.json({ error: "not found" }, { status: 404 });
		// The address changes whenever the contents do, so browsers can keep it.
		return new Response(body, { headers: { "Content-Type": "application/json", "Cache-Control": "public, max-age=345600, immutable" } });
	},
	async scheduled(event, env) {
		console.log(await collect(env, Math.floor(event.scheduledTime / 1000)));
	},
};
