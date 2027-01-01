"""Spojenie s CU3: udržiava TCP spojenie, číta stavy (udalosti + pravidelné čítanie) a posiela príkazy.

Hub je jeden na centrálnu jednotku. Entity sa prihlásia na kľúče, ktoré ich zaujímajú, a hub ich
upozorní pri každej zmene. Pri výpadku sa hub sám znova pripája (5 s, 10 s, … max. 60 s).
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import COUNTER_WRAP, DOMAIN, STORAGE_VERSION
from .cu3.keys import parse_key
from .cu3.protocol import CU3Client, CU3Error, Event
from .cu3.values import Decoded

_LOGGER = logging.getLogger(__name__)

WATCHDOG_TICK = 2          # s – ako často sa kontroluje, či CU žije
REREAD_EVERY = 30          # pri scan_interval 10 s = približne každých 5 minút


class CounterTotals:
    """Súčet impulzov 16-bitového čítača, ktorý prežije pretečenie aj vynulovanie po reštarte CU."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.counters")
        self.data: dict[str, dict] = {}

    async def async_load(self) -> None:
        self.data = await self._store.async_load() or {}

    def update(self, key: int, raw: int) -> float:
        k = f"{key:08X}"
        rec = self.data.get(k)
        if rec is None:
            rec = self.data[k] = {"last": raw, "total": 0}
        else:
            last = rec["last"]
            if raw >= last:
                delta = raw - last
            elif last - raw > COUNTER_WRAP // 2:
                delta = raw + COUNTER_WRAP - last          # pretečenie 65535 -> 0
            else:
                delta = raw                                # čítač vynulovaný (reštart CU)
            rec["total"] += delta
            rec["last"] = raw
        self._store.async_delay_save(lambda: self.data, 30)
        return rec["total"]

    def total(self, key: int) -> float:
        return self.data.get(f"{key:08X}", {}).get("total", 0)


class InelsHub:
    def __init__(self, hass: HomeAssistant, host: str, port: int, separator: str,
                 scan_interval: int, keys: list[int], counter_keys: set[int], entry_id: str) -> None:
        self.hass = hass
        self.host, self.port, self.separator = host, port, separator
        self.scan_interval = scan_interval
        self.keys = sorted(set(keys))
        self.counter_keys = counter_keys
        self.values: dict[int, Decoded] = {}
        self.unreadable: set[int] = set()        # kľúče, na ktoré CU odpovedá „GET N“
        self._polls = 0
        self.status: str | None = None
        self.connected = False
        self.counters = CounterTotals(hass, entry_id)
        self._client: CU3Client | None = None
        self._listeners: dict[int, set[Callable[[], None]]] = defaultdict(set)
        self._conn_listeners: set[Callable[[], None]] = set()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    # ---------- životný cyklus ----------
    async def async_start(self) -> None:
        await self.counters.async_load()
        self._task = self.hass.async_create_background_task(self._run(), f"{DOMAIN} {self.host}")

    async def async_stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
        if self._client:
            await self._client.close()

    async def _run(self) -> None:
        delay = 5
        while not self._stop.is_set():
            client = CU3Client(self.host, self.port, self.separator)
            client.on_event = self._on_event
            client.on_status = self._on_status
            try:
                await client.connect()
                self._client = client
                self.unreadable.clear()          # po novom pripojení skúsiť prečítať všetko znova
                self._polls = 0
                self.status = await client.get_status()
                await self._poll()
                self._set_connected(True)
                delay = 5
                loop = asyncio.get_running_loop()
                last_poll = loop.time()
                # kontrola spojenia každé 2 s (CU posiela NOP každých 10 s), čítanie podľa scan_interval
                while client.alive() and not self._stop.is_set():
                    try:
                        await asyncio.wait_for(self._stop.wait(), WATCHDOG_TICK)
                    except asyncio.TimeoutError:
                        pass
                    if self._stop.is_set() or not client.alive():
                        break
                    if loop.time() - last_poll >= self.scan_interval:
                        last_poll = loop.time()
                        await self._poll()
                if not self._stop.is_set() and not client.alive():
                    _LOGGER.warning("CU %s:%s neposiela NOP – spojenie prerušené, pripájam znova",
                                    self.host, self.port)
            except asyncio.CancelledError:
                raise
            except (OSError, CU3Error, asyncio.TimeoutError) as err:
                _LOGGER.warning("Spojenie s CU %s:%s zlyhalo: %s", self.host, self.port, err)
            finally:
                await client.close()
                self._client = None
                self._set_connected(False)
            if self._stop.is_set():
                break
            try:
                await asyncio.wait_for(self._stop.wait(), delay)
            except asyncio.TimeoutError:
                pass
            delay = min(delay * 2, 60)

    async def _poll(self) -> None:
        if not self._client or not self.keys:
            return
        # kľúče, ktoré CU na GET odmieta (čítače 0x0206…), sa nečítajú – ich hodnotu prinesie udalosť
        # raz za REREAD_EVERY čítaní sa skúsia znova aj tie (napr. regulátor bez teplotného čidla
        # vráti najprv N, po pripojení vypínača už platnú hodnotu)
        self._polls += 1
        retry = self._polls % REREAD_EVERY == 0
        keys = [k for k in self.keys if retry or k not in self.unreadable]
        if not keys:
            return
        result = await self._client.get_many(keys)
        for k, d in result.items():
            self._store_value(k, d)

    # ---------- príkazy ----------
    async def async_set(self, key: int | str, value: int, ramp: int | None = None) -> None:
        if not self._client or not self.connected:
            raise CU3Error("CU nie je pripojená")
        k = parse_key(key)
        client = self._client
        try:
            ok = await client.set(k, int(value), ramp)
        except CU3Error:
            if not client.alive():
                await client.close()             # slučka v _run to zistí a pripojí sa znova
            raise
        if not ok:
            raise CU3Error(f"CU odmietla SET {k:#010x}")
        # okamžite overiť skutočný stav (nečakať na udalosť ani na ďalšie čítanie)
        d = await self._client.get(k)
        self._store_value(k, d)

    async def async_refresh(self, keys: list[int], delay: float = 0.3) -> None:
        """Prečíta vybrané kľúče hneď (napr. výstupy kontroléra po zmene teploty)."""
        if not self._client or not self.connected or not keys:
            return
        await asyncio.sleep(delay)
        for k, d in (await self._client.get_many(keys)).items():
            self._store_value(k, d)

    # ---------- stavy ----------
    def value(self, key: int | str | None) -> Decoded | None:
        if key is None:
            return None
        return self.values.get(parse_key(key))

    def number(self, key: int | str | None) -> int | None:
        d = self.value(key)
        return d.number if d is not None else None

    def _store_value(self, k: int, d: Decoded) -> None:
        if d.fmt != "nack" and k in self.unreadable:
            self.unreadable.discard(k)
        if d.fmt in ("nack",):
            if k not in self.unreadable:
                self.unreadable.add(k)
                _LOGGER.info("CU nevracia kľúč %#010x cez GET (skupina, čítač alebo zatiaľ neplatná "
                             "hodnota) – berie sa z udalostí a čas od času sa skúsi znova", k)
            if k in self.values and self.values[k].number is not None:
                return                                   # nechať poslednú hodnotu z udalosti
        self.values[k] = d
        if k in self.counter_keys and d.number is not None:
            self.counters.update(k, d.number)
        for cb in list(self._listeners.get(k, ())):
            cb()

    async def _on_event(self, ev: Event) -> None:
        self._store_value(ev.key, ev.value)

    async def _on_status(self, status: str) -> None:
        self.status = status
        for cb in list(self._conn_listeners):
            cb()

    def _set_connected(self, value: bool) -> None:
        if self.connected != value:
            self.connected = value
            for cb in list(self._conn_listeners):
                cb()
            for cbs in list(self._listeners.values()):
                for cb in list(cbs):
                    cb()

    # ---------- odbery ----------
    @callback
    def subscribe(self, keys: list[int], cb: Callable[[], None]) -> Callable[[], None]:
        for k in keys:
            self._listeners[k].add(cb)
        self._conn_listeners.add(cb)

        def remove() -> None:
            for k in keys:
                self._listeners[k].discard(cb)
            self._conn_listeners.discard(cb)
        return remove
