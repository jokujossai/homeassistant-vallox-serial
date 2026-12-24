"""Vallox ventilation over RS485 serial, without MQTT."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_CLIENT_ID,
    CONF_ENABLE_WRITE,
    CONF_MIGRATION,
    CONF_MIGRATION_SOURCE,
    CONF_MONITOR,
    CONF_SERIAL_PORT,
)
from .hub import ValloxHub
from .migration import async_apply_migration
from .protocol import DEFAULT_CLIENT_ID

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SENSOR]

type ValloxConfigEntry = ConfigEntry[ValloxHub]


def _opt(entry: ConfigEntry, key: str, default=None):
    return entry.options.get(key, entry.data.get(key, default))


async def async_setup_entry(hass: HomeAssistant, entry: ValloxConfigEntry) -> bool:
    if mapping := entry.data.get(CONF_MIGRATION):
        # One-time takeover chosen in the config flow, before entities exist.
        moved = async_apply_migration(
            hass, entry, mapping, entry.data.get(CONF_MIGRATION_SOURCE)
        )
        _LOGGER.info("Took over %s entities", moved)
        data = {
            k: v for k, v in entry.data.items()
            if k not in (CONF_MIGRATION, CONF_MIGRATION_SOURCE)
        }
        hass.config_entries.async_update_entry(entry, data=data)

    hub = ValloxHub(
        hass,
        entry.entry_id,
        port=_opt(entry, CONF_SERIAL_PORT),
        client_id=int(_opt(entry, CONF_CLIENT_ID, DEFAULT_CLIENT_ID)),
        enable_write=bool(_opt(entry, CONF_ENABLE_WRITE, False)),
        monitor=bool(_opt(entry, CONF_MONITOR, False)),
    )
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hub.start()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ValloxConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and (hub := getattr(entry, "runtime_data", None)) is not None:
        await hub.stop()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ValloxConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
