"""``keyedit``: change keys and macros from the terminal."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from keyeditor import __version__
from keyeditor.keys import KeyError_, key_code, key_label, key_name
from keyeditor.layouts import LAYOUT_NAMES
from keyeditor.models import from_dict, macro_text, parse_macro, validate

client_factory = None  # tests replace this

EXAMPLES = """examples:
  keyedit                                  status and your keys
  keyedit capture                          press a key to see its name
  keyedit set "Caps Lock" Esc              Caps Lock becomes Esc
  keyedit set F13 Ctrl+Shift+T             F13 runs a shortcut
  keyedit text F14 "Thanks, talk soon!"     F14 types text
  keyedit macro F15 "Ctrl+C, wait 100, Ctrl+V"
  keyedit block Insert                     Insert does nothing
  keyedit remove F13                       back to normal
  keyedit off / keyedit on                 pause or resume everything
  keyedit layout tr                        text macros use Turkish Q

Stuck? Press Backspace + Esc + Enter together to release every keyboard.
"""


class CliError(Exception):
    pass


def _client():
    if client_factory is not None:
        return client_factory()
    from keyeditor.client import Client

    return Client()


def _canonical(name: str) -> str:
    try:
        return key_name(key_code(name))
    except KeyError_ as e:
        raise CliError(str(e)) from e


def _save(client, data: dict[str, Any]) -> None:
    errors = validate(from_dict(data))
    if errors:
        raise CliError("; ".join(errors))
    client.set_config(data)


def _upsert(client, mapping: dict[str, Any]) -> None:
    data = client.config()
    maps = [m for m in data.get("mappings", []) if m["key"] != mapping["key"]]
    data["mappings"] = [*maps, mapping]
    _save(client, data)


def cmd_status(args) -> int:
    c = _client()
    st, cfg = c.state(), from_dict(c.config())
    on = "on" if st["enabled"] else "paused"
    if st.get("panicked"):
        on = "released (emergency keys pressed); run: keyedit on"
    print(f"Key Editor: {on}, typing layout {LAYOUT_NAMES.get(st['layout'], st['layout'])}")
    grabbed = [k["name"] for k in st["keyboards"] if k["grabbed"]]
    print(f"Keyboards in use: {', '.join(grabbed) if grabbed else 'none'}")
    if not cfg.mappings:
        print('\nNo keys changed yet. Try: keyedit set "Caps Lock" Esc')
    else:
        print()
        for m in cfg.mappings:
            print(f"  {key_label(key_code(m.key)):<14} {m.describe()}")
    return 0


def cmd_set(args) -> int:
    _upsert(_client(), {"key": _canonical(args.key), "action": "key", "value": args.target})
    print(f"{args.key} now becomes {args.target}.")
    return 0


def cmd_text(args) -> int:
    _upsert(_client(), {"key": _canonical(args.key), "action": "text", "value": args.text})
    print(f"{args.key} now types the text.")
    return 0


def cmd_macro(args) -> int:
    steps = parse_macro(args.steps)
    _upsert(
        _client(),
        {"key": _canonical(args.key), "action": "macro",
         "steps": [{"kind": s.kind, "value": s.value} for s in steps]},
    )  # fmt: skip
    print(f"{args.key} now runs: {macro_text(steps)}")
    return 0


def cmd_block(args) -> int:
    _upsert(_client(), {"key": _canonical(args.key), "action": "disable"})
    print(f"{args.key} now does nothing.")
    return 0


def cmd_remove(args) -> int:
    c = _client()
    data = c.config()
    key = _canonical(args.key)
    before = len(data.get("mappings", []))
    data["mappings"] = [m for m in data.get("mappings", []) if m["key"] != key]
    if len(data["mappings"]) == before:
        raise CliError(f"{args.key} isn't changed")
    _save(c, data)
    print(f"{args.key} is back to normal.")
    return 0


def cmd_enable(args, on: bool) -> int:
    _client().set_enabled(on)
    print("Key Editor is on." if on else "Key Editor is paused; keys work normally.")
    return 0


def cmd_layout(args) -> int:
    c = _client()
    data = c.config()
    data["layout"] = args.layout
    _save(c, data)
    print(f"Text macros now type for {LAYOUT_NAMES[args.layout]}.")
    return 0


def cmd_capture(args) -> int:
    print("Press a key (10 seconds)...", flush=True)
    name = _client().capture(10)
    if not name:
        raise CliError("no key pressed")
    print(f"{key_label(key_code(name))}  (use it as: {name})")
    return 0


def cmd_keyboards(args) -> int:
    c = _client()
    if args.only or args.all:
        data = c.config()
        data["keyboards"] = [] if args.all else args.only
        _save(c, data)
    for k in c.state()["keyboards"]:
        mark = "*" if k["selected"] else " "
        print(f"{mark} {k['name']}{'  (in use)' if k['grabbed'] else ''}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="keyedit",
        description="Key Editor: turn unused keys into other keys, shortcuts, text or macros.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.set_defaults(func=cmd_status)
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    s = sub.add_parser("status", help="what's changed")
    s.set_defaults(func=cmd_status)
    s = sub.add_parser("set", help="make a key act as another key or shortcut")
    s.add_argument("key")
    s.add_argument("target", help="e.g. Esc or Ctrl+Shift+T")
    s.set_defaults(func=cmd_set)
    s = sub.add_parser("text", help="make a key type text")
    s.add_argument("key")
    s.add_argument("text")
    s.set_defaults(func=cmd_text)
    s = sub.add_parser("macro", help="make a key run several steps")
    s.add_argument("key")
    s.add_argument("steps", help='e.g. "Ctrl+C, wait 100, type hello, Enter"')
    s.set_defaults(func=cmd_macro)
    s = sub.add_parser("block", help="make a key do nothing")
    s.add_argument("key")
    s.set_defaults(func=cmd_block)
    s = sub.add_parser("remove", help="put a key back to normal")
    s.add_argument("key")
    s.set_defaults(func=cmd_remove)
    sub.add_parser("on", help="resume").set_defaults(func=lambda a: cmd_enable(a, True))
    sub.add_parser("off", help="pause everything").set_defaults(func=lambda a: cmd_enable(a, False))
    s = sub.add_parser("layout", help="keyboard layout used when typing text")
    s.add_argument("layout", choices=sorted(LAYOUT_NAMES))
    s.set_defaults(func=cmd_layout)
    sub.add_parser("capture", help="press a key to see its name").set_defaults(func=cmd_capture)
    s = sub.add_parser("keyboards", help="list keyboards or choose which ones to change")
    s.add_argument("--only", nargs="+", metavar="NAME")
    s.add_argument("--all", action="store_true")
    s.set_defaults(func=cmd_keyboards)
    s = sub.add_parser("update", help="check GitHub for a new version and install it")
    s.add_argument("--check", action="store_true", help="only report, don't install")
    s.set_defaults(func=cmd_update)
    return p


def cmd_update(args) -> int:
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path

    from keyeditor import updates

    print("Checking GitHub for a new version of Key Editor...")
    new = updates.check()
    if new is None:
        print(f"Key Editor {__version__} is up to date.")
        return 0
    print(f"Key Editor {__version__} -> {new.version}")
    if args.check:
        print("Install with: keyedit update")
        return 0
    work = Path(tempfile.mkdtemp(prefix="key-editor-"))
    try:
        print("Downloading and checking its fingerprint...")
        archive = updates.download(new, work)
        print("Installing (you'll be asked for your password)...")
        code = subprocess.run(updates.install_command(archive, new), check=False).returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if code == 0:
        print(f"Key Editor {new.version} is installed.")
    return code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from keyeditor.client import ServiceError
    from keyeditor.updates import UpdateError

    try:
        return args.func(args)
    except (CliError, ServiceError, UpdateError) as e:
        print(f"keyedit: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
