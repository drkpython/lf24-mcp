"""LF24 real-hardware MCP server."""
from __future__ import annotations

import argparse
import asyncio

from mcp.server.stdio import stdio_server

from .manager import DeviceManager
from .operations import LF24Operations
from .server import APP, configure
from .settings import Settings
from .version_check import CURRENT_VERSION

__version__ = CURRENT_VERSION


async def _serve():
    async with stdio_server() as (rx, tx):
        await APP.run(rx, tx, APP.create_initialization_options())


def main(argv=None):
    parser = argparse.ArgumentParser(description="LF24 real-hardware MCP server (stdio). Does not access serial at startup.")
    parser.add_argument("--version", action="version", version=f"lf24-mcp {__version__}")
    parser.add_argument("--self-test", action="store_true", help="Run offline protocol self-check; never opens a serial port.")
    flags = parser.parse_args(argv)
    if flags.self_test:
        from .selfcheck import main as run_self_check
        run_self_check()
        return
    settings = Settings.from_env()
    manager = DeviceManager(settings)
    configure(LF24Operations(manager, settings), settings)
    try:
        asyncio.run(_serve())
    finally:
        manager.close_all()


if __name__ == "__main__":
    main()
