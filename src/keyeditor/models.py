"""Key Editor settings: which key does what, validation, and the TOML file."""

from __future__ import annotations

import json
import os
import re
import tempfile
import tomllib
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from keyeditor.keys import PANIC_KEYS, KeyError_, key_code, key_name, parse_combo
from keyeditor.layouts import LAYOUTS, untypeable

ACTIONS = ("key", "text", "macro", "disable")
MAX_STEPS = 50
MAX_DELAY_MS = 10_000
CONFIG_PATH = Path("/etc/key-editor/config.toml")


class ConfigError(ValueError):
    """Wrong settings. The message is safe to show to users."""


@dataclass(frozen=True)
class Step:
    """One macro step: press a shortcut, type text, or wait."""

    kind: str  # "keys" | "text" | "delay"
    value: str | int


@dataclass(frozen=True)
class KeyMapping:
    key: str  # canonical key name, e.g. "F13", "CAPSLOCK"
    action: str  # "key" | "text" | "macro" | "disable"
    value: str = ""  # shortcut for "key", text for "text"
    steps: tuple[Step, ...] = ()  # for "macro"

    def describe(self) -> str:
        if self.action == "key":
            return f"becomes {self.value}"
        if self.action == "text":
            return f'types "{self.value}"'
        if self.action == "disable":
            return "does nothing"
        return f"runs a macro ({len(self.steps)} steps)"


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    layout: str = "us"
    keyboards: tuple[str, ...] = ()  # device names; empty = every keyboard
    mappings: tuple[KeyMapping, ...] = field(default_factory=tuple)

    def with_mapping(self, m: KeyMapping) -> Config:
        rest = tuple(x for x in self.mappings if x.key != m.key)
        return replace(self, mappings=(*rest, m))

    def without(self, key: str) -> Config:
        return replace(self, mappings=tuple(x for x in self.mappings if x.key != key))


# --------------------------------------------------------------------------- macro text


def parse_macro(text: str) -> tuple[Step, ...]:
    """'Ctrl+C, wait 200, type hello, Enter' -> steps."""
    steps = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        low = part.lower()
        if m := re.fullmatch(r"wait\s+(\d+)\s*(ms)?", low):
            steps.append(Step("delay", int(m.group(1))))
        elif low.startswith("type "):
            steps.append(Step("text", part[5:]))
        else:
            steps.append(Step("keys", part))
    return tuple(steps)


def macro_text(steps: tuple[Step, ...]) -> str:
    out = []
    for s in steps:
        out.append(
            f"wait {s.value}" if s.kind == "delay" else f"type {s.value}" if s.kind == "text"
            else str(s.value)
        )  # fmt: skip
    return ", ".join(out)


# --------------------------------------------------------------------------- validation


def validate(config: Config) -> list[str]:
    """Errors that would make the mapping not work; empty list = fine."""
    errors: list[str] = []
    if config.layout not in LAYOUTS:
        errors.append(f"unknown keyboard layout '{config.layout}'")
    seen: set[int] = set()
    for m in config.mappings:
        try:
            src = key_code(m.key)
        except KeyError_ as e:
            errors.append(str(e))
            continue
        label = m.key
        if src in seen:
            errors.append(f"{label} is set twice")
        seen.add(src)
        if src in PANIC_KEYS:
            errors.append(
                f"{label} can't be changed: Backspace + Esc + Enter is the emergency way out"
            )
        if m.action not in ACTIONS:
            errors.append(f"{label}: unknown action '{m.action}'")
        elif m.action == "key":
            try:
                target = parse_combo(m.value)
            except KeyError_ as e:
                errors.append(f"{label}: {e}")
                continue
            if target == [src]:
                errors.append(f"{label} is mapped to itself")
        elif m.action == "text":
            if not m.value:
                errors.append(f"{label}: the text is empty")
            if bad := untypeable(m.value, config.layout):
                errors.append(f"{label}: can't type {' '.join(bad)} with this keyboard layout")
        elif m.action == "macro":
            if not m.steps:
                errors.append(f"{label}: the macro has no steps")
            if len(m.steps) > MAX_STEPS:
                errors.append(f"{label}: a macro can have at most {MAX_STEPS} steps")
            for s in m.steps:
                if s.kind == "delay":
                    if not isinstance(s.value, int) or not 0 <= s.value <= MAX_DELAY_MS:
                        errors.append(f"{label}: wait must be 0–{MAX_DELAY_MS} ms")
                elif s.kind == "text":
                    if bad := untypeable(str(s.value), config.layout):
                        errors.append(f"{label}: can't type {' '.join(bad)} with this layout")
                elif s.kind == "keys":
                    try:
                        parse_combo(str(s.value))
                    except KeyError_ as e:
                        errors.append(f"{label}: {e}")
                else:
                    errors.append(f"{label}: unknown macro step '{s.kind}'")
    return errors


# --------------------------------------------------------------------------- dict / TOML


def to_dict(c: Config) -> dict[str, Any]:
    maps = []
    for m in c.mappings:
        d: dict[str, Any] = {"key": m.key, "action": m.action}
        if m.value:
            d["value"] = m.value
        if m.steps:
            d["steps"] = [{"kind": s.kind, "value": s.value} for s in m.steps]
        maps.append(d)
    out: dict[str, Any] = {"enabled": c.enabled, "layout": c.layout,
                           "keyboards": list(c.keyboards)}  # fmt: skip
    if maps:
        out["mappings"] = maps
    return out


def from_dict(data: MappingABC[str, Any]) -> Config:
    try:
        maps = []
        for d in data.get("mappings", []):
            key = key_name(key_code(str(d["key"])))
            steps = tuple(Step(str(s["kind"]), s["value"]) for s in d.get("steps", []))
            maps.append(KeyMapping(key, str(d["action"]), str(d.get("value", "")), steps))
        return Config(
            enabled=bool(data.get("enabled", True)),
            layout=str(data.get("layout", "us")),
            keyboards=tuple(str(k) for k in data.get("keyboards", [])),
            mappings=tuple(maps),
        )
    except (KeyError, TypeError, KeyError_) as e:
        raise ConfigError(f"settings are malformed: {e}") from e


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(type(v).__name__)


def dumps(c: Config) -> str:
    d = to_dict(c)
    lines = ["# Key Editor settings. Managed by keyeditd; edit with keyedit or the app.", ""]
    for k in ("enabled", "layout", "keyboards"):
        lines.append(f"{k} = {_toml_value(d[k])}")
    for m in d.get("mappings", []):
        lines += ["", "[[mappings]]"]
        lines += [f"{k} = {_toml_value(v)}" for k, v in m.items()]
    return "\n".join(lines) + "\n"


def load(path: Path = CONFIG_PATH) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"can't read {path}: {e}") from e
    return from_dict(data)


def save(c: Config, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(dumps(c))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
