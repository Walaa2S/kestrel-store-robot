"""Turn hand gestures from the laptop webcam into car commands and print them.

Index up = F, index down = B, thumb left = L, thumb right = R, open palm = S.
No hand or an unclear gesture is always S. Press Q to quit.

python gestures.py          print the commands only
python gestures.py COM4     also send them to the ESP32 over the USB cable
"""
import sys
import time
from math import acos, degrees, dist
from pathlib import Path

import cv2
import serial
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

MODEL = Path(__file__).parent / "hand_landmarker.task"
NAMES = {"F": "Forward", "B": "Backward", "L": "Left", "R": "Right", "S": "Stop"}
BLEND = 0.6  # share of the new frame in each point; lower is steadier but slower
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
         (18, 19), (19, 20), (0, 17)]
NEEDED = 4  # frames in a row before the car may move


def bend(w, a, b, c, d):
    """Angle in degrees between the first bone (a-b) and the last bone (c-d)."""
    u = [y - x for x, y in zip(w[a], w[b])]
    v = [y - x for x, y in zip(w[c], w[d])]
    size = dist(w[a], w[b]) * dist(w[c], w[d])
    if size == 0:
        return 60  # unclear
    return degrees(acos(max(-1, min(1, sum(x * y for x, y in zip(u, v)) / size))))


def reach(p, k):
    """Wrist-to-tip over wrist-to-middle-joint, for the finger that starts at k."""
    return dist(p[k + 3], p[0]) / max(dist(p[k + 1], p[0]), 1e-6)


def classify(p, w):
    """Return a command. p: 21 points (x, y) in pixels, mirrored image. w: the
    same points in 3D. The 2D view is better for the back of the hand, where
    the folded fingers are hidden; the 3D view helps when the hand is turned."""
    up = []
    for k in (5, 9, 13, 17):
        angle, flat = bend(w, k, k + 1, k + 2, k + 3), reach(p, k)
        # Anything between straight and folded is unclear, so it is None
        up.append(False if flat < 0.9 or angle > 75 else
                  True if flat > 1.15 and angle < 60 else None)

    # The 3D check rejects two raised fingers read as one
    if up[0] is True and up[1:] == [False] * 3 and all(reach(w, k) < 0.95 for k in (9, 13, 17)):
        dx, dy = p[8][0] - p[5][0], p[8][1] - p[5][1]
        if abs(dy) > 1.5 * abs(dx):
            return "F" if dy < 0 else "B"
    if up == [False] * 4 and dist(p[4], p[5]) > 0.5 * dist(p[0], p[9]):
        dx, dy = p[4][0] - p[2][0], p[4][1] - p[2][1]
        if abs(dx) > 1.2 * abs(dy):
            return "L" if dx < 0 else "R"
    return "S"


def steady(old, new):
    """Blend the points with the last frame to reduce shaking."""
    if not old or not new:
        return new
    return [tuple(a + BLEND * (b - a) for a, b in zip(q, r)) for q, r in zip(old, new)]


class Smoother:
    """Stop at once, but move only after NEEDED equal frames."""

    def __init__(self):
        self.command, self.last, self.streak = "S", "S", 0

    def update(self, new):
        self.streak = self.streak + 1 if new == self.last else 1
        self.last = new
        if new != self.command:
            # A changed gesture stops the car until the new one is confirmed
            self.command = new if new == "S" or self.streak >= NEEDED else "S"
        return self.command


def open_car(port):
    """Open the USB link to the ESP32 without resetting the board."""
    link = serial.Serial()
    link.port, link.baudrate, link.timeout = port, 115200, 0
    link.dtr = link.rts = False  # True would reset the ESP32
    link.open()
    return link


def main():
    car = open_car(sys.argv[1]) if len(sys.argv) > 1 else None
    cam = cv2.VideoCapture(0)
    if not cam.isOpened():
        sys.exit("Camera not found")
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)  # more pixels on the hand
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
    )
    points, world = [], []
    smoother, shown, start = Smoother(), None, time.monotonic()
    try:
        with vision.HandLandmarker.create_from_options(options) as hands:
            while True:
                ok, frame = cam.read()
                if not ok:
                    print("No video from the camera")
                    break
                frame = cv2.flip(frame, 1)  # mirror, so left is the user's left
                h, w = frame.shape[:2]
                image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                 data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                result = hands.detect_for_video(image, int((time.monotonic() - start) * 1000))
                found = bool(result.hand_landmarks)
                points = steady(points, [(q.x * w, q.y * h) for q in result.hand_landmarks[0]] if found else [])
                world = steady(world, [(q.x, q.y, q.z) for q in result.hand_world_landmarks[0]] if found else [])
                command = smoother.update(classify(points, world) if points else "S")
                if car:
                    car.write(command.encode())  # every frame, so the 0.5 s stop never fires while moving
                    car.read(car.in_waiting)     # throw away the board's messages
                if command != shown:
                    print(f"{command}  {NAMES[command]}", flush=True)
                    shown = command
                for a, b in BONES if points else []:
                    cv2.line(frame, tuple(map(int, points[a])), tuple(map(int, points[b])),
                             (255, 255, 255), 2, cv2.LINE_AA)
                for x, y in points:
                    cv2.circle(frame, (int(x), int(y)), 4, (0, 180, 0), -1)
                color = (0, 0, 255) if command == "S" else (0, 180, 0)
                cv2.putText(frame, f"{command}: {NAMES[command]}", (10, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.2, color, 3)
                if not points:
                    cv2.putText(frame, "No hand found", (10, 80),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                cv2.imshow("Kestrel gestures", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        cam.release()
        cv2.destroyAllWindows()
        if car:
            car.write(b"S")
            car.close()
        if shown != "S":
            print("S  Stop", flush=True)


if __name__ == "__main__":
    main()
