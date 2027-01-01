#!/usr/bin/env python3
"""The flipper as a web page:  python3 web.py  then open http://localhost:8000

Leave it running. It refreshes price history in the background, so your to-do list is
ready within half a minute of logging in."""

import argparse
import json
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import flipper
import history
import market
import recipes
import service

REFRESH = 3600         # seconds between history updates
AFTER_REFUSAL = 86400  # if Coflnet refuses us, leave it alone for a day

FILES = {"/": ("index.html", "text/html"), "/math": ("math.html", "text/html"), "/replay": ("replay.html", "text/html"),
         "/finder.mjs": ("finder.mjs", "text/javascript"), "/crafts.json": ("crafts.json", "application/json"),
         "/usual.json": ("usual.json", "application/json")}

status = {"message": "Starting", "refused": False}
planning = threading.Lock()  # planning is heavy, so one at a time


def keep_updated(items):
    while True:
        wait = REFRESH
        try:
            names = market.shortlist(market.fetch(), recipes.load(), .0125, items)
            status["message"] = f"Updating prices for {len(names)} items"
            ok = history.download(names, flipper.DAYS, progress=lambda s: status.update(message=s))
            status.update(refused=not ok, message="Prices are up to date" if ok else
                          "Coflnet refused the download. Trying again tomorrow.")
            wait = REFRESH if ok else AFTER_REFUSAL
        except Exception as exc:  # e.g. no internet: say so and try again
            status["message"], wait = f"Price update failed ({exc}). Trying again in 5 minutes.", 300
        time.sleep(wait)


def make_plan(data):
    with planning:
        live = market.fetch()
        return service.answer(data, live, service.search(data, live))


class Page(BaseHTTPRequestHandler):
    def reply(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in FILES:
            name, kind = FILES[self.path]
            self.reply(200, Path(__file__).with_name(name).read_bytes(), kind + "; charset=utf-8")
        elif self.path == "/api/status":
            self.reply(200, dict(status, updated=history.newest(), items=len(list(history.FOLDER.glob("*.json.gz")))))
        else:
            self.reply(404, dict(error="not found"))

    def do_POST(self):
        # Other websites can't send JSON here without permission we never give.
        if self.path != "/api/plan" or self.headers.get("Content-Type") != "application/json":
            return self.reply(404, dict(error="not found"))
        try:
            size = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
            self.reply(200, make_plan(json.loads(self.rfile.read(size))))
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
            self.reply(400, dict(error=str(exc)))

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 lets your phone open it on your home network")
    ap.add_argument("--items", type=int, default=400, help="how many items to keep price history for")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Page)
    threading.Thread(target=keep_updated, args=(args.items,), daemon=True).start()
    print(f"Open http://localhost:{args.port}  (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(f"http://localhost:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
