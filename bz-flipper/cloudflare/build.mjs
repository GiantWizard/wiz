// Packs the craft finder, the older planner page and the Python flipper into site.js, which the Worker serves.
import { readFileSync, writeFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const page = read("../replay.html").split("<script>\n");
if (page.length !== 2) throw Error("replay.html changed: expected exactly one <script>");

const files = {
	"/": ["text/html", read("../index.html")],
	"/math": ["text/html", read("../math.html")],
	"/finder.mjs": ["text/javascript", read("../finder.mjs")],
	"/crafts.json": ["application/json", read("../crafts.json")],
	"/usual.json": ["application/json", read("../usual.json")],
	"/replay": ["text/html", page.join('<script src="/planner.js"></script>\n<script>\n')],
	"/planner.js": ["text/javascript", read("planner.js")],
	"/planner-worker.js": ["text/javascript", read("planner-worker.js")],
	"/items.json": ["application/json", read("items.json")],
};
for (const f of ["recipes", "books", "fusions", "npc"]) files[`/python/${f}.json`] = ["application/json", read(`../${f}.json`)];
for (const f of ["competition", "flipper", "flips", "history", "market", "profit", "recipes", "service"])
	files[`/python/${f}.py`] = ["text/plain", read(`../${f}.py`)];
writeFileSync(new URL("site.js", import.meta.url), `export default ${JSON.stringify(files)};\n`);
