# Architecture and protocol notes

This document explains how the Vallox DIGIT RS485 bus works, how this
integration uses it, and why open source implementations of the same protocol
behave differently. Sources are listed at the end of the
[README](../README.md#references).

## Components

| Module | Responsibility |
|---|---|
| `protocol.py` | Frames, addresses, registers, value conversions. No Home Assistant imports. |
| `hub.py` | Serial connection, reader, sender queue, polling, write acknowledgement, reconnect, register cache. |
| `entity_defs.py` | Table of all entities: unique ID, name, registers, value function, device class, unit. No Home Assistant imports. |
| `entity.py`, `sensor.py`, `binary_sensor.py`, `number.py` | Home Assistant entities built from the table. |
| `config_flow.py`, `migration.py` | Setup, options and the takeover of existing entities. |
| `diagnostics.py` | Counters and raw register values. |

The hub keeps the latest raw byte of every register. Entities subscribe to
the registers they use and compute their state from the cache. A value change
sends a dispatcher signal; there is no polling coordinator in Home Assistant.

## The bus

- RS485, 9600 baud, 8N1. Half duplex, every module can send.
- A frame is six bytes: `system, sender, recipient, register, value, checksum`.
  `system` is always `0x01`, the checksum is the 8-bit sum of the first five.
- Addresses: `0x11`–`0x1F` mainboards, `0x21`–`0x2F` control panels,
  `0x10` all mainboards, `0x20` all panels. A PC or Home Assistant acts as a
  panel.

The protocol has three services:

| Service | How | Used for |
|---|---|---|
| Request / response | Register `0x00`, value = register to read, sent to one module. It answers with a normal frame to the requester. | Reading |
| Acknowledged send | Frame to one module. The recipient acknowledges by sending the **checksum byte** alone. Retry after 10 ms, up to 10 times. | Writing to the mainboard |
| Unacknowledged send | Frame to a group address (`0x10`, `0x20`). | Informing panels |

## What is on the bus without asking

The mainboard broadcasts only registers `0x2A`–`0x2C` (humidity, CO2) and
`0x32`–`0x35` (temperatures) to all panels, every 12 seconds, and not when the
unit is switched off. Panels poll what they display. **Every other register
has to be queried.** This is the main reason why implementations differ in
reliability:

| Implementation | Reading strategy |
|---|---|
| This integration | Passive reading of everything addressed to it or to all panels, fan speed queried every 60 s, all registers every 5 min. A query without an answer in 2 s is repeated, up to 3 attempts. An entity is unavailable only after 30 min without a value or when disconnected. |
| pvainio/vallox-rs485 + vallox-mqtt | Every 5 min, registers older than 15 min are queried. Temperatures and fan speed expire after 30 min in Home Assistant. |
| Forks without the periodic query | Registers are queried at start only. Values that never change are not published again, and entities with an expiry become unavailable. |
| skjall/home-assistant-vallox-rs485 | Passive reading, missing or stale registers polled every 30 s. |
| Tom-Bom-badil/home-assistant_helios-vallox | Reads all configured registers every 59 s. |

## Client address

Any free panel address works. The choice matters only when it collides with
a real panel, whose replies then also go to the integration and vice versa.

| Implementation | Address |
|---|---|
| This integration, pvainio | `0x27` (configurable here) |
| skjall, pecca/vallox_control | `0x22` |
| Tom-Bom-badil, Boogiez | `0x2E`. Annex B of the protocol description shows a user terminal using `0x2E`. |

## Writing

All implementations write the new value to the mainboard. They differ in
which group addresses also get it and in how the acknowledgement is handled:

| Implementation | Sequence |
|---|---|
| This integration | `0x11`, wait for the acknowledgement byte (250 ms, up to 5 attempts), then `0x20`, then read the value back. |
| pvainio | `0x11`, then `0x20`. Acknowledgement not checked. |
| Boogiez (Digit S) | Fan: `0x11`, then `0x20`. Temperature step: `0x11`, `0x10`, `0x20`. Read back. |
| skjall | `0x11` only. |
| windkh/node-red-contrib-vallox | `0x11` followed by the checksum again, then `0x20`, then `0x10`. |
| Tom-Bom-badil (SmartHomeNG plugin) | `0x20`, `0x10`, then `0x11` followed by the checksum again. |
| FHEM | `0x11`; optionally `0x20` and `0x10` first, "sometimes necessary for older systems" so that panel displays follow. |

Why they differ:

- **Panels.** Panels display what they read from the mainboard. Sending the
  new value also to `0x20` updates their displays immediately; without it they
  show it after their next poll.
- **"Checksum twice".** Annex B of the protocol description (written from
  experience with Helios units) says the last write "MUST be followed by
  sending its CHECKSUM twice". Bus captures show 7-byte writes. According to
  chapter 3.2 the 7th byte is the **mainboard's acknowledgement**, which has
  the same value as the checksum. Some implementations send the byte
  themselves, which is harmless. This integration waits for the
  acknowledgement instead, which also detects lost writes.
- **`0x10`.** Needed only with several mainboards (master/slave units).

## Register interpretation

The protocol description (P. Kähärä 2011, translated) is the reference. Where
implementations disagree:

| Register | Correct per documentation | Variants seen |
|---|---|---|
| `0x2A`, `0x2F`, `0x30`, `0xAE` %RH | `(x − 51) / 2.04`; `0x33` = 0 % | `(x + 51) / 2.04` (gives 25–150 %) |
| `0x2B` / `0x2C` CO2 | High and low byte of one 16-bit ppm value | Treated as two values ("current" and "maximum") |
| `0x36` fault | Number of the latest fault, compared with `==` | Bit mask test (`0x07` also matches `0x05`) |
| `0x08` bits 3 and 5 | Supply / exhaust fan, **1 = off** | Published as "on" when the bit is set |
| `0x6F` bit 7 | Master / slave | Mask `0xF0` (requires bits 4–7) |
| `0x70` bit 7 | Preheating status flag, **0 = on**. A function state; one implementation treats it as a writable setting. Whether the preheater heats is the relay output `0x08` bit 4. | Mask `0xF0` |
| `0xB2` | Anti-freeze hysteresis, `0x03` ≈ 1 °C | Read as an anti-freeze setpoint in °C |
| `0xA9` | "Basic fan speed" | Called "minimum fan speed"; it is the lowest speed used by the CO2/RH control |
| Temperatures | `0x32`–`0x35` | Some older mainboards use `0x58`–`0x5C` (Digit S, and pvainio's 2001 unit); pvainio has a switch, skjall reads both, Boogiez supports only the old layout |

The layout depends on the mainboard, not on the control panel: units with the
older LED panel also use `0x32`–`0x35`. The panel only displays what it reads
from the mainboard.

The NTC temperature table (256 values) is the same in all implementations and
matches the documentation.

### Multi-byte values

The two CO2 bytes arrive as two frames. Publishing after the high byte would
combine a new high byte with the old low byte (1023 → 1279 → 1024). pvainio
waits until both bytes are younger than 500 ms. This integration updates the
CO2 entities only when the low byte arrives; the mainboard always sends the
high byte first.

## Frame parsing

Bytes are collected into a buffer and scanned with a sliding window: if the
six bytes at the start are a valid frame (system `0x01`, checksum matches),
they are consumed, otherwise one byte is discarded. This resynchronises after
noise without timing information. A discarded byte that equals the checksum
of a pending write is the acknowledgement. A byte that follows another
module's write to the mainboard and equals its checksum is the mainboard
acknowledging that write; it is counted separately from noise.

Queries can collide with other traffic on the bus; about one in a hundred got
no answer on a unit with one control panel. They are repeated after 2 s, so a
lost answer does not leave a value missing until the next 5-minute refresh.

Frames sent by this integration may come back if the adapter echoes; frames
with this integration's address as sender are ignored. In normal mode only
frames to this integration and to all panels are used; *monitor mode* also
uses replies to other panels.

## Serial port

The port is opened with an exclusive lock (`flock`), so a second program
using locks cannot open it at the same time. USB auto-discovery is
deliberately not implemented: the common RS485 adapter chips (FTDI, CH340,
CP210x, PL2303) are the same as on Zigbee sticks and ESP boards, and probing a
port means opening it, which changes its baud rate and toggles DTR/RTS (which
can reset an ESP board) even if another integration uses it.

Network adapters work through pyserial URLs (`socket://host:port`).

## Entity takeover

Home Assistant's entity registry identifies an entity by
`(domain, platform, unique_id)`, while history and statistics are stored by
entity ID. The takeover therefore removes the old registry entry and creates
the new one with the old entity ID, before the entities of this integration
are created. See [MIGRATION.md](MIGRATION.md).
