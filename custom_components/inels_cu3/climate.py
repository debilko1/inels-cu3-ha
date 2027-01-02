"""Kúrenie / chladenie.

Plné ovládanie (kontrolér, manuál iDM3 kap. 15.7):
  nastavenie teploty: Manual-Therm-AIN = °C×100, potom Control-Manual-IN = 7
  návrat na časový plán: Control-Manual-IN = 0, protimrazová: 5
  zap/vyp okruhu: Control-IN, kúrenie/chladenie: Control-HC-IN (0/1)
Zjednodušené ovládanie (bez kontroléra, ako aplikácia iHC): stav okruhu 0x8203… –
bity 0–3 režim (1 minimum, 2 útlm, 3 normál, 4 komfort), bit 6 zapnuté, bit 7 automat.
"""
from __future__ import annotations

from homeassistant.components.climate import (
    ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import MANUAL_ANTIFREEZE, MANUAL_AUTO, MANUAL_TEMP
from .cu3.values import HcaState
from .entity import InelsEntity
from .mapdata import CLIMATE_POLL_PARTS, temp_c

PRESET_SCHEDULE = "schedule"
PRESET_MANUAL = "manual"
PRESET_ANTIFREEZE = "antifreeze"
HCA_PRESETS = {1: "minimum", 2: "setback", 3: "normal", 4: "comfort"}


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    async_add_entities(InelsClimate(entry, hub, e) for e in entry.runtime_data.entities
                       if e["kind"] == "climate")


class ClimateLogic:
    """Výpočet režimu a činnosti – spoločný pre termostat aj snímač „kúri“ (entity s raw/k/full)."""
    full: bool

    def _hca(self) -> HcaState | None:
        v = self.raw("state")
        return None if v is None else HcaState.decode(v)

    def _calc_mode(self) -> HVACMode | None:
        if self.full:
            st = self.raw("ctrl_status")
            if st is None:
                return None
            if st == 0:
                return HVACMode.OFF
            return HVACMode.COOL if self.raw("ctrl_heat_cool") == 1 else HVACMode.HEAT
        h = self._hca()
        if h is None:
            return None
        return HVACMode.HEAT if h.on else HVACMode.OFF

    def _calc_action(self) -> HVACAction | None:
        mode = self._calc_mode()
        if mode == HVACMode.OFF:
            return HVACAction.OFF
        # Required-Heat-DOUT znamená len „režim kúrenie“ (overené na CU 1.1.2027) –
        # či naozaj kúri, ukazuje relé okruhu
        if "relay" in self.k and self.raw("relay") is not None and mode == HVACMode.HEAT:
            return HVACAction.HEATING if self.raw("relay") == 1 else HVACAction.IDLE
        if self.raw("ctrl_heating_active") == 1:
            return HVACAction.HEATING
        if self.raw("ctrl_cooling_active") == 1:
            return HVACAction.COOLING
        return HVACAction.IDLE if "ctrl_heating_active" in self.k else None


def has_action(data: dict) -> bool:
    """Či vieme zistiť, že sa práve kúri (relé okruhu alebo výstup kontroléra)."""
    return "relay" in data["keys"] or "ctrl_heating_active" in data["keys"]


class InelsClimate(ClimateLogic, InelsEntity, ClimateEntity):
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_translation_key = "inels_climate"
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.full = "ctrl_manual_temp" in self.k and "ctrl_manual_mode" in self.k
        self._attr_min_temp = float(self.opts.get("min_temp", 5))
        self._attr_max_temp = float(self.opts.get("max_temp", 30))
        self._attr_target_temperature_step = float(self.opts.get("step", 0.5))
        modes = [HVACMode.OFF, HVACMode.HEAT]
        if self.full and "ctrl_heat_cool" in self.k and self.opts.get("cooling"):
            modes.append(HVACMode.COOL)
        self._attr_hvac_modes = modes
        feats = ClimateEntityFeature.PRESET_MODE | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
        if self.full:
            feats |= ClimateEntityFeature.TARGET_TEMPERATURE
            self._attr_preset_modes = [PRESET_SCHEDULE, PRESET_MANUAL, PRESET_ANTIFREEZE]
        else:
            self._attr_preset_modes = list(HCA_PRESETS.values())
        self._attr_supported_features = feats

    def _watched_keys(self) -> list[int]:
        return [v for n, v in self.k.items() if n in CLIMATE_POLL_PARTS]

    @property
    def available(self) -> bool:
        return self.hub.connected

    # ---------------- čítanie
    @property
    def current_temperature(self) -> float | None:
        for name in ("ctrl_current_ctrl", "current"):
            if name in self.k:
                return temp_c(self.raw(name))
        return None

    @property
    def target_temperature(self) -> float | None:
        cool = self.hvac_mode == HVACMode.COOL
        for name in (("ctrl_required_cool",) if cool else ()) + ("ctrl_required_ctrl", "required"):
            if name in self.k:
                return temp_c(self.raw(name))
        return None

    @property
    def hvac_mode(self) -> HVACMode | None:
        return self._calc_mode()

    @property
    def hvac_action(self) -> HVACAction | None:
        return self._calc_action()

    @property
    def preset_mode(self) -> str | None:
        if self.full:
            m = self.raw("ctrl_manual_mode")
            if m == MANUAL_ANTIFREEZE:
                return PRESET_ANTIFREEZE
            if m == MANUAL_AUTO or (m is None and self.raw("ctrl_auto_mode") == 1):
                return PRESET_SCHEDULE
            return PRESET_MANUAL if m is not None else None
        h = self._hca()
        return None if h is None else HCA_PRESETS.get(h.mode)

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        if "ctrl_window" in self.k:
            attrs["window_open"] = self.raw("ctrl_window") == 1
        if not self.full:
            h = self._hca()
            if h is not None:
                attrs["auto"] = h.auto
        return attrs

    # ---------------- zápis
    async def async_set_temperature(self, **kwargs) -> None:
        t = kwargs.get(ATTR_TEMPERATURE)
        if t is None or not self.full:
            return
        part = "ctrl_manual_cool_temp" if self.hvac_mode == HVACMode.COOL and "ctrl_manual_cool_temp" in self.k \
            else "ctrl_manual_temp"
        await self.hub.async_set(self.k[part], round(float(t) * 100))
        await self.hub.async_set(self.k["ctrl_manual_mode"], MANUAL_TEMP)
        await self.hub.async_refresh(self._watched_keys())

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if self.full:
            value = {PRESET_SCHEDULE: MANUAL_AUTO, PRESET_ANTIFREEZE: MANUAL_ANTIFREEZE,
                     PRESET_MANUAL: MANUAL_TEMP}[preset_mode]
            await self.hub.async_set(self.k["ctrl_manual_mode"], value)
            await self.hub.async_refresh(self._watched_keys())
            return
        h = self._hca() or HcaState()
        h.mode = {v: k for k, v in HCA_PRESETS.items()}[preset_mode]
        h.on = True
        await self.hub.async_set(self.k["state"], h.encode())

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if self.full:
            if hvac_mode == HVACMode.OFF:
                await self.hub.async_set(self.k["ctrl_control"], 0)
                await self.hub.async_refresh(self._watched_keys())
                return
            if "ctrl_heat_cool" in self.k:
                await self.hub.async_set(self.k["ctrl_heat_cool"], 1 if hvac_mode == HVACMode.COOL else 0)
            await self.hub.async_set(self.k["ctrl_control"], 1)
            await self.hub.async_refresh(self._watched_keys())
            return
        h = self._hca() or HcaState()
        h.on = hvac_mode != HVACMode.OFF
        await self.hub.async_set(self.k["state"], h.encode())

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
