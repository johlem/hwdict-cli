# Changelog

## 0.2.0 - 2026-12-31

- Added: `hwdict list hardware`, every component of the computer (Linux).
- Added: `--mask` hides serial numbers and MAC addresses, on screen and in every export.
- Added: a Nix flake, to install the `hwdict` command on NixOS.
- Fixed: `00:00:00:00:00:00` is reported as an empty address, not as Xerox.

## 0.1.0 - 2026-12-31

First version: MAC, USB, PCI and EAN/UPC/GTIN codes, registry download, exports to JSON, CSV and Markdown.
