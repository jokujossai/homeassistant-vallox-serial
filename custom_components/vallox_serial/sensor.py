"""Sensors for Vallox serial."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ValloxEntity
from .entity_defs import SENSORS, ValloxEntityDef
from .hub import ValloxHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: ValloxHub = entry.runtime_data
    async_add_entities(ValloxSensor(hub, d) for d in SENSORS)


class ValloxSensor(ValloxEntity, SensorEntity):
    def __init__(self, hub: ValloxHub, definition: ValloxEntityDef) -> None:
        super().__init__(hub, definition)
        if definition.device_class:
            self._attr_device_class = SensorDeviceClass(definition.device_class)
        if definition.state_class:
            self._attr_state_class = SensorStateClass(definition.state_class)
        self._attr_native_unit_of_measurement = definition.unit

    @property
    def native_value(self) -> Any:
        return self._value()
