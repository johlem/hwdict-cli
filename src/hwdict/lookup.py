"""Recognise a code, ask the right module, keep the useful answers."""
from . import chip, ean, ids, mac
from .model import USEFUL, Result, clean

TYPES = {
    "mac": ("MAC address or OUI prefix", "00:00:0C:12:34:56", "manufacturer of the network interface"),
    "usb": ("USB vendor:product", "046d:c52b", "vendor and product"),
    "pci": ("PCI vendor:device[:subvendor:subdevice]", "8086:15f3", "vendor, device and board"),
    "chip": ("Marking on a chip, or jedec:EF4018", "25Q128JVSQ", "maker, function, size, voltage, usual pins"),
    "ean": ("EAN, UPC or GTIN barcode", "4006381333931", "check digit and GS1 prefix"),
}


def identify(text, library, only=None):
    """Return one or more results. A code that fits two types gives two results."""
    text = clean(text)
    candidates = []
    if digits := ean.parse(text):
        candidates.append(("ean", lambda: ean.lookup(text, digits)))
    if address := mac.parse(text):
        candidates.append(("mac", lambda: mac.lookup(text, address, library)))
    for kind, parts in ids.parse(text):
        candidates.append((kind, lambda kind=kind, parts=parts: ids.lookup(text, kind, parts, library)))
    if marking := chip.parse(text):
        candidates.append(("chip", lambda: chip.lookup(text, marking)))
    if only:
        candidates = [c for c in candidates if c[0] == only]
    if not candidates and only in (None, "chip") and (found := chip.misread(text)):
        return [chip.lookup_misread(text, found)]
    if not candidates:
        wanted = f"a {only.upper()} code" if only else "a supported code"
        return [Result(text, only or "unknown", text, "unrecognised", f"This is not {wanted}",
                       notes=[chip.SHORT] if 1 < len(text) <= 4 and text.isalnum() and not text.islower()
                       else ["See the accepted forms with: hwdict list type"])]
    results = [look() for _, look in candidates]
    useful = [r for r in results if r.status in USEFUL]
    # An exact answer wins over a weak one, which stays visible as a note.
    strong = [r for r in useful if r.status == "found" or r.type in ("ean", "chip")]
    if strong and len(strong) < len(useful):
        for weak in useful:
            if weak not in strong:
                strong[0].notes.append(f"Also read as {weak.type.upper()}: {weak.summary}.")
        useful = strong
    if len(useful) > 1:
        for result in useful:
            others = ", ".join(r.type.upper() for r in useful if r is not result)
            result.notes.append(f"The same digits are also a valid {others} code: the context decides.")
            if result.confidence == "high":
                result.confidence = "medium"
    if useful:
        for other in results:
            if other.status == "not_checked":
                useful[0].notes.append(f"{other.type.upper()} not checked: registry not installed.")
        return useful
    unchecked = [r for r in results if r.status == "not_checked"]
    return unchecked or results
