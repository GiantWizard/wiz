// Plans in the visitor's browser: a few background threads each run the Python flipper on
// a share of the flips, then one of them picks the best set.
(() => {
	const phone = matchMedia("(pointer: coarse)").matches; // phones have less memory
	const count = Math.max(1, Math.min(phone ? 2 : 4, (navigator.hardwareConcurrency || 2) - 1));
	const BATCH = 30; // as in worker.js
	let threads = [], loaded = new Set(), preparing = null;

	const ask = (thread, message) => new Promise((resolve, reject) => {
		thread.onmessage = (e) => e.data.error ? reject(Error(e.data.error)) : resolve(e.data.result);
		thread.onerror = () => reject(Error("The planner failed to start. Reload the page and try again."));
		thread.postMessage(message);
	});

	async function get(url, what) {
		const reply = await fetch(url).catch(() => null);
		if (!reply?.ok) throw Error(`Couldn't load ${what}. Try again in a minute.`);
		return reply;
	}

	const all = (make) => Promise.all(threads.map((t, n) => ask(t, make(n))));

	function reset() {
		threads.forEach((t) => t.terminate());
		threads = [];
		loaded = new Set();
	}

	// Start Python and load price history that isn't loaded yet. The threads split the
	// reading, then each gets the whole result.
	async function prepare() {
		const [status, { items }] = await Promise.all([
			get("/api/status", "price history").then((r) => r.json()),
			get("/items.json", "the item list").then((r) => r.json()),
		]);
		if (!status.segments.length) throw Error("No price history yet. It takes about 2.5 hours to collect after setting up.");
		if (!threads.length) threads = Array.from({ length: count }, () => new Worker("/planner-worker.js", { type: "module" }));
		const fresh = status.segments.filter((s) => !loaded.has(s.url))
			.map((s) => ({ url: s.url, items: items.slice(s.batch * BATCH, (s.batch + 1) * BATCH) }));
		const read = (await all((n) => ({ do: "read", files: fresh.filter((_, k) => k % count === n) }))).flat();
		await all(() => ({ do: "feed", rows: read.flatMap((f) => f.rows), updated: status.updated }));
		read.forEach((f) => loaded.add(f.url));
	}

	const ready = () => preparing ??= prepare().catch((e) => { reset(); throw e; }).finally(() => { preparing = null; });

	window.planInBrowser = async (data, say) => {
		say("Loading prices");
		const live = await get("https://api.hypixel.net/v2/skyblock/bazaar", "live prices from Hypixel").then((r) => r.text());
		await ready();
		say("Replaying flips");
		const base = { data: JSON.stringify(data) };
		try {
			const found = await all((part) => ({ ...base, do: "search", live, part, parts: count }));
			return JSON.parse(await ask(threads[0], { ...base, do: "answer", found }));
		} catch (e) {
			reset(); // start clean next time
			throw e;
		}
	};

	ready().catch(() => {}); // get going while the visitor fills in the form; errors show on Plan
})();
