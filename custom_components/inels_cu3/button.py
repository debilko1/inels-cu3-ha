"""Scény z Connection Servera ako tlačidlá: stlačenie pošle do CU zoznam príkazov SET."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .cu3.keys import parse_key
from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    async_add_entities(InelsScene(entry, hub, e) for e in entry.runtime_data.entities
                       if e["kind"] == "script" and e["options"].get("actions"))


class InelsScene(InelsEntity, ButtonEntity):
    _attr_icon = "mdi:lightbulb-group-off-outline"

    def _watched_keys(self) -> list[int]:
        return []

    async def async_press(self) -> None:
        for a in self.opts.get("actions", []):
            await self.hub.async_set(parse_key(a["key"]), int(a.get("value", 0)))
