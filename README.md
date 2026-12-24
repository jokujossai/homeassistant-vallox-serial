# Vallox RS485 (serial) for Home Assistant

Monitor and control a Vallox Digit (SE) ventilation unit over its RS485 bus,
directly from Home Assistant through a USB–RS485 (or network serial) adapter.
No MQTT broker or add-on is needed.

## Features

- Temperatures, humidity, CO2, fan speeds, heating state, fault, alarm and
  status flags, service reminder and other unit settings
- Fan speed control (optional, writing must be enabled)
- Values broadcast by the unit are read passively; everything else is queried
  regularly (fan speed every minute, all registers every 5 minutes). An entity
  becomes unavailable only if the connection is lost or no value has been
  received for 30 minutes
- Writes are confirmed by the mainboard acknowledgement and retried if needed
- Automatic reconnect, exclusive serial port lock
- Debug logging and diagnostics for troubleshooting
- Optional takeover of the entities of an earlier installation (an MQTT
  gateway or another integration), keeping entity IDs and history

## Installation

### Marketplace (recommended)

1. Settings → Marketplace → **Add from link**, and enter
   `https://github.com/jokujossai/homeassistant-vallox-serial`.
2. Install *Vallox RS485 (serial)* and restart Home Assistant.

On Home Assistant versions before 2026.11, add the repository in HACS as a
custom repository (category *Integration*) instead.

### Manual

Copy `custom_components/vallox_serial` to `/config/custom_components/` and
restart Home Assistant.

## Configuration

Only one program can use the serial port at a time, so stop any other program
using the same port first (but do not remove an earlier installation whose
entities should be taken over).

Settings → Devices & services → Add integration → *Vallox RS485 (serial)*:

- **Serial port**: preferably a `/dev/serial/by-id/...` path. pyserial URLs
  also work, e.g. `socket://192.168.1.10:4001` (ser2net or a network adapter).
- **Allow writing**: required to change the fan speed.
- **Minimum fan speed**: lower limit for the fan speed slider.
- **Bus address**: address of this client on the bus (0x21–0x2F, default 0x27).
  Must not be used by a control panel.
- **Monitor mode**: also read frames addressed to other control panels.

In the next step, a device of an earlier installation can be chosen, and its
entities mapped to the entities of this integration. They keep their entity
IDs and history. Stop the old installation before this and remove it only
afterwards; see [docs/MIGRATION.md](docs/MIGRATION.md).

## Entities

Entity IDs are formed from the device name and the entity name, e.g.
`sensor.vallox_digit_se_ulkolampotila`. Renaming the device in Home Assistant
offers to rename the entity IDs as well (e.g. device `Vallox` →
`sensor.vallox_ulkolampotila`). Entities taken over from an earlier installation
keep their existing entity IDs.

Some interpretation notes, based on the Vallox DIGIT bus protocol description
(details and differences between implementations in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)):

- %RH = `(raw − 51) / 2.04`; a raw value below `0x33` means no sensor (unavailable).
- CO2 is a 16-bit value from registers `0x2B` (high) and `0x2C` (low).
- Register `0x36` holds the number of the *latest* fault, so a fault entity
  stays on until another fault replaces the code.
- Supply and exhaust fan bits in register `0x08` are 1 = stopped; the entities
  are on when the fan runs.
- Master/slave (`0x6F`) and preheating status (`0x70`, 0 = on) are bit 7.
- Anti-freeze hysteresis (`0xB2`): `0x03` ≈ 1 °C.
- The mainboard broadcasts only registers `0x2A`–`0x2C` and `0x32`–`0x35`
  (every 12 s); all other registers must be queried.
- *Etulämmitys* (register `0x08` bit 4) is the preheater relay, i.e. whether it
  heats now. *Etulämmityksen tilalippu* (`0x70` bit 7) is a function state flag,
  not the heater.

Measurements, the state of the unit, problems and alarms are primary
entities. Read-only settings (setpoints, basic and maximum fan speed, service
interval), internal control flags and installation details are diagnostic.
Additional entities (CO2, latest fault code, supply fan stop temperature, CO2
control setpoint, adjustment interval) are disabled by default.

## Limitations

- One ventilation unit per Home Assistant instance.
- Entity names are in Finnish.
- Uses the documented Digit SE register layout, which also applies to units
  with the older LED control panel. Some older mainboards
  (reported for Digit S units) report temperatures in registers `0x58`–`0x5C`
  instead of `0x32`–`0x35`; on those, the temperature entities stay unavailable.
- The fan speed is a number entity; there is no fan entity yet.

## Troubleshooting

Settings → Devices & services → Vallox RS485 → ⋮ → **Enable debug logging**.
When debug logging is disabled again, Home Assistant offers the log for download.
The log shows:

- sent writes (`TX …`) and the mainboard acknowledgement
  (`Ack 0x.. … after N ms`) or its absence (`No ack … attempt n/5`)
- queries that were not answered and are repeated
  (`No response to query of 0x2b (co2_high), attempt 1/3`), and those that got no
  answer at all (`No response to queries after 3 attempts: …`)
- register changes with names (`Register 0x32 (outdoor_temp) = 0x73`)
- disconnects and reconnects
- all bus traffic as bytes (`RX …`, `Frame …`, acknowledgements of other
  modules' writes, discarded bytes) on the logger
  `custom_components.vallox_serial.bus`

The same can be enabled in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.vallox_serial: debug
```

**Download diagnostics** on the device page shows counters and the raw value
and age of every register:

- `writes_acked` / `writes_unacked`: writes of this integration acknowledged
  or not acknowledged by the mainboard
- `queries_retried` / `queries_unanswered`: queries repeated after getting no
  answer (a collision with other traffic, normal now and then), and queries
  without an answer after all attempts
- `acks_seen`: acknowledgements of writes made by control panels
- `bytes_discarded`: bytes that are not part of any frame; more than a few
  point to interference or wiring problems
- `connects`, `last_error`: connections opened and the latest error

## Documentation

- [docs/MIGRATION.md](docs/MIGRATION.md): taking over entities from an earlier installation
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): protocol, design decisions and why
  implementations differ
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): tests, versioning and releases

## Development

Tests, versioning, changelog and releases: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## References

Protocol knowledge and ideas were taken from the following projects and
documents. This integration is an independent implementation.

- Vallox DIGIT bus protocol description (Petteri Kähärä, 2011), translation
  and Annex B in
  [windkh/node-red-contrib-vallox](https://github.com/windkh/node-red-contrib-vallox/tree/main/doc)
- [pvainio/vallox-rs485](https://github.com/pvainio/vallox-rs485) and
  [pvainio/vallox-mqtt](https://github.com/pvainio/vallox-mqtt) (Go)
- [FHEM 36_Vallox.pm](https://github.com/mhop/fhem-mirror/blob/master/fhem/FHEM/36_Vallox.pm)
- [windkh/valloxserial](https://github.com/windkh/valloxserial)
- [Tom-Bom-badil/home-assistant_helios-vallox](https://github.com/Tom-Bom-badil/home-assistant_helios-vallox)
- [skjall/home-assistant-vallox-rs485](https://github.com/skjall/home-assistant-vallox-rs485)

## License

[MIT](LICENSE)
