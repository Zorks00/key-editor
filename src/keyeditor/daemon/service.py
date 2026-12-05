"""D-Bus interface of keyeditord: ``io.github.zorks00.KeyEditor``.

Same pattern as Fan Editor: JSON payloads, polkit on every change. Reading the next key press
(for "press the key you want to change") also needs permission, so another user on the same
machine can't snoop keystrokes.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from keyeditor import __version__
from keyeditor.daemon.devices import KeyboardManager
from keyeditor.layouts import LAYOUT_NAMES
from keyeditor.models import ConfigError, from_dict, save, to_dict, validate

log = logging.getLogger("keyeditord")

BUS_NAME = "io.github.zorks00.KeyEditor"
OBJECT_PATH = "/io/github/zorks00/KeyEditor"
INTERFACE = BUS_NAME
ACTION = "io.github.zorks00.KeyEditor.change-settings"
ERR_FAILED = f"{INTERFACE}.Error.Failed"
ERR_DENIED = f"{INTERFACE}.Error.AccessDenied"

# name -> (in signature, out signature, needs permission)
METHODS = {
    "GetState": ("", "s", False),
    "GetConfig": ("", "s", False),
    "SetConfig": ("s", "", True),
    "SetEnabled": ("b", "", True),
    "CaptureKey": ("i", "s", True),
}

Authorizer = Callable[[str], Awaitable[bool]]


class Failure(Exception):
    def __init__(self, name: str, text: str) -> None:
        super().__init__(text)
        self.name, self.text = name, text


class PolkitAuthorizer:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus

    async def __call__(self, sender: str) -> bool:
        try:
            uid = await self.bus.call(
                Message(
                    destination="org.freedesktop.DBus",
                    path="/org/freedesktop/DBus",
                    interface="org.freedesktop.DBus",
                    member="GetConnectionUnixUser",
                    signature="s",
                    body=[sender],
                )
            )
            if uid.message_type == MessageType.METHOD_RETURN and uid.body[0] == 0:
                return True
            reply = await self.bus.call(
                Message(
                    destination="org.freedesktop.PolicyKit1",
                    path="/org/freedesktop/PolicyKit1/Authority",
                    interface="org.freedesktop.PolicyKit1.Authority",
                    member="CheckAuthorization",
                    signature="(sa{sv})sa{ss}us",
                    body=[["system-bus-name", {"name": Variant("s", sender)}], ACTION, {}, 1, ""],
                )
            )
        except Exception:
            log.exception("polkit check failed")
            return False
        return reply.message_type == MessageType.METHOD_RETURN and bool(reply.body[0][0])


async def allow_all(_sender: str) -> bool:
    return True


class KeyEditorService:
    def __init__(
        self, bus: Any, keyboards: KeyboardManager, config_path: Path, authorize: Authorizer
    ) -> None:
        self.bus = bus
        self.keyboards = keyboards
        self.config_path = config_path
        self.authorize = authorize
        self._tasks: set[asyncio.Task] = set()
        keyboards.on_change = self.publish

    def state(self) -> dict[str, Any]:
        c = self.keyboards.config
        return {
            "version": __version__,
            "enabled": c.enabled,
            "layout": c.layout,
            "layouts": LAYOUT_NAMES,
            "mappings": len(c.mappings),
            "keyboards": self.keyboards.describe(),
            "panicked": self.keyboards.panicked,
        }

    async def call(self, member: str, args: list[Any], sender: str) -> tuple[str, list[Any]]:
        if member not in METHODS:
            raise Failure("org.freedesktop.DBus.Error.UnknownMethod", f"no method {member}")
        _, out_sig, needs_auth = METHODS[member]
        if needs_auth and not await self.authorize(sender):
            raise Failure(ERR_DENIED, "you are not allowed to change Key Editor settings")
        if member == "GetState":
            return out_sig, [json.dumps(self.state())]
        if member == "GetConfig":
            return out_sig, [json.dumps(to_dict(self.keyboards.config), ensure_ascii=False)]
        if member == "SetConfig":
            try:
                config = from_dict(json.loads(args[0]))
            except (json.JSONDecodeError, ConfigError) as e:
                raise Failure(ERR_FAILED, str(e)) from e
            if errors := validate(config):
                raise Failure(ERR_FAILED, "; ".join(errors))
            self._apply(config)
            return out_sig, []
        if member == "SetEnabled":
            from dataclasses import replace

            self._apply(replace(self.keyboards.config, enabled=bool(args[0])))
            return out_sig, []
        # CaptureKey
        timeout = max(1, min(int(args[0]), 30_000)) / 1000
        return out_sig, [await self.keyboards.capture(timeout)]

    def _apply(self, config) -> None:
        try:
            save(config, self.config_path)
        except OSError as e:
            raise Failure(ERR_FAILED, f"couldn't save settings: {e}") from e
        self.keyboards.set_config(config)
        log.info("settings applied: %d mappings, enabled=%s", len(config.mappings), config.enabled)

    # ------------------------------------------------------------------ wire

    def handle(self, msg: Message):
        if msg.message_type != MessageType.METHOD_CALL or msg.path != OBJECT_PATH:
            return None
        if msg.interface == "org.freedesktop.DBus.Introspectable":
            return Message.new_method_return(msg, "s", [self.introspect()])
        if msg.interface not in (INTERFACE, None):
            return None
        task = asyncio.get_running_loop().create_task(self._reply(msg))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _reply(self, msg: Message) -> None:
        try:
            sig, body = await self.call(msg.member or "", list(msg.body), msg.sender or "")
            reply = Message.new_method_return(msg, sig, body)
        except Failure as f:
            reply = Message.new_error(msg, f.name, f.text)
        except Exception:
            log.exception("error in %s", msg.member)
            reply = Message.new_error(msg, ERR_FAILED, "internal error, see the service log")
        await self.bus.send(reply)

    def publish(self) -> None:
        if self.bus is None:
            return
        fut = self.bus.send(
            Message.new_signal(
                OBJECT_PATH, INTERFACE, "StateChanged", "s", [json.dumps(self.state())]
            )
        )
        if isinstance(fut, asyncio.Future):
            fut.add_done_callback(lambda f: f.exception())

    @staticmethod
    def introspect() -> str:
        methods = "".join(
            f'<method name="{n}">'
            + "".join(f'<arg type="{c}" direction="in"/>' for c in i)
            + "".join(f'<arg type="{c}" direction="out"/>' for c in o)
            + "</method>"
            for n, (i, o, _) in METHODS.items()
        )
        return (
            f'<node><interface name="{INTERFACE}">{methods}'
            '<signal name="StateChanged"><arg type="s"/></signal></interface></node>'
        )
