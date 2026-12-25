"""Read QR, Code 128 and EAN-13 from a camera and count each item once.

python read_codes.py                          laptop webcam
python read_codes.py http://PHONE_IP:8081/video   phone camera (asks for its user name and password)
Press Q to quit, R to reset the count.
"""
import base64
import json
import sys
import time
from pathlib import Path
from collections import Counter
from getpass import getpass
from queue import Queue
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import cv2
from pyzbar.pyzbar import ZBarSymbol, decode

from products import PRODUCTS, lookup

TYPES = [ZBarSymbol.QRCODE, ZBarSymbol.CODE128, ZBarSymbol.EAN13]
NEEDED = 3  # frames in a row with the same code before it is accepted
DASHBOARD = "http://127.0.0.1:8000/count"
LIVE = Path(__file__).parent / "live.jpg"  # latest frame, shown on the dashboard
to_send = Queue()


def send_items():
    """Send counted items to the dashboard. Keep trying if it is not running."""
    while True:
        body = json.dumps({"item": to_send.get()}).encode()
        while True:
            try:
                urlopen(Request(DASHBOARD, body, {"Content-Type": "application/json"}), timeout=2).close()
                break
            except OSError:
                time.sleep(1)


def read(frame):
    """Return the codes found in one image."""
    return decode(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), symbols=TYPES)


class ItemCounter:
    def __init__(self):
        self.streak = Counter()
        self.seen = set()
        self.count = Counter()

    def update(self, texts):
        texts = set(texts)
        self.streak = Counter({t: self.streak[t] + 1 for t in texts})
        for text in texts:
            key, item = lookup(text)
            # EAN-13 is the same on every bottle, so it is shown but not counted
            if item and item not in self.seen and self.streak[text] >= NEEDED:
                self.seen.add(item)
                self.count[key] += 1
                to_send.put(item)
                print(f"+1 {PRODUCTS[key]} ({item})")


def camera_source():
    """The laptop webcam, or the phone URL with the login the user types."""
    if len(sys.argv) < 2:
        return 0
    url = sys.argv[1]
    scheme, _, rest = url.partition("://")
    user = input("Camera user name (Enter if none): ").strip()
    password = getpass("Camera password: ") if user else ""
    if scheme == "http":
        check_phone(url, user, password)
    if not user:
        return url
    return f"{scheme}://{quote(user, safe='')}:{quote(password, safe='')}@{rest}"


def check_phone(url, user, password):
    """Say why the phone camera cannot be used, instead of only 'not found'."""
    request = Request(url)
    if user:
        login = base64.b64encode(f"{user}:{password}".encode()).decode()
        request.add_header("Authorization", "Basic " + login)
    try:
        with urlopen(request, timeout=10) as reply:
            print("Phone answered:", reply.headers.get("Content-Type"))
    except HTTPError as error:
        if error.code == 401:
            sys.exit(f"Wrong user name or password ({len(password)} characters typed)")
        sys.exit(f"The phone refused the video: error {error.code}")
    except OSError as error:
        sys.exit(f"The phone did not answer. Open the app and keep the screen on. ({error})")


def main():
    cam = cv2.VideoCapture(camera_source())
    if not cam.isOpened():
        sys.exit("Camera not found")
    Thread(target=send_items, daemon=True).start()
    counter = ItemCounter()
    last_live = 0
    while True:
        ok, frame = cam.read()
        if not ok:
            print("No video from the camera")
            break
        found = read(frame)
        counter.update(c.data.decode("utf-8", "replace") for c in found)
        for c in found:
            text = c.data.decode("utf-8", "replace")
            color = (0, 180, 0) if lookup(text)[0] else (0, 0, 255)  # red = unknown
            x, y, w, h = c.rect
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            cv2.putText(frame, f"{c.type}: {text}", (x, max(y - 8, 15)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        for i, (key, name) in enumerate(PRODUCTS.items()):
            cv2.putText(frame, f"{name}: {counter.count[key]}", (10, 30 + i * 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 120, 0), 2)
        if time.monotonic() - last_live > 0.3:
            last_live = time.monotonic()
            small = cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1])))
            ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                tmp = LIVE.with_suffix(".tmp")
                tmp.write_bytes(jpg.tobytes())
                try:
                    tmp.replace(LIVE)  # whole file at once, so the page never gets half a picture
                except PermissionError:
                    pass  # the dashboard is reading the old picture
        cv2.imshow("Kestrel", frame)
        pressed = cv2.waitKey(1) & 0xFF
        if pressed == ord("q"):
            break
        if pressed == ord("r"):
            counter = ItemCounter()
    cam.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
