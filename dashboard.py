"""Kestrel dashboard server. Uses only the Python standard library.

python dashboard.py     then open http://127.0.0.1:8000
Counts are kept in memory and are lost when the server stops.
"""
import csv
import json
import time
from collections import Counter
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from products import PRODUCTS, lookup

PAGE = Path(__file__).parent / "dashboard.html"
SHELVES = ["A", "B", "C"]  # change to the real shelf names
EXPIRY_FILE = Path(__file__).parent / "expiry.csv"
FRONT_DAYS = 7  # this many days left or fewer: move the item to the front
OFFER_DAYS = 2  # this many days left or fewer: put the item on offer


def load_expiry():
    """Read item expiry dates. Missing file or bad rows are skipped."""
    dates = {}
    try:
        with open(EXPIRY_FILE, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    dates[row["item"].strip()] = date.fromisoformat(row["expires"].strip())
                except (KeyError, ValueError, AttributeError):
                    print("Skipped expiry row:", row)
    except FileNotFoundError:
        print("No expiry.csv, expiry check is off")
    return dates


def action(days):
    if days < 0:
        return "Remove from shelf"
    if days <= OFFER_DAYS:
        return "Put on offer"
    if days <= FRONT_DAYS:
        return "Move to front"
    return None


class Store:
    def __init__(self):
        self.lock = Lock()
        self.shelf = SHELVES[0]
        self.seen = set()
        self.where = {}  # item id -> shelf
        self.expiry = load_expiry()
        self.counts = {s: Counter() for s in SHELVES}

    def set_shelf(self, shelf):
        if shelf not in SHELVES:
            return False
        with self.lock:
            self.shelf = shelf
        return True

    def add(self, text):
        """Count an item on the current shelf. Return False if it is a repeat
        or not a known item."""
        key, item = lookup(text)
        with self.lock:
            if not item or item in self.seen:
                return False
            self.seen.add(item)
            self.where[item] = self.shelf
            self.counts[self.shelf][key] += 1
        return True

    def alerts(self):
        """Counted items that need action, soonest first. Call with the lock held."""
        today, out = date.today(), []
        for item, shelf in self.where.items():
            if item in self.expiry:
                days = (self.expiry[item] - today).days
                if action(days):
                    out.append({"item": item, "shelf": shelf, "expires": self.expiry[item].isoformat(),
                                "days": days, "action": action(days)})
        return sorted(out, key=lambda a: a["days"])

    def state(self):
        with self.lock:
            return {
                "alerts": self.alerts(),
                "checked": sum(i in self.expiry for i in self.where),
                "products": PRODUCTS,
                "shelves": SHELVES,
                "shelf": self.shelf,
                "counts": {s: {k: self.counts[s][k] for k in PRODUCTS} for s in SHELVES},
            }


store = Store()


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path.startswith("/live.jpg"):
            live = Path(__file__).parent / "live.jpg"
            if live.exists() and time.time() - live.stat().st_mtime < 5:
                self.send(200, live.read_bytes(), "image/jpeg")
            else:
                self.send(404, {"error": "camera off"})
        elif self.path == "/state":
            self.send(200, store.state())
        else:
            self.send(404, {"error": "not found"})

    def do_POST(self):
        # Requiring JSON stops other web pages from posting here
        if self.headers.get("Content-Type") != "application/json":
            return self.send(415, {"error": "JSON only"})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            value = str(data["shelf" if self.path == "/shelf" else "item"])
        except (ValueError, KeyError, TypeError):
            return self.send(400, {"error": "bad request"})
        if self.path == "/shelf":
            ok = store.set_shelf(value)
            self.send(200 if ok else 400, {"ok": ok})
        elif self.path == "/count":
            self.send(200, {"added": store.add(value)})
        else:
            self.send(404, {"error": "not found"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    import socket
    print("Dashboard: http://127.0.0.1:8000  (Ctrl+C to stop)")
    # Phones on the same network (the laptop hotspot) open the laptop's address instead
    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        print(f"On the phone: http://{ip}:8000")
    try:
        ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
