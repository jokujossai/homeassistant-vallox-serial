"""Serial connection to the Vallox RS485 bus."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any

import serial_asyncio_fast

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import protocol as p
from .const import signal_availability, signal_update

_LOGGER = logging.getLogger(__name__)
# Every frame on the bus (very verbose). Enabled together with the
# integration's debug logging, or alone with
#   logger: logs: custom_components.vallox_serial.bus: debug
_BUS_LOGGER = logging.getLogger(f"{__name__.rsplit('.', 1)[0]}.bus")

BAUDRATE = 9600
# Minimum bus silence before we transmit (same as vallox-rs485).
BUS_QUIET = 0.05
# Fan speed is not broadcast by the unit, so ask it often.
FAN_SPEED_INTERVAL = 60
# All registers are re-queried this often; only a few registers are
# broadcast by the mainboard.
FULL_REFRESH_INTERVAL = 300
# A value not refreshed in this time is considered unavailable.
STALE_AFTER = 1800
# The mainboard answers a query within 10 ms. A query that collided with other
# traffic is repeated after this time, up to QUERY_ATTEMPTS times in total.
QUERY_TIMEOUT = 2
QUERY_ATTEMPTS = 3
QUERY_CHECK_INTERVAL = 1
# No bytes at all on the bus for this long -> reconnect.
BUS_SILENCE_TIMEOUT = 180
RECONNECT_MIN = 5
RECONNECT_MAX = 300
# Mainboard acknowledges a write with the checksum byte (protocol 3.2: within
# 10 ms, retried up to 10 times). Allow for USB adapter and event loop latency.
ACK_TIMEOUT = 0.25
WRITE_ATTEMPTS = 5
SPEED_DEBOUNCE = 0.5
SPEED_VERIFY_DELAY = 1.0

KNOWN_REGISTERS = frozenset(p.ALL_REGISTERS)


class ValloxHub:
    """Reads the bus, keeps a register cache and sends queries/writes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        port: str,
        client_id: int = p.DEFAULT_CLIENT_ID,
        enable_write: bool = False,
        monitor: bool = False,
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.port = port
        self.client_id = client_id
        self.enable_write = enable_write
        self.monitor = monitor

        self.values: dict[int, int] = {}
        self.updated: dict[int, float] = {}
        self.connected = False
        self.frames_received = 0
        self.last_error: str | None = None

        self._writer: asyncio.StreamWriter | None = None
        self._out: asyncio.Queue[p.Frame] = asyncio.Queue()
        self._last_activity = 0.0
        self._last_rx = 0.0
        self._main_task: asyncio.Task | None = None
        self._speed_task: asyncio.Task | None = None
        self._stopping = False
        self._ack_expected: int | None = None
        self._ack_event = asyncio.Event()
        self._ack_sent_at = 0.0
        # register -> (sent at, attempt); sent at is None while queued.
        self._pending_queries: dict[int, tuple[float | None, int]] = {}
        self._last_frame: p.Frame | None = None
        self.writes_unacked = 0
        self.writes_acked = 0
        self.queries_unanswered = 0
        self.queries_retried = 0
        self.acks_seen = 0
        self.bytes_discarded = 0
        self.connects = 0

    # ------------------------------------------------------------------ public

    def start(self) -> None:
        self._main_task = self.hass.async_create_background_task(
            self._run(), f"vallox_serial {self.port}"
        )

    async def stop(self) -> None:
        self._stopping = True
        for task in (self._speed_task, self._main_task):
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        await self._close()

    def is_fresh(self, register: int) -> bool:
        ts = self.updated.get(register)
        return self.connected and ts is not None and time.monotonic() - ts < STALE_AFTER

    def query(self, register: int) -> None:
        self._out.put_nowait(p.make_query(self.client_id, register))

    def query_all(self) -> None:
        for reg in p.ALL_REGISTERS:
            self.query(reg)

    @callback
    def set_fan_speed(self, speed: int) -> None:
        """Set fan speed; rapid changes (slider) are debounced, last wins."""
        if not self.enable_write:
            _LOGGER.warning(
                "Fan speed change to %s ignored: writing is disabled in the integration options",
                speed,
            )
            return
        if self._speed_task and not self._speed_task.done():
            self._speed_task.cancel()
        self._speed_task = self.hass.async_create_task(
            self._send_speed(speed), "vallox_serial set speed"
        )

    def diagnostics(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "port": self.port,
            "client_id": hex(self.client_id),
            "enable_write": self.enable_write,
            "monitor": self.monitor,
            "connected": self.connected,
            "frames_received": self.frames_received,
            "writes_acked": self.writes_acked,
            "writes_unacked": self.writes_unacked,
            "queries_retried": self.queries_retried,
            "queries_unanswered": self.queries_unanswered,
            "pending_queries": [f"0x{reg:02x}" for reg in sorted(self._pending_queries)],
            "acks_seen": self.acks_seen,
            "bytes_discarded": self.bytes_discarded,
            "connects": self.connects,
            "last_error": self.last_error,
            "registers": {
                f"0x{reg:02x}": {
                    "raw": val,
                    "age_s": round(now - self.updated.get(reg, now)),
                }
                for reg, val in sorted(self.values.items())
            },
        }

    # ---------------------------------------------------------------- internal

    async def _send_speed(self, speed: int) -> None:
        await asyncio.sleep(SPEED_DEBOUNCE)
        value = p.speed_to_value(speed)
        _LOGGER.debug("Setting fan speed %s (raw 0x%02x)", speed, value)
        # To the mainboard, and to all panels so they show the new speed.
        self._write(p.ADDR_MAINBOARD_1, p.REG_CURRENT_FAN_SPEED, value)
        self._write(p.ADDR_PANELS, p.REG_CURRENT_FAN_SPEED, value)
        await asyncio.sleep(SPEED_VERIFY_DELAY)
        self.query(p.REG_CURRENT_FAN_SPEED)

    def _write(self, destination: int, register: int, value: int) -> None:
        if not self.enable_write or register not in p.WRITABLE_REGISTERS:
            _LOGGER.warning("Write to register 0x%02x not allowed", register)
            return
        self._out.put_nowait(p.make_write(self.client_id, destination, register, value))

    async def _run(self) -> None:
        delay = RECONNECT_MIN
        while not self._stopping:
            try:
                reader, writer = await serial_asyncio_fast.open_serial_connection(
                    url=self.port,
                    baudrate=BAUDRATE,
                    bytesize=8,
                    parity="N",
                    stopbits=1,
                    # Lock the port so another program cannot share it.
                    exclusive=True,
                )
            except Exception as err:  # noqa: BLE001
                self.last_error = str(err)
                _LOGGER.warning(
                    "Cannot open Vallox serial port %s: %s (retry in %ss)", self.port, err, delay
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, RECONNECT_MAX)
                continue

            self.connects += 1
            _LOGGER.info("Connected to Vallox bus on %s", self.port)
            _LOGGER.debug(
                "client id 0x%02x, write %s, monitor %s",
                self.client_id,
                "enabled" if self.enable_write else "disabled",
                self.monitor,
            )
            self._writer = writer
            self._last_rx = time.monotonic()
            self._set_connected(True)
            # Drop stale queued frames from a previous connection.
            self._out = asyncio.Queue()
            self._pending_queries.clear()
            self.query_all()

            tasks = [
                asyncio.create_task(self._reader(reader)),
                asyncio.create_task(self._sender()),
                asyncio.create_task(self._poller()),
                asyncio.create_task(self._query_watchdog()),
            ]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
                for task in done:
                    if exc := task.exception():
                        raise exc
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                self.last_error = str(err)
                _LOGGER.warning("Vallox bus connection lost: %s", err)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await self._close()
                self._set_connected(False)

            if self._stopping:
                break
            delay = RECONNECT_MIN
            await asyncio.sleep(delay)

    async def _close(self) -> None:
        if self._writer is not None:
            writer, self._writer = self._writer, None
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _reader(self, reader: asyncio.StreamReader) -> None:
        buffer = bytearray()
        while True:
            try:
                data = await asyncio.wait_for(reader.read(64), BUS_SILENCE_TIMEOUT)
            except TimeoutError as err:
                raise ConnectionError(
                    f"no data on Vallox bus for {BUS_SILENCE_TIMEOUT} s"
                ) from err
            if not data:
                raise ConnectionError("serial port closed")
            now = time.monotonic()
            self._last_activity = now
            self._last_rx = now
            _BUS_LOGGER.debug("RX %s", data.hex(" "))
            buffer.extend(data)
            for item in p.parse_stream(buffer):
                if isinstance(item, p.Frame):
                    self._handle_frame(item)
                else:
                    self._skipped_byte(item)
            # A lone ack byte at the end of the data cannot wait for more bytes.
            if (
                self._ack_expected is not None
                and buffer
                and buffer[0] == self._ack_expected
                and (len(buffer) == 1 or buffer[0] != p.SYSTEM)
            ):
                self._check_ack(buffer.pop(0))

    @callback
    def _skipped_byte(self, byte: int) -> None:
        last, self._last_frame = self._last_frame, None
        if self._check_ack(byte):
            return
        if last is not None and p.needs_ack(last) and byte == last.checksum:
            # The mainboard acknowledging another module's write.
            self.acks_seen += 1
            _BUS_LOGGER.debug(
                "Ack 0x%02x for write by 0x%02x of register 0x%02x (%s)",
                byte, last.source, last.register, p.register_name(last.register),
            )
            return
        self.bytes_discarded += 1
        _BUS_LOGGER.debug("Discarded byte 0x%02x (not part of a valid frame)", byte)

    @callback
    def _check_ack(self, byte: int) -> bool:
        if self._ack_expected is not None and byte == self._ack_expected:
            self._ack_expected = None
            self._ack_event.set()
            return True
        return False

    async def _sender(self) -> None:
        while True:
            frame = await self._out.get()
            if not p.needs_ack(frame):
                await self._transmit(frame)
                continue
            for attempt in range(1, WRITE_ATTEMPTS + 1):
                self._ack_event.clear()
                self._ack_expected = frame.checksum
                await self._transmit(frame)
                sent = time.monotonic()
                try:
                    await asyncio.wait_for(self._ack_event.wait(), ACK_TIMEOUT)
                except TimeoutError:
                    _LOGGER.debug(
                        "No ack (0x%02x) for write %s within %d ms, attempt %d/%d",
                        frame.checksum, p.describe(frame), ACK_TIMEOUT * 1000,
                        attempt, WRITE_ATTEMPTS,
                    )
                    continue
                self.writes_acked += 1
                _LOGGER.debug(
                    "Ack 0x%02x for write of register 0x%02x (%s) after %.0f ms, attempt %d",
                    frame.checksum, frame.register, p.register_name(frame.register),
                    (time.monotonic() - sent) * 1000, attempt,
                )
                break
            else:
                self.writes_unacked += 1
                _LOGGER.warning(
                    "Vallox mainboard did not acknowledge write of register 0x%02x (%s) "
                    "after %d attempts",
                    frame.register, p.register_name(frame.register), WRITE_ATTEMPTS,
                )
            self._ack_expected = None

    async def _transmit(self, frame: p.Frame) -> None:
        # Wait for the bus to be quiet before sending.
        while (wait := BUS_QUIET - (time.monotonic() - self._last_activity)) > 0:
            await asyncio.sleep(wait)
        assert self._writer is not None
        self._writer.write(frame.to_bytes())
        await self._writer.drain()
        self._last_activity = time.monotonic()
        if frame.register == 0:
            _, attempt = self._pending_queries.get(frame.value, (None, 1))
            self._pending_queries[frame.value] = (self._last_activity, attempt)
            _BUS_LOGGER.debug("TX %s", p.describe(frame))
        else:
            _LOGGER.debug("TX %s", p.describe(frame))

    async def _poller(self) -> None:
        last_full = time.monotonic()
        while True:
            await asyncio.sleep(FAN_SPEED_INTERVAL)
            now = time.monotonic()
            if now - last_full >= FULL_REFRESH_INTERVAL:
                last_full = now
                self.query_all()
                self._notify_stale(now)
            else:
                self.query(p.REG_CURRENT_FAN_SPEED)

    async def _query_watchdog(self) -> None:
        while True:
            await asyncio.sleep(QUERY_CHECK_INTERVAL)
            self._check_queries(time.monotonic())

    @callback
    def _check_queries(self, now: float) -> None:
        """Repeat queries that got no answer; report those that never do."""
        unanswered = []
        for reg, (sent, attempt) in list(self._pending_queries.items()):
            if sent is None or now - sent <= QUERY_TIMEOUT:
                continue
            if attempt < QUERY_ATTEMPTS:
                self.queries_retried += 1
                self._pending_queries[reg] = (None, attempt + 1)
                _LOGGER.debug(
                    "No response to query of 0x%02x (%s), attempt %d/%d",
                    reg, p.register_name(reg), attempt, QUERY_ATTEMPTS,
                )
                self.query(reg)
            else:
                del self._pending_queries[reg]
                unanswered.append(reg)
        if unanswered:
            self.queries_unanswered += len(unanswered)
            _LOGGER.debug(
                "No response to queries after %d attempts: %s",
                QUERY_ATTEMPTS,
                ", ".join(f"0x{reg:02x} ({p.register_name(reg)})" for reg in sorted(unanswered)),
            )

    @callback
    def _notify_stale(self, now: float) -> None:
        """Let entities whose value went stale re-evaluate availability."""
        for reg, ts in self.updated.items():
            if STALE_AFTER <= now - ts < STALE_AFTER + FULL_REFRESH_INTERVAL:
                _LOGGER.info(
                    "No value for register 0x%02x (%s) in %d min, entities unavailable",
                    reg, p.register_name(reg), STALE_AFTER // 60,
                )
                async_dispatcher_send(self.hass, signal_update(self.entry_id, reg))

    @callback
    def _handle_frame(self, frame: p.Frame) -> None:
        self.frames_received += 1
        self._last_frame = frame
        _BUS_LOGGER.debug("Frame %s", p.describe(frame))
        if frame.source == self.client_id:
            return  # our own echo
        if not (self.monitor or p.is_for_client(frame, self.client_id)):
            return
        reg = frame.register
        if reg not in KNOWN_REGISTERS:
            if reg != 0:
                _LOGGER.debug("Ignoring unknown register in %s", p.describe(frame))
            return
        if frame.source == p.ADDR_MAINBOARD_1:
            self._pending_queries.pop(reg, None)
        now = time.monotonic()
        was_fresh = self.is_fresh(reg)
        changed = self.values.get(reg) != frame.value
        self.values[reg] = frame.value
        self.updated[reg] = now
        if changed or not was_fresh:
            _LOGGER.debug(
                "Register 0x%02x (%s) = 0x%02x%s",
                reg, p.register_name(reg), frame.value,
                "" if changed else " (refreshed)",
            )
            async_dispatcher_send(self.hass, signal_update(self.entry_id, reg))

    @callback
    def _set_connected(self, connected: bool) -> None:
        if self.connected != connected:
            self.connected = connected
            if not connected:
                # Values must be read again after a reconnect.
                self.updated.clear()
            async_dispatcher_send(self.hass, signal_availability(self.entry_id))
