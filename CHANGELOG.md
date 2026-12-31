# Changelog

## 0.4.0 - 2026-12-31

- Added: chip markings. SPI NOR flash (Winbond, Macronix, GigaDevice and others), I2C and Microwire EEPROM, STM32, Espressif.
- Added: `jedec:EF4018` decodes the identifier that a flash chip answers.
- Added: a doubtful reading (`2SQ12BJV5Q`) is corrected when look-alike characters lead to a known reference, and marked as low confidence.

## 0.3.0 - 2026-12-31

- Added: `hwdict list hardware --compare OLD` shows what was added, removed, replaced or changed since an export.
- Added: `--compare OLD NEW` compares two exports, on any computer.

## 0.2.1 - 2026-12-31

First corrections from a real computer.

- Fixed: a disk behind a USB adapter had its model name cut in two.
- Fixed: the PCI address of internal USB hubs was taken for a serial number.
- Added: the factory address of a Wi-Fi card, which names its maker when the current address is random.
- Added: the network card model, the USB connection of a disk, and the company a USB number is registered to.
- Changed: PCI bridges and bus controllers have their own section, after the devices.

## 0.2.0 - 2026-12-31

- Added: `hwdict list hardware`, every component of the computer (Linux).
- Added: `--mask` hides serial numbers and MAC addresses, on screen and in every export.
- Added: a Nix flake, to install the `hwdict` command on NixOS.
- Fixed: `00:00:00:00:00:00` is reported as an empty address, not as Xerox.

## 0.1.0 - 2026-12-31

First version: MAC, USB, PCI and EAN/UPC/GTIN codes, registry download, exports to JSON, CSV and Markdown.
