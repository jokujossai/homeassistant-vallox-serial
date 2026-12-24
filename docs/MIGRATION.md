# Taking over entities from an earlier installation

When the integration is added, it can take over the entities of an existing
device: an MQTT gateway, another Vallox integration, an ESPHome device or any
other integration. The taken-over entities keep their entity IDs, so history,
long-term statistics, dashboards, automations and scripts keep working.

## Order of operations

1. **Stop the old installation, do not remove it yet.**
   - MQTT gateway or add-on: stop it and turn off *Start on boot*.
   - Another integration: disable its config entry
     (Settings → Devices & services → ⋮ → Disable).

   The serial port is freed, and the old entities stay in Home Assistant's
   entity registry, which the takeover needs. If the old device is deleted
   first, there is nothing to take over.
2. **Add this integration** and choose the old device in the
   *Take over existing entities* step (see below).
3. **Check** that the values and the history graphs continue.
4. **Remove the old installation**: uninstall the add-on or delete the old
   integration. An MQTT device left without entities is removed automatically.

## The configuration steps

### Device to take over

After the serial port settings, the integration suggests the device that has
the most entities with matching unique IDs. Pick another device, or leave the
field empty to skip the takeover.

### Map entities

Every entity of the chosen device is listed with a drop-down of the entities
of this integration of the same type (sensor, binary sensor, number), plus
*skip*. Suggestions are made in this order:

1. **Same unique ID**, e.g. MQTT gateways that use the `vallox_*` unique IDs
   of this integration.
2. **Keywords** in the old unique ID, entity ID and name, in English and
   Finnish, for the main values: the four temperatures, humidity, CO2 and fan
   speeds. For example `Outdoor air temperature` → *Ulkolämpötila*
   (`vallox_temp_outdoor`). A suggestion is made only when it is unambiguous.
3. Everything else defaults to *skip*.

Check every row. Each entity of this integration can be chosen only once.
Entities of other types (e.g. a `fan` or `switch` of another integration) are
listed in the description but cannot be taken over: the entity ID includes the
type, so their history would not continue anyway.

## What is moved

| | Moved |
|---|---|
| Entity ID (and with it history and statistics) | ✅ |
| Name, icon, area, aliases, labels, categories | ✅ |
| Device class and entity options (display unit, precision) | ✅ |
| Disabled / hidden, if set by the user | ✅ |
| Disabled together with its old integration | ❌ enabled again |
| Device area, name and labels | ✅ to the new device |

The takeover is done once, when the integration starts for the first time
after the configuration. Entities that are not mapped stay with the old
integration.

## Notes

- **Units.** If the old entity had a different unit, Home Assistant may report
  a statistics unit issue (Developer tools → Statistics), which can be fixed
  there.
- **State right after the takeover.** The first value of an entity may be
  missing until the next value from the bus: temperatures within 12 seconds,
  other values within 5 minutes.
- **Old installation still running.** An MQTT gateway that keeps publishing
  discovery messages, or an enabled old integration, creates its entities
  again with `_2` entity IDs. Stop or remove it.
- **Entity IDs already used by this integration.** If the integration was
  added earlier without the takeover, remove it and add it again. Its own
  history under the new entity IDs is not merged.
- The log shows every moved entity (`Migration: sensor.x now provided by …`)
  and every skipped one with the reason.
