# Kestrel

![Cartoon of the Kestrel robot reading a QR label on a shop shelf](images/shop.svg)

A small store robot. It reads product codes with a camera, counts each item once, is driven by hand gestures, and shows the stock on a dashboard. It was built as a university robotics project.

You can try most of it with only a laptop and a webcam.

![Three steps: read the label, count it once, see the stock](images/how-it-works.svg)

The pictures are illustrations. The real car looks different.

## What works and what does not

- Reads QR and Code 128 labels and counts each item once per run.
- Drives the car by hand gestures, laptop keyboard, or a phone page.
- Shows counts per shelf, items close to their expiry date, and a CSV download.
- Sensors are not connected in the code. There is no obstacle stop, temperature reading or self-driving.
- `simulation.html` shows planned behavior with made-up values. They are not test results.

## Try it without installing

Download the project (Code > Download ZIP), open `simulation.html` in a browser and press Start.

## Set up (Windows)

You need [Python](https://www.python.org/downloads/) (tested with 3.14; tick "Add to PATH") and [Git](https://git-scm.com/).

```
git clone https://github.com/Walaa2S/kestrel-store-robot.git
cd kestrel-store-robot
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If pyzbar gives a DLL error, install the Visual C++ 2013 Redistributable (x64) from Microsoft.

## Run on the laptop

Use two terminals in the project folder:

```
.venv\Scripts\python.exe dashboard.py
```

```
.venv\Scripts\python.exe kestrel.py
```

Open http://127.0.0.1:8000, pick the shelf, then show a label to the webcam. Labels are in `labels`; print `QR_only_A4.pdf` or show `QR_only.png` on a phone. Press Q in the camera window to quit and R to reset its count. R does not reset the dashboard; restart `dashboard.py` for that.

![Hand gestures: index up, index down, thumb left, thumb right, open palm](images/gestures.svg)

| Gesture | Car |
|---|---|
| Index finger up | Forward |
| Index finger down | Backward |
| Thumb left | Left |
| Thumb right | Right |
| Open palm, unclear hand or no hand | Stop |

The dashboard has no password and other devices on your network can open it, so use a network you trust.

## Build the car

Parts: ESP32 dev board, L298N motor driver, 4 TT motors with wheels, chassis and battery.

| L298N | ESP32 pin |
|---|---|
| ENA, IN1, IN2 (right motors) | 25, 26, 27 |
| ENB, IN3, IN4 (left motors) | 33, 14, 13 |

Remove the ENA and ENB jumpers. Power the motors from the battery through the L298N, not from the ESP32, and connect all the grounds together.

1. Install the PlatformIO IDE extension in VS Code and open the `esp32` folder.
2. Copy `include/secrets.example.h` to `include/secrets.h` and set your own password. Without one, the board uses the public default `kestrel2026`, and anyone nearby could drive the car.
3. Press Upload.

**Lift the wheels off the ground for the first test.** The car cannot see obstacles. It stops after 0.5 seconds without a command.

## Drive the car

Replace `COM4` with your board's port. Only one program can use the port at a time.

| Way | How |
|---|---|
| Hand gestures and counting | `.venv\Scripts\python.exe kestrel.py COM4` |
| Same, with a phone camera | `.venv\Scripts\python.exe kestrel.py COM4 http://PHONE_IP:8081/video` |
| Keyboard (W A S D) | `.venv\Scripts\python.exe drive.py COM4` |
| Phone page | Join the Wi-Fi network `Kestrel`, then open http://192.168.4.1 |

For the phone camera, use an app that streams video over Wi-Fi and enter its address.

## Use your own products

1. Edit the names, item count and barcode numbers in `products.py`.
2. Put the expiry dates in `expiry.csv`. The dates there now are examples.
3. Run `.venv\Scripts\python.exe make_labels.py` to make new labels. It does not update the `QR_only` files, so print `labels/print_A4.pdf`.

Every item needs its own QR label, such as `WATER-001`. A normal shop barcode (EAN-13) is the same on every bottle, so it is read but not counted.

## Credits

Hand tracking uses Google's [MediaPipe](https://github.com/google-ai-edge/mediapipe) and its hand landmarker model (`hand_landmarker.task`).

## License

The project is under the [MIT License](LICENSE): you may use, change and share it if you keep the copyright and license notice. `hand_landmarker.task` is Google's file and keeps its own license.
