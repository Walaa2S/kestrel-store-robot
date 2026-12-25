"""Make product labels: one PNG each, plus a PDF to print on A4.

QR and Code 128 hold a unique ID per item (WATER-001).
EAN-13 holds one number per product, like a real shop barcode.
"""
from io import BytesIO
from pathlib import Path

import barcode
import qrcode
from barcode.writer import ImageWriter
from PIL import Image, ImageDraw, ImageFont

from products import EAN, ITEMS_PER_PRODUCT, PRODUCTS

OUT = Path(__file__).parent / "labels"
W, H = 700, 480  # one label, about 59 x 41 mm at 300 dpi


def qr_image(text):
    return qrcode.make(text, box_size=12, border=4).convert("RGB")


def bar_image(kind, text):
    buf = BytesIO()
    barcode.get(kind, text, writer=ImageWriter()).write(
        buf, {"write_text": False, "module_width": 0.34, "module_height": 18, "quiet_zone": 6}
    )
    return Image.open(buf).convert("RGB")


def make_label(code_img, text):
    label = Image.new("RGB", (W, H), "white")
    # Shrink only if needed, with no smoothing, so the bars stay sharp
    if code_img.width > W or code_img.height > H - 60:
        scale = min(W / code_img.width, (H - 60) / code_img.height)
        code_img = code_img.resize(
            (int(code_img.width * scale), int(code_img.height * scale)), Image.NEAREST
        )
    label.paste(code_img, ((W - code_img.width) // 2, (H - 60 - code_img.height) // 2))
    ImageDraw.Draw(label).text(
        (W // 2, H - 35), text, fill="black", anchor="mm", font=ImageFont.load_default(36)
    )
    return label


def main():
    OUT.mkdir(exist_ok=True)
    labels = []

    def add(name, img, text):
        label = make_label(img, text)
        label.save(OUT / f"{name}.png", dpi=(300, 300))
        labels.append(label)

    for key in PRODUCTS:
        for n in range(1, ITEMS_PER_PRODUCT + 1):
            item = f"{key}-{n:03d}"
            add(f"qr_{item}", qr_image(item), item)
            add(f"code128_{item}", bar_image("code128", item), item)
    for digits, key in EAN.items():
        add(f"ean13_{key}", bar_image("ean13", digits), f"{key} {digits}")

    # A4 at 300 dpi, 3 columns x 6 rows
    pages = []
    for start in range(0, len(labels), 18):
        page = Image.new("RGB", (2480, 3508), "white")
        for i, label in enumerate(labels[start:start + 18]):
            page.paste(label, (130 + (i % 3) * 760, 130 + (i // 3) * 545))
        pages.append(page)
    pages[0].save(OUT / "print_A4.pdf", save_all=True, append_images=pages[1:], resolution=300)
    print(f"{len(labels)} labels and print_A4.pdf saved in {OUT}")


if __name__ == "__main__":
    main()
