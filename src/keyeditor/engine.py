"""The remapper: turns one physical key event into the events to send instead.

Pure logic with no devices, so it is fully testable. The daemon feeds it events from the real
keyboard and writes what it returns to a virtual keyboard.

Output items:
- ``("key", code, value)``: send a key event (value 1 press, 0 release, 2 repeat)
- ``("sleep", ms)``: wait before the next item (macros, and a tiny gap while typing text)
"""

from __future__ import annotations

from typing import cast

from evdev import ecodes as e

from keyeditor.keys import PANIC_KEYS, key_code, parse_combo
from keyeditor.layouts import LAYOUTS
from keyeditor.models import Config, Step

Out = tuple
TYPE_GAP_MS = 3  # some apps drop characters typed with no gap at all


def _tap(codes: list[int]) -> list[Out]:
    return [("key", c, 1) for c in codes] + [("key", c, 0) for c in reversed(codes)]


def _type(text: str, layout: dict) -> list[Out]:
    out: list[Out] = []
    for ch in text:
        code, shift, altgr = layout[ch]
        mods = ([e.KEY_LEFTSHIFT] if shift else []) + ([e.KEY_RIGHTALT] if altgr else [])
        out += _tap([*mods, code])
        out.append(("sleep", TYPE_GAP_MS))
    return out


class Remapper:
    def __init__(self, config: Config) -> None:
        self.layout = LAYOUTS.get(config.layout, LAYOUTS["us"])
        self.table: dict[int, tuple[str, object]] = {}
        if config.enabled:
            for m in config.mappings:
                src = key_code(m.key)
                if m.action == "key":
                    self.table[src] = ("key", parse_combo(m.value))
                elif m.action == "text":
                    self.table[src] = ("text", m.value)
                elif m.action == "macro":
                    self.table[src] = ("macro", m.steps)
                elif m.action == "disable":
                    self.table[src] = ("disable", None)
        self.down: set[int] = set()  # physical keys currently held

    @property
    def active(self) -> bool:
        return bool(self.table)

    def panic(self) -> bool:
        """True while Backspace + Esc + Enter are all held: release everything."""
        return self.down >= PANIC_KEYS

    def handle(self, code: int, value: int) -> list[Out]:
        if value == 1:
            self.down.add(code)
        elif value == 0:
            self.down.discard(code)

        rule = self.table.get(code)
        if rule is None:
            return [("key", code, value)]
        kind, arg = rule
        if kind == "disable":
            return []
        if kind == "key":
            codes = cast(list[int], arg)
            if value == 1:
                return [("key", c, 1) for c in codes]
            if value == 0:
                return [("key", c, 0) for c in reversed(codes)]
            return [("key", codes[-1], 2)]  # held: repeat the main key
        if value != 1:
            return []  # text and macros run once, on press
        if kind == "text":
            return _type(cast(str, arg), self.layout)
        out: list[Out] = []
        for step in cast("tuple[Step, ...]", arg):
            if step.kind == "delay":
                out.append(("sleep", int(step.value)))
            elif step.kind == "text":
                out += _type(str(step.value), self.layout)
            else:
                out += _tap(parse_combo(str(step.value)))
        return out
