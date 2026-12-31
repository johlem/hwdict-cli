# hwdict-cli

`hwdict` looks up any hardware code from the terminal, offline first: MAC addresses, USB and PCI identifiers, chip markings, EAN/UPC barcodes. It also lists every component of your own computer, and shows what changed since an earlier export. For inventories, audits and anyone holding a part with a number on it.

![hwdict demo: a MAC address gives Cisco, a chip marking gives a Winbond flash memory with its pins, then five codes at once with one barcode error, and the differences between a computer and an earlier export](docs/images/demo.gif)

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

**Your computer** · `hwdict list hardware --mask`

![Inventory of a computer in sections: computer, processor, memory, disks, displays, network, battery, PCI and USB, with serial numbers and MAC addresses masked](docs/images/hardware.png)

**What changed** · `hwdict list hardware --compare before.json`

![Comparison with an earlier export: firmware changed, disk replaced by the same model with another serial number, network card replaced, battery removed, USB stick added](docs/images/compare.png)

**A chip** · the lines read under a magnifier

![Marking winbond 25Q128JVSQ 2423 decoded: SPI NOR flash of 16 MiB, 2.7 to 3.6 V, expected JEDEC identifier, usual pins and date code](docs/images/chip.png)

**A pair of numbers** · USB and PCI are both searched, the exact match wins

![Result for 8086:15f3: Intel Ethernet Controller I225-V on PCI, with a note about the weaker USB reading](docs/images/pci.png)

**Several codes** · one line each

![Five codes identified on one line each, including a barcode with a wrong check digit](docs/images/many.png)

*Captured from hwdict 0.4.0 with real public registries. The computer in the inventory is invented (`tests/fake_machine.py`); typing is sped up.*

## What it recognises

| Type | Examples | You get |
|---|---|---|
| MAC | `00:00:0C:12:34:56`, `0000.0c12.3456`, `28-6F-B9` | manufacturer, block size, local or universal, unicast or multicast |
| USB | `046d:c52b`, `usb:046d` | vendor and product |
| PCI | `8086:15f3`, `8086:15f3:8086:0003`, a Linux `modalias` | vendor, device, board |
| Chip | `25Q128JVSQ`, `"winbond 25Q128JVSQ 2423"`, `STM32F103C8T6`, `jedec:EF4018` | maker, function, size, voltage, usual pins, date |
| EAN, UPC, GTIN | `4006381333931`, `978-0-306-40615-7` | check digit, GS1 prefix, books and in-store codes |

## List your own hardware

```sh
hwdict list hardware                        # everything, with serial numbers and MAC addresses
hwdict list hardware --mask                 # the same, safe to share
hwdict list hardware --mask -o computer.json
hwdict list hardware -t disk -t usb         # only some kinds
```

**`--mask` works on screen and in every export.** Serial numbers disappear. A MAC address keeps its first half, which names the maker and not your machine. Without `--mask`, hwdict warns you when it writes a report that holds them. The host name and the user name are never read.

Linux only. It reads `/sys` and `/proc`, and changes nothing. Memory modules and the serial number of the computer are readable by root only: without root they are shown as "not checked". To include them:

```sh
sudo "$(command -v hwdict)" list hardware
```

## See what changed

```sh
hwdict list hardware -o before.json                       # keep a reference
hwdict list hardware --compare before.json                # later: what is different now?
hwdict list hardware --compare before.json after.json     # or compare two exports, on any computer
hwdict list hardware --compare before.json -o changes.md  # as a report
```

| Sign | Meaning |
|---|---|
| `+ added` | was not there |
| `- removed` | is gone, or unplugged |
| `! replaced` | another item in the same place, **or the same model with another serial number** |
| `~ changed` | same item, new firmware, BIOS, size... |

- References can be JSON or CSV exports. Prefer JSON.
- **Keep the reference unmasked, in a safe place.** With `--mask`, a disk swapped for the same model cannot be seen; hwdict says so. You can still add `--mask` when comparing, to share the result.
- Memory modules are compared only if both sides were made with `sudo`.
- Drivers, battery wear and random Wi-Fi addresses are ignored: they move by themselves.
- Exit code: `0` no difference, `1` differences, `2` the comparison could not be made.

## Read a chip

```sh
hwdict "winbond 25Q128JVSQ 2423"   # every line of the chip, in quotes
hwdict jedec:EF4018                # the identifier the flash answers (command 9Fh): does it agree?
hwdict 2SQ12BJV5Q                  # doubtful reading: 5 or S, 8 or B, 0 or Q
```

Known families: SPI NOR flash (Winbond, Macronix, GigaDevice, Micron, ISSI, Infineon, XMC, Eon, Boya, Puya, Zbit, XTX, Fudan), I2C EEPROM `24C..`, Microwire EEPROM `93C..`, STM32 and Espressif.

- The answer comes from the **naming rules** of the makers, not from a list of every chip: a reference that was never made can still be decoded. Confirm with the datasheet before you connect anything.
- **Check the voltage first.** One letter separates a 3 V flash (`W25Q128JV`) from a 1.8 V one (`W25Q128JW`).
- Codes of 2 or 3 characters on tiny parts are shared between makers. hwdict says so instead of guessing.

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
- A comparison helps to find a change. No difference is not proof that nothing was touched.
- An inventory shows what each device **says** it is. A malicious USB device can claim to be a keyboard from a known brand.
- FRU numbers are not supported yet.

## Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The design is explained in [ARCHITECTURE.md](ARCHITECTURE.md).

## Licence

[Apache License 2.0](LICENSE) © 2026 Johnny Lemarquis (JOHLEM). See [NOTICE](NOTICE).

---

An independent project by [johlem.net](https://johlem.net)
