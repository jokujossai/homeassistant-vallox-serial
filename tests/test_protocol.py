import pytest

from vallox_serial import entity_defs as d
from vallox_serial import protocol as p


def test_query_frame():
    assert p.make_query(0x27, 0x29).to_bytes() == bytes([0x01, 0x27, 0x11, 0x00, 0x29, 0x62])


def test_write_frame_checksum_wraps():
    f = p.make_write(0x27, 0x20, 0x29, 0xFF)
    assert f.to_bytes()[-1] == (0x01 + 0x27 + 0x20 + 0x29 + 0xFF) & 0xFF


def test_parse_frames_skips_garbage_and_keeps_tail():
    a = p.Frame(1, 0x11, 0x20, 0x32, 0x80).to_bytes()
    b = p.Frame(1, 0x11, 0x27, 0x29, 0x07).to_bytes()
    buf = bytearray(b"\x55\x01\x02" + a + b"\xff" + b + b[:3])
    frames = p.parse_frames(buf)
    assert [(f.register, f.value) for f in frames] == [(0x32, 0x80), (0x29, 0x07)]
    assert buf == bytearray(b[:3])


def test_parse_rejects_bad_checksum():
    raw = bytearray(p.Frame(1, 0x11, 0x20, 0x32, 0x80).to_bytes())
    raw[-1] ^= 1
    assert p.parse_frames(raw) == []


@pytest.mark.parametrize(
    ("raw", "speed"),
    [(1, 1), (3, 2), (7, 3), (15, 4), (31, 5), (63, 6), (127, 7), (255, 8)],
)
def test_speed(raw, speed):
    assert p.value_to_speed(raw) == speed
    assert p.speed_to_value(speed) == raw


def test_invalid_speed():
    assert p.value_to_speed(2) is None
    with pytest.raises(ValueError):
        p.speed_to_value(9)


@pytest.mark.parametrize(("raw", "temp"), [(0, -74), (255, 100), (246, 97), (247, 100), (100, 0)])
def test_temp(raw, temp):
    assert p.value_to_temp(raw) == temp


def test_temp_table_size():
    assert len(p.TEMP_TABLE) == 256


def test_rh():
    assert p.value_to_rh(0x33) == 0
    assert p.value_to_rh(255) == 100
    assert p.value_to_rh(0x10) is None


def test_co2():
    assert p.value_to_co2(0x03, 0x20) == 800
    assert p.value_to_co2(0, 0) is None


def test_is_for_client():
    assert p.is_for_client(p.Frame(1, 0x11, 0x20, 0x29, 1), 0x27)
    assert p.is_for_client(p.Frame(1, 0x11, 0x27, 0x29, 1), 0x27)
    assert not p.is_for_client(p.Frame(1, 0x11, 0x21, 0x29, 1), 0x27)


def _by_uid(uid):
    for defs in d.ALL_DEFS.values():
        for item in defs:
            if item.unique_id == uid:
                return item
    raise KeyError(uid)


def test_unique_ids_unique():
    uids = [e.unique_id for defs in d.ALL_DEFS.values() for e in defs]
    assert len(uids) == len(set(uids))


# unique_ids of existing MQTT discovery entities (compatibility)
MQTT_UIDS = {
    "binary_sensor": """vallox_io7_reheating vallox_io8_summer_mode vallox_io8_error_relay
    vallox_io8_flag_motor_in vallox_io8_preheating vallox_io8_motor_out vallox_io8_fireplace_switch
    vallox_status_power vallox_co2_status_1 vallox_co2_status_2 vallox_co2_status_3 vallox_co2_status_4
    vallox_fault_supply_sensor vallox_fault_co2_alarm vallox_fault_outdoor_sensor vallox_fault_exhaust_in
    vallox_fault_water_coil_freezing vallox_fault_exhaust_out vallox_flags2_co2_higher_speed_req
    vallox_flags2_co2_lower_speed_req vallox_flags2_rh_lower_speed_req vallox_flags2_switch_lower_speed_req
    vallox_flags2_co2_alarm vallox_flags2_cell_freeze_alarm vallox_flags4_water_coil_freezing_alert
    vallox_flags4_master vallox_flags5_preheating_status vallox_flags6_remote_control
    vallox_flags6_fireplace_switch_activation vallox_flags6_fireplace_function_state vallox_status_co2_key
    vallox_status_rh_key vallox_status_post_heating_key vallox_status_filter_guard_led
    vallox_status_post_heating_led vallox_status_fault_led vallox_status_service_reminder
    vallox_program_automatic_humidity vallox_program_fireplace_switch vallox_program_water
    vallox_program_cascade_control vallox_program2_max_speed""",
    "sensor": """vallox_rh_max vallox_message vallox_rh_1 vallox_rh_2 vallox_temp_outdoor
    vallox_temp_exhaust_out vallox_temp_exhaust_in vallox_temp_supply vallox_post_heating_on_time
    vallox_post_heating_off_time vallox_post_heating_target_temp vallox_fireplace_switch_counter
    vallox_post_heating_set_point vallox_max_fan_speed vallox_service_reminder_interval
    vallox_pre_heating_switching vallox_default_fan_speed vallox_service_reminder_counter vallox_rh_base
    vallox_cell_bypass_temp vallox_supply_fan_control_setpoint vallox_exhaust_fan_control_setpoint
    vallox_cell_antifreeze_hysteresis""",
    "number": "vallox_current_fan_speed",
}


@pytest.mark.parametrize("platform", list(MQTT_UIDS))
def test_all_mqtt_entities_present(platform):
    ours = {e.unique_id for e in d.ALL_DEFS[platform]}
    assert set(MQTT_UIDS[platform].split()) <= ours


def test_registers_are_queried():
    for defs in d.ALL_DEFS.values():
        for e in defs:
            assert set(e.registers) <= set(p.ALL_REGISTERS), e.unique_id


def test_values():
    v = {p.REG_OUTDOOR_TEMP: 100, p.REG_IO08: 0x08, p.REG_FAULT_CODE: 0x07,
         p.REG_CURRENT_FAN_SPEED: 0x07}
    assert _by_uid("vallox_temp_outdoor").value_fn(v) == 0
    # motor bit set = fan off
    assert _by_uid("vallox_io8_flag_motor_in").value_fn(v) is False
    assert _by_uid("vallox_io8_motor_out").value_fn(v) is True
    # fault code is compared, not masked (0x07 must not trigger 0x05)
    assert _by_uid("vallox_fault_outdoor_sensor").value_fn(v) is True
    assert _by_uid("vallox_fault_supply_sensor").value_fn(v) is False
    assert _by_uid("vallox_current_fan_speed").value_fn(v) == 3


# Values from the Vallox DIGIT bus protocol description (P. Kähärä 2011).
@pytest.mark.parametrize(
    ("raw", "temp"),
    [(0x00, -74), (0x18, -33), (0x40, -12), (0x64, 0), (0x80, 9), (0xA0, 20),
     (0xC0, 34), (0xE3, 59), (0xF3, 86), (0xF6, 97), (0xF7, 100), (0xFF, 100)],
)
def test_ntc_table_matches_documentation(raw, temp):
    assert p.value_to_temp(raw) == temp


def test_documented_broadcast_frames_parse():
    # Annex B: the master broadcasts these every 12 s.
    raw = bytes.fromhex("01 11 20 35 94 fb 01 11 20 2a 29 85")
    frames = p.parse_frames(bytearray(raw))
    assert [(f.register, f.value) for f in frames] == [(0x35, 0x94), (0x2A, 0x29)]
    assert p.value_to_temp(0x94) == 15


def test_flags_bits_from_documentation():
    master = _by_uid("vallox_flags4_master").value_fn
    assert master({p.REG_FLAGS04: 0x80}) is True
    assert master({p.REG_FLAGS04: 0x10}) is False
    preheat = _by_uid("vallox_flags5_preheating_status").value_fn
    assert preheat({p.REG_FLAGS05: 0x00}) is True  # 0 = on
    assert preheat({p.REG_FLAGS05: 0x80}) is False


def test_hysteresis_and_co2_setpoint():
    assert _by_uid("vallox_cell_antifreeze_hysteresis").value_fn({p.REG_ANTIFREEZE_HYSTERESIS: 3}) == 1
    v = {p.REG_CO2_SETPOINT_UPPER: 0x03, p.REG_CO2_SETPOINT_LOWER: 0x84}
    assert _by_uid("vallox_co2_setpoint").value_fn(v) == 900
    assert _by_uid("vallox_adjustment_interval").value_fn({p.REG_PROGRAM: 0x2A}) == 10


def test_parse_reports_skipped_ack_byte():
    frame = p.Frame(1, 0x11, 0x20, 0x32, 0x80).to_bytes()
    skipped = []
    frames = p.parse_frames(bytearray(b"\x9f" + frame), skipped.append)
    assert len(frames) == 1 and skipped == [0x9F]


def test_needs_ack():
    assert p.needs_ack(p.make_write(0x27, 0x11, 0x29, 1))
    assert not p.needs_ack(p.make_write(0x27, 0x20, 0x29, 1))
    assert not p.needs_ack(p.make_write(0x27, 0x10, 0x29, 1))
    assert not p.needs_ack(p.make_query(0x27, 0x29))


PRIMARY = {
    # state of the unit
    "vallox_temp_outdoor", "vallox_temp_supply", "vallox_temp_exhaust_in", "vallox_temp_exhaust_out",
    "vallox_rh_max", "vallox_rh_1", "vallox_rh_2", "vallox_co2", "vallox_current_fan_speed",
    "vallox_io7_reheating", "vallox_io8_preheating", "vallox_io8_summer_mode",
    "vallox_io8_flag_motor_in", "vallox_io8_motor_out", "vallox_io8_fireplace_switch",
    "vallox_flags6_fireplace_function_state", "vallox_fireplace_switch_counter",
    "vallox_post_heating_on_time", "vallox_post_heating_off_time", "vallox_post_heating_target_temp",
    "vallox_status_power", "vallox_status_co2_key", "vallox_status_rh_key",
    "vallox_status_post_heating_key", "vallox_status_post_heating_led",
    "vallox_service_reminder_counter",
    # problems and alarms
    "vallox_fault_supply_sensor", "vallox_fault_co2_alarm", "vallox_fault_outdoor_sensor",
    "vallox_fault_exhaust_in", "vallox_fault_water_coil_freezing", "vallox_fault_exhaust_out",
    "vallox_flags2_co2_alarm", "vallox_flags2_cell_freeze_alarm",
    "vallox_flags4_water_coil_freezing_alert", "vallox_status_filter_guard_led",
    "vallox_status_fault_led", "vallox_status_service_reminder",
}


def test_entity_categories():
    """Settings, control flags and installation details are diagnostic."""
    primary = {e.unique_id for defs in d.ALL_DEFS.values() for e in defs if not e.diagnostic}
    assert primary == PRIMARY


def test_parse_stream_keeps_order():
    write = p.Frame(1, 0x21, 0x11, 0x29, 0x07)
    other = p.Frame(1, 0x11, 0x20, 0x32, 0x80)
    items = p.parse_stream(bytearray(write.to_bytes() + bytes([write.checksum]) + other.to_bytes()))
    assert items == [write, write.checksum, other]
