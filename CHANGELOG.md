# Changelog

Meaningful changes are recorded here, with unreleased changes first.

## Unreleased

## 0.1.1 - 2026-12-24

### Changed

- Read-only settings and internal control flags are now diagnostic entities.
  Entity IDs and history are unchanged.

### Fixed

- A query without an answer is repeated, so values no longer stay unavailable
  until the next 5-minute refresh.
- Control panel write acknowledgements are no longer counted as discarded bytes
  in the diagnostics.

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
