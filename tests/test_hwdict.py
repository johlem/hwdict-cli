"""Run with: python3 -m unittest discover -s tests"""
import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_machine  # noqa: E402
from hwdict import cli, ean, hardware, sources  # noqa: E402
from hwdict.lookup import identify  # noqa: E402

DATA = str(ROOT / "tests" / "data")   # invented companies, not extracts of the real registries


def run(*argv, stdin="", env=None):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"HWDICT_DATA_DIR": DATA, **(env or {})}), \
            mock.patch("sys.stdin", io.StringIO(stdin)), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, {"HWDICT_DATA_DIR": DATA})
        patch.start()
        self.addCleanup(patch.stop)
        self.library = sources.Library()

    def one(self, code, only=None):
        results = identify(code, self.library, only)
        self.assertEqual(len(results), 1, results)
        return results[0]


class Mac(Base):
    def test_every_notation_gives_the_same_answer(self):
        for text in ("00:02:AA:12:34:56", "00-02-aa-12-34-56", "0002.aa12.3456", "0002AA123456",
                     "00:02:AA", "0002AA", "00:02:AA:FF:FE:12:34:56"):
            self.assertEqual(self.one(text).summary, "Example Networks", text)

    def test_longest_block_wins(self):
        self.assertEqual(self.one("00:02:BB:10:00:01").summary, "Medium Block Ltd")
        self.assertEqual(self.one("00:02:BB:23:40:01").summary, "Small Block GmbH")

    def test_shared_block_without_owner_is_only_partial(self):
        self.assertEqual(self.one("00:02:BB:F0:00:01").status, "partial")
        self.assertEqual(self.one("00:02:BB").status, "partial")

    def test_private_owner_and_quoted_address(self):
        self.assertIn("asked the IEEE", self.one("00:02:CC:00:00:01").summary)
        found = self.one("00:02:DD:00:00:01")
        self.assertEqual((found.summary, found.fields["address"]), ("Quoted, Inc.", "Line one Line two"))

    def test_local_address_has_no_manufacturer(self):
        for first in ("02", "06", "0A", "0E", "DA"):
            result = self.one(f"{first}:11:22:33:44:55")
            self.assertEqual((result.status, result.fields["scope"]), ("decoded", "locally administered"))

    def test_multicast_and_broadcast(self):
        self.assertIn("Broadcast", self.one("ff:ff:ff:ff:ff:ff").summary)
        self.assertIn("IPv4 multicast", self.one("01:00:5e:00:00:fb").summary)
        self.assertIn("IPv6 multicast", self.one("33:33:00:00:00:01").summary)

    def test_all_zero_address_is_not_a_manufacturer(self):
        self.assertIn("Empty address", self.one("00:00:00:00:00:00").summary)

    def test_unknown_prefix(self):
        self.assertEqual(self.one("00:99:99:00:00:0A").status, "not_found")


class Ids(Base):
    def test_a_pair_is_searched_on_both_buses(self):
        results = identify("1111:0001", self.library)
        self.assertEqual([(r.type, r.summary) for r in results],
                         [("usb", "Alpha Devices, Alpha Mouse"), ("pci", "Alpha PCI, Alpha Ethernet")])
        self.assertEqual({r.confidence for r in results}, {"medium"})

    def test_forced_type(self):
        for code, only in (("1111:0001", "usb"), ("usb:1111:0001", None), ("0x1111:0x0001", "usb"),
                           ("usb:v1111p0001d0100dc00", None)):
            self.assertEqual(self.one(code, only).summary, "Alpha Devices, Alpha Mouse")

    def test_exact_match_wins_over_vendor_only(self):
        result = self.one("1111:0002")   # known on USB, vendor only on PCI
        self.assertEqual((result.type, result.status), ("usb", "found"))
        self.assertIn("Also read as PCI: Alpha PCI, unknown device 0002.", result.notes)

    def test_board_and_modalias(self):
        for code in ("1111:0001:2222:0009", "pci:v00001111d00000001sv00002222sd00000009bc02"):
            result = self.one(code)
            self.assertEqual((result.fields["board_vendor"], result.fields["board"]), ("Beta PCI", "Beta Board"))

    def test_vendor_alone_and_last_line_of_file(self):
        self.assertEqual(self.one("usb:1111").fields["known_products"], 2)
        self.assertEqual(self.one("pci:ffff").summary, "Last Vendor")

    def test_unknown_product_is_partial(self):
        self.assertEqual(self.one("usb:1111:9999").status, "partial")
        self.assertEqual(self.one("usb:9999:9999").status, "not_found")

    def test_control_characters_are_removed(self):
        self.assertNotIn("\x1b", self.one("usb:1111:0002").summary)


class Ean(Base):
    def test_known_check_digits(self):
        # Public examples: GS1 documentation, Wikipedia and ISBN.
        for code in ("4006381333931", "9780306406157", "036000291452", "73513537", "10614141000415"):
            self.assertEqual(self.one(code, "ean").status, "decoded", code)

    def test_every_single_digit_error_is_caught(self):
        good = "4006381333931"
        for place in range(13):
            for digit in set("0123456789") - {good[place]}:
                self.assertEqual(self.one(good[:place] + digit + good[place + 1:]).status, "invalid")

    def test_prefix(self):
        self.assertEqual(self.one("4006381333931").fields["issued_by"], "GS1 Germany")
        self.assertEqual(self.one("978-0-306-40615-7").fields["use"], "book (ISBN)")
        self.assertEqual(self.one("036000291452", "ean").fields["issued_by"], "GS1 United States")
        in_store = "210000000000"
        self.assertIn("restricted", self.one(in_store + str(ean.check_digit(in_store))).fields["use"])

    def test_prefix_table_is_coherent(self):
        used = {n for low, high, _ in ean.USES for n in range(low, high + 1)}
        self.assertFalse(used & set(ean.MEMBERS))
        self.assertTrue(all(0 <= n <= 999 for n in ean.MEMBERS))

    def test_twelve_digits_can_also_be_a_mac_address(self):
        body = "0002" + "10000000"[:7]
        self.assertTrue(all(r.type in ("ean", "mac") for r in identify(body + str(ean.check_digit(body)), self.library)))


class Chip(Base):
    def test_flash_markings(self):
        cases = {"25Q128JVSQ": ("Winbond", "128 Mbit = 16 MiB (16777216 bytes)", "EF 40 18"),
                 "25Q128JVSM": ("Winbond", "128 Mbit = 16 MiB (16777216 bytes)", "EF 70 18"),
                 "W25Q80DVSNIG": ("Winbond", "8 Mbit = 1 MiB (1048576 bytes)", "EF 40 14"),
                 "GD25Q64CSIG": ("GigaDevice", "64 Mbit = 8 MiB (8388608 bytes)", "C8 40 17"),
                 "MX25L4006E": ("Macronix", "4 Mbit = 512 KiB (524288 bytes)", "C2 ...")}
        for code, expected in cases.items():
            fields = self.one(code).fields
            self.assertEqual((fields["maker"], fields["capacity"], fields["expected_jedec"]), expected, code)

    def test_512_is_not_always_megabits(self):
        sizes = {"GD25Q512": "512 Kbit", "GD25B512MF": "512 Mbit", "IS25LP512E": "512 Kbit", "IS25LP512MG": "512 Mbit",
                 "MX25L512E": "512 Kbit", "MX25L51245G": "512 Mbit", "W25Q512JV": "512 Mbit"}
        for code, size in sizes.items():
            self.assertTrue(self.one(code).fields["capacity"].startswith(size + " ="), code)

    def test_low_voltage_parts_carry_a_warning(self):
        for code in ("W25Q64JWSSIQ", "MX25U6435F", "GD25LQ64C", "IS25WP064A"):
            self.assertIn("1.8 V part", self.one(code).notes[0], code)
        self.assertNotIn("1.8 V part", " ".join(self.one("25Q128JVSQ").notes))

    def test_shared_name_needs_the_logo(self):
        self.assertEqual((self.one("25Q64CSIG").status, self.one("25Q32").status), ("partial", "partial"))
        self.assertEqual(self.one("GigaDevice 25Q64CSIG").fields["maker"], "GigaDevice")

    def test_date_code(self):
        self.assertIn("week 23 of 2024", self.one("winbond 25Q128JVSQ 2423").fields["date_code"])
        self.assertNotIn("date_code", self.one("winbond 25Q128JVSQ 2499").fields)

    def test_eeprom_and_microcontrollers(self):
        self.assertIn("32768 bytes", self.one("AT24C256").fields["capacity"])
        self.assertIn("256 bytes", self.one("24C02").fields["capacity"])
        for code in ("STM32F103C8T6", "STM32F103 C8T6 991KA"):
            fields = self.one(code).fields
            self.assertEqual((fields["core"], fields["flash"], fields["package"], fields["temperature"]),
                             ("Cortex-M3", "64 KiB", "LQFP 48 pins", "-40 to 85 °C"))
        self.assertEqual(self.one("STM32WB55RGV6").status, "decoded")
        self.assertIn("RISC-V", self.one("ESP32-C3FH4").fields["features"])
        self.assertIn("ESP8266", self.one("ESP-WROOM-02").summary)

    def test_jedec_identifier(self):
        found = self.one("jedec:EF 40 18")
        self.assertEqual((found.summary, found.code), ("Winbond, flash 128 Mbit", "EF 40 18"))
        for code, size in (("c22538", 128), ("9d6020", 512), ("ef4021", 1024)):
            self.assertIn(f"flash {size} Mbit", self.one("jedec:" + code).summary)
        self.assertNotIn("capacity", self.one("jedec:1f4501").fields)   # Atmel counts differently
        self.assertEqual(self.one("jedec:004018").status, "partial")

    def test_doubtful_reading_is_said_to_be_doubtful(self):
        found = self.one("2SQ12BJV5Q")
        self.assertEqual((found.status, found.confidence, found.fields["read_as"]), ("partial", "low", "25Q128JVSQ"))

    def test_short_codes_are_not_guessed(self):
        for code in ("1A", "1AM", "A7"):
            found = self.one(code)
            self.assertEqual(found.status, "unrecognised")
            self.assertIn("shared between makers", found.notes[0])

    def test_words_and_noise_are_not_chips(self):
        for code in ("hello", "winbond", "0OQ1I5S8B2Z6G0OQ1I", "25Q", "STM32", "jedec:12", "25Q999JVSQ"):
            self.assertEqual(identify(code, self.library)[0].status, "unrecognised", code)

    def test_forgotten_quotes(self):
        self.assertIn('hwdict "winbond 25Q128JVSQ 2423"', run("winbond", "25Q128JVSQ", "2423")[2])


class NoRegistry(unittest.TestCase):
    def test_not_checked_is_never_not_found(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(os.environ, {"HWDICT_DATA_DIR": empty}):
            library = sources.Library()
            self.assertEqual(identify("00:02:AA:00:00:01", library)[0].status, "not_checked")
            self.assertEqual({r.status for r in identify("1111:0001", library)}, {"not_checked"})
            self.assertEqual(identify("4006381333931", library)[0].status, "decoded")


class Update(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"HWDICT_DATA_DIR": folder.name})
        patch.start()
        self.addCleanup(patch.stop)
        self.source = sources.Source("usb", "t", ("usb.ids",), (("usb.ids", "https://a.example/usb.ids"),), 2)

    def update(self, opener, source=None):
        return sources.update(source or self.source, opener=opener, pause=lambda s: None)

    def test_good_file(self):
        path, entries, _ = self.update(lambda *a: b"1111  A\n2222  B\n")
        self.assertEqual((path.name, entries), ("usb.ids", 2))

    def test_broken_file_never_replaces_a_good_one(self):
        (self.folder / "usb.ids").write_text("good")
        for bad in (b"", b"<html>captive portal</html>"):
            with self.assertRaises(sources.SourceError):
                self.update(lambda *a: bad)
        self.assertEqual((self.folder / "usb.ids").read_text(), "good")
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_retry_then_success(self):
        answers = [urllib.error.URLError("down"), TimeoutError(), b"1111  A\n2222  B\n"]

        def opener(*_):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.assertEqual(self.update(opener)[1], 2)

    def test_fallback_only_without_a_better_file(self):
        source = sources.Source("oui", "t", ("oui.csv", "oui.txt"),
                                (("oui.csv", "https://a.example/x"), ("oui.txt", "https://b.example/y")), 1)

        def opener(url, *_):
            if "a.example" in url:
                raise urllib.error.HTTPError(url, 418, "", {}, None)
            return b"0002AA     (base 16)\t\tExample\n"
        self.assertEqual(self.update(opener, source)[0].name, "oui.txt")
        (self.folder / "oui.csv").write_text("better")
        with self.assertRaises(sources.SourceError):
            self.update(opener, source)

    def test_plain_http_redirect_is_refused(self):
        with self.assertRaises(sources.SourceError):
            sources._HttpsOnly().redirect_request(None, None, 302, "", {}, "http://a.example/")


class Cli(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(run("00:02:AA:00:00:01")[0], 0)
        self.assertEqual(run("usb:1111:0001", "4006381333932")[0], 1)
        for wrong in ((), ("--nope",), ("show",), ("show", "stauts"), ("docter",), ("--input", "/nope"),
                      ("1111:0001", "-o", "x.pdf"), ("1111:0001", "--json", "--format", "csv")):
            code, out, err = run(*wrong)
            self.assertEqual((code, out), (2, ""), wrong)
            self.assertTrue(err)

    def test_misspelt_command_is_suggested(self):
        self.assertIn("Did you mean: hwdict doctor", run("docter")[2])

    def test_json_is_valid_even_on_failure(self):
        code, out, _ = run("4006381333932", "hello world", "--json")
        body = json.loads(out)
        self.assertEqual((code, [r["status"] for r in body["results"]]), (1, ["invalid", "unrecognised"]))

    def test_input_file_stdin_and_comments(self):
        body = json.loads(run("--input", "-", "--json", stdin="# list\nusb:1111\n\nusb:1111\nusb:2222\n")[1])
        self.assertEqual([r["input"] for r in body["results"]], ["usb:1111", "usb:2222"])

    def test_exports_hold_the_same_items(self):
        with tempfile.TemporaryDirectory() as folder:
            codes = ("1111:0001", "00:02:AA", "=1+1")
            for extension in ("json", "csv", "md", "txt"):
                target = Path(folder, "r." + extension)
                self.assertEqual(run(*codes, "-o", str(target))[0], 1)
                self.assertEqual(run(*codes, "-o", str(target))[0], 1)   # refused: it exists
                self.assertIn("Alpha Ethernet", target.read_text())
            rows = list(csv.DictReader(io.StringIO(Path(folder, "r.csv").read_text())))
            self.assertEqual((len(rows), rows[-1]["input"]), (4, "'=1+1"))
            self.assertEqual(json.loads(Path(folder, "r.csv.meta.json").read_text())["codes"], 3)

    def test_no_colour_when_redirected(self):
        self.assertNotIn("\x1b", run("00:02:AA")[1])
        self.assertIn("\x1b", run("00:02:AA", "--color", "always")[1])

    def test_status_and_doctor(self):
        self.assertEqual(run("show", "status")[0], 0)
        self.assertEqual(run("doctor")[0], 1)   # the test registries are far too small


class Hardware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = str(fake_machine.build(Path(cls.folder.name, "machine")))

    def run_it(self, *argv, root=None):
        return run("list", "hardware", *argv, env={"HWDICT_ROOT": root or self.root})

    def items(self, *argv):
        code, out, _ = self.run_it("--json", *argv)
        self.assertEqual(code, 0)
        return {r["input"]: r for r in json.loads(out)["results"]}

    def test_every_kind_is_read(self):
        items = self.items()
        self.assertEqual({r["type"] for r in items.values()}, set(hardware.KINDS))
        expected = {"computer": "Example Computers Workstation 14", "tpm0": "TPM 2.0",
                    "cpu0": "AMD Ryzen 7 9800X3D 8-Core Processor", "DIMM_A2": "Crucial CP32G56C46U5",
                    "nvme0n1": "Samsung SSD 990 PRO 2TB", "DP-1": "DELL U2724DE", "BAT0": "Example Cells EC-57",
                    "1-4": "Example Keys Security Key"}
        self.assertEqual({k: items[k]["summary"] for k in expected}, expected)

    def test_details(self):
        items = self.items()
        self.assertEqual((items["cpu0"]["fields"]["cores"], items["cpu0"]["fields"]["threads"]), (8, 16))
        self.assertEqual(items["DIMM_A2"]["fields"]["size"], "32 GiB")
        self.assertEqual(items["DIMM_A2"]["fields"]["technology"], "DDR5 DIMM")
        self.assertEqual(items["DP-1"]["fields"]["resolution"], "2560x1440")
        self.assertEqual(items["BAT0"]["fields"]["health"], "91 % of the original capacity")
        self.assertNotIn("version", items["computer"]["fields"])   # "Default string" is a placeholder

    def test_pci_names_with_letters_in_the_number(self):
        card = self.items()["0000:0b:00.0"]
        self.assertEqual((card["summary"], card["fields"]["class"], card["fields"]["driver"]),
                         ("Example Silicon, Example Network Card", "Ethernet controller", "igc"))

    def test_lessons_from_a_real_computer(self):
        items = self.items()
        self.assertEqual(items["sda"]["summary"], "CT2000P3PSSD8")
        self.assertEqual(items["sda"]["fields"]["connection"], "USB")
        self.assertNotIn("connection", items["nvme0n1"]["fields"])
        self.assertNotIn("serial", items["usb1"]["fields"])
        self.assertEqual(items["wlp9s0"]["fields"]["factory_mac"], "00:00:0c:12:ab:cd")
        self.assertEqual(items["wlp9s0"]["fields"]["scope"], "locally administered")
        self.assertIn("0000:0b:00.0", self.items("--mask"))   # a PCI address is not a secret
        text = self.run_it()[1]
        self.assertLess(text.index("PCI devices"), text.index("PCI internals"))

    def test_what_is_not_hardware_is_left_out(self):
        items = self.items()
        for name in ("lo", "loop0", "HDMI-A-1", "DIMM_B2", "1-4:1.0"):
            self.assertNotIn(name, items)

    def test_everything_is_shown_by_default(self):
        out = self.run_it()[1]
        for secret in fake_machine.SECRETS:
            self.assertIn(secret, out)

    def test_mask_hides_every_secret_in_every_export(self):
        with tempfile.TemporaryDirectory() as folder:
            screens = [self.run_it("--mask")[1]]
            for extension in ("json", "csv", "md", "txt"):
                target = Path(folder, "r." + extension)
                code, _, err = self.run_it("--mask", "-o", str(target))
                self.assertEqual(code, 0)
                self.assertNotIn("Add --mask", err)
                screens.append(target.read_text())
            for content in screens:
                for secret in fake_machine.SECRETS:
                    self.assertNotIn(secret.lower(), content.lower())
                self.assertIn("Samsung SSD 990 PRO 2TB", content)
                self.assertIn("00:00:0c:xx:xx:xx", content.replace("\\", ""))

    def test_export_with_secrets_warns(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("Add --mask", self.run_it("-o", str(Path(folder, "r.json")))[2])

    def test_selection(self):
        self.assertEqual({r["type"] for r in self.items("-t", "disk", "--type", "cpu").values()}, {"disk", "cpu"})
        self.assertEqual(run("list", "hardware", "-t", "printer")[0], 2)

    def test_compare_with_itself(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, options in (("a.json", ()), ("a.csv", ()), ("m.json", ("--mask",)), ("m.csv", ("--mask",))):
                export = str(Path(folder, name))
                self.run_it("-o", export, *options)
                code, out, _ = self.run_it("--compare", export)
                self.assertEqual((code, "No difference" in out), (0, True), (name, out))
                self.assertEqual("masked" in out, bool(options), name)

    def changed(self, folder):
        """An export of the invented computer, then the same computer with six changes."""
        export = str(Path(folder, "before.json"))
        self.run_it("-o", export)
        root = fake_machine.build(Path(folder, "machine"))
        fake_machine.change(root)
        return export, str(root)

    def test_compare_finds_each_change(self):
        with tempfile.TemporaryDirectory() as folder:
            export, root = self.changed(folder)
            code, out, _ = self.run_it("--compare", export, "--json", root=root)
            body = json.loads(out)
            self.assertEqual((code, {(r["status"], r["input"]) for r in body["results"]}), (1, {
                ("changed", "firmware"), ("replaced", "nvme0n1"), ("replaced", "enx00000caabbcc"),
                ("removed", "BAT0"), ("replaced", "0000:0b:00.0"), ("added", "1-7")}))
            disk = next(r for r in body["results"] if r["input"] == "nvme0n1")
            self.assertIn("S7FAKE0044 -> S7OTHER999", disk["fields"]["reason"])
            after = str(Path(folder, "after.json"))
            self.run_it("-o", after, root=root)
            with tempfile.TemporaryDirectory() as empty:   # two exports need no Linux machine
                two = json.loads(self.run_it("--compare", export, after, "--json", root=empty)[1])
            self.assertEqual(two["results"], body["results"])
            code, out, _ = self.run_it("--compare", export, "--type", "battery", root=root)
            self.assertIn("1 difference: 1 removed", out)

    def test_compare_hides_the_numbers_too(self):
        with tempfile.TemporaryDirectory() as folder:
            export, root = self.changed(folder)
            for form in ("text", "json", "csv", "md"):
                out = self.run_it("--compare", export, "--mask", "--format", form, root=root)[1]
                self.assertIn("different serial number", out)
                for secret in (*fake_machine.SECRETS, "S7OTHER999", "99:99:99", "USBNEW12345"):
                    self.assertNotIn(secret.lower(), out.lower(), form)

    def test_compare_with_an_older_list_of_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            export = str(Path(folder, "pci.csv"))
            codes = [f"pci:v0000{v}d0000{d}sv0000{v}sd00000001bc02sc00i00" for v, d in
                     (("1002", "7550"), ("144D", "A80C"), ("8086", "15F3"), ("1022", "14E0"))]
            run("-", "-o", export, stdin="\n".join(codes))
            code, out, _ = self.run_it("--compare", export)
            self.assertEqual((code, "No difference" in out, "list of codes" in out), (0, True, True), out)

    def test_compare_refuses_what_is_not_an_inventory(self):
        bad = {"a.json": "{", "b.json": "[]", "c.json": '{"tool": "other", "results": []}', "d.txt": "hello",
               "e.json": '{"tool": "hwdict", "results": [{"type": "ean"}]}', "f.json": '{"tool":"hwdict","results":[7]}',
               "g.csv": "input,type,code,\nx,y,z\n", "h.json": '{"a":' * 50000}
        with tempfile.TemporaryDirectory() as folder:
            for name, content in bad.items():
                Path(folder, name).write_text(content)
                code, out, err = self.run_it("--compare", str(Path(folder, name)))
                self.assertEqual((code, out), (2, ""), name)
                self.assertNotIn("Traceback", err)
            self.assertEqual(self.run_it("--compare", str(Path(folder, "missing.json")))[0], 2)

    def test_compare_cleans_the_text_of_an_export(self):
        row = {"input": "1-9", "type": "usb", "code": "1111:0001", "status": "found", "summary": "x\x1b[31m",
               "fields": {"serial": ["odd"], "size": "\x1b[2J"}}
        with tempfile.TemporaryDirectory() as folder:
            export = Path(folder, "evil.json")
            export.write_text(json.dumps({"tool": "hwdict", "results": [row], "options": 5, "version": {}}))
            self.assertNotIn("\x1b", self.run_it("--compare", str(export), "-t", "usb")[1])

    def test_not_linux(self):
        with tempfile.TemporaryDirectory() as empty:
            code, out, err = self.run_it(root=empty)
            self.assertEqual((code, out), (1, ""))
            self.assertIn("Linux only", err)

    def test_broken_files_never_crash(self):
        with tempfile.TemporaryDirectory() as folder:
            root = fake_machine.build(Path(folder, "m"))
            table = root / "sys/firmware/dmi/tables/DMI"
            whole = table.read_bytes()
            for cut in range(0, len(whole), 7):
                table.write_bytes(whole[:cut])
                self.assertEqual(self.run_it("-t", "memory", root=str(root))[0], 0)
            for path in [p for p in root.rglob("*") if p.is_file()]:
                path.write_bytes(b"\xff\x1b[31m\x00" * 40)
            code, out, _ = self.run_it(root=str(root))
            self.assertNotIn("\x1b", out)


if __name__ == "__main__":
    unittest.main()
