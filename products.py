"""Product list shared by the label maker and the reader."""
PRODUCTS = {"WATER": "Water bottle", "JUICE": "Juice", "CHIPS": "Chips"}
ITEMS_PER_PRODUCT = 5

# EAN-13 test numbers. The 20 prefix is reserved for in-store use.
EAN = {"2000000000015": "WATER", "2000000000022": "JUICE", "2000000000039": "CHIPS"}


def lookup(text):
    """Return (product key, unique item id). The id is None for EAN-13."""
    if text in EAN:
        return EAN[text], None
    key, _, number = text.partition("-")
    if key in PRODUCTS and number.isdigit():
        return key, text
    return None, None
