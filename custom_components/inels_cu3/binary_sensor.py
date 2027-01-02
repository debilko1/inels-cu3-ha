"""Dvojstavové snímače: okná, dvere, pohyb, záplava, poruchy, systémové bity len na čítanie, spojenie s CU,
a pri každom kúrení snímač „kúri“ (pre panely – nahrádza šablónového pomocníka)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from homeassistant.components.climate import HVACAction

from .climate import ClimateLogic, has_action
from .entity import InelsEntity, room_device
from .mapdata import CLIMATE_POLL_PARTS

READ_ONLY_KINDS = {"light", "switch", "sysbit", "group"}


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    ents: list = [InelsConnection(entry, hub)]
    for e in entry.runtime_data.entities:
        if e["kind"] in ("binary_sensor", "trouble") or (e["read_only"] and e["kind"] in READ_ONLY_KINDS):
            ents.append(InelsBinary(entry, hub, e))
        elif e["kind"] == "climate" and has_action(e):
            ents.append(InelsHeating(entry, hub, e))
    async_add_entities(ents)


class InelsBinary(InelsEntity, BinarySensorEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        dc = self.opts.get("device_class")
        if self.data["kind"] == "trouble" and not dc:
            dc = "problem"
        try:
            self._attr_device_class = BinarySensorDeviceClass(dc) if dc else None
        except ValueError:
            self._attr_device_class = None
        self._invert = bool(self.opts.get("invert"))

    @property
    def is_on(self) -> bool | None:
        v = self.raw()
        if v is None:
            return None
        return (v != 0) != self._invert


class InelsHeating(ClimateLogic, InelsEntity, BinarySensorEntity):
    """Zapnuté, keď okruh práve kúri (relé okruhu) – rovnaké pravidlo ako hvac_action termostatu."""
    _attr_icon = "mdi:fire"

    def __init__(self, entry, hub, data) -> None:
        super().__init__(entry, hub, data)
        self.full = "ctrl_manual_temp" in self.k and "ctrl_manual_mode" in self.k
        self._attr_name = f"{data['name']} – kúri"
        self._attr_unique_id = f"{self._attr_unique_id}_heating"
        self._attr_icon = "mdi:fire"

    def _watched_keys(self) -> list[int]:
        return [v for n, v in self.k.items() if n in CLIMATE_POLL_PARTS]

    @property
    def available(self) -> bool:
        return self.hub.connected

    @property
    def is_on(self) -> bool | None:
        a = self._calc_action()
        return None if a is None else a == HVACAction.HEATING

    @property
    def extra_state_attributes(self) -> dict:
        return {"inels_id": self.data["id"], "heating_of": self.data["id"]}


class InelsConnection(BinarySensorEntity):
    """Diagnostika: či je HA práve spojený s CU (pre denník stability a upozornenia)."""
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "cu_connection"

    def __init__(self, entry, hub) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_connection"
        self._attr_device_info = room_device(entry, "")

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.subscribe([], self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return self.hub.connected

    @property
    def extra_state_attributes(self) -> dict:
        return {"cu_status": self.hub.status, "host": self.hub.host, "port": self.hub.port}
