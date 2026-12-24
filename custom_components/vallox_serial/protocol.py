"""Vallox RS485 protocol (Digit SE and similar).

Based on the Vallox DIGIT bus protocol description. No Home Assistant
dependencies, so it can be unit tested on its own.

A frame is 6 bytes: system, source, destination, register, value, checksum
where checksum is the 8-bit sum of the first five bytes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

FRAME_LEN = 6
SYSTEM = 0x01

ADDR_MAINBOARD_1 = 0x11
ADDR_MAINBOARDS = 0x10
ADDR_PANEL_1 = 0x21
ADDR_PANELS = 0x20

DEFAULT_CLIENT_ID = 0x27
MIN_CLIENT_ID = 0x21  # 0x20 is the group address of all panels
MAX_CLIENT_ID = 0x2F

# Registers
REG_IO07 = 0x07
REG_IO08 = 0x08
REG_CURRENT_FAN_SPEED = 0x29
REG_MAX_RH = 0x2A
REG_CO2_HIGH = 0x2B
REG_CO2_LOW = 0x2C
REG_CO2_STATUS = 0x2D
REG_MESSAGE = 0x2E
REG_RH1 = 0x2F
REG_RH2 = 0x30
REG_OUTDOOR_TEMP = 0x32
REG_EXHAUST_OUT_TEMP = 0x33
REG_EXHAUST_IN_TEMP = 0x34
REG_SUPPLY_TEMP = 0x35
REG_FAULT_CODE = 0x36
REG_POST_HEATING_ON_TIME = 0x55
REG_POST_HEATING_OFF_TIME = 0x56
REG_POST_HEATING_TARGET = 0x57
REG_FLAGS02 = 0x6D
REG_FLAGS04 = 0x6F
REG_FLAGS05 = 0x70
REG_FLAGS06 = 0x71
REG_FIREPLACE_COUNTER = 0x79
REG_STATUS = 0xA3
REG_POST_HEATING_SETPOINT = 0xA4
REG_MAX_FAN_SPEED = 0xA5
REG_SERVICE_INTERVAL = 0xA6
REG_PREHEATING_TEMP = 0xA7
REG_SUPPLY_FAN_STOP_TEMP = 0xA8
REG_DEFAULT_FAN_SPEED = 0xA9
REG_PROGRAM = 0xAA
REG_SERVICE_COUNTER = 0xAB
REG_BASIC_HUMIDITY = 0xAE
REG_BYPASS_TEMP = 0xAF
REG_SUPPLY_FAN_SETPOINT = 0xB0
REG_EXHAUST_FAN_SETPOINT = 0xB1
REG_ANTIFREEZE_HYSTERESIS = 0xB2
REG_CO2_SETPOINT_UPPER = 0xB3
REG_CO2_SETPOINT_LOWER = 0xB4
REG_PROGRAM2 = 0xB5

# Register names for logging, e.g. 0x32 -> "outdoor_temp".
REGISTER_NAMES: dict[int, str] = {
    value: name[4:].lower()
    for name, value in dict(globals()).items()
    if name.startswith("REG_") and isinstance(value, int)
}


def register_name(register: int) -> str:
    return REGISTER_NAMES.get(register, "unknown")


def describe(frame: "Frame") -> str:
    """Human readable frame for logs."""
    raw = frame.to_bytes().hex(" ")
    if frame.register == 0:
        return (
            f"{raw} (query 0x{frame.source:02x}->0x{frame.destination:02x} "
            f"reg 0x{frame.value:02x} {register_name(frame.value)})"
        )
    return (
        f"{raw} (0x{frame.source:02x}->0x{frame.destination:02x} "
        f"reg 0x{frame.register:02x} {register_name(frame.register)} = 0x{frame.value:02x})"
    )


# Registers queried on startup (same as sendInit in vallox-rs485)
ALL_REGISTERS: tuple[int, ...] = (
    REG_IO07, REG_IO08, REG_CURRENT_FAN_SPEED, REG_MAX_RH, REG_CO2_HIGH,
    REG_CO2_LOW, REG_CO2_STATUS, REG_MESSAGE, REG_RH1, REG_RH2,
    REG_OUTDOOR_TEMP, REG_EXHAUST_OUT_TEMP, REG_EXHAUST_IN_TEMP,
    REG_SUPPLY_TEMP, REG_FAULT_CODE, REG_POST_HEATING_ON_TIME,
    REG_POST_HEATING_OFF_TIME, REG_POST_HEATING_TARGET, REG_FLAGS02,
    REG_FLAGS04, REG_FLAGS05, REG_FLAGS06, REG_FIREPLACE_COUNTER, REG_STATUS,
    REG_POST_HEATING_SETPOINT, REG_MAX_FAN_SPEED, REG_SERVICE_INTERVAL,
    REG_PREHEATING_TEMP, REG_SUPPLY_FAN_STOP_TEMP, REG_DEFAULT_FAN_SPEED,
    REG_PROGRAM, REG_SERVICE_COUNTER, REG_BASIC_HUMIDITY, REG_BYPASS_TEMP,
    REG_SUPPLY_FAN_SETPOINT, REG_EXHAUST_FAN_SETPOINT,
    REG_ANTIFREEZE_HYSTERESIS, REG_CO2_SETPOINT_UPPER,
    REG_CO2_SETPOINT_LOWER, REG_PROGRAM2,
)

WRITABLE_REGISTERS = frozenset(
    {REG_CURRENT_FAN_SPEED, REG_MAX_FAN_SPEED, REG_DEFAULT_FAN_SPEED, REG_PROGRAM}
)

# Flags of IO07
IO07_REHEATING = 0x20
# Flags of IO08
IO08_SUMMER_MODE = 0x02
IO08_ERROR_RELAY = 0x04
IO08_MOTOR_IN = 0x08
IO08_PREHEATING = 0x10
IO08_MOTOR_OUT = 0x20
IO08_FIREPLACE_SWITCH = 0x40
# CO2 status (0x2d)
CO2_SENSOR_1 = 0x02
CO2_SENSOR_2 = 0x04
CO2_SENSOR_3 = 0x08
CO2_SENSOR_4 = 0x10
CO2_SENSOR_5 = 0x20
# Number of the latest fault (0x36). A code, not a bit mask: compare with ==.
FAULT_SUPPLY_SENSOR = 0x05
FAULT_CO2_ALARM = 0x06
FAULT_OUTDOOR_SENSOR = 0x07
FAULT_EXHAUST_IN_SENSOR = 0x08
FAULT_WATER_COIL_FREEZING = 0x09
FAULT_EXHAUST_OUT_SENSOR = 0x0A
# Flags 2
FLAGS2_CO2_HIGHER_SPEED_REQ = 0x01
FLAGS2_CO2_LOWER_SPEED_REQ = 0x02
FLAGS2_RH_LOWER_SPEED_REQ = 0x04
FLAGS2_SWITCH_LOWER_SPEED_REQ = 0x08
FLAGS2_CO2_ALARM = 0x40
FLAGS2_CELL_FREEZE_ALARM = 0x80
# Flags 4
FLAGS4_WATER_COIL_FREEZING = 0x10
FLAGS4_MASTER = 0x80  # vallox-rs485 used 0xf0 (needs bits 4-7 all set)
# Flags 5
FLAGS5_PREHEATING_STATUS = 0x80  # 0 = on, 1 = off; vallox-rs485 used 0xf0
# Flags 6
FLAGS6_REMOTE_CONTROL = 0x10
FLAGS6_ACTIVATE_FIREPLACE_SWITCH = 0x20
FLAGS6_FIREPLACE_FUNCTION = 0x40
# Status (0xa3)
STATUS_POWER = 0x01
STATUS_CO2 = 0x02
STATUS_RH = 0x04
STATUS_HEATING_MODE = 0x08
STATUS_FILTER = 0x10
STATUS_HEATING = 0x20
STATUS_FAULT = 0x40
STATUS_SERVICE = 0x80
# Program (0xaa); bits 0-3 = adjustment interval (minutes)
PROGRAM_ADJUSTMENT_INTERVAL = 0x0F
PROGRAM_AUTOMATIC_HUMIDITY = 0x10
PROGRAM_BOOST_SWITCH = 0x20
PROGRAM_WATER = 0x40
PROGRAM_CASCADE_CONTROL = 0x80
# Program 2 (0xb5)
PROGRAM2_MAXIMUM_SPEED_LIMIT = 0x01

FAN_SPEEDS = (0x01, 0x03, 0x07, 0x0F, 0x1F, 0x3F, 0x7F, 0xFF)

RH_OFFSET = 51
RH_DIVIDER = 2.04
TIME_DIVIDER = 2.5

# NTC sensor scale -> degrees C, from Annex A ("CONVERSION: NTC SENSOR SCALE")
# of the Vallox DIGIT bus protocol description.
TEMP_TABLE: tuple[int, ...] = (
     -74,  -70,  -66,  -62,  -59,  -56,  -54,  -52,  -50,  -48,  -47,  -46,  -44,  -43,  -42,  -41,  # 0x00
     -40,  -39,  -38,  -37,  -36,  -35,  -34,  -33,  -33,  -32,  -31,  -30,  -30,  -29,  -28,  -28,  # 0x10
     -27,  -27,  -26,  -25,  -25,  -24,  -24,  -23,  -23,  -22,  -22,  -21,  -21,  -20,  -20,  -19,  # 0x20
     -19,  -19,  -18,  -18,  -17,  -17,  -16,  -16,  -16,  -15,  -15,  -14,  -14,  -14,  -13,  -13,  # 0x30
     -12,  -12,  -12,  -11,  -11,  -11,  -10,  -10,   -9,   -9,   -9,   -8,   -8,   -8,   -7,   -7,  # 0x40
      -7,   -6,   -6,   -6,   -5,   -5,   -5,   -4,   -4,   -4,   -3,   -3,   -3,   -2,   -2,   -2,  # 0x50
      -1,   -1,   -1,   -1,    0,    0,    0,    1,    1,    1,    2,    2,    2,    3,    3,    3,  # 0x60
       4,    4,    4,    5,    5,    5,    5,    6,    6,    6,    7,    7,    7,    8,    8,    8,  # 0x70
       9,    9,    9,   10,   10,   10,   11,   11,   11,   12,   12,   12,   13,   13,   13,   14,  # 0x80
      14,   14,   15,   15,   15,   16,   16,   16,   17,   17,   18,   18,   18,   19,   19,   19,  # 0x90
      20,   20,   21,   21,   21,   22,   22,   22,   23,   23,   24,   24,   24,   25,   25,   26,  # 0xA0
      26,   27,   27,   27,   28,   28,   29,   29,   30,   30,   31,   31,   32,   32,   33,   33,  # 0xB0
      34,   34,   35,   35,   36,   36,   37,   37,   38,   38,   39,   40,   40,   41,   41,   42,  # 0xC0
      43,   43,   44,   45,   45,   46,   47,   48,   48,   49,   50,   51,   52,   53,   53,   54,  # 0xD0
      55,   56,   57,   59,   60,   61,   62,   63,   65,   66,   68,   69,   71,   73,   75,   77,  # 0xE0
      79,   81,   82,   86,   90,   93,   97,  100,  100,  100,  100,  100,  100,  100,  100,  100,  # 0xF0
)


@dataclass(frozen=True, slots=True)
class Frame:
    """One Vallox bus frame."""

    system: int
    source: int
    destination: int
    register: int
    value: int

    @property
    def checksum(self) -> int:
        return checksum(self.system, self.source, self.destination, self.register, self.value)

    def to_bytes(self) -> bytes:
        return bytes(
            (self.system, self.source, self.destination, self.register, self.value, self.checksum)
        )


def checksum(*values: int) -> int:
    return sum(values) & 0xFF


def make_query(client_id: int, register: int) -> Frame:
    """Ask mainboard for a register value (write register 0 = register)."""
    return Frame(SYSTEM, client_id, ADDR_MAINBOARD_1, 0, register)


def make_write(client_id: int, destination: int, register: int, value: int) -> Frame:
    return Frame(SYSTEM, client_id, destination, register, value)


def parse_stream(buffer: bytearray) -> list[Frame | int]:
    """Consume frames and discarded bytes from the buffer, in arrival order.

    Bytes that cannot start a valid frame are returned one at a time as ints
    (a lone byte is how the mainboard acknowledges a write); an incomplete tail
    is left in the buffer.
    """
    items: list[Frame | int] = []
    while len(buffer) >= FRAME_LEN:
        b = buffer[:FRAME_LEN]
        if b[0] == SYSTEM and checksum(*b[:5]) == b[5]:
            items.append(Frame(b[0], b[1], b[2], b[3], b[4]))
            del buffer[:FRAME_LEN]
        else:
            items.append(buffer.pop(0))
    return items


def parse_frames(
    buffer: bytearray, on_skip: Callable[[int], None] | None = None
) -> list[Frame]:
    """Like parse_stream, returning only the frames."""
    frames: list[Frame] = []
    for item in parse_stream(buffer):
        if isinstance(item, Frame):
            frames.append(item)
        elif on_skip is not None:
            on_skip(item)
    return frames


def needs_ack(frame: Frame) -> bool:
    """Writes to a single mainboard are acknowledged with the checksum byte."""
    return frame.register != 0 and 0x11 <= frame.destination <= 0x1F


def is_for_client(frame: Frame, client_id: int) -> bool:
    return frame.destination in (ADDR_PANELS, client_id)


def value_to_speed(raw: int) -> int | None:
    try:
        return FAN_SPEEDS.index(raw) + 1
    except ValueError:
        return None


def speed_to_value(speed: int) -> int:
    if not 1 <= speed <= 8:
        raise ValueError(f"invalid speed {speed}")
    return FAN_SPEEDS[speed - 1]


def value_to_temp(raw: int) -> int:
    return TEMP_TABLE[raw & 0xFF]


def value_to_rh(raw: int) -> float | None:
    """RH% = (raw - 51) / 2.04. Values below 0x33 mean no sensor.
    """
    if raw < RH_OFFSET:
        return None
    return round((raw - RH_OFFSET) / RH_DIVIDER, 1)


def value_to_co2(high: int, low: int) -> int | None:
    """CO2 ppm from high (0x2b) and low (0x2c) byte."""
    value = (high << 8) | low
    return value if value > 0 else None


def value_to_hysteresis(raw: int) -> float:
    """0xb2: 03H = 1 degree C."""
    return round(raw / 3, 1)


def value_to_time(raw: int) -> float:
    return raw / TIME_DIVIDER


def flag(raw: int, mask: int) -> bool:
    return raw & mask == mask
