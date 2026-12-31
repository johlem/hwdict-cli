"""MAC addresses (EUI-48, EUI-64) and OUI prefixes."""
import re

from .model import Result

_PAIRS = re.compile(r"[0-9A-Fa-f]{2}([:-])(?:[0-9A-Fa-f]{2}\1)*[0-9A-Fa-f]{2}")
_DOTS = re.compile(r"[0-9A-Fa-f]{4}(?:\.[0-9A-Fa-f]{4}){2,3}")
_BARE = re.compile(r"[0-9A-Fa-f]{6}|[0-9A-Fa-f]{12}|[0-9A-Fa-f]{16}")
BLOCKS = (("oui36", 9, "MA-S, 36 bits"), ("mam", 7, "MA-M, 28 bits"), ("oui", 6, "MA-L, 24 bits"))
WELL_KNOWN = (("FFFFFFFFFFFF", "Broadcast address: every device on the local network"),
              ("01005E", "IPv4 multicast group address"),
              ("3333", "IPv6 multicast group address"),
              ("0180C2", "IEEE 802.1 link control address (spanning tree, LLDP...)"))


def parse(text):
    if _PAIRS.fullmatch(text) or _DOTS.fullmatch(text) or _BARE.fullmatch(text):
        digits = re.sub(r"[^0-9A-Fa-f]", "", text).upper()
        if len(digits) in (6, 12, 16):
            return digits
    return None


def pretty(digits):
    return ":".join(digits[i:i + 2] for i in range(0, len(digits), 2))


def lookup(text, digits, library):
    first = int(digits[:2], 16)
    local, group = bool(first & 2), bool(first & 1)
    result = Result(text, "mac", pretty(digits), "decoded", "")
    result.fields = {"scope": "locally administered" if local else "universal",
                     "delivery": "multicast" if group else "unicast"}
    if len(digits) > 6 and not int(digits, 16):
        # The registry gives this block to Xerox, but nobody means Xerox here.
        result.summary, result.confidence = "Empty address: loopback interface or no address set", "high"
        result.source = "address structure"
        return result
    if group:
        for prefix, meaning in WELL_KNOWN:
            if digits.startswith(prefix):
                result.summary, result.confidence = meaning, "high"
                result.source = "address structure"
                return result

    missing, owner = [], None
    for key, size, label in BLOCKS:
        if len(digits) < size:
            continue
        registry = library.get(key)
        if registry is None:
            missing.append(key)
        elif found := registry.block(digits[:size]):
            owner = (*found, label, digits[:size], registry)
            break

    if owner:
        name, address, label, prefix, registry = owner
        result.source, result.source_date = registry.path.name, registry.date
        result.fields = {"organisation": name, "block": f"{label} ({prefix})",
                         "address": address, **result.fields}
        if name.lower() == "ieee registration authority":
            result.status, result.confidence = "partial", "low"
            result.summary = "Block shared between several companies by the IEEE"
            result.notes.append(
                "The 28 and 36 bit registries are needed to name the owner. Run: hwdict run update"
                if missing else "A full address is needed, or the owner is not published.")
            return result
        result.status, result.confidence, result.summary = "found", "high", name
        if name.lower() == "private":
            result.summary = "Private: the owner asked the IEEE not to be named"
        result.notes.append("This is the maker of the network interface, not always the brand of the product.")
        if local:
            result.confidence = "low"
            result.notes.append("The locally administered bit is set: the address may be made up.")
        return result

    if local:
        result.summary = "Locally administered address: no manufacturer to find"
        result.confidence, result.source = "high", "address structure"
        result.notes.append("Phones and PCs use random addresses of this kind on Wi-Fi; "
                            "virtual machines and containers do too.")
        return result
    result.summary = "No manufacturer registered for this prefix"
    result.status = "not_found"
    if "oui" in missing:
        result.status, result.summary = "not_checked", "MAC registry not installed"
        result.notes.append("Run: hwdict run update")
    elif missing:
        result.notes.append("Registries not installed: " + ", ".join(missing))
    else:
        result.source, result.source_date = library.get("oui").path.name, library.get("oui").date
    return result
