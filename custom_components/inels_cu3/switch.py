"""Spínače: relé zásuviek a spotrebičov, systémové bity, digitálne skupiny."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    ents = []
    for e in entry.runtime_data.entities:
        if e["read_only"]:
            continue
        if e["kind"] in ("switch", "sysbit") or (e["kind"] == "group" and not e["options"].get("analog")
                                                    and "press_value" not in e["options"]):
            ents.append(InelsSwitch(entry, hub, e))
    async_add_entities(ents)


class InelsSwitch(InelsEntity, SwitchEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        # skupina iNELS je z pohľadu CS len na zápis – stav nemusí byť spoľahlivý
        self._attr_assumed_state = self.data["kind"] == "group"

    @property
    def is_on(self) -> bool | None:
        v = self.raw()
        return None if v is None else v != 0

    async def async_turn_on(self, **kwargs) -> None:
        await self.hub.async_set(self.k["main"], 1)

    async def async_turn_off(self, **kwargs) -> None:
        await self.hub.async_set(self.k["main"], 0)
