from __future__ import annotations

import pytest
from evdev import ecodes as e

from keyeditor.engine import TYPE_GAP_MS, Remapper
from keyeditor.keys import KeyError_, combo_text, key_code, key_label, parse_combo
from keyeditor.layouts import untypeable
from keyeditor.models import (
    Config,
    ConfigError,
    KeyMapping,
    Step,
    dumps,
    from_dict,
    load,
    macro_text,
    parse_macro,
    save,
    to_dict,
    validate,
)


def keys(out):
    return [(c, v) for kind, *rest in out if kind == "key" for c, v in [rest]]


# --------------------------------------------------------------------------- key names


@pytest.mark.parametrize(
    ("name", "code"),
    [("a", e.KEY_A), ("Caps Lock", e.KEY_CAPSLOCK), ("KEY_F13", e.KEY_F13),
     ("ctrl", e.KEY_LEFTCTRL), ("Print Screen", e.KEY_SYSRQ), ("page up", e.KEY_PAGEUP),
     ("Win", e.KEY_LEFTMETA)],
)  # fmt: skip
def test_key_names(name, code):
    assert key_code(name) == code


def test_bad_key_names():
    for bad in ("", "nope"):
        with pytest.raises(KeyError_):
            key_code(bad)
    with pytest.raises(KeyError_):
        parse_combo("Ctrl+Nope")


def test_combo():
    assert parse_combo("Ctrl+Shift+T") == [e.KEY_LEFTCTRL, e.KEY_LEFTSHIFT, e.KEY_T]
    assert combo_text(parse_combo("ctrl+alt+del")) == "Left Ctrl+Left Alt+Delete"
    assert key_label(e.KEY_CAPSLOCK) == "Caps Lock"
    with pytest.raises(KeyError_, match="repeats"):
        parse_combo("A+A")


# --------------------------------------------------------------------------- validation


def test_validation():
    good = Config(mappings=(KeyMapping("CAPSLOCK", "key", "Esc"),))
    assert validate(good) == []
    bad = Config(
        mappings=(
            KeyMapping("F13", "key", "F13"),
            KeyMapping("F14", "text", ""),
            KeyMapping("F14", "disable"),
            KeyMapping("ESC", "disable"),
            KeyMapping("F15", "key", "Ctrl+Nope"),
            KeyMapping("F16", "macro", steps=(Step("delay", 99999),)),
        )
    )
    text = " | ".join(validate(bad))
    assert "mapped to itself" in text
    assert "text is empty" in text
    assert "set twice" in text
    assert "emergency way out" in text
    assert "unknown key 'Nope'" in text
    assert "wait must be" in text


def test_layout_checks():
    assert untypeable("hello", "us") == []
    assert untypeable("ğüşıöç", "us") == ["ç", "ö", "ü", "ğ", "ı", "ş"]
    assert untypeable("ğüşıöçİ@", "tr") == []
    cfg = Config(layout="us", mappings=(KeyMapping("F13", "text", "çay"),))
    assert "can't type ç" in validate(cfg)[0]


# --------------------------------------------------------------------------- engine


def test_passthrough_and_simple_remap():
    r = Remapper(Config(mappings=(KeyMapping("CAPSLOCK", "key", "Esc"),)))
    assert r.handle(e.KEY_A, 1) == [("key", e.KEY_A, 1)]
    assert r.handle(e.KEY_CAPSLOCK, 1) == [("key", e.KEY_ESC, 1)]
    assert r.handle(e.KEY_CAPSLOCK, 2) == [("key", e.KEY_ESC, 2)]
    assert r.handle(e.KEY_CAPSLOCK, 0) == [("key", e.KEY_ESC, 0)]


def test_shortcut_presses_and_releases_in_order():
    r = Remapper(Config(mappings=(KeyMapping("F13", "key", "Ctrl+Shift+T"),)))
    down = keys(r.handle(e.KEY_F13, 1))
    up = keys(r.handle(e.KEY_F13, 0))
    assert down == [(e.KEY_LEFTCTRL, 1), (e.KEY_LEFTSHIFT, 1), (e.KEY_T, 1)]
    assert up == [(e.KEY_T, 0), (e.KEY_LEFTSHIFT, 0), (e.KEY_LEFTCTRL, 0)]


def test_text_types_once_with_shift_and_gaps():
    r = Remapper(Config(mappings=(KeyMapping("F13", "text", "Hi"),)))
    out = r.handle(e.KEY_F13, 1)
    assert keys(out) == [(e.KEY_LEFTSHIFT, 1), (e.KEY_H, 1), (e.KEY_H, 0), (e.KEY_LEFTSHIFT, 0),
                         (e.KEY_I, 1), (e.KEY_I, 0)]  # fmt: skip
    assert ("sleep", TYPE_GAP_MS) in out
    assert r.handle(e.KEY_F13, 2) == []
    assert r.handle(e.KEY_F13, 0) == []


def test_turkish_layout_text():
    r = Remapper(Config(layout="tr", mappings=(KeyMapping("F13", "text", "iı@"),)))
    assert keys(r.handle(e.KEY_F13, 1)) == [
        (e.KEY_APOSTROPHE, 1), (e.KEY_APOSTROPHE, 0),  # i
        (e.KEY_I, 1), (e.KEY_I, 0),  # ı
        (e.KEY_RIGHTALT, 1), (e.KEY_Q, 1), (e.KEY_Q, 0), (e.KEY_RIGHTALT, 0),  # @
    ]  # fmt: skip


def test_macro_steps():
    steps = parse_macro("Ctrl+C, wait 150, type ok, Enter")
    assert macro_text(steps) == "Ctrl+C, wait 150, type ok, Enter"
    r = Remapper(Config(mappings=(KeyMapping("F13", "macro", steps=steps),)))
    out = r.handle(e.KEY_F13, 1)
    assert out[:4] == [("key", e.KEY_LEFTCTRL, 1), ("key", e.KEY_C, 1), ("key", e.KEY_C, 0),
                       ("key", e.KEY_LEFTCTRL, 0)]  # fmt: skip
    assert out[4] == ("sleep", 150)
    assert keys(out)[-2:] == [(e.KEY_ENTER, 1), (e.KEY_ENTER, 0)]


def test_disable_and_turned_off():
    r = Remapper(Config(mappings=(KeyMapping("INSERT", "disable"),)))
    assert r.handle(e.KEY_INSERT, 1) == []
    off = Remapper(Config(enabled=False, mappings=(KeyMapping("INSERT", "disable"),)))
    assert not off.active
    assert off.handle(e.KEY_INSERT, 1) == [("key", e.KEY_INSERT, 1)]


def test_panic_combo():
    r = Remapper(Config(mappings=(KeyMapping("F13", "disable"),)))
    for code in (e.KEY_BACKSPACE, e.KEY_ESC):
        r.handle(code, 1)
    assert not r.panic()
    r.handle(e.KEY_ENTER, 1)
    assert r.panic()


# --------------------------------------------------------------------------- file


def test_config_roundtrip(tmp_path):
    cfg = Config(
        enabled=True,
        layout="tr",
        keyboards=("AT Translated Set 2 keyboard",),
        mappings=(
            KeyMapping("CAPSLOCK", "key", "Esc"),
            KeyMapping("F13", "text", 'çay "lütfen"'),
            KeyMapping("F14", "macro", steps=parse_macro("Ctrl+C, wait 100, Ctrl+V")),
            KeyMapping("INSERT", "disable"),
        ),
    )
    path = tmp_path / "config.toml"
    save(cfg, path)
    assert load(path) == cfg
    assert from_dict(to_dict(cfg)) == cfg
    assert dumps(cfg).startswith("# Key Editor settings")
    assert load(tmp_path / "missing.toml") == Config()


def test_malformed_config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[[mappings]]\nkey = 'nope'\naction = 'key'\n")
    with pytest.raises(ConfigError):
        load(path)


def test_key_name_with_several_evdev_names():
    """evdev gives a tuple for codes with more than one name (Mute, Hangeul...)."""
    from keyeditor.keys import key_name

    ecodes = e

    assert key_name(ecodes.KEY_MUTE) == "MUTE"  # not the MIN_INTERESTING marker
    assert key_name(ecodes.KEY_SCREENLOCK) in {"COFFEE", "SCREENLOCK"}
    for code, names in ecodes.KEY.items():
        if not isinstance(names, str):
            assert key_code(key_name(code)) == code
