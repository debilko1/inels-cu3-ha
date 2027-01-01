"""Integrácia iNELS CU3 – ovládanie centrálnej jednotky iNELS3 cez ASCII protokol (port 1111).

Čo sa má v HA objaviť, určuje *mapa projektu* z programu iNELS Migrátor. Program ju pošle službou
``inels_cu3.import_map``; integrácia si ju uloží a podľa nej vytvorí entity rozdelené do miestností.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import voluptuous as vol
import yaml

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

from .const import (
    CONF_SCAN_INTERVAL, CONF_SEPARATOR, DEFAULT_SCAN_INTERVAL, DEFAULT_SEPARATOR, DOMAIN, PLATFORMS,
    SERVICE_IMPORT_MAP, SERVICE_SET_VALUE, STORAGE_VERSION,
)
from .cu3.keys import parse_key
from .cu3.protocol import CU3Error
from .hub import InelsHub
from .mapdata import CLIMATE_POLL_PARTS, KINDS, polled_keys, validate_map

_LOGGER = logging.getLogger(__name__)


@dataclass
class InelsData:
    hub: InelsHub
    entities: list[dict]
    map_info: dict = field(default_factory=dict)


type InelsConfigEntry = ConfigEntry[InelsData]


def _map_store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.map")


async def async_setup_entry(hass: HomeAssistant, entry: InelsConfigEntry) -> bool:
    stored = await _map_store(hass, entry.entry_id).async_load() or {}
    entities = stored.get("entities", [])
    keys, counters = polled_keys(entities)
    hub = InelsHub(hass, entry.data[CONF_HOST], entry.data.get(CONF_PORT, 1111),
                   entry.data.get(CONF_SEPARATOR, DEFAULT_SEPARATOR),
                   entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL), keys, counters, entry.entry_id)
    entry.runtime_data = InelsData(hub, entities, stored.get("info", {}))
    await hub.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entities:
        _remove_leftovers(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    _register_services(hass)
    return True


def _remove_leftovers(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Zmaže entity tejto integrácie, ktoré podľa aktuálnej mapy už nevznikli (prvok z mapy
    zmizol alebo zmenil druh, napr. stmievač -> tlačidlo), a miestnosti (zariadenia) bez entít.
    Vypnuté entity a entity iných integrácií nechá tak."""
    ent_reg = er.async_get(hass)
    removed = 0
    for reg in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        st = hass.states.get(reg.entity_id)
        # žiadny stav, alebo len náhradný stav „už nie je poskytovaná“ (restored), ktorý HA zapíše
        # za entitu, ktorú po novom načítaní už žiadna platforma nevytvorila
        if reg.disabled_by is None and (st is None or st.attributes.get("restored")):
            ent_reg.async_remove(reg.entity_id)
            if st is not None:
                hass.states.async_remove(reg.entity_id)
            removed += 1
    dev_reg = dr.async_get(hass)
    for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if not er.async_entries_for_device(ent_reg, dev.id, include_disabled_entities=True):
            dev_reg.async_update_device(dev.id, remove_config_entry_id=entry.entry_id)
    if removed:
        _LOGGER.info("Odstránené staré entity, ktoré už nie sú v mape: %d", removed)


async def _async_reload(hass: HomeAssistant, entry: InelsConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: InelsConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.hub.async_stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Pri odstránení integrácie zmazať aj uloženú mapu a súčty čítačov."""
    await _map_store(hass, entry.entry_id).async_remove()
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.counters").async_remove()


# ---------------------------------------------------------------------------------- služby
def _entry_for_call(hass: HomeAssistant, call: ServiceCall) -> ConfigEntry:
    entries = hass.config_entries.async_entries(DOMAIN)
    entry_id = call.data.get("entry_id")
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
    if len(entries) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_ambiguous")
    return entries[0]


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_IMPORT_MAP):
        return

    async def import_map(call: ServiceCall) -> dict:
        entry = _entry_for_call(hass, call)
        try:
            data = yaml.safe_load(call.data["map"])
        except yaml.YAMLError as err:
            raise ServiceValidationError(f"Mapa nie je platný YAML: {err}") from err
        entities, problems = validate_map(data)
        if problems:
            raise ServiceValidationError("Mapa obsahuje chyby: " + "; ".join(problems[:10]))
        info = {"source": call.data.get("source", ""), "count": len(entities)}
        await _map_store(hass, entry.entry_id).async_save({"entities": entities, "info": info})
        hass.config_entries.async_schedule_reload(entry.entry_id)
        kinds: dict[str, int] = {}
        for e in entities:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        return {"entities": len(entities), "kinds": kinds}

    async def set_value(call: ServiceCall) -> None:
        entry = _entry_for_call(hass, call)
        try:
            await entry.runtime_data.hub.async_set(parse_key(call.data["key"]), int(call.data["value"]))
        except CU3Error as err:
            raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN, SERVICE_IMPORT_MAP, import_map,
        schema=vol.Schema({vol.Required("map"): cv.string, vol.Optional("entry_id"): cv.string,
                           vol.Optional("source"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, SERVICE_SET_VALUE, set_value,
        schema=vol.Schema({vol.Required("key"): cv.string, vol.Required("value"): vol.Coerce(int),
                           vol.Optional("entry_id"): cv.string}))


__all__ = ["CLIMATE_POLL_PARTS", "KINDS"]
