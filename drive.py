"""Drive the car from the laptop keyboard over the USB cable.

python drive.py COM4

Hold W = forward, S = backward, A = left, D = right (arrow keys work too).
Space = stop. Q = quit. Letting go of the key stops the car.
Close kestrel.py first: only one program can use COM4.
"""
import msvcrt
import sys
import time

from gestures import NAMES, open_car

KEYS = {"w": "F", "s": "B", "a": "L", "d": "R", " ": "S",
        "H": "F", "P": "B", "K": "L", "M": "R"}  # H P K M = arrow keys after a 0xE0 byte
HOLD = 0.6  # s a key keeps the car moving; covers the keyboard's repeat delay


def main():
    if len(sys.argv) < 2:
        sys.exit("Use: python drive.py COM4")
    car = open_car(sys.argv[1])
    print(__doc__.split("\n\n")[2], flush=True)
    command, last_key, shown = "S", 0, None
    try:
        while True:
            while msvcrt.kbhit():
                key = msvcrt.getwch()
                if key in ("\x00", "\xe0"):  # arrow keys come as two characters
                    key = msvcrt.getwch()
                elif key.lower() == "q":
                    return
                else:
                    key = key.lower()
                if key in KEYS:
                    command, last_key = KEYS[key], time.monotonic()
            if time.monotonic() - last_key > HOLD:
                command = "S"
            car.write(command.encode())  # sent often, so the 0.5 s stop never fires while a key is held
            car.read(car.in_waiting)     # throw away the board's messages
            if command != shown:
                print(f"{command}  {NAMES[command]}", flush=True)
                shown = command
            time.sleep(0.1)
    finally:
        car.write(b"S")
        car.close()
        print("S  Stop")


if __name__ == "__main__":
    main()
