"""Command line: parse, run, choose the exit code."""
import argparse
import difflib
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, compare, hardware, output, sources
from .lookup import TYPES, identify
from .model import clean

MAX_CODES = 100_000
COMMANDS = ("list", "show", "run", "doctor")
MAIN_HELP = """\
hwdict: look up any hardware code, offline first.

Examples:
  hwdict 00:00:0C:12:34:56                 one code, every detail
  hwdict 046d:c52b 4006381333931           several codes, one line each
  hwdict "winbond 25Q128JVSQ 2423"         the lines engraved on a chip
  hwdict --input codes.txt -o report.csv   a whole file, exported
  hwdict list hardware --mask              this computer, without serial numbers
  hwdict list hardware --compare old.json  what changed since that export

Commands:
  hwdict CODE...           short for: hwdict show code CODE...
  hwdict list type         kinds of codes accepted, with an example of each
  hwdict list hardware     every component of this computer (Linux)
  hwdict show code CODE... identify one or more codes
  hwdict show status       registries installed, their date and origin
  hwdict run update        download the registries (the only command that uses the network)
  hwdict doctor            check the installation and give the fix for each problem

Options for codes:
  -i, --input FILE         read codes from a file, one per line (- for stdin)
  -t, --type TYPE          force the type: mac, usb, pci, chip or ean

Options for list hardware:
      --mask               hide serial numbers and MAC addresses, on screen and in exports
      --compare OLD [NEW]  differences between an export and this computer, or between two exports
                           (JSON or CSV)
  -t, --type KIND          only one kind (can be repeated): system, cpu, memory, disk, display,
                           network, battery, pci or usb

Exports, for codes and for list hardware:
      --json               same as --format json
      --format FORMAT      text, json, csv or md (default: text, or the extension of --output)
  -o, --output FILE        write to a file instead of the screen
      --force              replace an existing file

Options everywhere:
  -q, --quiet              errors only; the exit code tells the rest
  -v, --verbose            more detail on stderr
      --color WHEN         auto, always or never (default: auto)
      --version            name and version
  -h, --help               this help, also after a command

Exit codes: 0 every code identified or decoded, 1 at least one was not, 2 wrong usage, 130 interrupted.
With --compare: 0 no difference, 1 differences found, 2 the comparison could not be made.
"""


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def common(name, about, example):
    parser = Parser(prog=f"hwdict {name}", description=about, epilog=f"Example: {example}", allow_abbrev=False)
    parser.add_argument("-q", "--quiet", action="store_true", help="errors only")
    parser.add_argument("-v", "--verbose", action="store_true", help="more detail on stderr")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto", help="default: auto")
    return parser


def fail(message, paint=None):
    symbol = "✗" if (sys.stderr.encoding or "").lower().replace("-", "") == "utf8" else "[x]"
    print(f"{paint.state('invalid', symbol) if paint else symbol} {message}", file=sys.stderr)


def read_codes(names, path):
    codes = [clean(n) for n in names if n != "-"]
    if path or "-" in names:
        try:
            if path and path != "-":
                content = Path(path).read_text(encoding="utf-8-sig", errors="replace")
            else:
                content = sys.stdin.read()
        except OSError as error:
            raise Usage(f"cannot read {path}: {error.strerror}") from error
        codes += [clean(line) for line in content.splitlines()
                  if line.strip() and not line.lstrip().startswith("#")]
    codes = list(dict.fromkeys(c for c in codes if c))
    if len(codes) > MAX_CODES:
        raise Usage(f"{len(codes)} codes given, {MAX_CODES} at most")
    return codes


def add_exports(parser):
    parser.add_argument("--json", action="store_true", help="same as --format json")
    parser.add_argument("--format", choices=output.FORMATS, help="default: text")
    parser.add_argument("-o", "--output", metavar="FILE", help="write to a file")
    parser.add_argument("--force", action="store_true", help="replace an existing file")


def export_choice(args):
    """Return (format, file or None)."""
    if args.json and args.format not in (None, "json"):
        raise Usage(f"--json and --format {args.format} contradict each other")
    chosen = "json" if args.json else args.format
    target = Path(args.output) if args.output and args.output != "-" else None
    if target and not chosen:
        chosen = output.EXTENSIONS.get(target.suffix.lower())
        if not chosen:
            raise Usage(f"unknown extension {target.suffix or '(none)'}: use .txt, .json, .csv or .md, or add --format")
    return chosen or "text", target


def new_context(options, **more):
    return {"tool": "hwdict", "version": __version__,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "options": options, **more, "complete": True}


def show_code(argv):
    parser = common("show code", "Identify hardware codes.", "hwdict show code 046d:c52b --json")
    parser.add_argument("codes", nargs="*", metavar="CODE")
    parser.add_argument("-i", "--input", metavar="FILE", help="one code per line, - for stdin")
    parser.add_argument("-t", "--type", choices=tuple(TYPES), help="force the type")
    add_exports(parser)
    args = parser.parse_intermixed_args(argv)
    chosen, target = export_choice(args)
    codes = read_codes(args.codes, args.input)
    if not codes:
        raise Usage("no code given")
    # "hwdict show statu" or "hwdict docter": a word, not a code.
    if len(codes) == 1 and not args.input and codes[0].isalpha():
        near = difflib.get_close_matches(codes[0].lower(), COMMANDS + ("status", "update", "type", "hardware"), 1, 0.7)
        if near:
            full = {"status": "show status", "update": "run update", "type": "list type",
                    "hardware": "list hardware"}.get(near[0], near[0])
            raise Usage(f"unknown command {codes[0]!r}. Did you mean: hwdict {full}")

    library, results = sources.Library(), []
    for code in codes:
        results += identify(code, library, args.type)
    context = new_context({"type": args.type, "format": chosen}, codes=len(codes))
    if args.verbose:
        for key, registry in library._open.items():
            print(f"{key}: {registry.path if registry else 'not installed'}", file=sys.stderr)
    if target:
        content = output.render(chosen, results, context, output.Paint(sys.stderr, "never"))
        output.save(target, content, args.force, context if chosen == "csv" else None)
        if not args.quiet:
            print(f"{output.count_line(results)}\nWritten: {target} ({chosen}, {len(results)} items)", file=sys.stderr)
    elif not args.quiet:
        tty = sys.stdout.isatty()
        width = shutil.get_terminal_size().columns if tty else None
        sys.stdout.write(output.render(chosen, results, context, output.Paint(sys.stdout, args.color), width))
    words = [c for c in args.codes if c != "-"]
    if not args.quiet and 1 < len(words) <= 5 and any(r.type == "chip" for r in results) \
            and any(r.status == "unrecognised" for r in results):
        print(f'Several lines engraved on one chip? Keep them together: hwdict "{clean(" ".join(words))}"', file=sys.stderr)
    return output.exit_code(results)


def list_hardware(argv):
    parser = common("list hardware", "List every component of this computer. Linux only, nothing is changed.",
                    "hwdict list hardware --mask -o computer.json")
    parser.add_argument("--mask", action="store_true", help="hide serial numbers and MAC addresses, exports included")
    parser.add_argument("-t", "--type", action="append", choices=tuple(hardware.KINDS), metavar="KIND",
                        help="only this kind, can be repeated: " + ", ".join(hardware.KINDS))
    parser.add_argument("--compare", nargs="+", metavar=("OLD", "NEW"),
                        help="compare an export with this computer, or with a second export (JSON or CSV)")
    add_exports(parser)
    args = parser.parse_args(argv)
    chosen, target = export_choice(args)
    if args.compare:
        return compare_hardware(args, chosen, target)
    library = sources.Library()
    results = hardware.inventory(library, args.type)
    if args.mask:
        hardware.mask(results)
    context = new_context({"type": args.type, "format": chosen, "mask": args.mask})
    missing = [key for key in ("oui", "pci", "usb") if key in library._open and not library._open[key]]

    def render(paint, width=None):
        if chosen == "text":
            return output.hardware_text(results, hardware.KINDS, paint, width)
        if chosen == "md":
            return output.as_md(results, context, "Hardware inventory", f"{len(results)} items")
        return output.render(chosen, results, context, paint)

    if target:
        output.save(target, render(output.Paint(sys.stderr, "never")), args.force,
                    context if chosen == "csv" else None)
        if not args.quiet:
            print(f"Written: {target} ({chosen}, {len(results)} items)", file=sys.stderr)
    elif not args.quiet:
        width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
        sys.stdout.write(render(output.Paint(sys.stdout, args.color), width))
    if not args.quiet:
        if not args.mask and hardware.has_secrets(results) and (target or not sys.stdout.isatty()):
            print("This report holds serial numbers or MAC addresses. Add --mask before sharing it.", file=sys.stderr)
        if missing:
            print(f"Names are missing: registry not installed ({', '.join(missing)}). Run: hwdict run update",
                  file=sys.stderr)
    return 0 if results else 1


def compare_hardware(args, chosen, target):
    if len(args.compare) > 2:
        raise Usage("--compare takes one or two exports")
    try:
        sides = [compare.load(name) for name in args.compare]
        if len(sides) == 1:
            kinds = [k for k in hardware.KINDS if k in sides[0].kinds]
            now = hardware.inventory(sources.Library(), args.type or kinds)
            sides.append(compare.Inventory(now, set(args.type or kinds), "this computer", version=__version__))
        elif args.type:
            for side in sides:
                side.kinds &= set(args.type)
    except (compare.BadExport, hardware.NotLinux) as error:
        raise Usage(str(error)) from error   # code 2: nothing was compared
    if args.type:
        sides[0].kinds &= set(args.type)
    if not sides[0].kinds & sides[1].kinds:
        raise Usage("nothing to compare: the two sides have no kind of component in common")
    differences, unchanged, remarks = compare.compare(*sides, mask=args.mask)
    context = new_context({"type": args.type, "format": chosen, "mask": args.mask},
                          compared=[{"file": s.label, "generated_at": s.made, "version": s.version} for s in sides],
                          unchanged=unchanged, remarks=remarks)
    total = compare.counts(differences, unchanged)
    when = [s.label + (f" ({s.made[:16].replace('T', ' ')})" if s.made else "") for s in sides]

    def render(paint, width=None):
        if chosen == "text":
            return output.compare_text(differences, hardware.KINDS, f"From {when[0]} to {when[1]}", remarks, total,
                                       paint, width)
        if chosen == "md":
            return output.as_md(differences, context, "Hardware comparison", total)
        return output.render(chosen, differences, context, paint)

    if target:
        output.save(target, render(output.Paint(sys.stderr, "never")), args.force,
                    context if chosen == "csv" else None)
        if not args.quiet:
            print(f"{total}\nWritten: {target} ({chosen}, {len(differences)} items)", file=sys.stderr)
    elif not args.quiet:
        width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
        sys.stdout.write(render(output.Paint(sys.stdout, args.color), width))
    return 1 if differences else 0


def list_type(argv):
    args = common("list type", "List the kinds of codes accepted.", "hwdict list type").parse_args(argv)
    paint = output.Paint(sys.stdout, args.color)
    if not args.quiet:
        for key, (title, example, gives) in TYPES.items():
            print(f"  {paint.bold(f'{key:<4}')} {title:<40} {example:<18} {paint.dim(gives)}")
    return 0


def status_rows():
    for key, source in sources.SOURCES.items():
        path = sources.locate(key)
        if not path:
            yield key, source, None, "not installed"
            continue
        try:
            registry = sources.Registry(path)
        except sources.SourceError as error:
            yield key, source, None, str(error)
            continue
        broken = len(registry) < source.minimum
        yield key, source, registry, "too few entries: broken file" if broken else ""


def show_status(argv):
    args = common("show status", "Show the installed registries.", "hwdict show status").parse_args(argv)
    paint, missing = output.Paint(sys.stdout, args.color), 0
    if args.quiet:
        return 0
    for key, source, registry, problem in status_rows():
        if registry:
            state = "partial" if problem else "found"
            print(f"  {paint.state(state)} {key:<5}  {source.title:<28}  {len(registry):>6} entries  "
                  f"{registry.date} ({registry.date_kind})  {paint.dim(str(registry.path))}")
        else:
            missing += 1
            print(f"  {paint.state('not_checked')} {key:<5}  {source.title:<28}  {problem}")
    origin = "HWDICT_DATA_DIR" if os.environ.get("HWDICT_DATA_DIR") else "default"
    print(f"\nDownloads go to {sources.cache_dir()} ({origin}). EAN needs no registry.")
    if missing:
        print("Missing registries: run hwdict run update")
    return 0


def doctor(argv):
    args = common("doctor", "Check the installation. Exit code 1 if there is a problem.", "hwdict doctor").parse_args(argv)
    paint, bad = output.Paint(sys.stdout, args.color), 0
    for key, source, registry, problem in status_rows():
        bad += bool(problem)
        if args.quiet:
            continue
        if problem:
            print(f"  {paint.state('partial')} {key:<5}  {problem}\n           Fix: hwdict run update")
        else:
            print(f"  {paint.state('found')} {key:<5}  {len(registry)} entries, {registry.date}")
    if not args.quiet:
        print(f"\n{len(sources.SOURCES)} checks: {len(sources.SOURCES) - bad} ok, {bad} to fix")
    return 1 if bad else 0


def run_update(argv):
    parser = common("run update", "Download the registries from the IEEE and from the hwdata project.",
                    "hwdict run update --dry-run")
    parser.add_argument("-n", "--dry-run", action="store_true", help="show what would be downloaded")
    parser.add_argument("--timeout", type=float, default=30, metavar="S", help="seconds per request (default: 30)")
    args = parser.parse_args(argv)
    if not args.timeout > 0:
        raise Usage("--timeout must be above zero")
    paint = output.Paint(sys.stderr, args.color)
    progress, total = output.Progress(paint, args.quiet), len(sources.SOURCES)
    folder = sources.cache_dir()
    if args.dry_run:
        print(f"Would download {total} registries to {folder}:")
        for source in sources.SOURCES.values():
            print(f"  {source.key:<5}  {source.urls[0][1]}")
            for _, url in source.urls[1:]:
                print(f"         or, if that fails, {url}")
        return 0
    progress.line(f"Update of {total} registries to {folder}\n")
    done, failed = 0, []
    for number, source in enumerate(sources.SOURCES.values(), 1):
        label = f"{number}/{total} {source.title:<28}"
        progress.begin(label)
        try:
            path, entries, url = sources.update(
                source, args.timeout, progress.bytes, lambda text: progress.line(f"    {source.key}: {text}"))
        except sources.SourceError as error:
            failed.append(source.key)
            kept = sources.locate(source.key)
            progress.line(f"  {paint.state('invalid')} {label}  {error}"
                          + (f"\n         Kept: {kept}" if kept else ""))
            continue
        done += 1
        fallback = "" if url == source.urls[0][1] else "  (fallback source)"
        progress.line(f"  {paint.state('found')} {label}  {entries:>6} entries  {url.split('/')[2]}{fallback}")
        if args.verbose:
            progress.line(f"         {url} -> {path}")
    progress.line(f"\n{total} registries: {done} updated, {len(failed)} failed")
    if failed:
        progress.line("Existing files were kept. Try again later, or check your connection.")
    return 1 if failed else 0


def dispatch(argv):
    if not argv:
        print("hwdict: look up any hardware code, offline first.\n\n"
              "  hwdict 00:00:0C:12:34:56\n  hwdict --help", file=sys.stderr)
        return 2
    if argv[0] in ("-h", "--help"):
        print(MAIN_HELP, end="")
        return 0
    if argv[0] == "--version":
        print(f"hwdict {__version__}")
        return 0
    verb = argv[0]
    if verb == "doctor":
        return doctor(argv[1:])
    if verb in ("list", "show", "run"):
        table = {"list": {"type": list_type, "hardware": list_hardware}, "show": {"code": show_code, "status": show_status},
                 "run": {"update": run_update}}[verb]
        name = argv[1] if len(argv) > 1 else ""
        if name in table:
            return table[name](argv[2:])
        if name in ("-h", "--help"):
            print(MAIN_HELP, end="")
            return 0
        raise Usage((f"unknown command '{verb} {clean(name)}'" if name else f"'{verb}' needs an object")
                    + ". Use: " + ", ".join(f"hwdict {verb} {n}" for n in table))
    return show_code(argv)


def main(argv=None):
    try:
        code = dispatch(list(sys.argv[1:] if argv is None else argv))
        sys.stdout.flush()
        return code
    except Usage as error:
        fail(f"{error}\n  Help: hwdict --help")
        return 2
    except (sources.SourceError, hardware.NotLinux) as error:
        fail(str(error))
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. No half-written file was left behind.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
