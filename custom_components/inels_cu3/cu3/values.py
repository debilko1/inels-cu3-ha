"""Prevod hodnôt z/do CU3.

CU vracia hodnoty podľa nastavenia „Číselná sústava“ v iDM (Konfigurácia CU):
  dekadicky      1 / 43 / 1340 / -2580
  HEX bez 0x     00000001 / 0000002B / 0000053C / FFFFF5EC
  HEX s 0x       0x00000001 …
Formát rozpoznáme automaticky z odpovede.
Teploty: °C × 100 (16-bit so znamienkom). Chyba čidla: ???01 nepripojené, ???02 meria,
???03 mimo rozsah, ???04 nenakonfigurované (CS pozná aj kódy 32764/32766 v internom protokole).
Kúrenie (stav okruhu 0x8203…): bity 0–3 režim, bit 6 zapnuté, bit 7 automat.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TEMP_ERRORS = {"01": "nepripojené čidlo", "02": "prebieha meranie", "03": "mimo rozsahu",
               "04": "čidlo nie je nakonfigurované",
               "07": "bez hodnoty – čidlo nepripojené"}   # „????7“ – overené 18.12.2026 (vypínače s teplomermi ešte nezapojené)

HCA_MODES = {1: "minimum", 2: "útlm", 3: "normál", 4: "komfort"}


class ValueError_(Exception):
    pass


@dataclass
class Decoded:
    raw: str
    number: int | None
    fmt: str               # dec | hex | 0x | error | ack | nack
    error: str = ""


def detect_and_decode(raw: str) -> Decoded:
    s = raw.strip()
    if s == "A":
        return Decoded(s, None, "ack")
    if s == "N":
        return Decoded(s, None, "nack")
    m = re.fullmatch(r"\?{2,}(\d{1,2})", s)          # ???01 … aj „????7“ zo skutočnej CU3
    if m:
        code = m.group(1).zfill(2)
        return Decoded(s, None, "error", TEMP_ERRORS.get(code, f"chyba čidla {code}"))
    if s.lower().startswith("0x"):
        return Decoded(s, _signed32(int(s, 16)), "0x")
    if re.fullmatch(r"[0-9A-Fa-f]{8}", s) and (re.search(r"[A-Fa-f]", s) or s.startswith("0")):
        return Decoded(s, _signed32(int(s, 16)), "hex")
    if re.fullmatch(r"-?\d+", s):
        return Decoded(s, int(s), "dec")
    return Decoded(s, None, "error", f"nerozpoznaná hodnota '{s}'")


def _signed32(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


def encode(value: int, fmt: str) -> str:
    if fmt == "hex":
        return f"{value & 0xFFFFFFFF:08X}"
    if fmt == "0x":
        return f"0x{value & 0xFFFFFFFF:08X}"
    return str(int(value))


def temperature(n: int) -> float:
    n16 = n & 0xFFFF
    if n16 & 0x8000:
        n16 -= 0x10000
    return n16 / 100.0


@dataclass
class HcaState:
    mode: int = 3
    on: bool = False
    auto: bool = False

    @classmethod
    def decode(cls, v: int) -> "HcaState":
        return cls(v & 0x0F, bool(v & 0x40), bool(v & 0x80))

    def encode(self) -> int:
        return (self.mode & 0x0F) | (0x40 if self.on else 0) | (0x80 if self.auto else 0)

    @property
    def mode_name(self) -> str:
        return HCA_MODES.get(self.mode, f"režim {self.mode}")


def hca_correction_decode(v: int) -> float:
    return ((v & 127) - 60) / 10.0


def hca_correction_encode(corr: float) -> int:
    v = int(round(corr * 10)) + 60
    if not 0 <= v <= 127:
        raise ValueError_("korekcia mimo rozsahu −6,0 až +6,7 °C")
    return v
