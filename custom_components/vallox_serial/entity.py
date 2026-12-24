"""Base entity for Vallox serial."""

from __future__ import annotations

from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import (
    DEVICE_IDENTIFIER,
    DEVICE_MODEL,
    DEVICE_NAME,
    DOMAIN,
    MANUFACTURER,
    signal_availability,
    signal_update,
)
from .entity_defs import ValloxEntityDef
from .hub import ValloxHub


class ValloxEntity(Entity):
    """Entity backed by one or more Vallox registers."""

    _attr_should_poll = False
    # Like MQTT discovery entities: entity name is prefixed by the device name
    # ("Vallox Digit SE Ulkolämpötila", sensor.vallox_digit_se_ulkolampotila).
    _attr_has_entity_name = True

    def __init__(self, hub: ValloxHub, definition: ValloxEntityDef) -> None:
        self.hub = hub
        self.definition = definition
        self._attr_unique_id = definition.unique_id
        self._attr_name = definition.name
        self._attr_icon = definition.icon
        self._attr_entity_registry_enabled_default = definition.enabled_default
        if definition.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DEVICE_IDENTIFIER)},
            manufacturer=MANUFACTURER,
            name=DEVICE_NAME,
            model=DEVICE_MODEL,
        )

    @property
    def available(self) -> bool:
        if not all(self.hub.is_fresh(reg) for reg in self.definition.registers):
            return False
        return self._value() is not None

    def _value(self) -> Any:
        try:
            return self.definition.value_fn(self.hub.values)
        except KeyError:
            return None

    async def async_added_to_hass(self) -> None:
        for reg in self.definition.triggers or self.definition.registers:
            self.async_on_remove(
                async_dispatcher_connect(
                    self.hass,
                    signal_update(self.hub.entry_id, reg),
                    self.async_write_ha_state,
                )
            )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_availability(self.hub.entry_id),
                self.async_write_ha_state,
            )
        )
