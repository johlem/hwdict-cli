# Architecture

`cli` reads the arguments, `lookup` recognises the code, one module per type answers, `output` displays.

| File in `src/hwdict/` | Role |
|---|---|
| `cli.py` | commands, options, exit codes |
| `lookup.py` | tries each type, keeps the useful answers |
| `mac.py`, `ids.py`, `ean.py` | one kind of code each: `parse()` then `lookup()` |
| `sources.py` | registries: where they are, how to read and download them |
| `output.py` | text, exports, progress |
| `model.py` | `Result`, the only shape shared by all modules |

**Rules**

- A lookup module never prints and never uses the network.
- `parse()` returns nothing for a text it does not accept. It never repairs a code silently.
- Statuses are listed in `model.py`. Renaming one, or a JSON field, is a breaking change.
- Registry files are read whole and indexed once: a lookup is then immediate.

**Add a type**: write `parse()` and `lookup()` in a new module, register it in `lookup.py`, and add a `Source` in `sources.py` if it needs a registry.

**Planned**: chip markings, then FRU numbers, then an optional online search for product names.
