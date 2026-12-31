# Architecture

`cli` reads the arguments, `lookup` recognises the code, one module per type answers, `output` displays.

| File in `src/hwdict/` | Role |
|---|---|
| `cli.py` | commands, options, exit codes |
| `lookup.py` | tries each type, keeps the useful answers |
| `mac.py`, `ids.py`, `ean.py`, `chip.py` | one kind of code each: `parse()` then `lookup()` |
| `hardware.py` | inventory of the machine: one reader per kind, then `mask()` |
| `compare.py` | reads exports, pairs items from the surest rule to the weakest, lists differences |
| `sources.py` | registries: where they are, how to read and download them |
| `output.py` | text, exports, progress |
| `model.py` | `Result`, the only shape shared by all modules |

**Rules**

- `hardware.py` reads through `Files` only: bounded, cleaned, never an exception. A new secret field goes in `SECRET_FIELDS`, and its value in `tests/fake_machine.py`.
- `HWDICT_ROOT` replaces `/` for `/sys` and `/proc`: used by the tests and the README images.
- An export given to `--compare` is untrusted input: size limit, known kinds only, every text cleaned.
- `chip.py` holds published naming rules only. A new family needs a datasheet, a test, and its source in the docstring.
- A lookup module never prints and never uses the network.
- `parse()` returns nothing for a text it does not accept. It never repairs a code silently.
- Statuses are listed in `model.py`. Renaming one, or a JSON field, is a breaking change.
- Registry files are read whole and indexed once: a lookup is then immediate.

**Add a type**: write `parse()` and `lookup()` in a new module, register it in `lookup.py`, and add a `Source` in `sources.py` if it needs a registry.

**Planned**: FRU numbers, then an optional online search for product names.
