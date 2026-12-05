"""``keyeditord``: the Key Editor background service (runs as root under systemd)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from dbus_fast import BusType, NameFlag, RequestNameReply
from dbus_fast.aio import MessageBus

from keyeditor import __version__
from keyeditor.daemon.devices import KeyboardManager
from keyeditor.daemon.service import BUS_NAME, KeyEditorService, PolkitAuthorizer
from keyeditor.models import CONFIG_PATH, Config, ConfigError, load, validate

log = logging.getLogger("keyeditord")


async def run(config_path: Path) -> int:
    if os.geteuid() != 0:
        log.error("keyeditord must run as root (it reads keyboards and creates a virtual one)")
        return 1
    try:
        config = load(config_path)
    except ConfigError as e:
        log.error("%s; starting with nothing remapped", e)
        config = Config()
    if errors := validate(config):
        log.error("settings have problems (%s); starting with nothing remapped", "; ".join(errors))
        config = Config(enabled=False, layout=config.layout, mappings=config.mappings)

    keyboards = KeyboardManager()
    keyboards.set_config(config)
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    service = KeyEditorService(bus, keyboards, config_path, PolkitAuthorizer(bus))
    bus.add_message_handler(service.handle)
    reply = await bus.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE)
    if reply not in (RequestNameReply.PRIMARY_OWNER, RequestNameReply.ALREADY_OWNER):
        log.error("another keyeditord is already running")
        return 1
    log.info("keyeditord %s started (%d mappings)", __version__, len(config.mappings))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    await keyboards.run(stop)
    log.info("keyeditord stopped; keyboards released")
    bus.disconnect()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="keyeditord", description="Key Editor background service")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return asyncio.run(run(args.config))


if __name__ == "__main__":
    sys.exit(main())
