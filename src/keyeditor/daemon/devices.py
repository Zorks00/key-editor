"""Keyboards: find them, take them over when there is something to remap, and send keys.

How it works: each physical keyboard is read with evdev. When at least one mapping is active
the keyboard is *grabbed* (only we receive its keys) and everything is re-sent through one
virtual keyboard, with the mappings applied. With no mappings, nothing is grabbed and the
system receives keys directly.

Safety:
- A keyboard is grabbed only when no key on it is held, so no key gets stuck.
- Backspace + Esc + Enter held together releases every keyboard at once.
- Our own virtual keyboard is never grabbed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from evdev import InputDevice, UInput, ecodes, list_devices

from keyeditor.engine import Remapper
from keyeditor.keys import key_name
from keyeditor.models import Config

log = logging.getLogger("keyeditord")
VIRTUAL_NAME = "Key Editor virtual keyboard"
RESCAN_S = 2.0


def is_keyboard(dev: Any) -> bool:
    if dev.name == VIRTUAL_NAME:
        return False
    keys = dev.capabilities().get(ecodes.EV_KEY, [])
    return all(k in keys for k in (ecodes.KEY_A, ecodes.KEY_Z, ecodes.KEY_SPACE))


@dataclass
class Keyboard:
    dev: Any
    task: asyncio.Task | None = None
    grabbed: bool = False


class KeyboardManager:
    def __init__(
        self,
        list_paths: Callable[[], list[str]] = list_devices,
        open_device: Callable[[str], Any] = InputDevice,
        make_output: Callable[[], Any] = lambda: UInput(name=VIRTUAL_NAME),
    ) -> None:
        self.list_paths = list_paths
        self.open_device = open_device
        self.make_output = make_output
        self.output: Any = None
        self.keyboards: dict[str, Keyboard] = {}
        self.config = Config()
        self.remapper = Remapper(self.config)
        self.panicked = False
        self.on_change: Callable[[], None] = lambda: None
        self._capture: asyncio.Future | None = None

    # ------------------------------------------------------------------ config

    def set_config(self, config: Config) -> None:
        self.config = config
        self.remapper = Remapper(config)
        self.panicked = False
        self.reconcile()

    def _wanted(self, kb: Keyboard) -> bool:
        if self.panicked or not self.remapper.active:
            return False
        return not self.config.keyboards or kb.dev.name in self.config.keyboards

    def reconcile(self) -> None:
        """Grab or release each keyboard to match the settings."""
        for kb in self.keyboards.values():
            want = self._wanted(kb)
            if want and not kb.grabbed:
                if kb.dev.active_keys():
                    continue  # a key is held: try again on the next scan
                if self.output is None:
                    self.output = self.make_output()
                try:
                    kb.dev.grab()
                    kb.grabbed = True
                    log.info("remapping %s", kb.dev.name)
                except OSError as e:
                    log.warning("couldn't take over %s: %s", kb.dev.name, e)
            elif not want and kb.grabbed:
                self._release(kb)
        self.on_change()

    def _release(self, kb: Keyboard) -> None:
        with contextlib.suppress(OSError):
            kb.dev.ungrab()
        kb.grabbed = False
        log.info("released %s", kb.dev.name)

    # ------------------------------------------------------------------ devices

    def scan(self) -> None:
        """Open new keyboards, forget unplugged ones."""
        paths = set(self.list_paths())
        for path in list(self.keyboards):
            if path not in paths:
                self._forget(path)
        for path in paths - set(self.keyboards):
            try:
                dev = self.open_device(path)
            except OSError:
                continue
            if not is_keyboard(dev):
                with contextlib.suppress(OSError):
                    dev.close()
                continue
            kb = Keyboard(dev)
            kb.task = asyncio.get_running_loop().create_task(self._read(path, kb))
            self.keyboards[path] = kb
            log.info("found keyboard %s (%s)", dev.name, path)
        self.reconcile()

    def _forget(self, path: str) -> None:
        kb = self.keyboards.pop(path)
        if kb.task is not None:
            kb.task.cancel()
        with contextlib.suppress(OSError):
            kb.dev.close()

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            self.scan()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), RESCAN_S)
        for path in list(self.keyboards):
            kb = self.keyboards[path]
            if kb.grabbed:
                self._release(kb)
            self._forget(path)
        if self.output is not None:
            self.output.close()

    # ------------------------------------------------------------------ events

    async def _read(self, path: str, kb: Keyboard) -> None:
        try:
            async for ev in kb.dev.async_read_loop():
                if ev.type == ecodes.EV_KEY:
                    await self.handle(kb, ev.code, ev.value)
        except OSError:
            log.info("keyboard %s went away", path)
            if path in self.keyboards and self.keyboards[path] is kb:
                self.keyboards.pop(path, None)
                self.on_change()

    async def handle(self, kb: Keyboard, code: int, value: int) -> None:
        if value == 1 and self._capture is not None and not self._capture.done():
            self._capture.set_result(key_name(code))
        if not kb.grabbed:
            return
        outs = self.remapper.handle(code, value)
        if self.remapper.panic():
            self.panic()
            return
        for out in outs:
            if out[0] == "sleep":
                await asyncio.sleep(out[1] / 1000)
            else:
                self.output.write(ecodes.EV_KEY, out[1], out[2])
                self.output.syn()

    def panic(self) -> None:
        log.warning("Backspace + Esc + Enter pressed: releasing every keyboard")
        self.panicked = True
        if self.output is not None:
            for code in list(self.remapper.down):  # let go of anything we were holding
                self.output.write(ecodes.EV_KEY, code, 0)
            self.output.syn()
        for kb in self.keyboards.values():
            if kb.grabbed:
                self._release(kb)
        self.on_change()

    async def capture(self, timeout: float) -> str:
        """Name of the next key pressed on any keyboard, or '' after ``timeout`` seconds."""
        self._capture = asyncio.get_running_loop().create_future()
        try:
            return await asyncio.wait_for(self._capture, timeout)
        except TimeoutError:
            return ""
        finally:
            self._capture = None

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": kb.dev.name, "path": path, "grabbed": kb.grabbed,
             "selected": not self.config.keyboards or kb.dev.name in self.config.keyboards}
            for path, kb in sorted(self.keyboards.items())
        ]  # fmt: skip
