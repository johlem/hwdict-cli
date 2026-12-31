"""Build the /sys and /proc of an invented computer: for the tests, and for the README images.

    python3 tests/fake_machine.py /tmp/machine
    python3 tests/fake_machine.py /tmp/later --changed
    HWDICT_ROOT=/tmp/machine ./bin/hwdict list hardware
"""
import struct
import sys
from pathlib import Path

SECRETS = ("PC0FAKE1", "BOARDFAKE22", "RAMFAKE33", "S7FAKE0044", "SCREENFAKE5", "BATFAKE66", "USBFAKE7777",
           "00:00:0c:aa:bb:cc", "00000caabbcc",
           "f2:00:00:dd:ee:ff", "00:00:0c:12:ab:cd", "DISKFAKE88")


def smbios():
    def structure(kind, body, *strings):
        text = b"".join(s.encode() + b"\0" for s in strings) or b"\0"
        return bytes([kind, len(body) + 4]) + b"\1\0" + body + text + b"\0"

    def module(megabytes, slot, serial, part):
        body = bytearray(0x22 - 4)
        # From 32 GiB up, the size moves to a second field.
        struct.pack_into("<H", body, 0x0c - 4, 0x7fff if megabytes >= 0x7fff else megabytes)
        struct.pack_into("<I", body, 0x1c - 4, megabytes if megabytes >= 0x7fff else 0)
        body[0x0e - 4], body[0x10 - 4], body[0x12 - 4] = 0x09, 1, 0x22
        if megabytes:
            body[0x17 - 4], body[0x18 - 4], body[0x1a - 4] = 2, 3, 4
            struct.pack_into("<H", body, 0x20 - 4, 5600)
        return structure(17, bytes(body), slot, *(("Crucial", serial, part) if megabytes else ()))
    return (structure(0, b"\0" * 14) + module(32768, "DIMM_A2", "RAMFAKE33", "CP32G56C46U5")
            + module(0, "DIMM_B2", "", "") + structure(127, b""))


def edid():
    def text(tag, value):
        return b"\0\0\0" + bytes([tag, 0]) + (value + "\n").encode().ljust(13)[:13]
    letters = (4 << 10 | 5 << 5 | 12)   # DEL
    data = bytearray(b"\0\xff\xff\xff\xff\xff\xff\0" + struct.pack(">H", letters) + b"\x34\x12" + b"\1\1\1\1")
    data += bytes([12, 34, 1, 4, 0xa5, 60, 34]) + b"\0" * 31
    timing = bytearray(18)
    timing[0:2], timing[2], timing[4], timing[5], timing[7] = b"\x56\x5e", 2560 & 255, (2560 >> 8) << 4, 1440 & 255, (1440 >> 8) << 4
    data += timing + text(0xfc, "DELL U2724DE") + text(0xff, "SCREENFAKE5") + b"\0\0\0\x10" + b"\0" * 14
    return bytes(data) + b"\0\0"


def build(root):
    root = Path(root)

    def put(name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else f"{value}\n".encode())

    def many(folder, **values):
        for name, value in values.items():
            put(f"{folder}/{name}", value)

    def driver(folder, name):
        (root / "drivers" / name).mkdir(parents=True, exist_ok=True)
        (root / folder / "driver").symlink_to(root / "drivers" / name)

    many("sys/class/dmi/id", sys_vendor="Example Computers", product_name="Workstation 14", product_serial="PC0FAKE1",
         product_version="Default string", board_vendor="Example Computers", board_name="EX-B850",
         board_serial="BOARDFAKE22", bios_vendor="American Megatrends", bios_version="1.42", bios_date="10/02/2026")
    many("sys/class/tpm/tpm0", tpm_version_major=2)
    put("proc/cpuinfo", "\n".join(
        f"processor\t: {n}\nmodel name\t: AMD Ryzen 7 9800X3D 8-Core Processor\nmicrocode\t: 0xb404023\n"
        for n in range(16)))
    for n in range(16):
        many(f"sys/devices/system/cpu/cpu{n}/topology", physical_package_id=0, core_id=n % 8)
    put("proc/meminfo", "MemTotal:       32012345 kB")
    put("sys/firmware/dmi/tables/DMI", smbios())

    many("sys/block/nvme0n1", dev="259:0", size=3907029168, removable=0)
    many("sys/block/nvme0n1/queue", rotational=0)
    many("sys/block/nvme0n1/device", model="Samsung SSD 990 PRO 2TB", serial="S7FAKE0044", firmware_rev="4B2QJXD7")
    many("sys/block/loop0", size=8)
    enclosure = "sys/devices/pci0000:00/usb4/4-3/block/sda"   # an SSD behind a USB adapter
    many(enclosure, dev="8:0", size=3907029168, removable=0)
    many(f"{enclosure}/device", vendor="CT2000P3", model="PSSD8", rev="1.00")
    (root / "sys/block/sda").symlink_to(root / enclosure)
    put("run/udev/data/b8:0", "E:ID_SERIAL_SHORT=DISKFAKE88")
    put("sys/class/drm/card1-DP-1/edid", edid())
    put("sys/class/drm/card1-HDMI-A-1/edid", b"")

    many("sys/class/net/enx00000caabbcc", address="00:00:0c:aa:bb:cc")
    (root / "sys/class/net/enx00000caabbcc/device").mkdir()
    driver("sys/class/net/enx00000caabbcc/device", "r8169")
    many("sys/class/net/wlp9s0", address="f2:00:00:dd:ee:ff")
    many("sys/class/net/wlp9s0/phy80211", macaddress="00:00:0c:12:ab:cd")
    many("sys/class/net/wlp9s0/device", vendor="0x14c3", device="0x7925")
    many("sys/class/net/lo", address="00:00:00:00:00:00")
    many("sys/class/power_supply/BAT0", type="Battery", manufacturer="Example Cells", model_name="EC-57",
         technology="Li-ion", energy_full=52000000, energy_full_design=57000000, cycle_count=112,
         serial_number="BATFAKE66")

    devices = (("0000:01:00.0", "0x1002", "0x7550", "0x030000", "amdgpu"),
               ("0000:08:00.0", "0x144d", "0xa80c", "0x010802", "nvme"),
               ("0000:0b:00.0", "0x8086", "0x15f3", "0x020000", "igc"),
               ("0000:00:18.0", "0x1022", "0x14e0", "0x060000", ""), ("0000:00:18.1", "0x1022", "0x14e0", "0x060000", ""))
    for slot, vendor, device, number, name in devices:
        folder = f"sys/bus/pci/devices/{slot}"
        many(folder, vendor=vendor, device=device, subsystem_vendor=vendor, subsystem_device="0x0001",
             **{"class": number})
        if name:
            driver(folder, name)
    many("sys/bus/usb/devices/1-2", idVendor="046d", idProduct="c52b", manufacturer="Logitech", product="USB Receiver")
    many("sys/bus/usb/devices/1-2/1-2:1.0", bInterfaceClass="03")
    many("sys/bus/usb/devices/1-4", idVendor="f0f0", idProduct="0001", manufacturer="Example Keys",
         product="Security Key", serial="USBFAKE7777")
    many("sys/bus/usb/devices/1-4/1-4:1.0", bInterfaceClass="03")
    many("sys/bus/usb/devices/1-4:1.0", bInterfaceClass="03")
    many("sys/bus/usb/devices/usb1", idVendor="1d6b", idProduct="0002", manufacturer="Linux 6.18.71 xhci-hcd",
         product="xHCI Host Controller", serial="0000:0b:00.0")
    return root


def change(root):
    """Six changes, as an audit would look for: used to test and to show --compare."""
    root = Path(root)

    def put(name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{value}\n")
    put("sys/class/dmi/id/bios_version", "1.50")
    put("sys/block/nvme0n1/device/serial", "S7OTHER999")
    put("sys/class/net/enx00000caabbcc/address", "00:00:0c:99:99:99")
    put("sys/bus/pci/devices/0000:0b:00.0/device", "0x125c")
    put("sys/class/power_supply/BAT0/type", "Absent")
    for name, value in dict(idVendor="0781", idProduct="5581", manufacturer="SanDisk", product="Ultra",
                            serial="USBNEW12345").items():
        put(f"sys/bus/usb/devices/1-7/{name}", value)
    put("sys/bus/usb/devices/1-7/1-7:1.0/bInterfaceClass", "08")


if __name__ == "__main__":
    build(sys.argv[1])
    if "--changed" in sys.argv:
        change(sys.argv[1])
    print(sys.argv[1])
