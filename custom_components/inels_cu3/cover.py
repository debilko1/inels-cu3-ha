"""Žalúzie: dve relé (hore / dole). Pred zapnutím jedného smeru sa druhý vždy vypne."""
from __future__ import annotations

from homeassistant.components.cover import CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    async_add_entities(InelsCover(entry, hub, e) for e in entry.runtime_data.entities
                       if e["kind"] == "cover" and not e["read_only"])


class InelsCover(InelsEntity, CoverEntity):
    _attr_device_class = CoverDeviceClass.BLIND
    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    _attr_assumed_state = True

    @property
    def available(self) -> bool:
        return self.hub.connected

    @property
    def is_opening(self) -> bool:
        return bool(self.raw("up"))

    @property
    def is_closing(self) -> bool:
        return bool(self.raw("down"))

    @property
    def is_closed(self) -> bool | None:
        return None      # poloha nie je známa (relé bez spätnej väzby)

    async def async_open_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["down"], 0)
        await self.hub.async_set(self.k["up"], 1)

    async def async_close_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["up"], 0)
        await self.hub.async_set(self.k["down"], 1)

    async def async_stop_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["up"], 0)
        await self.hub.async_set(self.k["down"], 0)
