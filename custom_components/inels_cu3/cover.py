"""Žalúzie: dve relé (hore / dole). Pred zapnutím jedného smeru sa druhý vždy vypne.

Poloha nie je známa (relé bez spätnej väzby). Zobrazí sa posledný smer pohybu – otvorené / zatvorené –
a pamätá sa aj po reštarte Home Assistantu."""
from __future__ import annotations

from homeassistant.components.cover import CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.const import STATE_CLOSED, STATE_OPEN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    async_add_entities(InelsCover(entry, hub, e) for e in entry.runtime_data.entities
                       if e["kind"] == "cover" and not e["read_only"])


class InelsCover(InelsEntity, CoverEntity, RestoreEntity):
    _attr_device_class = CoverDeviceClass.BLIND
    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    _attr_assumed_state = True
    _last: str | None = None          # "open" / "closed" – posledný smer pohybu

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        if last is not None and last.state in (STATE_OPEN, STATE_CLOSED):
            self._last = "open" if last.state == STATE_OPEN else "closed"
        self.async_on_remove(self.hub.subscribe(self._watched_keys(), self._on_change))

    @callback
    def _on_change(self) -> None:
        # pohyb spustený aj tlačidlom na stene – zapamätá sa smer
        if self.raw("up"):
            self._last = "open"
        elif self.raw("down"):
            self._last = "closed"
        self.async_write_ha_state()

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
        if self._last is None:
            return None  # zatiaľ sa nehýbala – poloha nie je známa
        return self._last == "closed"

    async def async_open_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["down"], 0)
        await self.hub.async_set(self.k["up"], 1)
        self._last = "open"

    async def async_close_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["up"], 0)
        await self.hub.async_set(self.k["down"], 1)
        self._last = "closed"

    async def async_stop_cover(self, **kwargs) -> None:
        await self.hub.async_set(self.k["up"], 0)
        await self.hub.async_set(self.k["down"], 0)
