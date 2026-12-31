"""Markings engraved on chips, decoded with the naming rules of their makers. No registry is needed.

Only families whose rules are published are decoded. A short code on a tiny part is never guessed: it is not unique.
Checked against: Winbond W25Q128JV and W25Q64JV datasheets, STM32F103x8 datasheet, Espressif product pages,
and the identifiers listed in flashrom (include/flashchips.h).
"""
import itertools
import re
from datetime import date

from .model import Result

CHECKED = "2026-12-31"
MBIT = {"10": 1, "20": 2, "40": 4, "80": 8, "16": 16, "32": 32, "64": 64, "127": 128, "128": 128, "255": 256,
        "256": 256, "512": 512, "01": 1024, "02": 2048, "010": 1, "020": 2, "040": 4, "080": 8, "016": 16,
        "032": 32, "064": 64, "01G": 1024}
SIZE = "(" + "|".join(sorted(MBIT, key=len, reverse=True)) + ")"
V3, V18 = "3 V class (often 2.7 to 3.6 V)", "1.8 V class"
# Other SPI NOR families: prefix, maker, JEDEC maker byte, voltage.
SPI_NOR = (("EN25QH?", "Eon (now ESMT)", "1C", V3), ("XM25QH", "XMC", "20", V3), ("XM25QU", "XMC", "20", V18),
           ("IS25LP", "ISSI", "9D", V3), ("IS25WP", "ISSI", "9D", V18), ("MT25QL", "Micron", "20", V3),
           ("MT25QU", "Micron", "20", V18), ("N25Q", "Micron", "20", ""), ("S25FL", "Infineon (formerly Spansion)", "01", V3),
           ("S25FS", "Infineon (formerly Spansion)", "01", V18), ("BY25Q", "Boya", "68", ""), ("P25Q", "Puya", "85", ""),
           ("ZB25VQ", "Zbit", "5E", V3), ("XT25F", "XTX", "0B", ""), ("FM25Q", "Fudan", "A1", ""))
MACRONIX = {"L": "2.7 to 3.6 V", "U": "1.65 to 2.0 V", "V": "2.3 to 3.6 V", "R": "1.65 to 3.6 V"}
GIGADEVICE = {"Q": "2.7 to 3.6 V", "B": "2.7 to 3.6 V", "LQ": "1.65 to 2.0 V", "LB": "1.65 to 2.0 V",
              "LE": "1.65 to 2.0 V", "VQ": "2.3 to 3.6 V", "WQ": "1.65 to 3.6 V"}
WINBOND = {"V": "2.7 to 3.6 V", "L": "2.3 to 3.6 V", "W": "1.7 to 1.95 V"}
JEDEC = {0xEF: "Winbond", 0xC2: "Macronix", 0xC8: "GigaDevice", 0x20: "Micron, ST or XMC", 0x9D: "ISSI",
         0x1C: "Eon (now ESMT)", 0x01: "Infineon (formerly Spansion)", 0x68: "Boya", 0x85: "Puya", 0x5E: "Zbit",
         0x0B: "XTX", 0xA1: "Fudan", 0xBF: "SST (now Microchip)", 0x1F: "Atmel or Adesto (now Renesas)", 0x8C: "ESMT"}
SPI_PINS = "1 /CS, 2 DO, 3 /WP, 4 GND, 5 DI, 6 CLK, 7 /HOLD, 8 VCC"
I2C_PINS = "1-3 address, 4 GND, 5 SDA, 6 SCL, 7 WP, 8 VCC"
CORES = {"F0": "Cortex-M0", "F1": "Cortex-M3", "F2": "Cortex-M3", "F3": "Cortex-M4", "F4": "Cortex-M4",
         "F7": "Cortex-M7", "G0": "Cortex-M0+", "G4": "Cortex-M4", "H5": "Cortex-M33", "H7": "Cortex-M7",
         "L0": "Cortex-M0+", "L1": "Cortex-M3", "L4": "Cortex-M4", "L5": "Cortex-M33", "U5": "Cortex-M33",
         "C0": "Cortex-M0+", "WB": "Cortex-M4", "WL": "Cortex-M4"}
PINS = {"F": 20, "G": 28, "K": 32, "T": 36, "C": 48, "R": 64, "V": 100, "Z": 144, "I": 176}
FLASH = {"4": 16, "6": 32, "8": 64, "B": 128, "Z": 192, "C": 256, "D": 384, "E": 512, "F": 768, "G": 1024,
         "H": 1536, "I": 2048}
PACKAGE = {"T": "LQFP", "H": "BGA", "U": "QFN", "V": "QFN", "Y": "WLCSP", "P": "TSSOP"}
HEAT = {"6": "-40 to 85 °C", "7": "-40 to 105 °C", "3": "-40 to 125 °C"}
ESPRESSIF = {"ESP8266": "Wi-Fi 4, no Bluetooth, Tensilica L106", "ESP8285": "Wi-Fi 4, no Bluetooth, Tensilica L106, flash inside",
             "ESP32": "Wi-Fi 4, Bluetooth classic and LE, Xtensa LX6", "ESP32-S2": "Wi-Fi 4, no Bluetooth, Xtensa LX7",
             "ESP32-S3": "Wi-Fi 4, Bluetooth LE, dual Xtensa LX7", "ESP32-C2": "Wi-Fi 4, Bluetooth LE, RISC-V",
             "ESP32-C3": "Wi-Fi 4, Bluetooth LE, RISC-V", "ESP32-C5": "Wi-Fi 6 on 2.4 and 5 GHz, Bluetooth LE, 802.15.4, RISC-V",
             "ESP32-C6": "Wi-Fi 6, Bluetooth LE, 802.15.4 (Zigbee, Thread), RISC-V",
             "ESP32-H2": "Bluetooth LE, 802.15.4 (Zigbee, Thread), no Wi-Fi, RISC-V", "ESP32-P4": "no radio, dual RISC-V"}
MODULES = {"ESP-WROOM-32": "ESP32", "ESP-WROOM-02": "ESP8266", "ESP-12E": "ESP8266", "ESP-12F": "ESP8266"}
LOOKALIKES = {c: group.replace(c, "") for group in ("0OQ", "1IL", "5S", "8B", "2Z", "6G") for c in group}
SHORT = ("Short codes on tiny parts are shared between makers: 1A can be a BC846A or an FMMT3904. "
         "Use the logo, the package and the role in the circuit.")


def bits(mbit):
    return f"{mbit} Mbit" if mbit >= 1 else f"{int(mbit * 1024)} Kbit"


def small(mbit, following):
    """GigaDevice and ISSI write 512 for 512 Kbit, and 512M for 512 Mbit."""
    return 0.5 if mbit == 512 and not following.startswith("M") else mbit


def amount(mbit):
    count = int(mbit * 2**20) // 8
    return f"{bits(mbit)} = " + (f"{count // 2**20} MiB" if count >= 2**20 else f"{count // 1024} KiB") + f" ({count} bytes)"


def _nor(maker, family, mbit, voltage="", jedec="", **more):
    capacity = {512: "20", 1024: "21", 2048: "22"}.get(mbit) if maker == "Winbond" else None
    if not capacity and mbit <= 256:
        capacity = f"{int(mbit * 2**17).bit_length() - 1:02X}"
    fields = {"maker": maker, "kind": "SPI NOR flash memory", "capacity": amount(mbit), "voltage": voltage, **more,
              "expected_jedec": f"{jedec} {capacity}" if jedec.count(" ") and capacity else jedec and f"{jedec} ...",
              "usual_pins": f"{SPI_PINS} (8-pin packages)"}
    notes = ["Often holds the firmware of the device."]
    if voltage.startswith("1.") and not voltage.endswith("3.6 V"):
        notes.insert(0, "1.8 V part: a 3.3 V programmer can destroy it.")
    return family, f"{maker or 'Unknown maker'}, SPI NOR flash {bits(mbit)}", fields, notes


def _winbond(m, words):
    full, size, generation, power, rest = m.groups()
    named = bool(full) or "WINBOND" in words
    # Q at the end: identifier 40xx. M: 70xx. This applies to the JV and RV parts only.
    kind = {"M": "EF 70", "Q": "EF 40"}.get(rest[-1:], "EF") if power == "V" and generation in "JR" else (
        "EF 40" if power == "V" else "EF")
    more = {"package": "SOIC-8, 208 mil"} if generation == "J" and rest.startswith("S") else {}
    family, summary, fields, notes = _nor("Winbond", f"W25Q{size}{generation}{power}", MBIT[size], WINBOND[power],
                                          kind, **more)
    if not full:
        notes.append("Winbond leaves out the W, and part of the package code, when it engraves the reference.")
    return family, summary, fields, notes, "high" if named else "medium"


def _macronix_small(m, _):
    return *_nor("Macronix", m[0], 0.5, MACRONIX[m[1]], "C2"), "high"


def _macronix(m, _):
    return *_nor("Macronix", m[0], MBIT[m[2]], MACRONIX[m[1]], "C2"), "high"


def _gigadevice(m, _):
    return *_nor("GigaDevice", f"GD25{m[1]}{m[2]}{m[3] or ''}", small(MBIT[m[2]], m[3] or ""), GIGADEVICE[m[1]],
                 "C8 40" if m[1] in "QB" else "C8"), "high"


def _bare_nor(m, words):
    if "GIGADEVICE" in words:
        return *_nor("GigaDevice", f"GD25Q{m[1]}{m[2][:1]}", MBIT[m[1]], GIGADEVICE["Q"], "C8 40"), "high"
    family, summary, fields, notes = _nor("", f"25Q{m[1]}", MBIT[m[1]])
    notes.append("Several makers use 25Q: read the logo, then add it, as in: hwdict \"gigadevice 25Q64CSIG\"")
    return family, summary, fields, notes, "medium"


def _i2c(m, _):
    prefix, letters, size = m.groups()
    kbit = {"M01": 1024, "M02": 2048}.get(size) or int(size)
    maker = {"AT": "Microchip (formerly Atmel)", "M": "STMicroelectronics", "ST": "STMicroelectronics",
             "CAT": "onsemi"}.get(prefix) or ("Microchip" if letters in ("LC", "AA", "FC") else "")
    return m[0], f"{maker or 'Unknown maker'}, I2C EEPROM {kbit} Kbit", {
        "maker": maker, "kind": "I2C EEPROM (small settings memory)", "capacity": f"{kbit} Kbit = {kbit * 128} bytes",
        "usual_pins": f"{I2C_PINS} (8-pin packages)"}, ["Often holds settings, serial numbers or keys."], "high" if maker else "medium"


def _microwire(m, _):
    kbit = {"46": 1, "56": 2, "66": 4, "76": 8, "86": 16}[m[1]]
    return m[0], f"Microwire EEPROM {kbit} Kbit", {
        "kind": "Microwire EEPROM (small settings memory)", "capacity": f"{kbit} Kbit = {kbit * 128} bytes"}, [
        "Several makers use this number: read the logo."], "medium"


def _stm32(m, _):
    line, pins, flash, package, heat = m[1], m[2], m[3], m[4] or "", m[5] or ""
    fields = {"maker": "STMicroelectronics", "kind": "microcontroller", "core": CORES[line[:2]],
              "flash": f"{FLASH[flash]} KiB", "package": f"{PACKAGE.get(package, '')} {PINS[pins]} pins".strip(),
              "temperature": HEAT.get(heat, "")}
    return f"STM32{line}{pins}{flash}", f"STMicroelectronics, STM32{line[:2]} microcontroller, {FLASH[flash]} KiB flash", fields, [
        "The firmware is inside this chip. The debug port (SWD) may be closed by read protection.",
        "The exact number of pins of some packages differs by one: check the datasheet."], "high"


def _stm32_short(m, _):
    return m[0], f"STMicroelectronics, STM32{m[1][:2]} microcontroller", {
        "maker": "STMicroelectronics", "kind": "microcontroller", "core": CORES[m[1][:2]]}, [
        "The next characters, often on the line below, give the pins and the flash size: STM32F103 C8T6."], "medium"


def _espressif(m, _):
    name = MODULES.get(m[0]) or "-".join(p for p in (m[1], m[2]) if p)
    module = m[0] in MODULES or "WROOM" in m[0] or "WROVER" in m[0] or "MINI" in m[0]
    return name, f"Espressif, {name}{' module' if module else ''}", {
        "maker": "Espressif", "kind": "module" if module else "microcontroller with radio" if name != "ESP32-P4" else "microcontroller",
        "features": ESPRESSIF[name]}, ["The firmware is usually in an SPI flash, inside the module or next to the chip."], "high"


def _other_nor(maker, jedec, voltage):
    return lambda m, _: (*_nor(maker, m[0], small(MBIT[m[1]], m[0][m.end(1):]) if maker == "ISSI" else MBIT[m[1]],
                               voltage, jedec), "high")


RULES = [(re.compile(rf"(W)?25Q{SIZE}([A-Z])([VWL])([A-Z]*)"), _winbond),
         (re.compile(r"MX25([LUVR])(10|20|40|80|16|32|64|128|256|512)\d\d\d?(?:[A-Z][A-Z0-9-]*)?"), _macronix),
         (re.compile(r"MX25([LUVR])5121?(?:[A-Z][A-Z0-9-]*)?"), _macronix_small),
         (re.compile(rf"GD25(LQ|LB|LE|VQ|WQ|Q|B){SIZE}([A-Z])?[A-Z0-9]*"), _gigadevice),
         *((re.compile(rf"{prefix}{SIZE}(?:[A-Z][A-Z0-9-]*)?"), _other_nor(maker, jedec, voltage))
           for prefix, maker, jedec, voltage in SPI_NOR),
         (re.compile(rf"25Q{SIZE}([A-Z]*)"), _bare_nor),
         (re.compile(r"(AT|M|ST|CAT|BL|HT|FT|K|GT|P)?24(C|LC|AA|FC|WC)(01|02|04|08|16|32|64|128|256|512|1024|M01|M02)"
                     r"(?:[A-Z][A-Z0-9-]*)?"), _i2c),
         (re.compile(r"(?:AT|M|CAT)?93(?:C|LC|AA)(46|56|66|76|86)[A-Z0-9-]*"), _microwire),
         (re.compile(rf"STM32((?:{'|'.join(CORES)})[0-9A-Z]{{1,2}})([{''.join(PINS)}])([{''.join(FLASH)}])([A-Z])?([3567])?[A-Z]*"), _stm32),
         (re.compile(rf"STM32((?:{'|'.join(CORES)})[0-9A-Z]{{1,2}})"), _stm32_short),
         (re.compile("|".join(MODULES)), _espressif),
         (re.compile(r"(ESP8266|ESP8285|ESP32)(?:-(S2|S3|C2|C3|C5|C6|H2|P4))?(?:-?[A-Z][A-Z0-9-]*)?"), _espressif)]


def _decode(word, words=()):
    for pattern, rule in RULES:
        if match := pattern.fullmatch(word):
            return rule(match, words)
    return None


def _words(text):
    return re.sub(r"[^A-Z0-9 -]", " ", text.upper()).split()


def parse(text):
    """Return (decoded, reference, other words), or None."""
    if text.lower().startswith("jedec:"):
        digits = re.sub(r"[^0-9a-fA-F]", "", text[6:])
        return ("jedec", digits.upper(), []) if len(digits) == 6 else None
    words = _words(text)
    # A long reference is often engraved on two lines, so neighbours are tried together first.
    for size in (2, 1):
        for at in range(len(words) - size + 1):
            word = "".join(words[at:at + size])
            rest = words[:at] + words[at + size:]
            if size == 2 and not word.startswith("STM32"):
                continue
            if found := _decode(word, rest):
                return found, word, rest
    return None


def misread(text):
    """Try the letters and digits that look alike. Returns [(decoded, reference)], fewest corrections first."""
    results = {}
    for word in _words(text):
        doubtful = [i for i, c in enumerate(word) if c in LOOKALIKES]
        if not 5 <= len(word) <= 20 or len(doubtful) > 9 or word.isalpha():
            continue
        options = [[(c, 0)] + [(o, 1) for o in LOOKALIKES[c]] if c in LOOKALIKES else [(c, 0)] for c in word]
        for choice in itertools.product(*options):
            fixes = sum(cost for _, cost in choice)
            if not 0 < fixes <= 4:
                continue
            candidate = "".join(c for c, _ in choice)
            if found := _decode(candidate):
                known = results.get(found[1])
                if known is None or fixes < known[0]:
                    results[found[1]] = (fixes, found, candidate)
    return [(found, word) for _, found, word in sorted(results.values(), key=lambda r: r[0])]


def _date_code(words):
    for word in words:
        if re.fullmatch(r"\d{4}", word):
            year, week = 2000 + int(word[:2]), int(word[2:])
            if 1 <= week <= 53 and year <= date.today().year:
                return f"{word}: week {week} of {year}, if the maker writes year then week"
    return ""


def _result(text, decoded, word):
    family, summary, fields, notes, confidence = decoded
    result = Result(text, "chip", word, "decoded" if fields.get("maker") else "partial", summary,
                    source="naming rules, built in", source_date=CHECKED, confidence=confidence)
    result.fields = {k: v for k, v in {**fields, "datasheet": f'search for "{family}" datasheet'}.items() if v}
    result.notes = list(notes)
    return result


def lookup(text, parsed):
    decoded, word, rest = parsed
    if decoded == "jedec":
        return _jedec(text, word)
    result = _result(text, decoded, word)
    if code := _date_code(rest):
        result.fields["date_code"] = code
    return result


def lookup_misread(text, found):
    decoded, word = found[0]
    result = _result(text, decoded, word)
    result.status, result.confidence = "partial", "low"
    result.fields = {"read_as": word, **result.fields}
    result.notes.insert(0, "Corrected from look-alike characters (0/O/Q, 1/I/L, 5/S, 8/B, 2/Z, 6/G): look at the chip again.")
    if len(found) > 1:
        result.notes.insert(1, "Other possible readings: " + ", ".join(word for _, word in found[1:4]))
    return result


def _jedec(text, digits):
    maker, kind, capacity = bytes.fromhex(digits)
    name = JEDEC.get(maker)
    result = Result(text, "chip", " ".join(re.findall("..", digits)), "decoded" if name else "partial", "",
                    source="JEDEC identifier, built in", source_date=CHECKED, confidence="high" if name else "low")
    size = {0x20: 512, 0x21: 1024, 0x22: 2048}.get(capacity) if maker in (0xEF, 0x20, 0x9D, 0x01) else None
    if maker == 0xC2 and kind == 0x25 and 0x30 <= capacity <= 0x3C:
        capacity -= 0x20   # Macronix MX25U: 38h stands for 18h
    # Atmel and SST number their sizes differently.
    if not size and 0x10 <= capacity <= 0x1C and maker not in (0x1F, 0xBF):
        size = 2 ** (capacity - 17)
    result.fields = {"maker": name or f"unknown ({maker:02X}h)", "memory_type": f"{kind:02X}h",
                     **({"capacity": amount(size)} if size else {})}
    result.summary = f"{name or 'Unknown maker'}, " + (f"flash {bits(size)}" if size else f"capacity code {capacity:02X}h")
    result.notes.append("Compare it with the marking: if they disagree, the chip may be remarked.")
    return result
