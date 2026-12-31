"""Where the registries live on disk, how to read them, how to download them."""
import csv
import io
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .model import clean

HWDATA = "https://raw.githubusercontent.com/vcrhonek/hwdata/master/"
IEEE = "https://standards-oui.ieee.org/"
MAX_BYTES = 40 * 1024 * 1024


@dataclass(frozen=True)
class Source:
    key: str
    title: str
    files: tuple      # accepted file names, best first
    urls: tuple       # (file name, URL), best first
    minimum: int      # fewer entries than this means a broken or wrong file


SOURCES = {s.key: s for s in (
    Source("oui", "MAC blocks, 24 bits (MA-L)", ("oui.csv", "oui.txt"),
           (("oui.csv", IEEE + "oui/oui.csv"), ("oui.txt", HWDATA + "oui.txt")), 20000),
    Source("mam", "MAC blocks, 28 bits (MA-M)", ("mam.csv",),
           (("mam.csv", IEEE + "oui28/mam.csv"),), 2000),
    Source("oui36", "MAC blocks, 36 bits (MA-S)", ("oui36.csv",),
           (("oui36.csv", IEEE + "oui36/oui36.csv"),), 2000),
    Source("usb", "USB vendors and products", ("usb.ids",),
           (("usb.ids", HWDATA + "usb.ids"),), 2000),
    Source("pci", "PCI vendors and devices", ("pci.ids",),
           (("pci.ids", HWDATA + "pci.ids"),), 1500),
)}

SYSTEM_DIRS = (
    "/usr/share/hwdata", "/usr/share/ieee-data", "/usr/share/misc", "/var/lib/usbutils",
    "/run/current-system/sw/share/hwdata", "~/.nix-profile/share/hwdata",
)


class SourceError(Exception):
    pass


def cache_dir():
    custom = os.environ.get("HWDICT_DATA_DIR")
    if custom:
        return Path(custom).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or "~/.cache"
    return Path(base).expanduser() / "hwdict"


def search_dirs():
    """HWDICT_DATA_DIR, when set, is the only place read."""
    if os.environ.get("HWDICT_DATA_DIR"):
        return [cache_dir()]
    folders = [cache_dir()]
    if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("SUDO_USER"):
        # Under sudo, read the registries that the user already downloaded.
        folders.append(Path("~" + os.environ["SUDO_USER"]).expanduser() / ".cache" / "hwdict")
    return folders + [Path(d).expanduser() for d in SYSTEM_DIRS]


def locate(key):
    for folder in search_dirs():
        for name in SOURCES[key].files:
            path = folder / name
            if path.is_file():
                return path
    return None


# --- readers ---------------------------------------------------------------

_CSV_ROW = re.compile(r"^MA-[LMS],([0-9A-Fa-f]{6,9}),", re.M)
_TXT_ROW = re.compile(r"^([0-9A-Fa-f]{6})\s+\(base 16\)\s*(.*)$", re.M)
_IDS_ROW = re.compile(r"^([0-9a-fA-F]{4})  (.*)$", re.M)


def index_text(name, text):
    """Map each prefix or vendor to its offset: one pass, then instant lookups."""
    pattern = _CSV_ROW if name.endswith(".csv") else _TXT_ROW if name.endswith(".txt") else _IDS_ROW
    index = {}
    for match in pattern.finditer(text):
        index.setdefault(match.group(1).upper(), match.start())
    return index


class Registry:
    def __init__(self, path):
        self.path = Path(path)
        try:
            self.text = self.path.read_text(encoding="utf-8", errors="replace")
            stamp = self.path.stat().st_mtime
        except OSError as error:
            raise SourceError(f"cannot read {self.path}: {error.strerror}") from error
        self.index = index_text(self.path.name, self.text)
        version = re.search(r"^#\s*Version:\s*([\d.\-]+)", self.text[:4000], re.M)
        self.date = (version.group(1).replace(".", "-") if version
                     else datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d"))
        self.date_kind = "published" if version else "file date"

    def __len__(self):
        return len(self.index)

    def block(self, prefix):
        """Owner of a MAC block: (organisation, address) or None."""
        start = self.index.get(prefix.upper())
        if start is None:
            return None
        if self.path.suffix == ".csv":
            # The address may hold line breaks inside quotes: let csv find the end of the row.
            row = next(csv.reader(io.StringIO(self.text[start:start + 4000], newline="")))
            address = " ".join(row[3].split()) if len(row) > 3 else ""
            return clean(row[2]), clean(address)
        lines = self.text[start:start + 1000].split("\n")
        address = []
        for line in lines[1:]:
            if not line.strip():
                break
            address.append(" ".join(line.split()))
        return clean(_TXT_ROW.match(lines[0]).group(2)), clean(", ".join(address))

    def classes(self):
        """{'02': 'Network controller', '0200': 'Ethernet controller'}, from the end of usb.ids or pci.ids."""
        table, current = {}, None
        for line in self.text.splitlines():
            if match := re.match(r"C ([0-9a-fA-F]{2})  (.+)", line):
                current = match[1].lower()
                table[current] = clean(match[2])
            elif current and (match := re.match(r"\t([0-9a-fA-F]{2})  (.+)", line)):
                table[current + match[1].lower()] = clean(match[2])
            elif line and not line.startswith(("\t", "#")):
                current = None
        return table

    def vendor(self, vendor_id):
        """(name, {device: name}, {(device, subvendor, subdevice): name}) or None."""
        start = self.index.get(vendor_id.upper())
        if start is None:
            return None
        end = self.text.find("\n", start)
        name = self.text[start + 6:end if end >= 0 else None]
        devices, subsystems, current = {}, {}, None
        while 0 <= end < len(self.text) - 1:
            start, end = end + 1, self.text.find("\n", end + 1)
            line = self.text[start:end if end >= 0 else None]
            if line.startswith("\t\t"):
                match = re.match(r"\t\t([0-9a-fA-F]{4}) ([0-9a-fA-F]{4})  (.*)", line)
                if match and current:
                    subsystems[(current, match[1].upper(), match[2].upper())] = clean(match[3])
            elif line.startswith("\t"):
                match = re.match(r"\t([0-9a-fA-F]{4})  (.*)", line)
                current = match[1].upper() if match else None
                if match:
                    devices[current] = clean(match[2])
            elif line and not line.startswith("#"):
                break
        return clean(name), devices, subsystems


class Library:
    """Opens each registry once, only when a code needs it."""

    def __init__(self):
        self._open = {}

    def get(self, key):
        if key not in self._open:
            path = locate(key)
            self._open[key] = Registry(path) if path else None
        return self._open[key]


# --- download --------------------------------------------------------------

class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise SourceError(f"refused a redirect to a non-HTTPS address: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, timeout, progress=None):
    request = urllib.request.Request(
        url, headers={"User-Agent": f"hwdict/{__version__} (+https://github.com/johlem/hwdict-cli)"})
    opener = urllib.request.build_opener(_HttpsOnly)
    with opener.open(request, timeout=timeout) as response:
        total = int(response.headers.get("Content-Length") or 0)
        if response.headers.get("Content-Encoding"):
            total = 0
        chunks, done = [], 0
        while chunk := response.read(65536):
            chunks.append(chunk)
            done += len(chunk)
            if done > MAX_BYTES:
                raise SourceError(f"file larger than {MAX_BYTES // 2**20} MiB: refused")
            if progress:
                progress(done, total)
        if total and done != total:
            raise SourceError(f"incomplete download: {done} of {total} bytes")
    return b"".join(chunks)


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def update(source, timeout=30, progress=None, say=lambda text: None, opener=fetch, pause=time.sleep):
    """Download one registry, check it, then swap it in. Returns (path, entries, url)."""
    errors = []
    for name, url in source.urls:
        # A fallback file never hides a better one that is already there.
        if errors and (cache_dir() / source.files[0]).is_file():
            break
        for attempt in (1, 2, 3):
            try:
                data = opener(url, timeout, progress)
                entries = len(index_text(name, data.decode("utf-8", errors="replace")))
                if entries < source.minimum:
                    raise SourceError(f"only {entries} entries, at least {source.minimum} expected")
                path = cache_dir() / name
                write_atomic(path, data)
                return path, entries, url
            except urllib.error.HTTPError as error:
                reason, again = f"HTTP {error.code}", error.code >= 500 or error.code == 429
            except SourceError as error:
                reason, again = str(error), False
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                reason, again = str(getattr(error, "reason", error)) or "timed out", True
            except OSError as error:
                raise SourceError(f"cannot write to {cache_dir()}: {error}") from error
            if not again or attempt == 3:
                break
            say(f"retry {attempt + 1}/3, {reason}")
            pause(attempt)
        errors.append(f"{url.split('/')[2]}: {clean(reason)}")
    raise SourceError("; ".join(errors))
