"""Spoločný základ entít: zariadenie = miestnosť (HA z nej vytvorí oblasť), stav z hubu."""
from __future__ import annotations

import re
import unicodedata

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .hub import InelsHub


def slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "x"


def room_device(entry: ConfigEntry, room: str) -> DeviceInfo:
    if not room:
        return DeviceInfo(identifiers={(DOMAIN, f"{entry.entry_id}_cu")}, name="iNELS CU3",
                          manufacturer="ELKO EP", model="CU3")
    return DeviceInfo(identifiers={(DOMAIN, f"{entry.entry_id}_room_{slug(room)}")}, name=room,
                      manufacturer="ELKO EP", model="iNELS3", suggested_area=room,
                      via_device=(DOMAIN, f"{entry.entry_id}_cu"))


class InelsEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, hub: InelsHub, data: dict) -> None:
        self.hub = hub
        self.data = data
        self.opts: dict = data.get("options", {})
        self.k: dict[str, int] = data["keys"]
        self._attr_name = data["name"]
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_{data['id']}"
        self._attr_device_info = room_device(entry, data.get("room", ""))
        if self.opts.get("icon"):
            self._attr_icon = self.opts["icon"]

    def _watched_keys(self) -> list[int]:
        return list(self.k.values())

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.subscribe(self._watched_keys(), self.async_write_ha_state))

    @property
    def available(self) -> bool:
        if not self.hub.connected:
            return False
        main = self.k.get("main")
        if main is None:
            return True
        d = self.hub.value(main)
        return d is None or d.fmt != "nack"

    @property
    def extra_state_attributes(self) -> dict:
        attrs = {"inels_id": self.data["id"]}
        main = self.k.get("main")
        if main is not None:
            attrs["inels_key"] = f"0x{main:08X}"
            d = self.hub.value(main)
            if d is not None and d.error:
                attrs["inels_error"] = d.error
        return attrs

    def raw(self, name: str = "main") -> int | None:
        return self.hub.number(self.k.get(name))
