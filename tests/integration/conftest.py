"""Home Assistant integration test fixtures (skipped without the HA test plugin)."""

import asyncio
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.vallox_serial import hub as hub_mod  # noqa: E402
from custom_components.vallox_serial.const import (  # noqa: E402
    CONF_ENABLE_WRITE,
    CONF_MIGRATION,
    CONF_MIGRATION_SOURCE,
    CONF_SERIAL_PORT,
    CONF_SPEED_MIN,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class FakeWriter:
    def __init__(self, bus: "FakeBus") -> None:
        self.bus = bus
        self.written = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written.extend(data)
        # Mainboard acknowledges writes addressed to it with the checksum.
        if self.bus.auto_ack and data[2] == 0x11 and data[3] != 0:
            self.bus.reader.feed_data(bytes([data[5]]))

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None

    def frames(self):
        from custom_components.vallox_serial import protocol as p

        return p.parse_frames(bytearray(self.written))


class FakeBus:
    """Replaces serial_asyncio_fast.open_serial_connection."""

    def __init__(self) -> None:
        self.reader: asyncio.StreamReader | None = None
        self.writer: FakeWriter | None = None
        self.fail = False
        self.auto_ack = True
        self.open_kwargs: dict = {}
        self.opened = asyncio.Event()

    async def open(self, **kwargs):
        if self.fail:
            raise OSError("no such device")
        self.open_kwargs = kwargs
        self.reader = asyncio.StreamReader()
        self.writer = FakeWriter(self)
        self.opened.set()
        return self.reader, self.writer

    def feed(self, *frames) -> None:
        for frame in frames:
            self.reader.feed_data(frame.to_bytes())

    def disconnect(self) -> None:
        self.reader.feed_eof()


@pytest.fixture
def bus():
    fake = FakeBus()
    with (
        patch.object(hub_mod.serial_asyncio_fast, "open_serial_connection", fake.open),
        patch.object(hub_mod, "SPEED_DEBOUNCE", 0),
        patch.object(hub_mod, "SPEED_VERIFY_DELAY", 0),
        patch.object(hub_mod, "BUS_QUIET", 0),
        patch.object(hub_mod, "RECONNECT_MIN", 0.01),
        patch.object(hub_mod, "ACK_TIMEOUT", 0.2),
    ):
        yield fake


def make_entry(enable_write=True, speed_min=1, migration=None, source=None) -> MockConfigEntry:
    data = {CONF_SERIAL_PORT: "/dev/ttyUSB0"}
    if migration:
        data[CONF_MIGRATION] = migration
        data[CONF_MIGRATION_SOURCE] = source
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data=data,
        options={CONF_ENABLE_WRITE: enable_write, CONF_SPEED_MIN: speed_min},
    )
