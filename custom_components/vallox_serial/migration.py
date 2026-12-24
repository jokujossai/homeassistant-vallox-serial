"""Take over entities from another device (MQTT gateway or another integration).

The user picks a source device in the config flow and maps each of its
entities to an entity of this integration. The mapping is stored in the
config entry and applied in async_setup_entry before the platforms create
their entities, so the new entities get the old entity_ids. History and
long-term statistics are stored by entity_id, so they continue.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import DEVICE_IDENTIFIER, DEVICE_MODEL, DEVICE_NAME, DOMAIN, MANUFACTURER
from .entity_defs import ALL_DEFS, ValloxEntityDef

_LOGGER = logging.getLogger(__name__)

SKIP = "skip"

# Keyword rules for entities of other integrations whose unique_ids differ.
# A rule matches when all "required" tokens and none of the "excluded" tokens
# are found in the old entity's unique_id, entity_id and names.
_RULES: dict[str, list[tuple[set[str], set[str]]]] = {
    "vallox_temp_outdoor": [
        ({"ulkolampotila"}, set()),
        ({"outdoor"}, {"fan", "stop"}),
        ({"incoming", "outside"}, set()),
        ({"temp", "outside"}, {"outgoing", "exhaust"}),
    ],
    "vallox_temp_supply": [
        ({"tuloilman", "lampotila"}, set()),
        ({"supply", "temp"}, {"stop", "fan"}),
        ({"incoming", "inside"}, set()),
        ({"temp", "incoming"}, {"outside"}),
    ],
    "vallox_temp_exhaust_in": [
        ({"poistoilman", "lampotila"}, set()),
        ({"extract", "temp"}, set()),
        ({"outgoing", "inside"}, set()),
        ({"temp", "inside"}, {"incoming"}),
    ],
    "vallox_temp_exhaust_out": [
        ({"jateilman", "lampotila"}, set()),
        ({"outgoing", "outside"}, set()),
        ({"exhaust", "temp"}, {"in", "inside", "extract"}),
    ],
    "vallox_rh_1": [({"rh", "1"}, set()), ({"humidity", "1"}, set())],
    "vallox_rh_2": [({"rh", "2"}, set()), ({"humidity", "2"}, set())],
    "vallox_rh_max": [({"humidity"}, {"1", "2", "basic", "base", "level"})],
    "vallox_co2": [({"co2"}, {"setpoint", "alarm", "sensor", "status", "key", "req", "adjust"})],
    "vallox_current_fan_speed": [({"fan", "speed"}, {"max", "maximum", "min", "minimum", "default", "basic"})],
    "vallox_max_fan_speed": [({"fan", "speed", "max"}, set()), ({"maksimipuhallinnopeus"}, set())],
    "vallox_default_fan_speed": [({"fan", "speed", "min"}, set()), ({"fan", "speed", "basic"}, set())],
}


_SYNONYMS = {"temperature": "temp", "humidity": "rh", "kosteus": "rh"}


def _tokens(*texts: str | None) -> set[str]:
    text = " ".join(t for t in texts if t)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    tokens = set(re.split(r"[^a-z0-9]+", text.lower())) - {""}
    for word, synonym in _SYNONYMS.items():
        if word in tokens:
            tokens.add(synonym)
    return tokens


def target_defs(domain: str) -> tuple[ValloxEntityDef, ...]:
    return ALL_DEFS.get(domain, ())


def def_by_unique_id(unique_id: str) -> tuple[str, ValloxEntityDef] | None:
    for domain, defs in ALL_DEFS.items():
        for definition in defs:
            if definition.unique_id == unique_id:
                return domain, definition
    return None


@callback
def source_entities(hass: HomeAssistant, device_id: str) -> list[er.RegistryEntry]:
    ent_reg = er.async_get(hass)
    return sorted(
        er.async_entries_for_device(ent_reg, device_id, include_disabled_entities=True),
        key=lambda e: e.entity_id,
    )


@callback
def suggest_device(hass: HomeAssistant) -> str | None:
    """Device with the most entities whose unique_ids match ours."""
    ent_reg = er.async_get(hass)
    ours = {d.unique_id for defs in ALL_DEFS.values() for d in defs}
    counts: dict[str, int] = {}
    for entry in ent_reg.entities.values():
        if entry.platform != DOMAIN and entry.unique_id in ours and entry.device_id:
            counts[entry.device_id] = counts.get(entry.device_id, 0) + 1
    return max(counts, key=counts.__getitem__) if counts else None


@callback
def suggest_mapping(hass: HomeAssistant, device_id: str) -> dict[str, str]:
    """Suggest a target unique_id (or SKIP) for each entity of the device."""
    suggestion: dict[str, str] = {}
    used: set[str] = set()
    entries = [e for e in source_entities(hass, device_id) if e.domain in ALL_DEFS]

    # 1. identical unique_id
    for entry in entries:
        if any(d.unique_id == entry.unique_id for d in target_defs(entry.domain)):
            suggestion[entry.entity_id] = entry.unique_id
            used.add(entry.unique_id)

    # 2. keyword rules; a target is suggested only for a single, unambiguous source
    matches: dict[str, list[str]] = {}
    for entry in entries:
        if entry.entity_id in suggestion:
            continue
        tokens = _tokens(
            entry.unique_id, entry.entity_id.split(".", 1)[1], entry.original_name, entry.name
        )
        hits = [
            d.unique_id
            for d in target_defs(entry.domain)
            if d.unique_id not in used
            and any(req <= tokens and not exc & tokens for req, exc in _RULES.get(d.unique_id, ()))
        ]
        if len(hits) == 1:
            matches.setdefault(hits[0], []).append(entry.entity_id)
    for uid, sources in matches.items():
        if len(sources) == 1:
            suggestion[sources[0]] = uid

    for entry in entries:
        suggestion.setdefault(entry.entity_id, SKIP)
    return suggestion


@callback
def async_apply_migration(
    hass: HomeAssistant, entry: ConfigEntry, mapping: dict[str, str], source_device_id: str | None
) -> int:
    """Move the mapped entities to this integration. Returns the count moved."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    moved = 0

    for old_entity_id, uid in mapping.items():
        if uid == SKIP:
            continue
        target = def_by_unique_id(uid)
        if target is None:
            _LOGGER.warning("Migration: unknown target %s for %s", uid, old_entity_id)
            continue
        domain, _ = target
        old = ent_reg.async_get(old_entity_id)
        if old is None:
            _LOGGER.warning("Migration: %s no longer exists, skipped", old_entity_id)
            continue
        if old.domain != domain:
            _LOGGER.warning("Migration: %s cannot become a %s entity", old_entity_id, domain)
            continue
        if ent_reg.async_get_entity_id(domain, DOMAIN, uid) is not None:
            _LOGGER.warning("Migration: %s already exists, %s skipped", uid, old_entity_id)
            continue

        ent_reg.async_remove(old_entity_id)
        # Free the entity_id now; the old entity object removes itself later.
        hass.states.async_remove(old_entity_id)

        user = er.RegistryEntryDisabler.USER
        new = ent_reg.async_get_or_create(
            domain,
            DOMAIN,
            uid,
            suggested_object_id=old_entity_id.split(".", 1)[1],
            config_entry=entry,
            # Keep only the user's own choices, not "disabled with its integration".
            disabled_by=user if old.disabled_by == user else None,
            hidden_by=old.hidden_by if old.hidden_by == er.RegistryEntryHider.USER else None,
        )
        if new.entity_id != old_entity_id:
            try:
                new = ent_reg.async_update_entity(new.entity_id, new_entity_id=old_entity_id)
            except ValueError:
                _LOGGER.warning(
                    "Migration: could not keep entity_id %s, got %s", old_entity_id, new.entity_id
                )
        ent_reg.async_update_entity(
            new.entity_id,
            name=old.name,
            icon=old.icon,
            area_id=old.area_id,
            aliases=old.aliases,
            labels=old.labels,
            categories=old.categories,
            device_class=old.device_class,
        )
        for option_domain, options in old.options.items():
            ent_reg.async_update_entity_options(new.entity_id, option_domain, options)
        _LOGGER.info("Migration: %s now provided by %s (%s)", new.entity_id, DOMAIN, uid)
        moved += 1

    if source_device_id and (old_device := dev_reg.async_get(source_device_id)):
        new_device = dev_reg.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, DEVICE_IDENTIFIER)},
            manufacturer=MANUFACTURER,
            name=DEVICE_NAME,
            model=DEVICE_MODEL,
        )
        dev_reg.async_update_device(
            new_device.id,
            area_id=old_device.area_id or new_device.area_id,
            name_by_user=old_device.name_by_user or new_device.name_by_user,
            labels=old_device.labels | new_device.labels,
        )
        remaining = er.async_entries_for_device(
            ent_reg, source_device_id, include_disabled_entities=True
        )
        owners = {
            e.domain
            for ce_id in old_device.config_entries
            if (e := hass.config_entries.async_get_entry(ce_id))
        }
        if not remaining and owners <= {"mqtt"}:
            # MQTT devices are not recreated once the gateway is stopped.
            dev_reg.async_remove_device(source_device_id)
        elif not remaining:
            _LOGGER.info(
                "Migration: source device %s is empty; remove its integration (%s)",
                old_device.name_by_user or old_device.name, ", ".join(sorted(owners)),
            )

    return moved
