from __future__ import annotations

import asyncio
import json

import pytest
from evdev import ecodes as e

from keyeditor.daemon.devices import VIRTUAL_NAME, KeyboardManager, is_keyboard
from keyeditor.daemon.service import ERR_DENIED, Failure, KeyEditorService
from keyeditor.models import Config, KeyMapping, load

KEYBOARD_CAPS = {e.EV_KEY: [e.KEY_A, e.KEY_Z, e.KEY_SPACE, e.KEY_CAPSLOCK, e.KEY_ESC]}


class FakeDevice:
    def __init__(self, name="AT Translated Set 2 keyboard", caps=None) -> None:
        self.name = name
        self.caps = caps or KEYBOARD_CAPS
        self.grabbed = False
        self.held: list[int] = []
        self.closed = False

    def capabilities(self):
        return self.caps

    def active_keys(self):
        return list(self.held)

    def grab(self):
        self.grabbed = True

    def ungrab(self):
        self.grabbed = False

    def close(self):
        self.closed = True

    async def async_read_loop(self):
        await asyncio.Event().wait()  # tests inject events with handle()
        yield  # pragma: no cover


class FakeOutput:
    def __init__(self) -> None:
        self.events: list[tuple[int, int]] = []

    def write(self, _type, code, value):
        self.events.append((code, value))

    def syn(self):
        pass

    def close(self):
        pass


def manager(devices: dict[str, FakeDevice]) -> tuple[KeyboardManager, FakeOutput]:
    out = FakeOutput()
    m = KeyboardManager(
        list_paths=lambda: list(devices), open_device=devices.__getitem__, make_output=lambda: out
    )
    return m, out


CAPS_TO_ESC = Config(mappings=(KeyMapping("CAPSLOCK", "key", "Esc"),))


def run(coro):
    return asyncio.run(coro)


def test_is_keyboard():
    assert is_keyboard(FakeDevice())
    assert not is_keyboard(FakeDevice(caps={e.EV_KEY: [e.BTN_LEFT]}))
    assert not is_keyboard(FakeDevice(name=VIRTUAL_NAME))


def test_grabs_only_with_mappings_and_remaps():
    async def scenario():
        kb = FakeDevice()
        m, out = manager({"/dev/input/event3": kb})
        m.scan()
        assert not kb.grabbed  # nothing to remap yet
        m.set_config(CAPS_TO_ESC)
        assert kb.grabbed
        k = m.keyboards["/dev/input/event3"]
        await m.handle(k, e.KEY_CAPSLOCK, 1)
        await m.handle(k, e.KEY_A, 1)
        assert out.events == [(e.KEY_ESC, 1), (e.KEY_A, 1)]
        m.set_config(Config())
        assert not kb.grabbed

    run(scenario())


def test_waits_for_held_keys_before_grabbing():
    async def scenario():
        kb = FakeDevice()
        kb.held = [e.KEY_ENTER]
        m, _ = manager({"p": kb})
        m.scan()
        m.set_config(CAPS_TO_ESC)
        assert not kb.grabbed
        kb.held = []
        m.reconcile()
        assert kb.grabbed

    run(scenario())


def test_panic_releases_everything():
    async def scenario():
        kb = FakeDevice()
        m, out = manager({"p": kb})
        m.scan()
        m.set_config(CAPS_TO_ESC)
        k = m.keyboards["p"]
        for code in (e.KEY_BACKSPACE, e.KEY_ESC, e.KEY_ENTER):
            await m.handle(k, code, 1)
        assert m.panicked and not kb.grabbed
        assert (e.KEY_ENTER, 0) in out.events  # held keys let go
        m.set_config(CAPS_TO_ESC)  # saving settings again turns it back on
        assert not m.panicked and kb.grabbed

    run(scenario())


def test_only_selected_keyboards():
    async def scenario():
        a, b = FakeDevice("Laptop keyboard"), FakeDevice("USB keyboard")
        m, _ = manager({"a": a, "b": b})
        m.scan()
        m.set_config(Config(keyboards=("USB keyboard",), mappings=CAPS_TO_ESC.mappings))
        assert b.grabbed and not a.grabbed
        names = {d["name"]: d["selected"] for d in m.describe()}
        assert names == {"Laptop keyboard": False, "USB keyboard": True}

    run(scenario())


def test_unplugged_keyboard_is_forgotten():
    async def scenario():
        devices = {"a": FakeDevice()}
        m, _ = manager(devices)
        m.scan()
        assert "a" in m.keyboards
        devices.clear()
        m.scan()
        assert m.keyboards == {}

    run(scenario())


def test_capture_next_key():
    async def scenario():
        kb = FakeDevice()
        m, _ = manager({"p": kb})
        m.scan()
        task = asyncio.create_task(m.capture(1))
        await asyncio.sleep(0)
        await m.handle(m.keyboards["p"], e.KEY_F13, 1)
        assert await task == "F13"
        assert await m.capture(0.01) == ""

    run(scenario())


# --------------------------------------------------------------------------- D-Bus service


def service(tmp_path, allowed=True):
    async def authorize(_sender):
        return allowed

    m, out = manager({"p": FakeDevice()})
    return KeyEditorService(None, m, tmp_path / "config.toml", authorize), m


def test_service_set_config_saves_and_applies(tmp_path):
    async def scenario():
        svc, m = service(tmp_path)
        m.scan()
        cfg = {"enabled": True, "layout": "us",
               "mappings": [{"key": "Caps Lock", "action": "key", "value": "Esc"}]}  # fmt: skip
        await svc.call("SetConfig", [json.dumps(cfg)], ":1.5")
        assert m.keyboards["p"].grabbed
        assert load(tmp_path / "config.toml").mappings[0].key == "CAPSLOCK"
        state = json.loads((await svc.call("GetState", [], ":1.5"))[1][0])
        assert state["mappings"] == 1 and state["keyboards"][0]["grabbed"]
        await svc.call("SetEnabled", [False], ":1.5")
        assert not m.keyboards["p"].grabbed

    run(scenario())


def test_service_rejects_bad_settings_and_strangers(tmp_path):
    async def scenario():
        svc, _ = service(tmp_path)
        bad = {"mappings": [{"key": "Esc", "action": "disable"}]}
        with pytest.raises(Failure, match="emergency way out"):
            await svc.call("SetConfig", [json.dumps(bad)], ":1.5")
        stranger, _ = service(tmp_path, allowed=False)
        with pytest.raises(Failure) as err:
            await stranger.call("CaptureKey", [1000], ":1.9")
        assert err.value.name == ERR_DENIED
        assert (await stranger.call("GetConfig", [], ":1.9"))[0] == "s"  # reading is open

    run(scenario())
