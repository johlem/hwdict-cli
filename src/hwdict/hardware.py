"""Inventory of the machine it runs on, read from /sys and /proc. Linux only, read only."""
import errno
import os
import re
import struct
from pathlib import Path

from . import mac
from .model import Result, clean

KINDS = {"system": "Computer", "cpu": "Processor", "memory": "Memory", "disk": "Disks", "display": "Displays",
         "network": "Network interfaces", "battery": "Batteries", "pci": "PCI devices", "usb": "USB devices"}
SECRET_FIELDS = ("serial", "mac", "factory_mac")
MASK = "(masked)"
ROOT_HINT = 'Only root can read this. Run: sudo "$(command -v hwdict)" list hardware'
# Text left by manufacturers who did not fill in the field.
EMPTY = re.compile(r"(to be filled.*|default string|system (product name|manufacturer|version|serial number)|"
                   r"not (specified|applicable|available|provided)|none|n/?a|unknown|undefined|o\.?e\.?m\.?|invalid|"
                   r"no asset.*|(chassis|base board) serial number|0?123456789(abcdef)?|[0 .\-xf]+)", re.I)
# Source: arch/arm64/include/asm/cputype.h, Linux.
ARM = {0xd03: "Cortex-A53", 0xd04: "Cortex-A35", 0xd05: "Cortex-A55", 0xd07: "Cortex-A57", 0xd08: "Cortex-A72",
       0xd09: "Cortex-A73", 0xd0a: "Cortex-A75", 0xd0b: "Cortex-A76", 0xd0c: "Neoverse N1", 0xd0d: "Cortex-A77",
       0xd40: "Neoverse V1", 0xd41: "Cortex-A78", 0xd44: "Cortex-X1", 0xd46: "Cortex-A510", 0xd47: "Cortex-A710",
       0xd48: "Cortex-X2", 0xd49: "Neoverse N2", 0xd4d: "Cortex-A715", 0xd4e: "Cortex-X3", 0xd4f: "Neoverse V2",
       0xd80: "Cortex-A520", 0xd81: "Cortex-A720", 0xd82: "Cortex-X4", 0xd84: "Neoverse V3", 0xd85: "Cortex-X925",
       0xd87: "Cortex-A725", 0xd8e: "Neoverse N3", 0xd8f: "Cortex-A320"}
# Source: pnp.ids, hwdata. Common display makers only; the three letters are always shown.
DISPLAY_MAKERS = {"ACI": "ASUS", "ACR": "Acer", "APP": "Apple", "AUO": "AU Optronics", "AUS": "ASUS", "BOE": "BOE",
                  "CMN": "Innolux", "DEL": "Dell", "ENC": "Eizo", "GBT": "Gigabyte", "GSM": "LG", "HPN": "HP",
                  "HWP": "HP", "IVM": "iiyama", "LEN": "Lenovo", "LGD": "LG Display", "MSI": "MSI", "NEC": "NEC",
                  "PHL": "Philips", "SAM": "Samsung", "SDC": "Samsung Display", "SHP": "Sharp", "SNY": "Sony",
                  "VSC": "ViewSonic"}
RAM_TYPES = {0x18: "DDR3", 0x1a: "DDR4", 0x1b: "LPDDR", 0x1c: "LPDDR2", 0x1d: "LPDDR3", 0x1e: "LPDDR4",
             0x22: "DDR5", 0x23: "LPDDR5"}
RAM_FORMS = {0x09: "DIMM", 0x0b: "soldered chips", 0x0d: "SODIMM", 0x10: "die"}


class NotLinux(Exception):
    pass


class Files:
    """Every read goes through here: bounded, cleaned, and never an exception."""

    def __init__(self, root="/"):
        self.root = Path(root)

    def path(self, name):
        return self.root / name.lstrip("/")

    def data(self, path, limit=65536):
        try:
            with open(path, "rb") as stream:
                return stream.read(limit)
        except OSError:
            return b""

    def text(self, path):
        return clean(self.data(path, 4096).split(b"\0")[0].decode("utf-8", errors="replace"))

    def value(self, path):
        """Like text(), but empty when the manufacturer left a placeholder."""
        found = self.text(path)
        return "" if EMPTY.fullmatch(found) else found

    def number(self, path):
        found = self.text(path)
        return int(found) if re.fullmatch(r"-?\d+", found) else None

    def forbidden(self, path):
        try:
            with open(path, "rb"):
                return False
        except OSError as error:
            return error.errno in (errno.EACCES, errno.EPERM)

    def folder(self, name):
        try:
            return sorted(self.path(name).iterdir(), key=lambda p: [int(t) if t.isdigit() else t
                                                                    for t in re.split(r"(\d+)", p.name)])
        except OSError:
            return []

    def target(self, path):
        """Name of what a link points to: a driver, for example."""
        try:
            return os.path.basename(os.readlink(path))
        except OSError:
            return ""


def item(kind, place, summary, status="found", source="reported by the device", confidence="medium", code="",
         **fields):
    kept = {name: value for name, value in fields.items() if value not in ("", None)}
    return Result(place, kind, code, status, summary, kept, source=source, confidence=confidence)


def join(*parts):
    return " ".join(p for p in parts if p)


def brand(maker, model):
    """'Dell' + 'DELL U2724DE' gives 'DELL U2724DE', not the brand twice."""
    return model if maker and model.lower().startswith(maker.split()[0].lower()) else join(maker, model)


def size(count):
    for unit, step in (("TB", 10**12), ("GB", 10**9), ("MB", 10**6)):
        if count >= step:
            return f"{count / step:.4g} {unit}"
    return f"{count} bytes"


# --- one function per kind ---------------------------------------------------

def system(files, _):
    base = "/sys/class/dmi/id/"
    get = lambda name: files.value(files.path(base + name))  # noqa: E731
    serial = lambda name: {"serial": get(name)} if get(name) else (  # noqa: E731
        {"serial": "not checked, root only"} if files.forbidden(files.path(base + name)) else {})
    maker, model, version = get("sys_vendor"), get("product_name"), get("product_version")
    if model or maker:
        yield item("system", "computer", brand(maker, model), source="SMBIOS", version=version,
                   **serial("product_serial"))
    else:
        tree = files.value(files.path("/proc/device-tree/model"))
        if tree:
            yield item("system", "computer", tree, source="device tree",
                       serial=files.value(files.path("/proc/device-tree/serial-number")))
    if get("board_name"):
        yield item("system", "board", brand(get("board_vendor"), get("board_name")), source="SMBIOS",
                   version=get("board_version"), **serial("board_serial"))
    if get("bios_version"):
        yield item("system", "firmware", join(get("bios_vendor"), get("bios_version")), source="SMBIOS",
                   date=get("bios_date"))
    for chip in files.folder("/sys/class/tpm"):
        major = files.text(chip / "tpm_version_major")
        yield item("system", chip.name, f"TPM {major}.0" if major == "2" else join("TPM", major))


def cpu(files, _):
    models, vendor = {}, ""
    for block in files.data(files.path("/proc/cpuinfo"), 4 * 1024 * 1024).decode("utf-8", "replace").split("\n\n"):
        rows = {k.strip(): clean(v) for k, _, v in (line.partition(":") for line in block.splitlines())}
        if "processor" not in rows:
            continue
        name = rows.get("model name", "")
        if "CPU part" in rows:
            part = int(rows["CPU part"], 16) if re.fullmatch(r"0x[0-9a-fA-F]+", rows["CPU part"]) else 0
            arm = rows.get("CPU implementer", "").lower() == "0x41"
            name = f"Arm {ARM[part]}" if arm and part in ARM else name or (
                f"Unknown processor (implementer {rows.get('CPU implementer')}, part {rows['CPU part']})")
        name = " ".join(name.split()) or rows.get("uarch") or "Unknown processor"
        entry = models.setdefault(name, {"threads": 0, "cores": set(), "microcode": rows.get("microcode", "")})
        entry["threads"] += 1
        topology = files.path(f"/sys/devices/system/cpu/cpu{rows['processor']}/topology")
        entry["cores"].add((files.text(topology / "physical_package_id"), files.text(topology / "core_id")))
    for number, (name, entry) in enumerate(models.items()):
        unknown = name.startswith("Unknown")
        known = {core for core in entry["cores"] if core[1]}
        yield item("cpu", f"cpu{number}", name, "partial" if unknown else "found", "/proc/cpuinfo",
                   "low" if unknown else "medium", cores=len(known) or None, threads=entry["threads"],
                   microcode=entry["microcode"])


def _strings(table, start):
    """SMBIOS strings follow the structure and end with two zero bytes."""
    end = table.find(b"\0\0", start)
    end = len(table) if end < 0 else end
    return [clean(s.decode("utf-8", "replace")) for s in table[start:end].split(b"\0")], end + 2


def memory(files, _):
    path = files.path("/sys/firmware/dmi/tables/DMI")
    table = files.data(path, 1024 * 1024)
    match = re.search(rb"MemTotal:\s+(\d+) kB", files.data(files.path("/proc/meminfo")))
    usable = f"{int(match[1]) / 2**20:.1f} GiB" if match else ""
    offset, count, empty = 0, 0, 0
    while offset + 4 <= len(table):
        kind, length = table[offset], table[offset + 1]
        if length < 4 or kind == 127:
            break
        body = table[offset:offset + length].ljust(0x22, b"\0")
        strings, following = _strings(table, offset + length)
        name = lambda at: strings[body[at] - 1] if 0 < body[at] <= len(strings) else ""  # noqa: E731
        if kind == 17:
            megabytes, = struct.unpack_from("<H", body, 0x0c)
            if megabytes == 0x7fff:
                megabytes, = struct.unpack_from("<I", body, 0x1c)
            elif megabytes & 0x8000 and megabytes != 0xffff:
                megabytes = (megabytes & 0x7fff) / 1024
            if not megabytes:
                empty += 1
            else:
                filled = lambda at: "" if EMPTY.fullmatch(name(at)) else name(at)  # noqa: E731
                speed, = struct.unpack_from("<H", body, 0x20)
                capacity = "" if megabytes == 0xffff else f"{megabytes / 1024:g} GiB"
                yield item("memory", name(0x10) or f"slot {count + empty}",
                           join(filled(0x17), filled(0x1a)) or "Unnamed module",
                           "found" if filled(0x1a) else "partial", "SMBIOS", size=capacity,
                           technology=join(RAM_TYPES.get(body[0x12], ""), RAM_FORMS.get(body[0x0e], "")),
                           speed=f"{speed} MT/s" if speed not in (0, 0xffff) else "", serial=filled(0x18))
                count += 1
        offset = following
    if count:
        return
    denied = files.forbidden(path)
    result = item("memory", "modules", "Memory modules not read", "not_checked", "", "none", usable=usable)
    result.notes.append(ROOT_HINT if denied else "This machine does not describe its memory modules.")
    yield result


def disk(files, _):
    for block in files.folder("/sys/block"):
        device = block / "device"
        if not device.exists():
            continue   # loop, zram, RAID and encrypted volumes are not hardware
        model = files.value(device / "model") or files.value(device / "name")
        maker = files.value(device / "vendor")
        raw = files.data(device / "vendor", 64).split(b"\n")[0]
        if model and len(raw) == 8 and raw[-1:] not in (b" ", b"") and maker.isupper() and any(map(str.isdigit, maker)):
            # USB adapters cut a long model name after 8 characters: CT2000P3 + PSSD8.
            maker, model = "", maker + model
        # Without a real vendor, the kernel gives the bus (ATA) or a PCI number.
        maker = "" if maker in ("ATA", "USB") or maker.startswith("0x") else maker
        serial = files.value(device / "serial") or files.value(block / "serial")
        if not serial:
            udev = files.data(files.path(f"/run/udev/data/b{files.text(block / 'dev')}")).decode("utf-8", "replace")
            match = re.search(r"^E:ID_SERIAL_SHORT=(.+)$", udev, re.M)
            serial = clean(match[1]) if match else ""
        if not serial:
            page = files.data(device / "vpd_pg80", 256)
            serial = clean(page[4:].decode("ascii", "replace")) if len(page) > 4 else ""
        spinning, sectors = files.text(block / "queue/rotational"), files.number(block / "size")
        kind = "optical drive" if block.name.startswith("sr") else "NVMe SSD" if block.name.startswith("nvme") else (
            "card or eMMC" if block.name.startswith("mmc") else "hard disk" if spinning == "1" else "SSD or flash")
        if block.name.startswith("vd"):
            kind = "virtual disk"
        yield item("disk", block.name, brand(maker, model) or f"Unnamed {kind}", "found" if model else "partial",
                   size=size(sectors * 512) if sectors else "", technology=kind,
                   connection="USB" if "/usb" in os.path.realpath(block) else "",
                   removable="yes" if files.text(block / "removable") == "1" else "",
                   firmware=files.value(device / "firmware_rev") or files.value(device / "rev"), serial=serial)


def display(files, _):
    for port in files.folder("/sys/class/drm"):
        edid = files.data(port / "edid", 256)
        if len(edid) < 128 or edid[:8] != b"\0\xff\xff\xff\xff\xff\xff\0":
            continue
        letters = struct.unpack_from(">H", edid, 8)[0]
        maker = "".join(chr(64 + (letters >> shift & 31)) for shift in (10, 5, 0))
        texts = {edid[at + 3]: clean(edid[at + 5:at + 18].split(b"\n")[0].decode("cp437"))
                 for at in (54, 72, 90, 108) if edid[at:at + 3] == b"\0\0\0"}
        number = struct.unpack_from("<I", edid, 12)[0]
        wide, high = edid[56] | (edid[58] & 0xf0) << 4, edid[59] | (edid[61] & 0xf0) << 4
        product = struct.unpack_from("<H", edid, 10)[0]
        name = texts.get(0xfc) or f"display {product:04x}"
        yield item("display", re.sub(r"^card\d+-", "", port.name), brand(DISPLAY_MAKERS.get(maker, maker), name),
                   source="EDID", maker_id=maker, resolution=f"{wide}x{high}" if edid[54:56] != b"\0\0" else "",
                   size=f"{edid[21]} x {edid[22]} cm" if edid[21] and edid[22] else "",
                   year=1990 + edid[17] if edid[17] else None,
                   serial=texts.get(0xff) or (str(number) if number not in (0, 0x01010101, 0xffffffff) else ""))


def network(files, library):
    for link in files.folder("/sys/class/net"):
        if not (link / "device").exists():
            continue   # loopback, bridges, containers, VPN
        address = files.text(link / "address").lower()
        digits = mac.parse(address)
        wireless = (link / "wireless").exists() or (link / "phy80211").exists()
        base = dict(technology="Wi-Fi" if wireless else "wired or other", driver=files.target(link / "device/driver"))
        if not digits:
            yield item("network", link.name, "Interface without a MAC address", "partial", **base)
            continue
        # Wi-Fi often uses a random address: the factory one, kept by the driver, names the maker.
        factory = files.text(link / "phy80211/macaddress").lower()
        factory = factory if factory != address and mac.parse(factory) else ""
        found = mac.lookup(factory or address, mac.parse(factory) or digits, library)
        parts = [files.text(link / "device" / name).lower().removeprefix("0x") for name in ("vendor", "device")]
        if all(re.fullmatch(r"[0-9a-f]{4}", p) for p in parts):
            card = _registry_item("pci", link.name, parts, library)
            base["adapter"] = card.summary if card.status == "found" else ""
        result = item("network", link.name, found.summary, found.status, found.source, found.confidence,
                      mac=address, factory_mac=factory,
                      scope=mac.lookup(address, digits, library).fields.get("scope"), **base)
        result.source_date = found.source_date
        yield result


def battery(files, _):
    for supply in files.folder("/sys/class/power_supply"):
        if files.text(supply / "type") != "Battery":
            continue
        get = lambda name: files.value(supply / name)  # noqa: E731
        full = files.number(supply / "energy_full") or files.number(supply / "charge_full")
        design = files.number(supply / "energy_full_design") or files.number(supply / "charge_full_design")
        cycles = files.number(supply / "cycle_count")
        yield item("battery", supply.name, brand(get("manufacturer"), get("model_name")) or "Unnamed battery",
                   "found" if get("model_name") else "partial", technology=get("technology"),
                   health=f"{100 * full // design} % of the original capacity" if full and design else "",
                   cycles=cycles if cycles and cycles > 0 else None, serial=get("serial_number"),
                   used_by="a connected device" if files.text(supply / "scope") == "Device" else "")


def pci(files, library):
    registry = library.get("pci")
    classes = registry.classes() if registry else {}
    for device in files.folder("/sys/bus/pci/devices"):
        get = lambda name: files.text(device / name).lower().removeprefix("0x")  # noqa: E731
        parts = [get("vendor"), get("device")]
        if not all(re.fullmatch(r"[0-9a-f]{4}", p) for p in parts):
            continue
        board = [get("subsystem_vendor"), get("subsystem_device")]
        if all(re.fullmatch(r"[0-9a-f]{4}", p) for p in board) and board[0] not in ("0000", "ffff"):
            parts += board
        result = _registry_item("pci", device.name, parts, library)
        number = get("class")
        result.fields = {"class": classes.get(number[:4]) or classes.get(number[:2], ""), **result.fields,
                         "driver": files.target(device / "driver")}
        yield result


def usb(files, library):
    registry = library.get("usb")
    classes = registry.classes() if registry else {}
    for device in files.folder("/sys/bus/usb/devices"):
        parts = [files.text(device / "idVendor").lower(), files.text(device / "idProduct").lower()]
        if not all(re.fullmatch(r"[0-9a-f]{4}", p) for p in parts):
            continue   # an interface, not a device
        result = _registry_item("usb", device.name, parts, library)
        says = brand(files.value(device / "manufacturer"), files.value(device / "product"))
        serial = files.value(device / "serial")
        if parts[0] == "1d6b":
            says = serial = ""   # a hub made by the kernel: its "serial" is a PCI address
        if result.status != "found" and says:
            vendor = registry.vendor(parts[0]) if registry else None
            result.fields["registered_to"] = vendor[0] if vendor else ""
            result.summary, result.confidence = says, "medium"
            result.status, result.source, result.source_date = "found", "reported by the device", ""
        functions = {files.text(part / "bInterfaceClass").lower()
                     for part in device.glob(f"{glob_escape(device.name)}:*")}
        result.fields.update(device_says=says, functions=", ".join(sorted(
            classes.get(f, f"class {f}") for f in functions if f)), serial=serial)
        yield result


def glob_escape(name):
    return re.sub(r"([*?\[])", r"[\1]", name)


def _registry_item(kind, place, parts, library):
    from .ids import lookup
    result = lookup(place, kind, [p.upper() for p in parts], library)
    result.fields.pop("vendor", None)
    result.fields.pop("device", None)
    result.fields.pop("product", None)
    if result.status == "not_checked":
        result.notes = []   # said once, at the end, by the command
    if result.status == "not_found":
        result.status, result.confidence = "partial", "low"
        result.summary = f"Unknown {kind.upper()} device {':'.join(parts[:2])}"
    return result


READERS = {"system": system, "cpu": cpu, "memory": memory, "disk": disk, "display": display, "network": network,
           "battery": battery, "pci": pci, "usb": usb}


def inventory(library, kinds=None, root=None):
    files = Files(root or os.environ.get("HWDICT_ROOT") or "/")
    if not files.path("/sys/devices").is_dir() and not files.path("/sys/class").is_dir():
        raise NotLinux("this command reads /sys: it works on Linux only")
    results = []
    for kind, reader in READERS.items():
        if kinds and kind not in kinds:
            continue
        for result in reader(files, library):
            result.fields = {k: v for k, v in result.fields.items() if v not in ("", None)}
            results.append(result)
    return results


def mask(results):
    """Hide serial numbers and MAC addresses, wherever they appear in the results."""
    secrets = set()
    for result in results:
        for name in SECRET_FIELDS:
            value = str(result.fields.get(name, ""))
            if not value or value.startswith("not checked"):
                continue
            # A MAC address keeps its first half: it names the maker, not the machine.
            shown = f"{value[:8]}:xx:xx:xx" if name.endswith("mac") and len(value) == 17 else MASK
            secrets.add((value, shown))
            if name.endswith("mac"):
                secrets.add((value.replace(":", ""), MASK))   # interface names such as enx001122334455
            result.fields[name] = shown
    # Longest first, and nothing so short that it would match ordinary words.
    rules = [(re.compile(re.escape(value), re.I), shown)
             for value, shown in sorted(secrets, key=lambda s: -len(s[0])) if len(value) >= 6]

    def hide(text):
        for pattern, shown in rules:
            text = pattern.sub(lambda _: shown, text)
        return text
    for result in results:
        result.input, result.code, result.summary = hide(result.input), hide(result.code), hide(result.summary)
        result.notes = [hide(note) for note in result.notes]
        result.fields = {k: v if k in SECRET_FIELDS or not isinstance(v, str) else hide(v)
                         for k, v in result.fields.items()}
    return results


def has_secrets(results):
    return any(str(r.fields.get(name, "not checked")).split(",")[0] not in ("not checked", MASK)
               and "xx:xx" not in str(r.fields.get(name, "")) for r in results for name in SECRET_FIELDS)
