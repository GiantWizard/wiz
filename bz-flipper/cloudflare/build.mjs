// Puts the page, the Python flipper and Python itself (Pyodide) into public/.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";

const here = new URL(".", import.meta.url), at = (p) => new URL(p, here);
rmSync(at("public"), { recursive: true, force: true });
mkdirSync(at("public/python"), { recursive: true });
mkdirSync(at("public/pyodide"));
for (const f of ["competition", "flipper", "flips", "history", "market", "profit", "recipes", "service"])
	cpSync(at(`../${f}.py`), at(`public/python/${f}.py`));
cpSync(at("../recipes.json"), at("public/python/recipes.json"));
for (const f of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"])
	cpSync(at(`node_modules/pyodide/${f}`), at(`public/pyodide/${f}`));
for (const f of ["planner.js", "planner-worker.js", "items.json"]) cpSync(at(f), at(`public/${f}`));
const page = readFileSync(at("../index.html"), "utf8"), mark = "<script>\n";
if (page.split(mark).length !== 2) throw Error("index.html changed: expected exactly one <script>");
writeFileSync(at("public/index.html"), page.replace(mark, '<script src="/planner.js"></script>\n' + mark));
