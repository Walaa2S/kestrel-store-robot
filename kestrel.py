"""Kestrel in one window: read product codes and drive the car by hand, from the laptop webcam.

python kestrel.py          codes are counted, hand commands are only shown
python kestrel.py COM4     hand commands are also sent to the ESP32 over the USB cable
python kestrel.py COM4 http://PHONE_IP:8081/video   codes and hand both from the phone camera

Hand: index up = forward, index down = backward, thumb left/right = turn, open palm = stop.
No hand or an unclear one always stops the car. Press Q to quit, R to reset the count.
"""
import json
import sys
import time
from threading import Thread

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from gestures import BONES, MODEL, NAMES, Smoother, classify, open_car, steady
from products import PRODUCTS, lookup
import read_codes
from read_codes import LIVE, ItemCounter, read, send_items


def save_live(frame):
    """Save a small copy of the frame for the dashboard."""
    small = cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1])))
    ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if ok:
        tmp = LIVE.with_suffix(".tmp")
        tmp.write_bytes(jpg.tobytes())
        try:
            tmp.replace(LIVE)
        except PermissionError:
            pass  # the dashboard is reading the old picture; try again next time


class Car:
    """USB link to the ESP32 that does not crash the program if the cable moves."""

    def __init__(self, port):
        self.port, self.link, self.next_try = port, None, 0

    def send(self, data):
        if self.link is None:
            if time.monotonic() < self.next_try:
                return
            try:
                self.link = open_car(self.port)
                print("Car connected", flush=True)
            except Exception:
                self.next_try = time.monotonic() + 2
                return
        try:
            self.link.write(data)
            self.link.read(self.link.in_waiting)  # throw away the board's messages
        except Exception:
            print("Car link lost (check the USB cable). Trying again...", flush=True)
            try:
                self.link.close()
            except Exception:
                pass
            self.link, self.next_try = None, time.monotonic() + 2


class Phone(Thread):
    """Reads the phone video and its codes in the background, so the hand
    control never waits for the phone (the phone video can lag)."""

    def __init__(self, source, counter):
        super().__init__(daemon=True)
        self.video, self.counter, self.shot, self.found = cv2.VideoCapture(source), counter, None, []
        self.frames = 0

    def run(self):
        while True:
            ok, shot = self.video.read()
            if not ok:
                print("No video from the phone", flush=True)
                time.sleep(1)
                continue
            found = read(shot)
            self.counter.update(c.data.decode("utf-8", "replace") for c in found)
            self.shot, self.found = shot, found
            self.frames += 1


def main():
    port = next((a for a in sys.argv[1:] if a.upper().startswith("COM")), None)
    url = next((a for a in sys.argv[1:] if "://" in a), None)
    car = Car(port) if port else None
    phone = None
    if url:
        sys.argv = [sys.argv[0], url]  # camera_source() reads the URL from here
        source = read_codes.camera_source()
    cam = None
    if not url:  # with a phone, the phone camera reads both the codes and the hand
        cam = cv2.VideoCapture(0)
        if not cam.isOpened():
            sys.exit("Camera not found")
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    Thread(target=send_items, daemon=True).start()

    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
    )
    counter, smoother = ItemCounter(), Smoother()
    if url:
        phone = Phone(source, counter)
        if not phone.video.isOpened():
            sys.exit("Phone camera not found")
        phone.start()
    points, world, shown = [], [], None
    used = 0  # last phone frame handled
    start = last_live = last_counts = time.monotonic()
    try:
        with vision.HandLandmarker.create_from_options(options) as hands:
            while True:
                if phone:
                    # Wait for a new phone frame. Nothing is sent meanwhile, so if the
                    # phone video stops, the car stops by itself after 0.5 s.
                    if phone.frames == used:
                        if cv2.waitKey(5) & 0xFF == ord("q"):
                            break
                        continue
                    used = phone.frames
                    raw, found = phone.shot.copy(), phone.found  # codes already read and counted
                else:
                    ok, raw = cam.read()
                    if not ok:
                        print("No video from the camera")
                        break
                h, w = raw.shape[:2]

                # Codes are read from the normal image (a mirrored QR code cannot be read)
                if not phone:
                    found = read(raw)
                    counter.update(c.data.decode("utf-8", "replace") for c in found)

                # Hands use the mirrored image, so left is the user's left
                frame = cv2.flip(raw, 1)
                image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                 data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                result = hands.detect_for_video(image, int((time.monotonic() - start) * 1000))
                seen = bool(result.hand_landmarks)
                points = steady(points, [(q.x * w, q.y * h) for q in result.hand_landmarks[0]] if seen else [])
                world = steady(world, [(q.x, q.y, q.z) for q in result.hand_world_landmarks[0]] if seen else [])
                command = smoother.update(classify(points, world) if points else "S")

                if car:
                    car.send(command.encode())  # every frame, so the 0.5 s stop never fires while moving
                if car and time.monotonic() - last_counts > 1:
                    last_counts = time.monotonic()  # counts for the phone page at 192.168.4.1
                    names = {name: counter.count[key] for key, name in PRODUCTS.items()}
                    car.send((json.dumps(names) + "\n").encode())
                if command != shown:
                    print(f"{command}  {NAMES[command]}", flush=True)
                    shown = command

                # Drawing on the mirrored image
                for c in found:
                    text = c.data.decode("utf-8", "replace")
                    color = (0, 180, 0) if lookup(text)[0] else (0, 0, 255)  # red = unknown
                    x, y, bw, bh = c.rect
                    x = w - x - bw  # mirror the box
                    cv2.rectangle(frame, (x, y), (x + bw, y + bh), color, 2)
                    cv2.putText(frame, text, (x, max(y - 8, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                for a, b in BONES if points else []:
                    cv2.line(frame, tuple(map(int, points[a])), tuple(map(int, points[b])),
                             (255, 255, 255), 2, cv2.LINE_AA)
                color = (0, 0, 255) if command == "S" else (0, 180, 0)
                cv2.putText(frame, f"Car: {NAMES[command]}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 3)
                for i, (key, name) in enumerate(PRODUCTS.items()):
                    cv2.putText(frame, f"{name}: {counter.count[key]}", (10, 80 + i * 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 120, 0), 2)

                if time.monotonic() - last_live > 0.3:
                    last_live = time.monotonic()
                    save_live(frame)
                cv2.imshow("Kestrel", frame)
                pressed = cv2.waitKey(1) & 0xFF
                if pressed == ord("q"):
                    break
                if pressed == ord("r"):
                    counter = ItemCounter()
                    if phone:
                        phone.counter = counter
    finally:
        if car:
            car.send(b"S")
        if cam:
            cam.release()
        if phone:
            phone.video.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
