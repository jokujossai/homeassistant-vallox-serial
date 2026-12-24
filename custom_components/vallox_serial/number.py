"""Fan speed number for Vallox serial."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_SPEED_MIN, DEFAULT_SPEED_MIN
from .entity import ValloxEntity
from .entity_defs import FAN_SPEED
from .hub import ValloxHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: ValloxHub = entry.runtime_data
    speed_min = int(entry.options.get(CONF_SPEED_MIN, DEFAULT_SPEED_MIN))
    async_add_entities([ValloxFanSpeed(hub, speed_min)])


class ValloxFanSpeed(ValloxEntity, NumberEntity):
    _attr_native_max_value = 8
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, hub: ValloxHub, speed_min: int) -> None:
        super().__init__(hub, FAN_SPEED)
        self._attr_native_min_value = speed_min

    @property
    def native_value(self) -> float | None:
        return self._value()

    async def async_set_native_value(self, value: float) -> None:
        if not self.hub.enable_write:
            raise HomeAssistantError(
                "Writing is disabled: enable it in the Vallox integration options"
            )
        speed = max(int(self.native_min_value), min(8, round(value)))
        self.hub.set_fan_speed(speed)
