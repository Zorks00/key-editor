"""Key names people can type ("Caps Lock", "Ctrl+Shift+T", "F13") <-> Linux key codes.

Codes come from evdev's ``ecodes`` (the kernel's input-event-codes.h).
"""

from __future__ import annotations

from evdev import ecodes

ALIASES = {
    "CTRL": "LEFTCTRL",
    "CONTROL": "LEFTCTRL",
    "LCTRL": "LEFTCTRL",
    "RCTRL": "RIGHTCTRL",
    "SHIFT": "LEFTSHIFT",
    "LSHIFT": "LEFTSHIFT",
    "RSHIFT": "RIGHTSHIFT",
    "ALT": "LEFTALT",
    "LALT": "LEFTALT",
    "ALTGR": "RIGHTALT",
    "RALT": "RIGHTALT",
    "SUPER": "LEFTMETA",
    "META": "LEFTMETA",
    "WIN": "LEFTMETA",
    "WINDOWS": "LEFTMETA",
    "CMD": "LEFTMETA",
    "ESCAPE": "ESC",
    "RETURN": "ENTER",
    "CAPS": "CAPSLOCK",
    "CAPS_LOCK": "CAPSLOCK",
    "DEL": "DELETE",
    "INS": "INSERT",
    "PGUP": "PAGEUP",
    "PAGE_UP": "PAGEUP",
    "PGDN": "PAGEDOWN",
    "PAGE_DOWN": "PAGEDOWN",
    "PRINTSCREEN": "SYSRQ",
    "PRINT": "SYSRQ",
    "PRTSC": "SYSRQ",
    "MENU": "COMPOSE",
    "BACK": "BACKSPACE",
    "SPACEBAR": "SPACE",
    "VOLUMEUP": "VOLUMEUP",
    "VOLUME_UP": "VOLUMEUP",
    "VOLUME_DOWN": "VOLUMEDOWN",
    "PLAY": "PLAYPAUSE",
    "PLAY_PAUSE": "PLAYPAUSE",
    "NEXT": "NEXTSONG",
    "PREVIOUS": "PREVIOUSSONG",
    "PREV": "PREVIOUSSONG",
}

MODIFIERS = {
    ecodes.KEY_LEFTCTRL,
    ecodes.KEY_RIGHTCTRL,
    ecodes.KEY_LEFTSHIFT,
    ecodes.KEY_RIGHTSHIFT,
    ecodes.KEY_LEFTALT,
    ecodes.KEY_RIGHTALT,
    ecodes.KEY_LEFTMETA,
    ecodes.KEY_RIGHTMETA,
}

# Pressing these three together releases every keyboard (a way out if a mapping goes wrong).
PANIC_KEYS = frozenset({ecodes.KEY_BACKSPACE, ecodes.KEY_ESC, ecodes.KEY_ENTER})


class KeyError_(ValueError):
    """A key name we don't recognise. The message is safe to show to users."""


def key_code(name: str) -> int:
    """'a', 'Caps Lock', 'KEY_F13', 'ctrl' -> evdev key code."""
    raw = name.strip()
    if not raw:
        raise KeyError_("empty key name")
    norm = raw.upper().replace(" ", "_").replace("-", "_")
    if norm.startswith("KEY_"):
        norm = norm[4:]
    for candidate in (norm, norm.replace("_", "")):
        candidate = ALIASES.get(candidate, candidate)
        code = ecodes.ecodes.get(f"KEY_{candidate}")
        if isinstance(code, int):
            return code
    raise KeyError_(f"unknown key '{name}'")


def key_name(code: int) -> str:
    """evdev key code -> the canonical name stored in the config ('CAPSLOCK', 'F13')."""
    names = ecodes.KEY.get(code)
    if names is None:
        return f"KEY_{code}"
    if not isinstance(names, str):
        # Several names share this code (a tuple, or a list in older evdev). Skip range
        # markers like KEY_MIN_INTERESTING, which shares its code with KEY_MUTE.
        real = [n for n in names if not n.startswith(("KEY_MIN_", "KEY_MAX_"))]
        names = (real or list(names))[0]
    return names.removeprefix("KEY_")


def key_label(code: int) -> str:
    """A friendlier label for the UI: 'Caps Lock', 'Left Ctrl', 'F13'."""
    name = key_name(code)
    special = {
        "CAPSLOCK": "Caps Lock",
        "LEFTCTRL": "Left Ctrl",
        "RIGHTCTRL": "Right Ctrl",
        "LEFTSHIFT": "Left Shift",
        "RIGHTSHIFT": "Right Shift",
        "LEFTALT": "Left Alt",
        "RIGHTALT": "AltGr",
        "LEFTMETA": "Super",
        "RIGHTMETA": "Right Super",
        "SYSRQ": "Print Screen",
        "COMPOSE": "Menu",
        "PAGEUP": "Page Up",
        "PAGEDOWN": "Page Down",
        "BACKSPACE": "Backspace",
        "PLAYPAUSE": "Play/Pause",
        "NEXTSONG": "Next track",
        "PREVIOUSSONG": "Previous track",
        "VOLUMEUP": "Volume up",
        "VOLUMEDOWN": "Volume down",
        "MUTE": "Mute",
    }
    if name in special:
        return special[name]
    return name if len(name) <= 3 else name.replace("_", " ").title()


def parse_combo(text: str) -> list[int]:
    """'Ctrl+Shift+T' -> [LEFTCTRL, LEFTSHIFT, T]. Modifiers first, one main key last."""
    parts = [p for p in text.replace(" + ", "+").split("+") if p.strip()]
    if not parts:
        raise KeyError_("empty shortcut")
    codes = [key_code(p) for p in parts]
    if len(set(codes)) != len(codes):
        raise KeyError_(f"'{text}' repeats a key")
    return codes


def combo_text(codes: list[int]) -> str:
    return "+".join(key_label(c) for c in codes)
