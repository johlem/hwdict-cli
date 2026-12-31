"""Screen text, exports and progress lines."""
import csv
import io
import json
import os
import shutil
import sys
import textwrap
import time
from collections import Counter

from .model import USEFUL
from .sources import SourceError, write_atomic

FORMATS = ("text", "json", "csv", "md")
EXTENSIONS = {".txt": "text", ".json": "json", ".csv": "csv", ".md": "md"}
STATES = {  # status: (symbol, plain symbol, 24-bit colour, 16-colour code, words)
    "found": ("✓", "[ok]", "163;196;163", "32", "identified"),
    "decoded": ("✓", "[ok]", "163;196;163", "32", "decoded"),
    "partial": ("!", "[!]", "214;182;126", "33", "partly identified"),
    "not_found": ("!", "[!]", "214;182;126", "33", "not found"),
    "not_checked": ("·", "[-]", "168;168;165", "90", "not checked"),
    "invalid": ("✗", "[x]", "224;160;160", "31", "invalid"),
    # Comparison of two inventories
    "added": ("+", "+", "163;196;163", "32", "added"),
    "removed": ("-", "-", "224;160;160", "31", "removed"),
    "replaced": ("!", "!", "214;182;126", "33", "replaced"),
    "changed": ("~", "~", "166;189;212", "34", "changed"),
    "unrecognised": ("✗", "[x]", "224;160;160", "31", "not recognised"),
}


class Paint:
    def __init__(self, stream, choice="auto"):
        auto = stream.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
        self.on = choice == "always" or (choice == "auto" and auto)
        self.rich = os.environ.get("COLORTERM", "") in ("truecolor", "24bit")
        self.utf8 = (getattr(stream, "encoding", "") or "").lower().replace("-", "") == "utf8"

    def _wrap(self, code, text):
        return f"\x1b[{code}m{text}\x1b[0m" if self.on else text

    def bold(self, text):
        return self._wrap("1", text)

    def dim(self, text):
        return self._wrap("38;2;168;168;165" if self.rich else "90", text)

    def state(self, status, text=None):
        symbol, plain, rich, basic, _ = STATES[status]
        text = text if text is not None else (symbol if self.utf8 else plain)
        return self._wrap(f"38;2;{rich}" if self.rich else basic, text)


def count_line(results):
    codes = len({r.input for r in results})
    counts = Counter(STATES[r.status][4] for r in results)
    detail = ", ".join(f"{n} {word}" for word, n in counts.items())
    answers = "" if len(results) == codes else f", {len(results)} answers"
    return f"{codes} code{'s' if codes > 1 else ''}{answers}: {detail}"


def source_line(result):
    date = f", {result.source_date}" if result.source_date else ""
    return f"{result.source}{date}" if result.source else ""


def text(results, paint, width=None, detailed=None):
    """One code: every detail. Several codes: one line each."""
    lines = []
    if detailed is None:
        detailed = len({r.input for r in results}) == 1
    if detailed:
        last = None
        for r in results:
            if r.input != last:
                lines += [paint.bold(r.input), ""]
                last = r.input
            kind = r.type.upper() if r.type != "unknown" else "?"
            lines.append(f"  {paint.state(r.status)} {kind:<4} {paint.bold(r.summary)}")
            rows = [(k.replace("_", " "), str(v)) for k, v in r.fields.items() if v != ""]
            rows += [("source", source_line(r))] if r.source else []
            rows += [("confidence", r.confidence)] if r.confidence != "none" else []
            room = max(width - 27, 20) if width else 10**6
            for key, value in rows:
                first, *rest = textwrap.wrap(value, room, break_on_hyphens=False) or [""]
                lines.append(f"           {paint.dim(f'{key:<15}')} {first}")
                lines += [f"           {'':<15} {line}" for line in rest]
            lines += [f"           {paint.dim(line)}" for note in r.notes
                      for line in textwrap.wrap(note, room + 16, break_on_hyphens=False)]
            lines.append("")
    else:
        size = max(len(r.input) for r in results)
        for r in results:
            kind = r.type.upper() if r.type != "unknown" else "?"
            room = width - size - 13 if width else None
            summary = r.summary
            if room and room > 10 and len(summary) > room:
                summary = summary[:room - 1] + ("…" if paint.utf8 else "~")
            lines.append(f"  {paint.state(r.status)} {r.input:<{size}}  {kind:<4}  {summary}")
        lines.append("")
    return "\n".join(lines + [count_line(results)]) + "\n"


def hardware_text(results, titles, paint, width=None):
    """One section per kind. Identical PCI and USB lines are shown once, with their number."""
    def section(r):
        # Bridges, memory controllers and other internals would bury the cards that matter.
        internal = ("bridge", "iommu", "smbus", "memory controller", "system peripheral", "signal processing")
        name = str(r.fields.get("class", "")).lower()
        return "internal" if r.type == "pci" and "non-volatile" not in name and any(
            word in name for word in internal) else r.type

    lines = []
    for kind, title in {**titles, "internal": "PCI internals (bridges, bus controllers)"}.items():
        rows = {}
        for r in (r for r in results if section(r) == kind):
            fields = {k: v for k, v in r.fields.items() if k not in ("class", "board_vendor", "board", "driver")}
            if fields.get("device_says", "").lower() == r.summary.lower():
                del fields["device_says"]
            details = [str(v) if k in ("size", "technology", "resolution", "health", "mac", "functions", "adapter")
                       else f"{k.replace('_', ' ')} {v}" for k, v in fields.items()]
            place = ":".join(r.code.split(":")[:2]) if r.type in ("pci", "usb") else r.input
            name = f"{r.fields['class']}: {r.summary}" if r.fields.get("class") else r.summary
            key = (r.status, place, name, ", ".join(details), tuple(r.notes))
            rows[key] = rows.get(key, 0) + 1
        if not rows:
            continue
        lines += [paint.bold(title), ""]
        size = min(max(len(key[1]) for key in rows), 18)
        for (status, place, name, details, notes), count in rows.items():
            name += f"  (x{count})" if count > 1 else ""
            room = max(width - size - 6, 20) if width else 10**6
            wrap = lambda text: textwrap.wrap(text, room, break_on_hyphens=False) or [""]  # noqa: E731
            first, *rest = wrap(name)
            lines.append(f"  {paint.state(status)} {place:<{size}}  {first}")
            lines += [f"    {'':<{size}}  {line}" for line in rest]
            lines += [f"    {'':<{size}}  {paint.dim(line)}" for text in (details, *notes) if text for line in wrap(text)]
        lines.append("")
    if not results:
        return "Nothing found for this selection.\n"
    counts = Counter(STATES[r.status][4] for r in results)
    lines.append(f"{len(results)} item{'s' if len(results) != 1 else ''}: " + ", ".join(f"{n} {word}" for word, n in counts.items()))
    return "\n".join(lines) + "\n"


def compare_text(differences, titles, headline, remarks, total, paint, width=None):
    room = max(width - 14, 20) if width else 10**6
    wrap = lambda text: textwrap.wrap(text, room, break_on_hyphens=False) or [""]  # noqa: E731
    lines = [headline, ""]
    for kind, title in titles.items():
        rows = [d for d in differences if d.type == kind]
        if not rows:
            continue
        lines += [paint.bold(title), ""]
        for d in rows:
            place = f" ({d.input})" if d.type != "pci" else f" ({d.code[:9]})"
            first, *rest = wrap(d.summary + place)
            lines.append(f"  {paint.state(d.status)} {d.status:<8}  {first}")
            details = ", ".join(str(v) if k in ("size", "technology", "functions", "reason", "mac")
                                else f"{k.replace('_', ' ')} {v}" for k, v in d.fields.items())
            lines += [f"              {line}" for line in rest]
            lines += [f"              {paint.dim(line)}" for line in wrap(details) if details]
        lines.append("")
    lines.append(total)
    lines += [paint.dim(line) for remark in remarks for line in (textwrap.wrap(remark, width) if width else [remark])]
    return "\n".join(lines) + "\n"


def as_json(results, context):
    body = {**context, "count": len(results), "results": [r.as_dict() for r in results]}
    return json.dumps(body, ensure_ascii=False, indent=2) + "\n"


def _flat(r):
    fields = "; ".join(f"{k}={v}" for k, v in r.fields.items() if v != "")
    return [r.input, r.type, r.code, r.status, r.summary, r.confidence, fields,
            " ".join(r.notes), r.source, r.source_date]


HEAD = ["input", "type", "code", "status", "summary", "confidence", "fields", "notes", "source", "source_date"]


def as_csv(results):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEAD)
    for r in results:
        # A cell starting with one of these is a formula for a spreadsheet.
        writer.writerow([f"'{c}" if c[:1] in ("=", "+", "-", "@", "\t", "\r") else c for c in _flat(r)])
    return out.getvalue()


def as_md(results, context, title="hwdict report", count=None):
    def cell(value):
        for char in "\\|*_`<>[]":
            value = value.replace(char, "\\" + char)
        return value
    lines = [f"# {title}", "",
             f"{context['tool']} {context['version']}, {context['generated_at']}. {count or count_line(results)}.", "",
             "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
    lines += ["| " + " | ".join(cell(c) for c in _flat(r)) + " |" for r in results]
    return "\n".join(lines) + "\n"


def render(name, results, context, paint, width=None):
    if name == "json":
        return as_json(results, context)
    if name == "csv":
        return as_csv(results)
    if name == "md":
        return as_md(results, context)
    return text(results, paint, width)


def save(path, content, force, context=None):
    """Write an export; a CSV gets its context in a second file."""
    files = [(path, content)]
    if context is not None:
        files.append((path.with_name(path.name + ".meta.json"),
                      json.dumps(context, ensure_ascii=False, indent=2) + "\n"))
    for target, _ in files:
        if target.exists() and not force:
            raise SourceError(f"{target} already exists\n  Fix: add --force to replace it")
        if not target.parent.is_dir():
            raise SourceError(f"no such folder: {target.parent}")
    for target, body in files:
        try:
            write_atomic(target, body.encode())
        except OSError as error:
            raise SourceError(f"cannot write {target}: {error.strerror}") from error


class Progress:
    """Real progress on stderr: a moving line in a terminal, plain lines elsewhere."""

    def __init__(self, paint, quiet=False):
        self.paint, self.quiet = paint, quiet
        self.live = sys.stderr.isatty() and os.environ.get("TERM") != "dumb" and not quiet
        self.last = self.start = 0.0
        self.label = ""

    def line(self, content=""):
        if not self.quiet:
            self.clear()
            print(content, file=sys.stderr, flush=True)

    def clear(self):
        if self.live:
            print("\r\x1b[2K", end="", file=sys.stderr, flush=True)

    def begin(self, label):
        self.label, self.start, self.last = label, time.monotonic(), 0.0
        self.bytes(0, 0)

    def bytes(self, done, total):
        now = time.monotonic()
        if not self.live or (now - self.last < 0.1 and done != total):
            return
        self.last = now
        size, elapsed = done / 1e6, now - self.start
        if total:
            filled = 12 * done // total
            full, empty = ("█", "░") if self.paint.utf8 else ("#", "-")
            left = f"  about {elapsed * (total - done) / done:.0f} s left" if elapsed > 1 and 0 < done < total else ""
            tail = f"[{full * filled}{empty * (12 - filled)}] {size:.1f}/{total / 1e6:.1f} MB {100 * done // total:3d}%{left}"
        else:
            tail = f"{size:.1f} MB, {elapsed:.0f} s"
        content = f"  {'▶' if self.paint.utf8 else '>'} {self.label}  {tail}"
        print("\r\x1b[2K" + content[:shutil.get_terminal_size().columns - 1], end="", file=sys.stderr, flush=True)


def exit_code(results):
    good = {r.input for r in results if r.status in USEFUL}
    return 0 if all(r.input in good for r in results) else 1
