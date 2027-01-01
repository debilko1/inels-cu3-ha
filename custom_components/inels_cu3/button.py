"""Tlačidlá: scény z Connection Servera (zoznam príkazov SET) a skupiny na hromadné vypnutie („sv VYP“)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .cu3.keys import parse_key
from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    ents: list = [InelsScene(entry, hub, e) for e in entry.runtime_data.entities
                  if e["kind"] == "script" and e["options"].get("actions")]
    ents += [InelsGroupButton(entry, hub, e) for e in entry.runtime_data.entities
             if e["kind"] == "group" and "press_value" in e["options"] and not e["read_only"]]
    async_add_entities(ents)


class InelsScene(InelsEntity, ButtonEntity):
    _attr_icon = "mdi:lightbulb-group-off-outline"

    def _watched_keys(self) -> list[int]:
        return []

    @property
    def available(self) -> bool:
        # stav skupiny sa čítať nedá (CU vracia N) – tlačidlo je dostupné, kým je CU pripojená
        return self.hub.connected

    async def async_press(self) -> None:
        for a in self.opts.get("actions", []):
            await self.hub.async_set(parse_key(a["key"]), int(a.get("value", 0)))


class InelsGroupButton(InelsEntity, ButtonEntity):
    """Skupina výstupov iNELS: stlačenie pošle do skupiny hodnotu (pri „VYP“ 0 = všetko vypnúť)."""
    _attr_icon = "mdi:lightbulb-group-off-outline"

    def _watched_keys(self) -> list[int]:
        return []

    @property
    def available(self) -> bool:
        # stav skupiny sa čítať nedá (CU vracia N) – tlačidlo je dostupné, kým je CU pripojená
        return self.hub.connected

    async def async_press(self) -> None:
        await self.hub.async_set(self.k["main"], int(self.opts.get("press_value", 0)))
