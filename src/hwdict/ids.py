"""USB and PCI identifiers (vendor:device), as printed by lsusb and lspci -nn."""
import re

from .model import Result

_HEX = r"(?:0[xX])?([0-9A-Fa-f]{4})"
_PLAIN = re.compile(rf"(?:(usb|pci):)?{_HEX}(?::{_HEX})?(?::{_HEX}:{_HEX})?", re.I)
_USB_MODALIAS = re.compile(r"usb:v([0-9A-F]{4})p([0-9A-F]{4}).*", re.I)
_PCI_MODALIAS = re.compile(r"pci:v0000([0-9A-F]{4})d0000([0-9A-F]{4})"
                           r"(?:sv0000([0-9A-F]{4})sd0000([0-9A-F]{4}))?.*", re.I)
ITEM = {"usb": "product", "pci": "device"}


def parse(text):
    """Return [(kind, parts)]. A bare pair can be either bus, so both are tried."""
    if match := _USB_MODALIAS.fullmatch(text):
        return [("usb", [p.upper() for p in match.groups()])]
    if match := _PCI_MODALIAS.fullmatch(text):
        return [("pci", [p.upper() for p in match.groups() if p])]
    match = _PLAIN.fullmatch(text)
    if not match:
        return []
    kind, parts = (match[1] or "").lower(), [p.upper() for p in match.groups()[1:] if p]
    if len(parts) == 1:
        return [(kind, parts)] if kind else []
    if len(parts) == 4:
        return [] if kind == "usb" else [("pci", parts)]
    return [(kind, parts)] if kind else [("usb", parts), ("pci", parts)]


def lookup(text, kind, parts, library):
    item = ITEM[kind]
    result = Result(text, kind, ":".join(parts).lower(), "not_found", "")
    registry = library.get(kind)
    if registry is None:
        result.status, result.summary = "not_checked", f"{kind.upper()} registry not installed"
        result.notes.append("Run: hwdict run update")
        return result
    result.source, result.source_date = registry.path.name, registry.date
    vendor = registry.vendor(parts[0])
    if vendor is None:
        result.summary = f"No {kind.upper()} vendor {parts[0].lower()} in the registry"
        return result
    name, devices, subsystems = vendor
    result.fields["vendor"] = name
    if len(parts) == 1:
        result.status, result.summary, result.confidence = "found", name, "high"
        result.fields[f"known_{item}s"] = len(devices)
        return result
    device = devices.get(parts[1])
    if device is None:
        result.status, result.confidence = "partial", "medium"
        result.summary = f"{name}, unknown {item} {parts[1].lower()}"
        return result
    result.status, result.confidence, result.summary = "found", "high", f"{name}, {device}"
    result.fields[item] = device
    if len(parts) == 4:
        board = registry.vendor(parts[2])
        result.fields["board_vendor"] = board[0] if board else f"unknown ({parts[2].lower()})"
        result.fields["board"] = subsystems.get((parts[1], parts[2], parts[3]),
                                                f"unknown ({parts[3].lower()})")
    return result
