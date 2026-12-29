// One background thread: Python (Pyodide) running the same flipper as the terminal version.
import { loadPyodide } from "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/pyodide.mjs";

const FIELDS = ["buy", "sell", "minBuy", "maxBuy", "minSell", "maxSell", "sellVolume", "buyVolume", "buyMovingWeek", "sellMovingWeek"];
const FILES = ["competition.py", "flipper.py", "flips.py", "history.py", "market.py", "profit.py", "recipes.py", "service.py", "recipes.json", "books.json", "fusions.json", "npc.json"];

async function start() {
	const py = await loadPyodide({ indexURL: "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/" });
	py.FS.mkdir("/flipper");
	await Promise.all(FILES.map(async (f) => {
		const reply = await fetch(`/python/${f}`);
		if (!reply.ok) throw Error(`missing ${f}`);
		py.FS.writeFile(`/flipper/${f}`, new Uint8Array(await reply.arrayBuffer()));
	}));
	py.runPython(`
import sys, json, pickle
from array import array
sys.path.insert(0, "/flipper")
import history, service

def feed(item, data):
    numbers = array("d")
    numbers.frombytes(data.to_py())
    history.feed(item, numbers)  # slices of an array take half the memory of lists

def updated(when):
    history.feed_time = when

def search(data, text, part, parts):
    global live
    live = {i: p for i, p in json.loads(text)["products"].items() if p["sell_summary"] and p["buy_summary"]}
    return pickle.dumps(service.search(json.loads(data), live, part, parts))

def answer(data, found):
    found = [r for part in found.to_py() for r in pickle.loads(part)]
    return json.dumps(service.answer(json.loads(data), live, found))
`);
	return py;
}

// Download stored replies and pack each item's rows into one block of numbers.
async function read(files) {
	return (await Promise.all(files.map(async ({ url, items }) => {
		const reply = await fetch(url);
		if (!reply.ok) return []; // replaced a moment ago: the next plan gets it
		const rows = (await reply.json()).map((list, n) => {
			const flat = new Float64Array(list.length * (FIELDS.length + 1));
			let i = 0;
			for (const r of list) {
				flat[i++] = Date.parse(r.timestamp.slice(0, 19) + "Z") / 1000;
				for (const f of FIELDS) flat[i++] = r[f] ?? 0;
			}
			return { item: items[n], bytes: new Uint8Array(flat.buffer) };
		});
		return [{ url, rows: rows.filter((r) => r.bytes.length) }];
	}))).flat();
}

const python = start();
const actions = {
	read: (py, m) => read(m.files),
	feed(py, m) {
		const feed = py.globals.get("feed");
		for (const { item, bytes } of m.rows) feed(item, bytes);
		py.globals.get("updated")(m.updated);
	},
	search(py, m) {
		const bytes = py.globals.get("search")(m.data, m.live, m.part, m.parts), found = bytes.toJs();
		bytes.destroy();
		return found;
	},
	answer: (py, m) => py.globals.get("answer")(m.data, m.found),
};

onmessage = async ({ data: m }) => {
	try {
		postMessage({ result: await actions[m.do](await python, m) });
	} catch (e) {
		// Python errors end with "SomeError: what happened"
		postMessage({ error: String(e.message ?? e).trim().split("\n").pop().replace(/^\w+Error: /, "") });
	}
};
