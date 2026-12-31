"""The one result shape shared by every module and every export."""
from dataclasses import asdict, dataclass, field

# found        the registry names the exact item
# decoded      the code itself is valid and explained; there is no name to look up offline
# partial      only part of the code is known (vendor known, device unknown)
# not_found    the registry was read and has no entry
# not_checked  the registry is not installed: nothing can be concluded
# invalid      the code breaks its own rules (wrong check digit)
# unrecognised the text matches no supported kind of code
USEFUL = ("found", "decoded", "partial")


@dataclass
class Result:
    input: str
    type: str
    code: str
    status: str
    summary: str
    fields: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    source: str = ""
    source_date: str = ""
    confidence: str = "none"

    def as_dict(self):
        return asdict(self)


def clean(text):
    """Drop control characters: outside text must not be able to drive the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(text)).strip()
