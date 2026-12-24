# Changelog

Meaningful changes are recorded here, with unreleased changes first.

## Unreleased

### Changed

- Read-only settings (post-heating and preheating setpoints, bypass
  temperature, basic and maximum fan speed, basic humidity), the internal
  speed request flags, the remote monitoring and fireplace switch activation
  flags, the preheating status flag and the fault relay are now diagnostic
  entities. They no longer appear among the device's measurements and
  controls; entity IDs and history are unchanged.
- The documentation explains that *Etulämmitys* is the preheater relay and
  *Etulämmityksen tilalippu* only a function state.

### Fixed

- A query that gets no answer, for example after colliding with a control
  panel's traffic, is repeated after 2 seconds (up to 3 attempts). Previously
  the value was read again only at the next 5-minute refresh, and right after
  start the entity stayed unavailable until then.
- The mainboard's acknowledgements of control panel writes are no longer
  counted as discarded bytes in the diagnostics; they are shown as
  `acks_seen`, so `bytes_discarded` indicates actual interference. The
  diagnostics also show `queries_retried`.

## 0.1.0 - 2026-12-24

### Added

- Home Assistant integration for Vallox Digit SE ventilation units over the
  RS485 bus through a serial or network adapter, configured in the UI.
- Sensors and binary sensors for temperatures, humidity, CO2, fan speeds,
  heating, faults, alarms, status flags and unit settings, and a fan speed
  control when writing is enabled.
- Values broadcast by the unit are read as they arrive; all registers are
  queried every 5 minutes and the fan speed every minute, so values that do
  not change stay available. Entities become unavailable when the connection
  is lost or a value is older than 30 minutes.
- Writes wait for the mainboard's acknowledgement and are retried.
- Exclusive lock on the serial port and automatic reconnect.
- Takeover of the entities of an earlier installation (an MQTT gateway or
  another integration) in the configuration, keeping entity IDs and history.
- Debug logging of writes, acknowledgements, unanswered queries and bus
  traffic, and counters and raw register values in the diagnostics.
