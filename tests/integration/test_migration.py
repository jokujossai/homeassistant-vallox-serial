"""Entity takeover from an MQTT gateway or another integration."""

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vallox_serial import migration
from custom_components.vallox_serial import protocol as p
from custom_components.vallox_serial.const import (
    CONF_MIGRATION,
    CONF_MIGRATION_SOURCE,
    CONF_SERIAL_PORT,
    DOMAIN,
)

from .conftest import make_entry
from .test_integration import eid, reply, settle, setup


def mqtt_device(hass: HomeAssistant):
    """Device as created by an MQTT gateway using vallox_* unique_ids."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    mqtt_entry = MockConfigEntry(domain="mqtt")
    mqtt_entry.add_to_hass(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=mqtt_entry.entry_id, identifiers={("mqtt", "vallox")},
        name="Vallox Digit SE",
    )
    for domain, uid, object_id in (
        ("sensor", "vallox_temp_outdoor", "ulkolampotila"),
        ("number", "vallox_current_fan_speed", "nykyinen_puhallinnopeus"),
        ("sensor", "something_unknown", "tuntematon"),
    ):
        ent_reg.async_get_or_create(
            domain, "mqtt", uid, suggested_object_id=object_id,
            config_entry=mqtt_entry, device_id=device.id,
        )
    return device


def other_integration_device(hass: HomeAssistant):
    """Device of another Vallox integration with different unique_ids."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    other = MockConfigEntry(domain="helios_vallox_ventilation")
    other.add_to_hass(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("helios_vallox_ventilation", "x")},
        name="Ventilation",
    )
    created = {}
    for domain, uid, name in (
        ("sensor", "abc_temperature_outdoor_air", "Outdoor air temperature"),
        ("sensor", "abc_temperature_supply_air", "Supply air temperature"),
        ("sensor", "abc_temperature_extract_air", "Extract air temperature"),
        ("sensor", "abc_temperature_exhaust_air", "Exhaust air temperature"),
        ("sensor", "abc_co2", "CO2"),
        ("sensor", "abc_co2_setpoint", "CO2 setpoint"),
        ("fan", "abc_fan", "Ventilation"),
    ):
        created[uid] = ent_reg.async_get_or_create(
            domain, "helios_vallox_ventilation", uid, config_entry=other,
            device_id=device.id, original_name=name,
        )
    return device, created


async def test_mapping_suggestion_same_unique_id(hass: HomeAssistant) -> None:
    device = mqtt_device(hass)
    assert migration.suggest_device(hass) == device.id
    assert migration.suggest_mapping(hass, device.id) == {
        "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
        "sensor.tuntematon": migration.SKIP,
        "sensor.ulkolampotila": "vallox_temp_outdoor",
    }


async def test_mapping_suggestion_other_integration(hass: HomeAssistant) -> None:
    device, created = other_integration_device(hass)
    suggestion = migration.suggest_mapping(hass, device.id)
    by_uid = {created[uid].entity_id: uid for uid in created}
    result = {by_uid[k]: v for k, v in suggestion.items()}
    assert result == {
        "abc_temperature_outdoor_air": "vallox_temp_outdoor",
        "abc_temperature_supply_air": "vallox_temp_supply",
        "abc_temperature_extract_air": "vallox_temp_exhaust_in",
        "abc_temperature_exhaust_air": "vallox_temp_exhaust_out",
        "abc_co2": "vallox_co2",
        "abc_co2_setpoint": migration.SKIP,
    }  # fan: other entity type, not offered


async def test_migration_applied_on_setup(hass: HomeAssistant, bus) -> None:
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    device = mqtt_device(hass)
    area = ar.async_get(hass).async_create("Tekninen tila")
    dev_reg.async_update_device(device.id, area_id=area.id)
    ent_reg.async_update_entity("sensor.ulkolampotila", name="Ulkona", aliases={"ulko"})
    hass.states.async_set("sensor.ulkolampotila", "5")

    entry = make_entry(
        migration={
            "sensor.ulkolampotila": "vallox_temp_outdoor",
            "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
        },
        source=device.id,
    )
    await setup(hass, bus, entry)

    new = ent_reg.async_get("sensor.ulkolampotila")
    assert new.platform == DOMAIN and new.unique_id == "vallox_temp_outdoor"
    assert new.name == "Ulkona" and new.aliases == {"ulko"}
    assert eid(hass, "number", "vallox_current_fan_speed") == "number.nykyinen_puhallinnopeus"
    # unmapped entity stays with MQTT, so the MQTT device is kept
    assert ent_reg.async_get("sensor.tuntematon").platform == "mqtt"
    assert dev_reg.async_get(device.id) is not None
    (new_device,) = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert new_device.area_id == area.id
    # mapping is applied once and removed from the entry
    assert CONF_MIGRATION not in entry.data and CONF_MIGRATION_SOURCE not in entry.data

    bus.feed(reply(p.REG_OUTDOOR_TEMP, 100))
    await settle(hass)
    assert hass.states.get("sensor.ulkolampotila").state == "0"


async def test_empty_mqtt_device_removed(hass: HomeAssistant, bus) -> None:
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    device = mqtt_device(hass)
    ent_reg.async_remove("sensor.tuntematon")
    await setup(hass, bus, make_entry(
        migration={
            "sensor.ulkolampotila": "vallox_temp_outdoor",
            "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
        },
        source=device.id,
    ))
    assert dev_reg.async_get(device.id) is None


async def test_migration_from_disabled_integration(hass: HomeAssistant, bus) -> None:
    """Entities disabled with their (old) integration are enabled again."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    device, created = other_integration_device(hass)
    old = created["abc_temperature_outdoor_air"]
    ent_reg.async_update_entity(
        old.entity_id, disabled_by=er.RegistryEntryDisabler.CONFIG_ENTRY
    )
    await setup(hass, bus, make_entry(
        migration={old.entity_id: "vallox_temp_outdoor"}, source=device.id,
    ))
    new = ent_reg.async_get(old.entity_id)
    assert new.platform == DOMAIN
    assert new.disabled_by is None
    # device of another integration is not removed by us
    assert dev_reg.async_get(device.id) is not None


async def test_config_flow_with_migration(hass: HomeAssistant) -> None:
    device = mqtt_device(hass)
    with (
        patch("custom_components.vallox_serial.config_flow._list_ports", return_value=[]),
        patch("custom_components.vallox_serial.config_flow._test_port"),
        patch("custom_components.vallox_serial.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_SERIAL_PORT: "/dev/ttyUSB0", "enable_write": False, "speed_min": 1,
             "client_id": 39, "monitor": False},
        )
        assert result["step_id"] == "migrate_source"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"source_device": device.id}
        )
        assert result["step_id"] == "migrate_entities"
        assert result["description_placeholders"]["count"] == "2"

        # duplicate target is rejected
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "sensor.ulkolampotila": "vallox_temp_outdoor",
                "sensor.tuntematon": "vallox_temp_outdoor",
                "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
            },
        )
        assert result["errors"] == {"base": "duplicate_target"}

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "sensor.ulkolampotila": "vallox_temp_outdoor",
                "sensor.tuntematon": migration.SKIP,
                "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_MIGRATION] == {
        "sensor.ulkolampotila": "vallox_temp_outdoor",
        "number.nykyinen_puhallinnopeus": "vallox_current_fan_speed",
    }
    assert result["data"][CONF_MIGRATION_SOURCE] == device.id


async def test_config_flow_device_without_entities(hass: HomeAssistant) -> None:
    dev_reg = dr.async_get(hass)
    other = MockConfigEntry(domain="zha")
    other.add_to_hass(hass)
    empty = dev_reg.async_get_or_create(config_entry_id=other.entry_id, identifiers={("zha", "1")})
    with (
        patch("custom_components.vallox_serial.config_flow._list_ports", return_value=[]),
        patch("custom_components.vallox_serial.config_flow._test_port"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_SERIAL_PORT: "/dev/ttyUSB0", "enable_write": False, "speed_min": 1,
             "client_id": 39, "monitor": False},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"source_device": empty.id}
        )
    assert result["errors"] == {"source_device": "no_entities"}
