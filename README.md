# hwdict-cli

`hwdict` looks up any hardware code from the terminal, offline first: MAC addresses, USB and PCI identifiers, EAN/UPC barcodes. For inventories, audits and anyone holding a part with a number on it.

![hwdict demo: a MAC address gives Cisco, a PCI identifier gives an Intel network card, then five codes at once with one barcode error, and an export to CSV](docs/images/demo.gif)

- **One command, no type to choose.** Paste a code: hwdict recognises what it is.
- **Offline and private.** Your codes never leave your machine. Only `hwdict run update` uses the network, to download public registries.
- **Honest answers.** Each result gives its source, date and confidence. "Not checked" is never shown as "not found".
- **No dependency.** Python 3.10 or later, nothing else.

## Quick start

```sh
git clone https://github.com/johlem/hwdict-cli && cd hwdict-cli
./bin/hwdict run update
./bin/hwdict 00:00:0C:12:34:56
```

Expected result: `Cisco Systems, Inc`, with the address block, the source and its date.

### Install the `hwdict` command

From the clone:

| System | Command |
|---|---|
| NixOS, or Nix with flakes | `nix profile add .` |
| Other Linux, macOS | `pipx install .` |

With Nix, update with `git pull` then `nix profile upgrade hwdict-cli`.

## Screenshots

**One code** · every detail, with source and confidence

![Result for the MAC address 00:00:0C:12:34:56: Cisco Systems, block MA-L, postal address, source oui.txt, confidence high](docs/images/mac.png)

**A pair of numbers** · USB and PCI are both searched, the exact match wins

![Result for 8086:15f3: Intel Ethernet Controller I225-V on PCI, with a note about the weaker USB reading](docs/images/pci.png)

**Several codes** · one line each, then an export

![Five codes identified on one line each, including a barcode with a wrong check digit, then a CSV export of three codes](docs/images/many.png)

*Captured from hwdict 0.1.0 with real public registries. Nothing is simulated; typing is sped up.*

## What it recognises

| Type | Examples | You get |
|---|---|---|
| MAC | `00:00:0C:12:34:56`, `0000.0c12.3456`, `28-6F-B9` | manufacturer, block size, local or universal, unicast or multicast |
| USB | `046d:c52b`, `usb:046d` | vendor and product |
| PCI | `8086:15f3`, `8086:15f3:8086:0003`, a Linux `modalias` | vendor, device, board |
| EAN, UPC, GTIN | `4006381333931`, `978-0-306-40615-7` | check digit, GS1 prefix, books and in-store codes |

## Usage

```sh
hwdict 046d:c52b 4006381333931            # several codes, one line each
hwdict --input codes.txt -o report.csv    # a file, one code per line
cat codes.txt | hwdict - --json | jq .    # in a script
hwdict usb:8086:15f3                      # force the type
hwdict list type                          # accepted forms
hwdict show status                        # registries, dates and origin
hwdict doctor                             # what is missing, and the fix
```

Exports: `text`, `json`, `csv`, `md`. A CSV comes with a `.meta.json` file (tool version, date, options). Exit codes: `0` every code identified or decoded, `1` at least one was not, `2` wrong usage, `130` interrupted.

## Registries

| Data | Source | Kept in |
|---|---|---|
| MAC blocks (24, 28, 36 bits) | [IEEE Registration Authority](https://standards.ieee.org/products-programs/regauth/); the 24-bit list falls back to hwdata | `~/.cache/hwdict` |
| USB and PCI | [hwdata](https://github.com/vcrhonek/hwdata) | `~/.cache/hwdict` |
| GS1 prefixes | [GS1](https://www.gs1.org/standards/id-keys/company-prefix) | built in |

The registries are **not** part of this repository and keep their own licences. If your system already has `/usr/share/hwdata` or `/usr/share/ieee-data`, hwdict reads them without any download. Set `HWDICT_DATA_DIR` to use another folder.

## Security and privacy

No account, no telemetry, no code sent anywhere. Downloads use HTTPS only, have a time and size limit, and are checked before they replace a file. Control characters are removed from everything displayed, and CSV cells cannot become formulas.

Found a problem? Please report it privately: see [SECURITY.md](SECURITY.md).

## Limits

- A MAC address names the maker of the **network interface**, not always the brand of the product, and it can be changed by software.
- A barcode gives its validity and the GS1 organisation that issued the number. It does **not** give the product name or the country of manufacture.
- FRU numbers and chip markings are not supported yet.

## Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The design is explained in [ARCHITECTURE.md](ARCHITECTURE.md).

## Licence

[Apache License 2.0](LICENSE) © 2026 Johnny Lemarquis (JOHLEM). See [NOTICE](NOTICE).

---

An independent project by [johlem.net](https://johlem.net)
