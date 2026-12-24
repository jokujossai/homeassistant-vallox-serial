"""Entity definitions.

unique_ids are compatible with existing MQTT discovery entities for Vallox
RS485 gateways, so those entities can be taken over without changing
entity_ids.

This module has no Home Assistant imports so it can be tested standalone.
Device classes, units and state classes are plain strings that match the
Home Assistant enum values.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import protocol as p

# Entity categories: values that describe the current state of the unit are
# primary; read-only settings, internal control flags and installation details
# are diagnostic. Home Assistant reserves the config category for entities
# that change a setting.

Values = Mapping[int, int]
ValueFn = Callable[[Values], Any]


@dataclass(frozen=True, slots=True)
class ValloxEntityDef:
    """One entity."""

    unique_id: str
    name: str
    registers: tuple[int, ...]
    value_fn: ValueFn
    device_class: str | None = None
    unit: str | None = None
    state_class: str | None = None
    icon: str | None = None
    enabled_default: bool = True
    diagnostic: bool = False
    # Registers whose update refreshes the state (default: all registers).
    # Multi-byte values refresh only on their last byte to avoid publishing
    # a mix of a new high byte and an old low byte.
    triggers: tuple[int, ...] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _raw(reg: int) -> ValueFn:
    return lambda v: v[reg]


def _flag(reg: int, mask: int, invert: bool = False) -> ValueFn:
    return lambda v: p.flag(v[reg], mask) != invert


def _code(reg: int, code: int) -> ValueFn:
    return lambda v: v[reg] == code


def _temp(reg: int) -> ValueFn:
    return lambda v: p.value_to_temp(v[reg])


def _rh(reg: int) -> ValueFn:
    return lambda v: p.value_to_rh(v[reg])


def _speed(reg: int) -> ValueFn:
    return lambda v: p.value_to_speed(v[reg])


def _time(reg: int) -> ValueFn:
    return lambda v: p.value_to_time(v[reg])


def _bin(uid: str, name: str, reg: int, mask: int, device_class: str | None = None,
         invert: bool = False, diagnostic: bool = False) -> ValloxEntityDef:
    return ValloxEntityDef(uid, name, (reg,), _flag(reg, mask, invert),
                           device_class=device_class, diagnostic=diagnostic)


# 0x36 holds the number of the *latest* fault, so these stay on until
# another fault replaces the code.
def _fault(uid: str, name: str, code: int) -> ValloxEntityDef:
    return ValloxEntityDef(uid, name, (p.REG_FAULT_CODE,), _code(p.REG_FAULT_CODE, code),
                           device_class="problem")


def _temp_sensor(uid: str, name: str, reg: int, measurement: bool = True,
                 diagnostic: bool = False) -> ValloxEntityDef:
    return ValloxEntityDef(uid, name, (reg,), _temp(reg), device_class="temperature",
                           unit="°C", state_class="measurement" if measurement else None,
                           diagnostic=diagnostic)


def _rh_sensor(uid: str, name: str, reg: int, device_class: str | None = "humidity",
               measurement: bool = True, diagnostic: bool = False) -> ValloxEntityDef:
    return ValloxEntityDef(uid, name, (reg,), _rh(reg), device_class=device_class, unit="%",
                           state_class="measurement" if measurement else None,
                           diagnostic=diagnostic)


BINARY_SENSORS: tuple[ValloxEntityDef, ...] = (
    _bin("vallox_io7_reheating", "Jälkilämmitys", p.REG_IO07, p.IO07_REHEATING, "heat"),
    _bin("vallox_io8_summer_mode", "Peltimoottorin asento (kesä)", p.REG_IO08, p.IO08_SUMMER_MODE),
    _bin("vallox_io8_error_relay", "Vikatietorele", p.REG_IO08, p.IO08_ERROR_RELAY, diagnostic=True),
    # Vallox documentation: motor bits are 1 = off; "on" means the fan runs.
    _bin("vallox_io8_flag_motor_in", "Tulopuhallin", p.REG_IO08, p.IO08_MOTOR_IN, "running", invert=True),
    _bin("vallox_io8_preheating", "Etulämmitys", p.REG_IO08, p.IO08_PREHEATING, "heat"),
    _bin("vallox_io8_motor_out", "Poistopuhallin", p.REG_IO08, p.IO08_MOTOR_OUT, "running", invert=True),
    _bin("vallox_io8_fireplace_switch", "Takka/tehostuskytkin", p.REG_IO08, p.IO08_FIREPLACE_SWITCH),
    _bin("vallox_status_power", "Virtanäppäin", p.REG_STATUS, p.STATUS_POWER, "power"),
    _bin("vallox_co2_status_1", "CO2 anturi 1", p.REG_CO2_STATUS, p.CO2_SENSOR_1, diagnostic=True),
    _bin("vallox_co2_status_2", "CO2 anturi 2", p.REG_CO2_STATUS, p.CO2_SENSOR_2, diagnostic=True),
    _bin("vallox_co2_status_3", "CO2 anturi 3", p.REG_CO2_STATUS, p.CO2_SENSOR_3, diagnostic=True),
    _bin("vallox_co2_status_4", "CO2 anturi 4", p.REG_CO2_STATUS, p.CO2_SENSOR_4, diagnostic=True),
    _fault("vallox_fault_supply_sensor", "Tuloilma-anturivika", p.FAULT_SUPPLY_SENSOR),
    _fault("vallox_fault_co2_alarm", "Hiilidioksidihälytys", p.FAULT_CO2_ALARM),
    _fault("vallox_fault_outdoor_sensor", "Ulkoilma-anturivika", p.FAULT_OUTDOOR_SENSOR),
    _fault("vallox_fault_exhaust_in", "Poistoilma-anturivika", p.FAULT_EXHAUST_IN_SENSOR),
    _fault("vallox_fault_water_coil_freezing", "Vesipatterin jäätymisvaara", p.FAULT_WATER_COIL_FREEZING),
    _fault("vallox_fault_exhaust_out", "Jäteilma-anturivika", p.FAULT_EXHAUST_OUT_SENSOR),
    _bin("vallox_flags2_co2_higher_speed_req", "CO2 suurempi nopeus -pyyntö", p.REG_FLAGS02, p.FLAGS2_CO2_HIGHER_SPEED_REQ, diagnostic=True),
    _bin("vallox_flags2_co2_lower_speed_req", "CO2 pienempi nopeus -pyyntö", p.REG_FLAGS02, p.FLAGS2_CO2_LOWER_SPEED_REQ, diagnostic=True),
    _bin("vallox_flags2_rh_lower_speed_req", "%RH pienempi nopeus -pyyntö", p.REG_FLAGS02, p.FLAGS2_RH_LOWER_SPEED_REQ, diagnostic=True),
    _bin("vallox_flags2_switch_lower_speed_req", "Kytkin pien. nop. -pyyntö", p.REG_FLAGS02, p.FLAGS2_SWITCH_LOWER_SPEED_REQ, diagnostic=True),
    _bin("vallox_flags2_co2_alarm", "CO2 -hälytys", p.REG_FLAGS02, p.FLAGS2_CO2_ALARM, "problem"),
    _bin("vallox_flags2_cell_freeze_alarm", "Kennon jäätymishälytys", p.REG_FLAGS02, p.FLAGS2_CELL_FREEZE_ALARM, "problem"),
    _bin("vallox_flags4_water_coil_freezing_alert", "Vesipatterin jäätymisvaara", p.REG_FLAGS04, p.FLAGS4_WATER_COIL_FREEZING, "problem"),
    _bin("vallox_flags4_master", "slave(false)/master(true) valinta", p.REG_FLAGS04, p.FLAGS4_MASTER, diagnostic=True),
    # Documentation: bit 7, 0 = on, 1 = off. A function state, not the heater:
    # whether the preheater heats is the relay output, register 0x08 bit 4.
    _bin("vallox_flags5_preheating_status", "Etulämmityksen tilalippu", p.REG_FLAGS05, p.FLAGS5_PREHEATING_STATUS,
         invert=True, diagnostic=True),
    _bin("vallox_flags6_remote_control", "Kaukovalvontaohjaus", p.REG_FLAGS06, p.FLAGS6_REMOTE_CONTROL, diagnostic=True),
    _bin("vallox_flags6_fireplace_switch_activation", "Takkakykimen aktivointi", p.REG_FLAGS06, p.FLAGS6_ACTIVATE_FIREPLACE_SWITCH, diagnostic=True),
    _bin("vallox_flags6_fireplace_function_state", "Takka/tehostustoiminto", p.REG_FLAGS06, p.FLAGS6_FIREPLACE_FUNCTION),
    _bin("vallox_status_co2_key", "CO2 -näppäin", p.REG_STATUS, p.STATUS_CO2),
    _bin("vallox_status_rh_key", "%RH -näppäin", p.REG_STATUS, p.STATUS_RH),
    _bin("vallox_status_post_heating_key", "Jälkilämmityksen näppäin", p.REG_STATUS, p.STATUS_HEATING_MODE),
    _bin("vallox_status_filter_guard_led", "Suodatinvahdin merkkivalo", p.REG_STATUS, p.STATUS_FILTER, "problem"),
    _bin("vallox_status_post_heating_led", "Jälkilämmityksen merkkivalo", p.REG_STATUS, p.STATUS_HEATING, "heat"),
    _bin("vallox_status_fault_led", "Vian merkkivalo", p.REG_STATUS, p.STATUS_FAULT, "problem"),
    _bin("vallox_status_service_reminder", "Huoltomuistutin", p.REG_STATUS, p.STATUS_SERVICE, "problem"),
    _bin("vallox_program_automatic_humidity", "Kosteustason automaattihaku", p.REG_PROGRAM, p.PROGRAM_AUTOMATIC_HUMIDITY, diagnostic=True),
    _bin("vallox_program_fireplace_switch", "tehostus(on)/takkakytkimen(off) tila", p.REG_PROGRAM, p.PROGRAM_BOOST_SWITCH, diagnostic=True),
    _bin("vallox_program_water", "Vesi(on)/sähköpatterimalli(off)", p.REG_PROGRAM, p.PROGRAM_WATER, diagnostic=True),
    _bin("vallox_program_cascade_control", "Kaskadisäätö", p.REG_PROGRAM, p.PROGRAM_CASCADE_CONTROL, diagnostic=True),
    _bin("vallox_program2_max_speed", "Maksiminopeuden rajoitus", p.REG_PROGRAM2, p.PROGRAM2_MAXIMUM_SPEED_LIMIT, diagnostic=True),
)

SENSORS: tuple[ValloxEntityDef, ...] = (
    _rh_sensor("vallox_rh_max", "Nykyinen maksimi ilmankosteus", p.REG_MAX_RH),
    ValloxEntityDef("vallox_message", "Milliampeeri-/jänniteviesti", (p.REG_MESSAGE,), _raw(p.REG_MESSAGE),
                    diagnostic=True),
    _rh_sensor("vallox_rh_1", "%RH #1", p.REG_RH1),
    _rh_sensor("vallox_rh_2", "%RH #2", p.REG_RH2),
    _temp_sensor("vallox_temp_outdoor", "Ulkolämpötila", p.REG_OUTDOOR_TEMP),
    _temp_sensor("vallox_temp_exhaust_out", "Jäteilman lämpötila", p.REG_EXHAUST_OUT_TEMP),
    _temp_sensor("vallox_temp_exhaust_in", "Poistoilman lämpötila", p.REG_EXHAUST_IN_TEMP),
    _temp_sensor("vallox_temp_supply", "Tuloilman lämpötila", p.REG_SUPPLY_TEMP),
    ValloxEntityDef("vallox_post_heating_on_time", "Jälilämmityksen ON-laskuri", (p.REG_POST_HEATING_ON_TIME,),
                    _time(p.REG_POST_HEATING_ON_TIME), unit="%", state_class="measurement"),
    ValloxEntityDef("vallox_post_heating_off_time", "Jälkilämmityksen OFF-aika", (p.REG_POST_HEATING_OFF_TIME,),
                    _time(p.REG_POST_HEATING_OFF_TIME), unit="%", state_class="measurement"),
    _temp_sensor("vallox_post_heating_target_temp", "Jäkilämmityksen kohdearvo", p.REG_POST_HEATING_TARGET),
    ValloxEntityDef("vallox_fireplace_switch_counter", "Takka/tehostuskytkimen laskuri", (p.REG_FIREPLACE_COUNTER,),
                    _raw(p.REG_FIREPLACE_COUNTER), unit="min", icon="mdi:fireplace"),
    _temp_sensor("vallox_post_heating_set_point", "Jälkilämmityksen asetusarvo", p.REG_POST_HEATING_SETPOINT,
                 measurement=False, diagnostic=True),
    ValloxEntityDef("vallox_max_fan_speed", "Maksimipuhallinnopeus", (p.REG_MAX_FAN_SPEED,),
                    _speed(p.REG_MAX_FAN_SPEED), icon="mdi:fan", diagnostic=True),
    ValloxEntityDef("vallox_service_reminder_interval", "Huoltomuistuttimen aikaväli", (p.REG_SERVICE_INTERVAL,),
                    _raw(p.REG_SERVICE_INTERVAL), unit="kk", icon="mdi:calendar-clock", diagnostic=True),
    _temp_sensor("vallox_pre_heating_switching", "Etulämmityksen kytkentälämpötila", p.REG_PREHEATING_TEMP,
                 measurement=False, diagnostic=True),
    ValloxEntityDef("vallox_default_fan_speed", "Peruspuhallinnopeus", (p.REG_DEFAULT_FAN_SPEED,),
                    _speed(p.REG_DEFAULT_FAN_SPEED), icon="mdi:fan", diagnostic=True),
    ValloxEntityDef("vallox_service_reminder_counter", "Huoltomuistuttimen kuukausilaskuri", (p.REG_SERVICE_COUNTER,),
                    _raw(p.REG_SERVICE_COUNTER), unit="kk", icon="mdi:calendar-clock"),
    _rh_sensor("vallox_rh_base", "Peruskosteustaso", p.REG_BASIC_HUMIDITY, device_class=None, measurement=False,
               diagnostic=True),
    _temp_sensor("vallox_cell_bypass_temp", "Kennonohituksen toimintalämpötila", p.REG_BYPASS_TEMP,
                 measurement=False, diagnostic=True),
    ValloxEntityDef("vallox_supply_fan_control_setpoint", "Tasaviratuloilmapuhaltimen säädön asetusarvo",
                    (p.REG_SUPPLY_FAN_SETPOINT,), _raw(p.REG_SUPPLY_FAN_SETPOINT), unit="%", diagnostic=True),
    ValloxEntityDef("vallox_exhaust_fan_control_setpoint", "Tasavirtapoistoilmapuhaltimen säädön asetusarvo",
                    (p.REG_EXHAUST_FAN_SETPOINT,), _raw(p.REG_EXHAUST_FAN_SETPOINT), unit="%", diagnostic=True),
    ValloxEntityDef("vallox_cell_antifreeze_hysteresis", "Kennon jäätymiseneston lämpötilojen hystereesi",
                    (p.REG_ANTIFREEZE_HYSTERESIS,), lambda v: p.value_to_hysteresis(v[p.REG_ANTIFREEZE_HYSTERESIS]),
                    unit="°C", diagnostic=True),
    # Disabled by default
    ValloxEntityDef("vallox_supply_fan_stop_temp", "Tulopuhaltimen pysäytyslämpötila", (p.REG_SUPPLY_FAN_STOP_TEMP,),
                    _temp(p.REG_SUPPLY_FAN_STOP_TEMP), device_class="temperature", unit="°C",
                    enabled_default=False, diagnostic=True),
    ValloxEntityDef("vallox_co2", "Hiilidioksidi", (p.REG_CO2_HIGH, p.REG_CO2_LOW),
                    lambda v: p.value_to_co2(v[p.REG_CO2_HIGH], v[p.REG_CO2_LOW]),
                    device_class="carbon_dioxide", unit="ppm", state_class="measurement",
                    enabled_default=False, triggers=(p.REG_CO2_LOW,)),
    ValloxEntityDef("vallox_co2_setpoint", "CO2-säädön asetusarvo", (p.REG_CO2_SETPOINT_UPPER, p.REG_CO2_SETPOINT_LOWER),
                    lambda v: p.value_to_co2(v[p.REG_CO2_SETPOINT_UPPER], v[p.REG_CO2_SETPOINT_LOWER]),
                    unit="ppm", enabled_default=False, diagnostic=True,
                    triggers=(p.REG_CO2_SETPOINT_LOWER,)),
    ValloxEntityDef("vallox_adjustment_interval", "Säätöväli", (p.REG_PROGRAM,),
                    lambda v: v[p.REG_PROGRAM] & p.PROGRAM_ADJUSTMENT_INTERVAL,
                    unit="min", enabled_default=False, diagnostic=True),
    ValloxEntityDef("vallox_fault_code", "Viimeisin vikakoodi", (p.REG_FAULT_CODE,), _raw(p.REG_FAULT_CODE),
                    icon="mdi:alert-circle-outline", enabled_default=False, diagnostic=True),
)

FAN_SPEED = ValloxEntityDef(
    "vallox_current_fan_speed", "Nykyinen puhallinnopeus", (p.REG_CURRENT_FAN_SPEED,),
    _speed(p.REG_CURRENT_FAN_SPEED), icon="mdi:fan",
)

ALL_DEFS: dict[str, tuple[ValloxEntityDef, ...]] = {
    "binary_sensor": BINARY_SENSORS,
    "sensor": SENSORS,
    "number": (FAN_SPEED,),
}
