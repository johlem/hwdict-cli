# Security policy

## Supported versions

Only the latest version on the `main` branch receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private form instead:
[Report a vulnerability](https://github.com/johlem/hwdict-cli/security/advisories/new).

Helpful details:

- the version or commit you tested, and your system;
- the steps to reproduce, with made-up data;
- what an attacker could do with it.

Never send passwords, tokens or personal data.

This is a personal project maintained in spare time: reports are handled on a best-effort basis, with no
guaranteed response time and no paid bounty. Reporters are credited in the advisory if they wish.

## Particularly interesting

- a registry file or a code that runs commands, writes outside its folder or drives the terminal;
- a download accepted without HTTPS, or a broken file replacing a good one;
- a serial number or MAC address that survives `--mask`;
- a CSV export that runs a formula in a spreadsheet.

## Out of scope

- errors inside the public registries: report them to the IEEE, USB ID, PCI ID or GS1 projects;
- a device that is already compromised.
