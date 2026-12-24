"""Config flow for Vallox serial."""

from __future__ import annotations

import contextlib
import os
from typing import Any

import serial
import serial.tools.list_ports
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, selector

from .const import (
    CONF_CLIENT_ID,
    CONF_ENABLE_WRITE,
    CONF_MIGRATION,
    CONF_MIGRATION_SOURCE,
    CONF_MONITOR,
    CONF_SERIAL_PORT,
    CONF_SPEED_MIN,
    DEFAULT_SERIAL_PORT,
    DEFAULT_SPEED_MIN,
    DOMAIN,
    MIGRATION_DOCS_URL,
)
from . import migration
from .entity_defs import ALL_DEFS
from .protocol import DEFAULT_CLIENT_ID, MAX_CLIENT_ID, MIN_CLIENT_ID


CONF_SOURCE_DEVICE = "source_device"


def _list_ports() -> list[str]:
    """Serial ports, stable /dev/serial/by-id paths first."""
    ports: list[str] = []
    by_id = "/dev/serial/by-id"
    with contextlib.suppress(OSError):
        ports.extend(os.path.join(by_id, name) for name in sorted(os.listdir(by_id)))
    ports.extend(port.device for port in serial.tools.list_ports.comports())
    return ports


def _test_port(port: str) -> None:
    # exclusive: fail instead of sharing a port another program holds locked.
    ser = serial.serial_for_url(port, baudrate=9600, timeout=1, exclusive=True)
    ser.close()


async def _validate(hass: HomeAssistant, port: str) -> str | None:
    try:
        await hass.async_add_executor_job(_test_port, port)
    except (serial.SerialException, OSError, ValueError):
        return "cannot_connect"
    return None


def _options_schema(hass_ports: list[str], current: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SERIAL_PORT, default=current.get(CONF_SERIAL_PORT, DEFAULT_SERIAL_PORT)
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=hass_ports, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN
                )
            ),
            vol.Required(
                CONF_ENABLE_WRITE, default=current.get(CONF_ENABLE_WRITE, False)
            ): bool,
            vol.Required(
                CONF_SPEED_MIN, default=current.get(CONF_SPEED_MIN, DEFAULT_SPEED_MIN)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=8, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
            vol.Required(
                CONF_CLIENT_ID, default=current.get(CONF_CLIENT_ID, DEFAULT_CLIENT_ID)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_CLIENT_ID, max=MAX_CLIENT_ID, step=1, mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(CONF_MONITOR, default=current.get(CONF_MONITOR, False)): bool,
        }
    )


def _normalize(user_input: dict[str, Any]) -> dict[str, Any]:
    data = dict(user_input)
    data[CONF_SPEED_MIN] = int(data[CONF_SPEED_MIN])
    data[CONF_CLIENT_ID] = int(data[CONF_CLIENT_ID])
    return data


class ValloxSerialConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._options: dict[str, Any] = {}
        self._source_device: str | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        # Fixed device identifier: one unit per Home Assistant instance.
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        if user_input is not None:
            if (error := await _validate(self.hass, user_input[CONF_SERIAL_PORT])) is None:
                options = _normalize(user_input)
                self._data = {CONF_SERIAL_PORT: options.pop(CONF_SERIAL_PORT)}
                self._options = options
                return await self.async_step_migrate_source()
            errors[CONF_SERIAL_PORT] = error

        ports = await self.hass.async_add_executor_job(_list_ports)
        return self.async_show_form(
            step_id="user", data_schema=_options_schema(ports, user_input or {}), errors=errors
        )

    async def async_step_migrate_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionally pick a device whose entities this integration takes over."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (device_id := user_input.get(CONF_SOURCE_DEVICE)):
                return self._create()
            if any(
                e.domain in ALL_DEFS for e in migration.source_entities(self.hass, device_id)
            ):
                self._source_device = device_id
                return await self.async_step_migrate_entities()
            errors[CONF_SOURCE_DEVICE] = "no_entities"

        suggested = migration.suggest_device(self.hass)
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SOURCE_DEVICE, description={"suggested_value": suggested}
                ): selector.DeviceSelector(),
            }
        )
        return self.async_show_form(
            step_id="migrate_source",
            data_schema=schema,
            errors=errors,
            description_placeholders={"docs_url": MIGRATION_DOCS_URL},
        )

    async def async_step_migrate_entities(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Map each entity of the source device to an entity of this integration."""
        assert self._source_device is not None
        entries = migration.source_entities(self.hass, self._source_device)
        migratable = [e for e in entries if e.domain in ALL_DEFS]
        other = [e.entity_id for e in entries if e.domain not in ALL_DEFS]

        errors: dict[str, str] = {}
        if user_input is not None:
            targets = [uid for uid in user_input.values() if uid != migration.SKIP]
            if len(targets) != len(set(targets)):
                errors["base"] = "duplicate_target"
            else:
                mapping = {k: v for k, v in user_input.items() if v != migration.SKIP}
                if mapping:
                    self._data[CONF_MIGRATION] = mapping
                    self._data[CONF_MIGRATION_SOURCE] = self._source_device
                return self._create()

        defaults = user_input or migration.suggest_mapping(self.hass, self._source_device)
        schema: dict[Any, Any] = {}
        for entry in migratable:
            options = [selector.SelectOptionDict(value=migration.SKIP, label="— skip —")] + [
                selector.SelectOptionDict(value=d.unique_id, label=f"{d.name} ({d.unique_id})")
                for d in migration.target_defs(entry.domain)
            ]
            schema[
                vol.Required(entry.entity_id, default=defaults.get(entry.entity_id, migration.SKIP))
            ] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )

        device = dr.async_get(self.hass).async_get(self._source_device)
        return self.async_show_form(
            step_id="migrate_entities",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "device": (device.name_by_user or device.name or "") if device else "",
                "count": str(sum(1 for v in defaults.values() if v != migration.SKIP)),
                "not_migratable": ", ".join(other) or "-",
                "docs_url": MIGRATION_DOCS_URL,
            },
        )

    @callback
    def _create(self) -> ConfigFlowResult:
        return self.async_create_entry(title="Vallox", data=self._data, options=self._options)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ValloxSerialOptionsFlow()


class ValloxSerialOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            if (error := await _validate_if_changed(self, user_input)) is None:
                return self.async_create_entry(data=_normalize(user_input))
            errors[CONF_SERIAL_PORT] = error
            current = user_input

        ports = await self.hass.async_add_executor_job(_list_ports)
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(ports, current), errors=errors
        )


async def _validate_if_changed(flow: ValloxSerialOptionsFlow, user_input: dict[str, Any]) -> str | None:
    entry = flow.config_entry
    current_port = entry.options.get(CONF_SERIAL_PORT, entry.data.get(CONF_SERIAL_PORT))
    if user_input[CONF_SERIAL_PORT] == current_port:
        # The integration itself holds the port open, do not re-test it.
        return None
    return await _validate(flow.hass, user_input[CONF_SERIAL_PORT])
