"""Binary sensors for Vallox serial."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ValloxEntity
from .entity_defs import BINARY_SENSORS, ValloxEntityDef
from .hub import ValloxHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: ValloxHub = entry.runtime_data
    async_add_entities(ValloxBinarySensor(hub, d) for d in BINARY_SENSORS)


class ValloxBinarySensor(ValloxEntity, BinarySensorEntity):
    def __init__(self, hub: ValloxHub, definition: ValloxEntityDef) -> None:
        super().__init__(hub, definition)
        if definition.device_class:
            self._attr_device_class = BinarySensorDeviceClass(definition.device_class)

    @property
    def is_on(self) -> bool | None:
        return self._value()
