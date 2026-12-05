"""The D-Bus side: message handling, polkit, the client, and a real session-bus round trip."""

from __future__ import annotations

import asyncio
import json
import os

import pytest
from dbus_fast import BusType, Message, MessageType
from test_daemon import FakeDevice, manager

from keyeditor import client as client_mod
from keyeditor.client import Client, ServiceError
from keyeditor.daemon.service import (
    ERR_DENIED,
    ERR_FAILED,
    INTERFACE,
    OBJECT_PATH,
    KeyEditorService,
    PolkitAuthorizer,
    allow_all,
)


class FakeBus:
    def __init__(self, replies=()) -> None:
        self.sent: list[Message] = []
        self.calls: list[Message] = []
        self.replies = list(replies)

    def send(self, msg):  # like dbus_fast: returns a future
        self.sent.append(msg)
        done = asyncio.get_running_loop().create_future()
        done.set_result(None)
        return done

    async def call(self, msg):
        self.calls.append(msg)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def service(tmp_path, authorize=allow_all, bus=None):
    m, _ = manager({"p": FakeDevice()})  # scanned inside the event loop, see reply_for
    return KeyEditorService(bus or FakeBus(), m, tmp_path / "config.toml", authorize)


def method_call(member, signature="", body=(), interface=INTERFACE, path=OBJECT_PATH):
    msg = Message(
        destination="io.github.zorks00.KeyEditor",
        path=path,
        interface=interface,
        member=member,
        signature=signature,
        body=list(body),
    )
    msg.sender = ":1.42"
    msg.serial = 7
    return msg


def reply_for(svc, msg):
    async def go():
        if not svc.keyboards.keyboards:
            svc.keyboards.scan()
        assert svc.handle(msg) is True
        await asyncio.gather(*svc._tasks)
        return svc.bus.sent[-1]

    return asyncio.run(go())


# --------------------------------------------------------------------------- service wire


def test_handle_answers_calls_and_errors(tmp_path):
    svc = service(tmp_path)
    ok = reply_for(svc, method_call("GetState"))
    assert ok.message_type == MessageType.METHOD_RETURN
    assert json.loads(ok.body[0])["keyboards"]

    bad = reply_for(svc, method_call("SetConfig", "s", ["not json"]))
    assert bad.message_type == MessageType.ERROR and bad.error_name == ERR_FAILED

    unknown = reply_for(svc, method_call("Nope"))
    assert unknown.error_name == "org.freedesktop.DBus.Error.UnknownMethod"


def test_handle_ignores_other_objects_and_introspects(tmp_path):
    svc = service(tmp_path)
    assert svc.handle(method_call("GetState", path="/other")) is None
    assert svc.handle(method_call("Get", interface="org.freedesktop.DBus.Properties")) is None
    intro = svc.handle(method_call("Introspect", interface="org.freedesktop.DBus.Introspectable"))
    assert "CaptureKey" in intro.body[0] and "StateChanged" in intro.body[0]


def test_denied_without_permission(tmp_path):
    async def deny(_sender):
        return False

    svc = service(tmp_path, authorize=deny)
    r = reply_for(svc, method_call("SetEnabled", "b", [False]))
    assert r.error_name == ERR_DENIED
    assert reply_for(svc, method_call("GetConfig")).message_type == MessageType.METHOD_RETURN


def test_invalid_config_and_save_failure(tmp_path):
    svc = service(tmp_path)
    cfg = {"mappings": [{"key": "ESC", "action": "key", "value": "A"}]}
    r = reply_for(svc, method_call("SetConfig", "s", [json.dumps(cfg)]))
    assert r.error_name == ERR_FAILED and "emergency" in r.body[0]

    svc.config_path = tmp_path / "missing" / "dir" / "config.toml"
    svc.config_path.parent.parent.write_text("a file, not a folder")
    r = reply_for(svc, method_call("SetEnabled", "b", [False]))
    assert r.error_name == ERR_FAILED and "couldn't save" in r.body[0]


def test_unexpected_error_is_reported_safely(tmp_path):
    svc = service(tmp_path)

    async def boom(*_args):
        raise RuntimeError("secret details")

    svc.call = boom
    r = reply_for(svc, method_call("GetState"))
    assert r.error_name == ERR_FAILED and "secret" not in r.body[0]


def test_publish_sends_state_signal(tmp_path):
    svc = service(tmp_path)
    asyncio.run(_publish(svc))
    sig = svc.bus.sent[-1]
    assert sig.message_type == MessageType.SIGNAL and sig.member == "StateChanged"
    svc.bus = None
    svc.publish()  # no bus (tests, shutdown): does nothing


async def _publish(svc):
    svc.publish()


def test_capture_timeout_is_clamped(tmp_path):
    svc = service(tmp_path)
    seen = []

    async def capture(timeout):
        seen.append(timeout)
        return "F13"

    svc.keyboards.capture = capture
    assert reply_for(svc, method_call("CaptureKey", "i", [999_999])).body == ["F13"]
    assert reply_for(svc, method_call("CaptureKey", "i", [0])).body == ["F13"]
    assert seen == [30.0, 0.001]


# --------------------------------------------------------------------------- polkit


def ret(*body):
    m = Message.new_method_return(method_call("x"), "", [])
    m.body = list(body)
    return m


def err():
    return Message.new_error(method_call("x"), "org.freedesktop.DBus.Error.Failed", "no")


@pytest.mark.parametrize(
    ("replies", "allowed"),
    [
        ([ret(0)], True),  # root is always allowed, polkit isn't asked
        ([ret(1000), ret([True, False, {}])], True),
        ([ret(1000), ret([False, True, {}])], False),
        ([ret(1000), err()], False),
        ([OSError("bus gone")], False),
    ],
)
def test_polkit_authorizer(replies, allowed):
    auth = PolkitAuthorizer(FakeBus(replies))
    assert asyncio.run(auth(":1.42")) is allowed


# --------------------------------------------------------------------------- client


class FakeMessageBus:
    reply: Message | None = None
    fail_connect = False

    def __init__(self, bus_type=None) -> None:
        self.sent: list[Message] = []

    async def connect(self):
        if FakeMessageBus.fail_connect:
            raise OSError("no bus")
        return self

    async def call(self, msg):
        self.sent.append(msg)
        return FakeMessageBus.reply

    def disconnect(self):
        pass


@pytest.fixture
def fake_bus(monkeypatch):
    monkeypatch.setattr(client_mod, "MessageBus", FakeMessageBus)
    FakeMessageBus.fail_connect = False
    return FakeMessageBus


def test_client_methods(fake_bus):
    c = Client()
    fake_bus.reply = ret(json.dumps({"enabled": True}))
    assert c.state() == {"enabled": True}
    assert c.config() == {"enabled": True}
    fake_bus.reply = ret()
    assert c.set_config({"mappings": []}) is None
    assert c.set_enabled(False) is None
    fake_bus.reply = ret("F13")
    assert c.capture(5) == "F13"


def test_client_errors(fake_bus):
    c = Client()
    fake_bus.reply = Message.new_error(
        method_call("x"), "org.freedesktop.DBus.Error.ServiceUnknown", "gone"
    )
    with pytest.raises(ServiceError, match="isn't running"):
        c.state()
    fake_bus.reply = Message.new_error(method_call("x"), ERR_DENIED, "not allowed")
    with pytest.raises(ServiceError, match="not allowed"):
        c.set_enabled(True)
    fake_bus.fail_connect = True
    with pytest.raises(ServiceError, match="can't connect"):
        c.state()


# --------------------------------------------------------------------------- real round trip


@pytest.mark.skipif(not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), reason="no session bus")
def test_round_trip_on_session_bus(tmp_path, monkeypatch):
    """Service and client really talking over D-Bus (under a private name)."""
    from dbus_fast.aio import MessageBus

    name = f"io.github.zorks00.KeyEditorTest{os.getpid()}"
    monkeypatch.setattr(client_mod, "BUS_NAME", name)

    async def go():
        bus = await MessageBus(bus_type=BusType.SESSION).connect()
        svc = service(tmp_path, bus=bus)
        svc.keyboards.scan()
        bus.add_message_handler(svc.handle)
        await bus.request_name(name)
        c = Client(BusType.SESSION)
        try:
            state = await c._call("GetState", [], 10)
            await c._call("SetEnabled", [False], 10)
            after = json.loads(await c._call("GetState", [], 10))
        finally:
            bus.disconnect()
        return json.loads(state), after

    before, after = asyncio.run(go())
    assert before["enabled"] is True and after["enabled"] is False
