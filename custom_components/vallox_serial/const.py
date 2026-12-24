"""Constants for Vallox serial integration."""

DOMAIN = "vallox_serial"

CONF_SERIAL_PORT = "serial_port"
CONF_ENABLE_WRITE = "enable_write"
CONF_SPEED_MIN = "speed_min"
CONF_CLIENT_ID = "client_id"
CONF_MIGRATION = "migration"
CONF_MIGRATION_SOURCE = "migration_source_device"
CONF_MONITOR = "monitor"

DEFAULT_SERIAL_PORT = "/dev/ttyUSB0"
DEFAULT_SPEED_MIN = 1

# Fixed device identifier, shared with MQTT gateways using the same unique IDs.
DEVICE_IDENTIFIER = "vallox"
DEVICE_NAME = "Vallox Digit SE"
DEVICE_MODEL = "Digit SE"
MANUFACTURER = "Vallox"


def signal_update(entry_id: str, register: int) -> str:
    return f"{DOMAIN}_{entry_id}_{register:02x}"


def signal_availability(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_available"

MIGRATION_DOCS_URL = (
    "https://github.com/jokujossai/homeassistant-vallox-serial/blob/main/docs/MIGRATION.md"
)
