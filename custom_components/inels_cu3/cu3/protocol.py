"""Klient ASCII protokolu centrálnej jednotky CU3 (TCP, štandardne port 1111).

Príkazy (oddeľovač podľa nastavenia CU, štandardne medzera, koniec riadku CRLF):
  GET k1 k2 k3           -> GET k1 v1 N k3 v3  (overené na skutočnej CU3 18.12.2026)
                             viac kľúčov v jednom GET; pri zlom/nečitateľnom kľúči CU vráti len „N“
                             (bez kľúča), preto sa odpoveď páruje podľa poradia kľúčov v príkaze.
                             „GET a ; GET b“ CU NEPOZNÁ – bodkočiarku a slovo GET berie ako ďalšie kľúče.
  SET kľúč hodnota [rampa]-> SET kľúč A         | SET N
  Čítače (0x0206….) skutočná CU cez GET nevracia (N) – ich hodnota príde len udalosťou 1F
  (v iDM zaškrtnúť Counter_Change).
  GETSTATUS               -> GETSTATUS RUN|FASTRUN|STOP|…
Asynchrónne správy z CU:
  NOP                     každých 10 s (kontrola spojenia)
  EVENT kód kľúč hodnota  udalosti zaškrtnuté v iDM (Konfigurácia CU)
  EVENTSTATUS stav        zmena stavu CU (pri FASTRUN CU pošle stavy všetkých prvkov)
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Awaitable, Callable

from .keys import fmt_key, parse_key
from .values import Decoded, detect_and_decode, encode

log = logging.getLogger(__name__)

EVENT_NAMES = {
    "01": "Digital IN Short Down", "02": "Digital IN Short Up", "03": "Digital IN Long Down",
    "04": "Digital IN Long Up", "05": "Digital OUT Switch On", "06": "Digital OUT Switch Off",
    "07": "Analog IN Value Change", "08": "Analog IN Error", "09": "Analog OUT Value Changed",
    "0A": "Analog OUT Switch On", "0B": "Analog OUT Switch Off", "0C": "Analog IN ErrorBack",
    "0D": "Temperature High Overflow", "0E": "Temperature High Overflow Back",
    "0F": "Temperature Low Overflow", "10": "Temperature Low Overflow Back",
    "11": "Trouble Over Load Error", "12": "Trouble Over Load Error Back",
    "13": "Trouble Over Temp Error", "14": "Trouble Over Temp Error Back",
    "15": "Temperature Change", "1D": "Timer Tick", "1E": "Timer Elapsed",
    "1F": "Counter Change", "20": "Counter Reached Value", "23": "Program Value Switch On",
    "24": "Program Value Switch Off", "26": "SysInt Change", "27": "SysInt Change Up",
    "28": "SysInt Change Down", "29": "Digital IN Switch On", "30": "Digital IN Switch Off",
    "31": "GSM IncomeCall", "32": "GSM EndIncomeCall", "33": "GSM IncomeSMS",
    "34": "GSM EndIncomeSMS", "35": "GSM OutcomeCall", "36": "GSM EndOutcomeCall",
}

CU_STATES = {"RUN", "RUNWARNING", "FASTRUN", "FASTRUNWARNING", "ERROR", "BOOT", "WAITFIRMWARE", "STOP"}


@dataclass
class Event:
    code: str
    key: int
    value: Decoded

    @property
    def name(self) -> str:
        return EVENT_NAMES.get(self.code.upper(), f"udalosť {self.code}")


class CU3Error(Exception):
    pass


class CU3Client:
    def __init__(self, host: str, port: int = 1111, separator: str = " ",
                 timeout: float = 5.0, batch: int = 20, nop_timeout: float = 25.0):
        self.host, self.port, self.sep = host, port, separator
        self.timeout, self.batch, self.nop_timeout = timeout, batch, nop_timeout
        self.value_format: str | None = None          # dec | hex | 0x – zistené z odpovedí
        self.on_event: Callable[[Event], Awaitable[None] | None] | None = None
        self.on_status: Callable[[str], Awaitable[None] | None] | None = None
        self.on_line: Callable[[str, str], None] | None = None   # (smer '<'/'>', riadok) – pre log
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None
        self._get_batches: deque[tuple[list[int], asyncio.Future]] = deque()   # odoslané GET v poradí
        self._set_waiters: dict[int, deque[asyncio.Future]] = defaultdict(deque)
        self._set_order: deque[tuple[int, asyncio.Future]] = deque()
        self._status_waiters: deque[asyncio.Future] = deque()
        self._last_rx = 0.0
        self._lock = asyncio.Lock()
        self.connected = False

    # ---------- spojenie ----------
    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), self.timeout)
        self.connected = True
        self._last_rx = asyncio.get_running_loop().time()
        self._task = asyncio.create_task(self._read_loop())

    async def close(self) -> None:
        self.connected = False
        if self._task:
            self._task.cancel()
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:
                pass
        self._fail_all(CU3Error("spojenie zatvorené"))

    def seconds_since_rx(self) -> float:
        return asyncio.get_running_loop().time() - self._last_rx

    def alive(self) -> bool:
        """CU posiela NOP každých 10 s – ak dlho nič neprišlo, spojenie je mŕtve."""
        return self.connected and self.seconds_since_rx() < self.nop_timeout

    # ---------- príkazy ----------
    async def get(self, key: int | str) -> Decoded:
        return (await self.get_many([key]))[parse_key(key)]

    async def get_many(self, keys: list[int | str]) -> dict[int, Decoded]:
        """Prečíta viac kľúčov príkazom „GET k1 k2 …“ (po dávkach). Ak CU na dávku neodpovie,
        kľúče sa skúsia ešte po jednom a ďalej sa číta už po jednom."""
        keys = [parse_key(k) for k in keys]
        result: dict[int, Decoded] = {}
        i = 0
        while i < len(keys):
            chunk = keys[i:i + self.batch]
            i += len(chunk)
            got = await self._get_batch(chunk)
            if got is None and not self.alive():
                # CU neodpovedá a neposiela ani NOP – spojenie je mŕtve, nečítať ďalej po jednom
                raise CU3Error("CU neodpovedá (spojenie prerušené)")
            if got is None and len(chunk) > 1:
                log.warning("CU neodpovedala na GET s %d kľúčmi – ďalej po jednom", len(chunk))
                self.batch = 1
                got = {}
                for k in chunk:
                    if not self.alive():
                        raise CU3Error("CU neodpovedá (spojenie prerušené)")
                    one = await self._get_batch([k])
                    if one:
                        got.update(one)
            for k in chunk:
                result[k] = (got or {}).get(k) or Decoded("", None, "error", "CU neodpovedala")
        return result

    async def _get_batch(self, chunk: list[int]) -> dict[int, Decoded] | None:
        f = asyncio.get_running_loop().create_future()
        entry = (chunk, f)
        self._get_batches.append(entry)
        await self._send("GET" + self.sep + self.sep.join(fmt_key(k) for k in chunk))
        try:
            return await asyncio.wait_for(f, self.timeout)
        except asyncio.TimeoutError:
            try:
                self._get_batches.remove(entry)
            except ValueError:
                pass
            return None

    def _parse_get(self, chunk: list[int], tokens: list[str]) -> dict[int, Decoded] | None:
        """Spáruje „k1 v1 N k3 v3“ s poradím kľúčov v príkaze; None = odpoveď k dávke nepatrí."""
        res: dict[int, Decoded] = {}
        i = 0
        for k in chunk:
            if i >= len(tokens):
                return None
            if tokens[i].upper() == "N":
                res[k] = Decoded("N", None, "nack", "CU kľúč odmietla (N)")
                i += 1
                continue
            try:
                if parse_key(tokens[i]) != k or i + 1 >= len(tokens):
                    return None
            except ValueError:
                return None
            d = detect_and_decode(tokens[i + 1])
            self._learn_format(d)
            if d.fmt == "nack":
                d = Decoded(tokens[i + 1], None, "nack", "neznámy kľúč (NACK)")
            res[k] = d
            i += 2
        return res

    async def set(self, key: int | str, value: int, ramp: int | None = None) -> bool:
        k = parse_key(key)
        fmt = self.value_format or "dec"
        cmd = f"SET{self.sep}{fmt_key(k)}{self.sep}{encode(value, fmt)}"
        if ramp is not None:
            cmd += f"{self.sep}{encode(ramp, fmt)}"
        f = asyncio.get_running_loop().create_future()
        self._set_waiters[k].append(f)
        self._set_order.append((k, f))
        await self._send(cmd)
        try:
            return await asyncio.wait_for(f, self.timeout)
        except asyncio.TimeoutError:
            self._discard(self._set_waiters, k, f)
            raise CU3Error(f"CU nepotvrdila SET {fmt_key(k)}")
        finally:
            self._prune(self._set_order)

    async def get_status(self) -> str:
        f = asyncio.get_running_loop().create_future()
        self._status_waiters.append(f)
        await self._send("GETSTATUS")
        return await asyncio.wait_for(f, self.timeout)

    # ---------- vnútro ----------
    async def _send(self, line: str) -> None:
        if not self._writer or not self.connected:
            raise CU3Error("nie je spojenie s CU")
        async with self._lock:
            if self.on_line:
                self.on_line(">", line)
            self._writer.write((line + "\r\n").encode("ascii"))
            await self._writer.drain()

    async def _read_loop(self) -> None:
        try:
            while True:
                raw = await self._reader.readline()
                if not raw:
                    break
                self._last_rx = asyncio.get_running_loop().time()
                for line in raw.decode("ascii", "replace").strip().split(";"):
                    line = line.strip()
                    if line:
                        await self._handle(line)
        except asyncio.CancelledError:
            return
        except Exception as e:  # pragma: no cover
            log.warning("chyba čítania: %s", e)
        self.connected = False
        self._fail_all(CU3Error("CU ukončila spojenie"))

    async def _handle(self, line: str) -> None:
        if self.on_line:
            self.on_line("<", line)
        tok = line.split(self.sep) if self.sep != " " else line.split()
        tok = [t for t in tok if t != ""]
        cmd = tok[0].upper()
        if cmd == "NOP":
            return
        if cmd == "GET":
            if not self._get_batches:
                log.debug("odpoveď GET bez čakajúceho príkazu: %s", line)
                return
            chunk, f = self._get_batches[0]
            res = self._parse_get(chunk, tok[1:])
            if res is None:                       # oneskorená odpoveď na už zrušený príkaz
                log.debug("odpoveď GET nesedí s čakajúcim príkazom: %s", line)
                return
            self._get_batches.popleft()
            if not f.done():
                f.set_result(res)
        elif cmd == "SET" and len(tok) == 2 and tok[1].upper() == "N":
            k, f = self._oldest(self._set_order)
            if f is not None:
                self._discard(self._set_waiters, k, f)
                f.set_result(False)
        elif cmd == "SET" and len(tok) >= 3:
            self._resolve(self._set_waiters, parse_key(tok[1]), tok[2].upper() == "A")
        elif cmd == "GETSTATUS" and len(tok) >= 2:
            if self._status_waiters:
                f = self._status_waiters.popleft()
                if not f.done():
                    f.set_result(tok[1])
        elif cmd == "EVENTSTATUS" and len(tok) >= 2:
            await self._call(self.on_status, tok[1])
        elif cmd == "EVENT" and len(tok) >= 4:
            d = detect_and_decode(tok[3])
            self._learn_format(d)
            await self._call(self.on_event, Event(tok[1].upper(), parse_key(tok[2]), d))
        else:
            log.debug("neznámy riadok: %s", line)

    @staticmethod
    def _prune(order: deque) -> None:
        while order and order[0][1].done():
            order.popleft()

    @staticmethod
    def _oldest(order: deque) -> tuple[int | None, asyncio.Future | None]:
        """Najstarší ešte nevybavený príkaz (odpovede bez kľúča sa párujú podľa poradia)."""
        while order:
            k, f = order.popleft()
            if not f.done():
                return k, f
        return None, None

    def _learn_format(self, d: Decoded) -> None:
        if d.fmt in ("dec", "hex", "0x") and (self.value_format is None or d.fmt != "dec"):
            self.value_format = d.fmt

    @staticmethod
    async def _call(cb, *args):
        if cb:
            r = cb(*args)
            if asyncio.iscoroutine(r):
                await r

    @staticmethod
    def _resolve(waiters, k, value):
        q = waiters.get(k)
        while q:
            f = q.popleft()
            if not f.done():
                f.set_result(value)
                return

    @staticmethod
    def _discard(waiters, k, f):
        try:
            waiters[k].remove(f)
        except ValueError:
            pass

    def _fail_all(self, exc: Exception) -> None:
        while self._get_batches:
            _, f = self._get_batches.popleft()
            if not f.done():
                f.set_exception(exc)
                f.exception()
        for waiters in (self._set_waiters,):
            for q in waiters.values():
                while q:
                    f = q.popleft()
                    if not f.done():
                        f.set_exception(exc)
                        f.exception()        # označiť ako prevzatú – inak „Future exception was never retrieved“
        self._set_order.clear()
        while self._status_waiters:
            f = self._status_waiters.popleft()
            if not f.done():
                f.set_exception(exc)
                f.exception()
