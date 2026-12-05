"""Which keys to press to type a character, per keyboard layout.

Text macros send key codes, and the desktop turns them into characters using the user's
layout, so we must know that layout. Supported: US and Turkish Q.
"""

from __future__ import annotations

from evdev import ecodes as e

# char -> (key code, shift, altgr)
Stroke = tuple[int, bool, bool]

_LETTERS = {chr(c): getattr(e, f"KEY_{chr(c).upper()}") for c in range(ord("a"), ord("z") + 1)}
_DIGITS = {str(d): getattr(e, f"KEY_{d}") for d in range(10)}


def _us() -> dict[str, Stroke]:
    m: dict[str, Stroke] = {}
    for ch, code in _LETTERS.items():
        m[ch] = (code, False, False)
        m[ch.upper()] = (code, True, False)
    for ch, code in _DIGITS.items():
        m[ch] = (code, False, False)
    for ch, code in zip(")!@#$%^&*(", "0123456789", strict=True):
        m[ch] = (_DIGITS[code], True, False)
    plain = {" ": e.KEY_SPACE, "-": e.KEY_MINUS, "=": e.KEY_EQUAL, "[": e.KEY_LEFTBRACE,
             "]": e.KEY_RIGHTBRACE, "\\": e.KEY_BACKSLASH, ";": e.KEY_SEMICOLON,
             "'": e.KEY_APOSTROPHE, ",": e.KEY_COMMA, ".": e.KEY_DOT, "/": e.KEY_SLASH,
             "`": e.KEY_GRAVE, "\n": e.KEY_ENTER, "\t": e.KEY_TAB}  # fmt: skip
    shifted = {"_": e.KEY_MINUS, "+": e.KEY_EQUAL, "{": e.KEY_LEFTBRACE, "}": e.KEY_RIGHTBRACE,
               "|": e.KEY_BACKSLASH, ":": e.KEY_SEMICOLON, '"': e.KEY_APOSTROPHE,
               "<": e.KEY_COMMA, ">": e.KEY_DOT, "?": e.KEY_SLASH, "~": e.KEY_GRAVE}  # fmt: skip
    m.update({ch: (code, False, False) for ch, code in plain.items()})
    m.update({ch: (code, True, False) for ch, code in shifted.items()})
    return m


def _tr_q() -> dict[str, Stroke]:
    m: dict[str, Stroke] = {}
    for ch, code in _LETTERS.items():
        m[ch] = (code, False, False)
        m[ch.upper()] = (code, True, False)
    # Turkish Q moves a few letters: the I key types dotless ı, and i lives on its own key.
    m["ı"] = (e.KEY_I, False, False)
    m["I"] = (e.KEY_I, True, False)
    m["i"] = (e.KEY_APOSTROPHE, False, False)
    m["İ"] = (e.KEY_APOSTROPHE, True, False)
    for ch, code, upper in (("ğ", e.KEY_LEFTBRACE, "Ğ"), ("ü", e.KEY_RIGHTBRACE, "Ü"),
                            ("ş", e.KEY_SEMICOLON, "Ş"), ("ö", e.KEY_COMMA, "Ö"),
                            ("ç", e.KEY_DOT, "Ç")):  # fmt: skip
        m[ch] = (code, False, False)
        m[upper] = (code, True, False)
    for ch, code in _DIGITS.items():
        m[ch] = (code, False, False)
    for ch, digit in zip("=!'^+%&/()", "0123456789", strict=True):
        m[ch] = (_DIGITS[digit], True, False)
    plain = {" ": e.KEY_SPACE, ".": e.KEY_SLASH, ",": e.KEY_BACKSLASH, "*": e.KEY_MINUS,
             "-": e.KEY_EQUAL, '"': e.KEY_GRAVE, "<": e.KEY_102ND, "\n": e.KEY_ENTER,
             "\t": e.KEY_TAB}  # fmt: skip
    shifted = {":": e.KEY_SLASH, ";": e.KEY_BACKSLASH, "?": e.KEY_MINUS, "_": e.KEY_EQUAL,
               ">": e.KEY_102ND}  # fmt: skip
    altgr = {"@": e.KEY_Q, "#": e.KEY_3, "$": e.KEY_4, "{": e.KEY_7, "[": e.KEY_8,
             "]": e.KEY_9, "}": e.KEY_0, "\\": e.KEY_MINUS, "|": e.KEY_102ND,
             "€": e.KEY_E}  # fmt: skip
    m.update({ch: (code, False, False) for ch, code in plain.items()})
    m.update({ch: (code, True, False) for ch, code in shifted.items()})
    m.update({ch: (code, False, True) for ch, code in altgr.items()})
    return m


LAYOUTS: dict[str, dict[str, Stroke]] = {"us": _us(), "tr": _tr_q()}
LAYOUT_NAMES = {"us": "English (US)", "tr": "Turkish Q"}


def untypeable(text: str, layout: str) -> list[str]:
    """Characters in ``text`` this layout can't type (shown to the user as an error)."""
    table = LAYOUTS.get(layout, {})
    return sorted({ch for ch in text if ch not in table})
