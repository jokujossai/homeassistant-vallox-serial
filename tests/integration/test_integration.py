"""End-to-end tests against a real Home Assistant core with a fake serial bus."""

import asyncio

import pytest
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vallox_serial import protocol as p
from custom_components.vallox_serial.const import (
    CONF_ENABLE_WRITE,
    CONF_SERIAL_PORT,
    DOMAIN,
)

from .conftest import make_entry

MAIN = p.ADDR_MAINBOARD_1
ME = p.DEFAULT_CLIENT_ID


def reply(register: int, value: int, dst: int = ME) -> p.Frame:
    return p.Frame(p.SYSTEM, MAIN, dst, register, value)


async def setup(hass: HomeAssistant, bus, entry=None):
    entry = entry or make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await bus.opened.wait()
    await settle(hass)
    return entry


async def settle(hass: HomeAssistant) -> None:
    """Let the hub's background reader/sender tasks run."""
    for _ in range(5):
        await hass.async_block_till_done()
        for _ in range(10):
            await asyncio.sleep(0)


def eid(hass, platform, uid):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, uid)


async def test_values_and_initial_queries(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus)
    temp = eid(hass, "sensor", "vallox_temp_outdoor")
    # No value yet -> unavailable
    assert hass.states.get(temp).state == STATE_UNAVAILABLE

    bus.feed(
        reply(p.REG_OUTDOOR_TEMP, 100),
        reply(p.REG_IO08, 0x08),  # supply motor bit set = stopped
        reply(p.REG_CURRENT_FAN_SPEED, 0x07),
        reply(p.REG_RH1, 0x33 + 102),  # 50 %
    )
    await settle(hass)

    assert hass.states.get(temp).state == "0"
    assert hass.states.get(temp).attributes["unit_of_measurement"] == "°C"
    assert hass.states.get(eid(hass, "binary_sensor", "vallox_io8_flag_motor_in")).state == STATE_OFF
    assert hass.states.get(eid(hass, "binary_sensor", "vallox_io8_motor_out")).state == STATE_ON
    assert hass.states.get(eid(hass, "number", "vallox_current_fan_speed")).state == "3"
    assert hass.states.get(eid(hass, "sensor", "vallox_rh_1")).state == "50.0"

    queried = {f.value for f in bus.writer.frames() if f.register == 0 and f.destination == MAIN}
    assert queried == set(p.ALL_REGISTERS)


async def test_frames_for_other_panels_ignored(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus)
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100, dst=p.ADDR_PANEL_1))
    await settle(hass)
    assert hass.states.get(eid(hass, "sensor", "vallox_temp_outdoor")).state == STATE_UNAVAILABLE


async def test_set_fan_speed(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus)
    bus.feed(reply(p.REG_CURRENT_FAN_SPEED, 0x01))
    await settle(hass)
    bus.writer.written.clear()

    entity_id = eid(hass, "number", "vallox_current_fan_speed")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": 4}, blocking=True
    )
    await settle(hass)

    writes = [(f.destination, f.register, f.value) for f in bus.writer.frames()]
    assert (MAIN, p.REG_CURRENT_FAN_SPEED, 0x0F) in writes
    assert (p.ADDR_PANELS, p.REG_CURRENT_FAN_SPEED, 0x0F) in writes
    assert (MAIN, 0, p.REG_CURRENT_FAN_SPEED) in writes  # verify query


async def test_set_fan_speed_write_disabled(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus, make_entry(enable_write=False))
    bus.feed(reply(p.REG_CURRENT_FAN_SPEED, 0x01))
    await settle(hass)
    bus.writer.written.clear()
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": eid(hass, "number", "vallox_current_fan_speed"), "value": 4},
            blocking=True,
        )
    await settle(hass)
    assert not [f for f in bus.writer.frames() if f.register != 0]


async def test_disconnect_marks_unavailable_and_reconnects(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus)
    temp = eid(hass, "sensor", "vallox_temp_outdoor")
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))
    await settle(hass)
    assert hass.states.get(temp).state == "0"

    bus.opened.clear()
    bus.disconnect()
    await settle(hass)
    assert hass.states.get(temp).state == STATE_UNAVAILABLE

    await bus.opened.wait()  # reconnected
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 110))
    await settle(hass)
    assert hass.states.get(temp).state != STATE_UNAVAILABLE


async def test_unchanged_value_stays_available(hass: HomeAssistant, bus) -> None:
    """The old add-on problem: values that never change went unavailable."""
    from custom_components.vallox_serial import hub as hub_mod

    entry = await setup(hass, bus)
    hub = entry.runtime_data
    temp = eid(hass, "sensor", "vallox_temp_outdoor")
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))
    await settle(hass)

    # Pretend the value is 1 h old: entity unavailable until the next refresh answers.
    hub.updated[p.REG_OUTDOOR_TEMP] -= 3600
    hub._notify_stale(hub.updated[p.REG_OUTDOOR_TEMP] + hub_mod.STALE_AFTER)
    await settle(hass)
    assert hass.states.get(temp).state == STATE_UNAVAILABLE

    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))  # same value again
    await settle(hass)
    assert hass.states.get(temp).state == "0"


async def test_entity_ids_without_migration(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus, make_entry())
    # Same naming as current MQTT discovery entities: device name + entity name
    assert eid(hass, "sensor", "vallox_temp_outdoor") == "sensor.vallox_digit_se_ulkolampotila"
    assert eid(hass, "number", "vallox_current_fan_speed") == "number.vallox_digit_se_nykyinen_puhallinnopeus"


async def test_unload(hass: HomeAssistant, bus) -> None:
    entry = await setup(hass, bus)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await settle(hass)
    assert bus.writer.closed


async def test_config_flow(hass: HomeAssistant) -> None:
    with (
        patch("custom_components.vallox_serial.config_flow._list_ports", return_value=["/dev/ttyUSB0"]),
        patch("custom_components.vallox_serial.config_flow._test_port"),
        patch("custom_components.vallox_serial.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_SERIAL_PORT: "/dev/ttyUSB0", CONF_ENABLE_WRITE: True, "speed_min": 2,
             "client_id": 39, "monitor": False},
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "migrate_source"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_SERIAL_PORT: "/dev/ttyUSB0"}
    assert result["options"]["speed_min"] == 2
    assert result["options"][CONF_ENABLE_WRITE] is True


async def test_config_flow_bad_port(hass: HomeAssistant) -> None:
    with (
        patch("custom_components.vallox_serial.config_flow._list_ports", return_value=[]),
        patch("custom_components.vallox_serial.config_flow._test_port", side_effect=OSError),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_SERIAL_PORT: "/dev/nope", CONF_ENABLE_WRITE: False, "speed_min": 1,
             "client_id": 39, "monitor": False},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_SERIAL_PORT: "cannot_connect"}


async def _set_speed(hass, bus, speed):
    bus.feed(reply(p.REG_CURRENT_FAN_SPEED, 0x01))  # entity needs a value to be available
    await settle(hass)
    bus.writer.written.clear()
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": eid(hass, "number", "vallox_current_fan_speed"), "value": speed},
        blocking=True,
    )
    for _ in range(30):
        await settle(hass)
        await asyncio.sleep(0.05)


async def test_write_acknowledged_once(hass: HomeAssistant, bus) -> None:
    entry = await setup(hass, bus)
    await settle(hass)
    bus.writer.written.clear()
    await _set_speed(hass, bus, 4)
    to_main = [f for f in bus.writer.frames() if f.destination == MAIN and f.register == 0x29]
    assert len(to_main) == 1
    assert entry.runtime_data.writes_unacked == 0


async def test_write_retried_without_ack(hass: HomeAssistant, bus) -> None:
    from custom_components.vallox_serial import hub as hub_mod

    entry = await setup(hass, bus)
    bus.auto_ack = False
    await settle(hass)
    bus.writer.written.clear()
    await _set_speed(hass, bus, 4)
    to_main = [f for f in bus.writer.frames() if f.destination == MAIN and f.register == 0x29]
    assert len(to_main) == hub_mod.WRITE_ATTEMPTS
    assert entry.runtime_data.writes_unacked == 1
    # panels (group address) are not acknowledged and sent once
    assert len([f for f in bus.writer.frames() if f.destination == p.ADDR_PANELS]) == 1


async def test_port_opened_exclusively(hass: HomeAssistant, bus) -> None:
    await setup(hass, bus)
    assert bus.open_kwargs["exclusive"] is True
    assert bus.open_kwargs["baudrate"] == 9600


async def test_co2_updates_only_on_low_byte(hass: HomeAssistant, bus) -> None:
    ent_reg = er.async_get(hass)
    entry = await setup(hass, bus)
    entity_id = eid(hass, "sensor", "vallox_co2")
    bus.opened.clear()
    ent_reg.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await bus.opened.wait()
    await settle(hass)
    entity_id = eid(hass, "sensor", "vallox_co2")

    bus.feed(reply(p.REG_CO2_HIGH, 0x03), reply(p.REG_CO2_LOW, 0xFF))
    await settle(hass)
    assert hass.states.get(entity_id).state == "1023"

    seen = []
    hass.bus.async_listen("state_changed", lambda e: seen.append(e.data["new_state"].state)
                          if e.data["entity_id"] == entity_id else None)
    # 1023 -> 1024: high byte first, then low; no 1279 spike in between
    bus.feed(reply(p.REG_CO2_HIGH, 0x04))
    await settle(hass)
    bus.feed(reply(p.REG_CO2_LOW, 0x00))
    await settle(hass)
    assert seen == ["1024"]


async def test_debug_logging_ack_and_unanswered(hass: HomeAssistant, bus, caplog) -> None:
    import logging

    from custom_components.vallox_serial import hub as hub_mod

    caplog.set_level(logging.DEBUG, logger="custom_components.vallox_serial")
    entry = await setup(hass, bus)
    await _set_speed(hass, bus, 4)
    assert "Ack 0x" in caplog.text
    assert "current_fan_speed" in caplog.text
    assert "TX 01 27 11 29 0f" in caplog.text
    assert "RX " in caplog.text  # bus logger

    hub = entry.runtime_data
    hub._pending_queries[0x07] = (0.0, hub_mod.QUERY_ATTEMPTS)
    hub._check_queries(hub_mod.QUERY_TIMEOUT + 1)
    assert "No response to queries after 3 attempts: 0x07 (io07)" in caplog.text
    assert hub.queries_unanswered > 0
    diag = hub.diagnostics()
    assert diag["writes_acked"] >= 1 and "pending_queries" in diag


def _queries_of(bus, register):
    return [f for f in bus.writer.frames() if f.register == 0 and f.value == register]


async def _wait(hass, seconds):
    for _ in range(int(seconds / 0.05)):
        await asyncio.sleep(0.05)
        await settle(hass)


async def test_unanswered_query_is_retried(hass: HomeAssistant, bus) -> None:
    from custom_components.vallox_serial import hub as hub_mod

    with (
        patch.object(hub_mod, "QUERY_TIMEOUT", 0.1),
        patch.object(hub_mod, "QUERY_CHECK_INTERVAL", 0.05),
    ):
        entry = await setup(hass, bus)
        hub = entry.runtime_data
        # the fake mainboard answers nothing: every query is sent QUERY_ATTEMPTS times
        await _wait(hass, 2)
        assert len(_queries_of(bus, p.REG_IO07)) == hub_mod.QUERY_ATTEMPTS
        assert hub.queries_unanswered == len(p.ALL_REGISTERS)
        assert hub.queries_retried == len(p.ALL_REGISTERS) * (hub_mod.QUERY_ATTEMPTS - 1)
        assert hub.diagnostics()["pending_queries"] == []


async def test_answered_retry_is_not_unanswered(hass: HomeAssistant, bus) -> None:
    from custom_components.vallox_serial import hub as hub_mod

    with (
        patch.object(hub_mod, "QUERY_TIMEOUT", 0.2),
        patch.object(hub_mod, "QUERY_CHECK_INTERVAL", 0.05),
    ):
        entry = await setup(hass, bus)
        hub = entry.runtime_data
        # wait until the first attempt timed out and the retry was sent
        for _ in range(100):
            if len(_queries_of(bus, p.REG_IO07)) >= 2:
                break
            await _wait(hass, 0.05)
        sent = len(_queries_of(bus, p.REG_IO07))
        assert 2 <= sent <= hub_mod.QUERY_ATTEMPTS
        bus.feed(reply(p.REG_IO07, 0x20))
        await _wait(hass, 1)
        assert len(_queries_of(bus, p.REG_IO07)) == sent  # no more retries
        assert "0x07" not in hub.diagnostics()["pending_queries"]
        assert hass.states.get(eid(hass, "binary_sensor", "vallox_io7_reheating")).state == STATE_ON
        # other registers stayed unanswered
        assert hub.queries_unanswered == len(p.ALL_REGISTERS) - 1


async def test_foreign_acks_are_not_discarded_bytes(hass: HomeAssistant, bus) -> None:
    entry = await setup(hass, bus)
    hub = entry.runtime_data
    panel_write = p.Frame(p.SYSTEM, 0x21, MAIN, p.REG_CURRENT_FAN_SPEED, 0x07)
    bus.feed(panel_write)
    bus.reader.feed_data(bytes([panel_write.checksum]))  # mainboard ack
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))
    bus.reader.feed_data(b"\x55")  # noise
    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))
    await settle(hass)
    assert hub.acks_seen == 1
    assert hub.bytes_discarded == 1
