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

REFRESH = 3600         # seconds between history updates
AFTER_REFUSAL = 86400  # if Coflnet refuses us, leave it alone for a day
LIMITS = {"hours": (.5, 24), "minutes": (1, 60), "coins": (1e6, 1e12), "slots": (2, 28),
          "forge_slots": (1, 7), "tax": (0, .1), "max_depth": (0, 6)}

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


def settings(data):
    """Settings from the page, with every number checked."""
    values = {}
    for name, (low, high) in LIMITS.items():
        if name in data:
            x = float(data[name])
            if not low <= x <= high:
                raise ValueError(f"{name.replace('_', ' ')} must be between {low:g} and {high:g}")
            values[name] = int(x) if name in ("slots", "forge_slots", "max_depth") else x
    return flipper.Settings(**values, skip=[str(i).upper() for i in data.get("skip", [])])


def summary(r, steps=()):
    p = r.plan
    return dict(item=p.item, craft=p.depth, buy=p.buy, sell=p.sell, profit=r.expected, coins=r.coins,
                slots=r.slots, seconds=r.seconds, up=sum(x > 0 for x in r.profits), visits=len(r.profits),
                steps=steps)


def make_plan(data):
    with planning:
        chosen, singles, steps = flipper.plan(settings(data))
    return dict(set=[summary(r, s) for r, s in zip(chosen, steps)], singles=[summary(r) for r in singles[:25]],
                orders=[o for s in steps for o in flipper.placed(s)],
                age=time.time() - history.newest())


def save_orders(data):
    orders = [[str(i), side, float(price)] for i, side, price in data["orders"]
              if side in ("sell_summary", "buy_summary")]
    flipper.remember(orders)
    return dict(saved=len(orders))


class Page(BaseHTTPRequestHandler):
    def reply(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(200, Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self.reply(200, dict(status, updated=history.newest(), items=len(list(history.FOLDER.glob("*.json.gz")))))
        else:
            self.reply(404, dict(error="not found"))

    def do_POST(self):
        action = {"/api/plan": make_plan, "/api/placed": save_orders}.get(self.path)
        # Other websites can't send JSON here without permission we never give.
        if not action or self.headers.get("Content-Type") != "application/json":
            return self.reply(404, dict(error="not found"))
        try:
            size = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
            self.reply(200, action(json.loads(self.rfile.read(size))))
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
