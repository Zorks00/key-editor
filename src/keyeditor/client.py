"""Talk to keyeditord over the system D-Bus (used by keyedit and the window)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from dbus_fast import BusType, Message, MessageFlag, MessageType
from dbus_fast.aio import MessageBus

from keyeditor.daemon.service import BUS_NAME, INTERFACE, METHODS, OBJECT_PATH

NOT_RUNNING = (
    "org.freedesktop.DBus.Error.ServiceUnknown",
    "org.freedesktop.DBus.Error.NameHasNoOwner",
)


class ServiceError(Exception):
    """The service refused or isn't running. The message is safe to show."""


class Client:
    def __init__(self, bus_type: BusType = BusType.SYSTEM) -> None:
        self.bus_type = bus_type

    async def _call(self, member: str, args: list[Any], timeout: float) -> Any:
        try:
            bus = await MessageBus(bus_type=self.bus_type).connect()
        except OSError as e:
            raise ServiceError(f"can't connect to D-Bus: {e}") from e
        try:
            reply = await asyncio.wait_for(
                bus.call(
                    Message(
                        destination=BUS_NAME,
                        path=OBJECT_PATH,
                        interface=INTERFACE,
                        member=member,
                        signature=METHODS[member][0],
                        body=args,
                        flags=MessageFlag.ALLOW_INTERACTIVE_AUTHORIZATION,
                    )
                ),
                timeout,
            )
        finally:
            bus.disconnect()
        if reply.message_type == MessageType.ERROR:
            if reply.error_name in NOT_RUNNING:
                raise ServiceError(
                    "the Key Editor service isn't running "
                    "(start it with: sudo systemctl start keyeditord)"
                )
            raise ServiceError(reply.body[0] if reply.body else reply.error_name)
        return reply.body[0] if reply.body else None

    def call(self, member: str, *args: Any, timeout: float = 120) -> Any:
        return asyncio.run(self._call(member, list(args), timeout))

    def state(self) -> dict[str, Any]:
        return json.loads(self.call("GetState"))

    def config(self) -> dict[str, Any]:
        return json.loads(self.call("GetConfig"))

    def set_config(self, config: dict[str, Any]) -> None:
        self.call("SetConfig", json.dumps(config, ensure_ascii=False))

    def set_enabled(self, enabled: bool) -> None:
        self.call("SetEnabled", enabled)

    def capture(self, seconds: int = 10) -> str:
        return self.call("CaptureKey", seconds * 1000, timeout=seconds + 120)
