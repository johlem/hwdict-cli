"""Compare two inventories made by `list hardware`: now and an export, or two exports."""
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path

from . import hardware
from .model import Result, clean

MAX_BYTES = 20 * 1024 * 1024
# What counts as a change. Health, cycles, drivers or random addresses move by themselves.
FACTS = ("version", "date", "firmware", "microcode", "cores", "threads", "size", "speed", "resolution")
SLOTS = ("system", "cpu", "memory", "pci", "network")   # kinds whose place is stable enough to say "replaced"
FIELDS = [f.name for f in Result.__dataclass_fields__.values()]


class BadExport(Exception):
    pass


class Inventory:
    def __init__(self, results, kinds, label, made="", version="", mask=False, once=False):
        self.results, self.kinds, self.label = results, kinds, label
        self.made, self.version, self.mask = made, version, mask
        self.once = once   # a list of codes, where each one is written a single time


def load(name):
    """Read an export. The file may come from anywhere: check it, trust nothing in it."""
    path = Path(name)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise BadExport(f"{path} is too large to be an inventory")
        text = path.read_text(encoding="utf-8-sig")
    except OSError as error:
        raise BadExport(f"cannot read {path}: {error.strerror}") from error
    except UnicodeDecodeError as error:
        raise BadExport(f"{path} is not a text file") from error
    if text.lstrip().startswith("{"):
        context, rows = _json(path, text)
    elif text.startswith("input,type,code,"):
        context, rows = _csv(path, text)
    else:
        raise BadExport(f"{path} cannot be compared: use a JSON or CSV export of hwdict list hardware")
    results = []
    for row in rows:
        if not isinstance(row, dict) or row.get("type") not in hardware.KINDS:
            raise BadExport(f"{path} is not an export of hwdict list hardware")
        fields = row.get("fields") if isinstance(row.get("fields"), dict) else {}
        results.append(Result(**{name: clean(row.get(name, "")) for name in ("input", "type", "code", "status",
                                                                              "summary", "source", "source_date")},
                              fields={clean(k): clean(v) for k, v in fields.items()}))
    options = context.get("options") if isinstance(context.get("options"), dict) else {}
    chosen = options.get("type")
    kinds = {k for k in chosen if k in hardware.KINDS} if isinstance(chosen, list) else set(hardware.KINDS)
    if not context or "codes" in context:
        kinds = {r.type for r in results}   # a CSV without its .meta.json, or a list of codes: only what is in it
    masked = options.get("mask") is True or any(hardware.MASK in str(r.fields.get("serial")) for r in results)
    return Inventory(results, kinds, str(path), clean(context.get("generated_at", "")),
                     clean(context.get("version", "")), masked, "codes" in context)


def _json(path, text):
    try:
        body = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise BadExport(f"{path} is not valid JSON") from error
    if body.get("tool") != "hwdict" or not isinstance(body.get("results"), list):
        raise BadExport(f"{path} is not an export of hwdict list hardware")
    return body, body["results"]


def _csv(path, text):
    rows = []
    try:
        for row in csv.DictReader(io.StringIO(text)):
            row = {k: re.sub(r"^'(?=[=+\-@\t\r])", "", v or "") for k, v in row.items() if k in FIELDS}
            row["fields"] = dict(part.split("=", 1) for part in re.split(r"; (?=[a-z_]+=)", row.get("fields", ""))
                                 if "=" in part)
            rows.append(row)
    except csv.Error as error:
        raise BadExport(f"{path} is not a valid CSV file") from error
    meta = path.with_name(path.name + ".meta.json")
    try:
        context = json.loads(meta.read_text(encoding="utf-8")) if meta.stat().st_size < 65536 else {}
    except (OSError, ValueError):
        context = {}
    return context if isinstance(context, dict) else {}, rows


# --- matching ----------------------------------------------------------------

def identity(r):
    """The number that names this very object, or '' when it is unknown, masked or random."""
    fields = r.fields
    if r.type == "network":
        value = fields.get("factory_mac") or ("" if fields.get("scope") == "locally administered" else fields.get("mac"))
        return str(value or "").lower()
    if r.code.lower().startswith("1d6b:"):
        return ""   # hubs of the kernel: before 0.2.1 their PCI address was exported as a serial number
    value = str(fields.get("serial", ""))
    return "" if value.startswith("not checked") or value == hardware.MASK else value


def conflict(a, b):
    """True when both numbers are known and differ. A masked MAC still shows its first half."""
    one, two = identity(a), identity(b)
    if "xx" in one or "xx" in two:
        return bool(one and two) and one[:8] != two[:8]
    return bool(one and two) and one != two


def model(r):
    if r.type in ("pci", "usb"):
        return re.sub(r"(:0000:0000)$", "", r.code.lower())
    if r.type in ("system", "network"):
        return r.input if r.type == "system" else ""
    return re.sub(r"\s+", "", r.summary).lower()   # 0.2.0 cut some disk names in two


def place(r):
    return re.sub(r"^enx[0-9a-f]{12}$", f"enx{hardware.MASK}", r.input)   # a name made from the MAC address


def _pair(old, new, same):
    pairs = []
    for a in list(old):
        for b in new:
            if same(a, b):
                old.remove(a)
                new.remove(b)
                pairs.append((a, b))
                break
    return pairs


def match(old, new):
    """Pair the items of one kind, from the surest rule to the weakest. Returns (same, replaced, left, added)."""
    old, new = list(old), list(new)
    sure = lambda a, b: "xx" not in identity(a) and identity(a) and identity(a) == identity(b)  # noqa: E731
    same = _pair(old, new, lambda a, b: model(a) == model(b) and sure(a, b))
    same += _pair(old, new, lambda a, b: model(a) == model(b) and place(a) == place(b) and not conflict(a, b))
    same += _pair(old, new, lambda a, b: model(a) == model(b) and a.type != "network" and not conflict(a, b))
    replaced = _pair(old, new, lambda a, b: model(a) == model(b) and place(a) == place(b))
    replaced += _pair(old, new, lambda a, b: model(a) == model(b) and a.type != "network")
    replaced += _pair(old, new, lambda a, b: a.type in SLOTS and place(a) == place(b))
    return same, replaced, old, new


def compare(before, after, mask=False):
    """Return (differences, number of unchanged items, remarks)."""
    kinds = [k for k in hardware.KINDS if k in before.kinds and k in after.kinds]
    remarks, plan, unchanged, blind = [], [], 0, 0
    for kind in kinds:
        old = [r for r in before.results if r.type == kind]
        new = [r for r in after.results if r.type == kind]
        for side, rows in ((before, old), (after, new)):
            if any(r.status == "not_checked" and not r.code and kind == "memory" for r in rows):
                remarks.append(f"Memory not compared: {side.label} was made without root.")
                old = new = []
        if before.once or after.once:
            old, new = ([*{model(r): r for r in rows}.values()] for rows in (old, new))
        same, replaced, gone, added = match(old, new)
        for a, b in same:
            if kind == "system" and a.input != "firmware" and _name(a) != _name(b):
                plan.append(("replaced", a, b, []))
                continue
            facts = [f for f in FACTS if a.fields.get(f) and b.fields.get(f) and str(a.fields[f]) != str(b.fields[f])]
            if a.input == "firmware" and kind == "system" and a.summary != b.summary:
                facts.insert(0, "summary")
            if facts:
                plan.append(("changed", a, b, facts))
            else:
                unchanged += 1
            blind += bool(identity(a)) != bool(identity(b))
        plan += [("replaced", a, b, []) for a, b in replaced]
        plan += [("removed", a, None, []) for a in gone] + [("added", None, b, []) for b in added]
    if before.once or after.once:
        remarks.append("One side is a list of codes, not an inventory: only the models are compared, not how many there are.")
    left_out = [hardware.KINDS[k] for k in hardware.KINDS if (k in before.kinds) != (k in after.kinds)]
    if left_out:
        remarks.append("Not compared, present on one side only: " + ", ".join(left_out) + ".")
    if before.version and after.version and before.version != after.version:
        remarks.append(f"Made with hwdict {before.version} and {after.version}: "
                       "a small difference can come from the tool.")
    if blind and (before.mask or after.mask):
        remarks.append(f"{blind} item{'s' if blind > 1 else ''} compared by model only, because serial numbers are masked "
                       "in one export: a swap for the same model would not be seen.")
    for change, a, b, _ in plan:
        if change == "replaced" and a.type == "system" and a.input in ("computer", "board"):
            remarks.append("The computer or its board is different: this may be another machine.")
            break
    # Matching needs the real numbers, so they are hidden only now.
    differ = [bool(a and b and conflict(a, b)) for _, a, b, _ in plan]
    if mask:
        hardware.mask([r for _, a, b, _ in plan for r in (a, b) if r])
    return [_difference(*row, serial) for row, serial in zip(plan, differ)], unchanged, remarks


def _name(r):
    return re.sub(r"\s+", " ", r.summary).strip().lower()


def _difference(change, a, b, facts, serial):
    shown = b or a
    result = Result(shown.input, shown.type, shown.code, change, shown.summary, source="comparison", confidence="high")
    number = "factory_mac" if shown.fields.get("factory_mac") else "mac" if shown.type == "network" else "serial"
    if change in ("added", "removed"):
        for name in ("size", "technology", "functions", "registered_to", number):
            if shown.fields.get(name):
                result.fields[name] = shown.fields[name]
    elif change == "changed":
        for name in facts:
            one, two = (a.summary, b.summary) if name == "summary" else (a.fields[name], b.fields[name])
            result.fields["name" if name == "summary" else name] = f"{one} -> {two}"
    else:
        if a.summary != b.summary:
            result.fields["before"], result.fields["after"] = a.summary, b.summary
        elif a.code != b.code:
            result.fields["before"], result.fields["after"] = a.code, b.code
        if serial:
            one, two = a.fields.get(number, ""), b.fields.get(number, "")
            what = "MAC address" if shown.type == "network" else "serial number"
            result.fields["reason"] = f"different {what}" + (
                "" if one == two else f": {one} -> {two}")
    return result


def counts(differences, unchanged):
    if not differences:
        return f"No difference, {unchanged} items unchanged"
    parts = Counter(d.status for d in differences)
    total = len(differences)
    return (f"{total} difference{'s' if total > 1 else ''}: "
            + ", ".join(f"{n} {name}" for name, n in parts.items()) + f". {unchanged} items unchanged")
