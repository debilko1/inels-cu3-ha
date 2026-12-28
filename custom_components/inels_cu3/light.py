"""Svetlá (relé) a stmievače (analógový výstup 0–100 %)."""
from __future__ import annotations

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_TRANSITION, ColorMode, LightEntity, LightEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import InelsEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    ents = []
    for e in entry.runtime_data.entities:
        if e["read_only"]:
            continue
        if e["kind"] == "light":
            ents.append(InelsLight(entry, hub, e))
        elif e["kind"] == "dimmer" or (e["kind"] == "group" and e["options"].get("analog")
                                         and "press_value" not in e["options"]):
            ents.append(InelsDimmer(entry, hub, e))
    async_add_entities(ents)


class InelsLight(InelsEntity, LightEntity):
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    @property
    def is_on(self) -> bool | None:
        v = self.raw()
        return None if v is None else v != 0

    async def async_turn_on(self, **kwargs) -> None:
        await self.hub.async_set(self.k["main"], 1)

    async def async_turn_off(self, **kwargs) -> None:
        await self.hub.async_set(self.k["main"], 0)


class InelsDimmer(InelsEntity, LightEntity):
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_supported_features = LightEntityFeature.TRANSITION

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._last_on = 100

    @property
    def is_on(self) -> bool | None:
        v = self.raw()
        return None if v is None else v > 0

    @property
    def brightness(self) -> int | None:
        v = self.raw()
        if v is None:
            return None
        if v > 0:
            self._last_on = v
        return round(max(0, min(100, v)) * 255 / 100)

    async def async_turn_on(self, **kwargs) -> None:
        pct = self._last_on
        if ATTR_BRIGHTNESS in kwargs:
            pct = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
        ramp = kwargs.get(ATTR_TRANSITION)
        await self.hub.async_set(self.k["main"], pct, int(ramp) if ramp else None)

    async def async_turn_off(self, **kwargs) -> None:
        ramp = kwargs.get(ATTR_TRANSITION)
        await self.hub.async_set(self.k["main"], 0, int(ramp) if ramp else None)
