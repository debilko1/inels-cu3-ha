"""Merané hodnoty (teplota, vlhkosť, tlak, analógové snímače), systémové integery a vodomer (čítač)."""
from __future__ import annotations

from homeassistant.components.sensor import DEVICE_CLASS_UNITS, SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import InelsEntity, room_device
from .mapdata import scaled


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data.hub
    ents: list = [InelsCuStatus(entry, hub)]
    for e in entry.runtime_data.entities:
        if e["kind"] in ("sensor", "sysint"):
            ents.append(InelsSensor(entry, hub, e))
        elif e["kind"] == "counter":
            ents.append(InelsCounter(entry, hub, e))
    async_add_entities(ents)


def _device_class(name: str | None) -> SensorDeviceClass | None:
    try:
        return SensorDeviceClass(name) if name else None
    except ValueError:
        return None


class InelsSensor(InelsEntity, SensorEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._attr_device_class = _device_class(self.opts.get("device_class"))
        unit = self.opts.get("unit")
        self._attr_native_unit_of_measurement = unit or None
        if self._attr_device_class is not None and not unit:
            self._attr_device_class = None        # HA vyžaduje jednotku pri triede zariadenia
        allowed = DEVICE_CLASS_UNITS.get(self._attr_device_class) if self._attr_device_class else None
        if allowed is not None and unit not in allowed:
            self._attr_device_class = None        # napr. „tlak“ v mV – jednotka ostane, trieda nie
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        d = self.hub.value(self.k["main"])
        if d is None or d.number is None:
            return None
        v = scaled(d.number, self.opts)
        # mimo rozsahu z aplikácie iHC (napr. miestnosť bez čidla) = neznáma hodnota
        try:
            lo = float(self.opts["min_disp"]) if "min_disp" in self.opts else None
            hi = float(self.opts["max_disp"]) if "max_disp" in self.opts else None
        except (TypeError, ValueError):
            lo = hi = None
        if v is not None and ((lo is not None and v < lo) or (hi is not None and v > hi)):
            return None
        return v


class InelsCounter(InelsEntity, SensorEntity):
    """Súčet impulzov vodomeru – nepretržitý aj po pretečení 16-bitového čítača a reštarte CU."""
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, *args) -> None:
        super().__init__(*args)
        dc = self.opts.get("device_class", "water")
        self._attr_device_class = _device_class(dc)
        unit = self.opts.get("unit")
        if not unit and self._attr_device_class == SensorDeviceClass.WATER:
            unit = UnitOfVolume.LITERS
        self._attr_native_unit_of_measurement = unit
        self._per_unit = float(self.opts.get("pulses_per_unit", 1) or 1)

    @property
    def available(self) -> bool:
        return True     # súčet je uložený v HA, ukazuje sa aj pri výpadku CU

    @property
    def native_value(self):
        return round(self.hub.counters.total(self.k["main"]) / self._per_unit, 3)

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        attrs["cu_counter_raw"] = self.raw()
        return attrs


class InelsCuStatus(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "cu_status"

    def __init__(self, entry, hub) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_cu_status"
        self._attr_device_info = room_device(entry, "")

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.subscribe([], self.async_write_ha_state))

    @property
    def native_value(self) -> str | None:
        return self.hub.status if self.hub.connected else "offline"
