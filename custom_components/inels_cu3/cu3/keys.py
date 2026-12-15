"""Typy unikátnych kľúčov iNELS3 (CU3).

Kľúč má tvar 0xOOTTNNNN:
  OO   – objekt (0x01 zariadenie, 0x02 systémové zariadenie, 0x82 špeciálne parametre kúrenia)
  TT   – typ v rámci objektu
  NNNN – poradové číslo

Zdroj: iDM3 tutoriál č. 17 (tabuľka unikátnych kľúčov) a správanie Connection Servera 3.265
(epsnet/inels3/inels_items, read_cu3_export).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class KeyType:
    code: int            # horných 16 bitov kľúča, napr. 0x0102
    name: str            # anglický názov z dokumentácie ELKO
    sk: str              # slovenský popis
    value: str           # bool | percent | temp | int | analog | hca_state | hca_corr | ezs
    writable: bool       # dá sa nastaviť príkazom SET
    note: str = ""


KEY_TYPES: dict[int, KeyType] = {k.code: k for k in [
    KeyType(0x0101, "Digital IN", "digitálny vstup", "bool", False),
    KeyType(0x0102, "Digital OUT", "digitálny výstup (relé, LED)", "bool", True),
    KeyType(0x0103, "Analog IN", "analógový vstup", "analog", False),
    KeyType(0x0104, "Analog OUT", "analógový výstup (stmievač, 0–10 V)", "percent", True,
            "SET podporuje aj rampu: SET kľúč hodnota sekundy"),
    KeyType(0x0105, "Temperature", "teplotný vstup", "temp", False, "hodnota = °C × 100"),
    KeyType(0x0106, "Special", "špeciálny prvok", "int", False),
    KeyType(0x0107, "Trouble", "porucha jednotky", "bool", False),
    KeyType(0x0108, "Analog Sensor IN", "analógový snímač (napr. ADC3, termostat)", "analog", False),
    KeyType(0x010A, "ZoneStatusOutput", "stav zóny EZS", "ezs", False),
    KeyType(0x0111, "Controller IN", "kontrolér kúrenia – riadiaci vstup", "int", True,
            "Control-IN (1 štart/0 stop), Control-HC-IN (1 chladenie/0 kúrenie), "
            "Control-Manual-IN (0 automat, 1–4 obľúbené, 5 protimrazová, 6 maximálna, 7 ručná teplota), "
            "Control-Plan-IN (0 bežný, 0x40 dovolenka, 0x80 sviatok) – manuál iDM3 kap. 15.7"),
    KeyType(0x0112, "Controller AIN", "kontrolér kúrenia – analógový vstup", "temp", True,
            "Manual-Therm-AIN / Manual-Cool-Therm-AIN = °C × 100 (−5000…20000), "
            "Correction = °C × 100 (−500…500 po 50); Actual/Critical-Therm-AIN sú spravidla napojené "
            "drôtom z čidla a zápis by sa prepísal"),
    KeyType(0x0201, "System", "systém", "int", False),
    KeyType(0x0202, "SystemInteger", "systémový integer", "int", True),
    KeyType(0x0203, "SystemBit", "systémový bit", "bool", True),
    KeyType(0x0204, "Group", "skupina", "bool", True,
            "digitálna skupina sa nastavuje ako digitálny výstup, analógová ako analógový"),
    KeyType(0x0205, "Timer", "časovač", "int", False, "hodnota v ms"),
    KeyType(0x0206, "Counter", "čítač", "int", False,
            "Connection Server s ním počíta ako so 16-bitovým (pretečie pri 65535)"),
    KeyType(0x0207, "SystemProgram", "systémový program", "int", False),
    KeyType(0x0208, "HeatCoolArea", "okruh kúrenia/chladenia", "hca_state", True,
            "číslo okruhu (spodných 16 bitov) sa používa v kľúčoch 0x8201–0x8204"),
    KeyType(0x0501, "HeatCoolWeekProgram", "týždenný plán kúrenia", "int", False),
    KeyType(0x0209, "AnalogGroup", "analógová skupina", "percent", True),
    KeyType(0x8201, "HeatCoolArea_CurrentTemp", "kúrenie – aktuálna teplota", "temp", False),
    KeyType(0x8202, "HeatCoolArea_RequiredTemp", "kúrenie – požadovaná teplota", "temp", False,
            "Connection Server ju len číta; zapisovateľnosť cez ASCII treba overiť"),
    KeyType(0x8203, "HeatCoolArea_CurrentProg", "kúrenie – režim (stav okruhu)", "hca_state", True,
            "bity 0–3 režim (1 min, 2 útlm, 3 normál, 4 komfort), bit 6 zapnuté, bit 7 automat"),
    KeyType(0x8204, "HeatCoolArea_TempCorrection", "kúrenie – korekcia teploty", "hca_corr", False,
            "kód: (hodnota & 127) − 60 = korekcia v desatinách °C; zápis treba overiť"),
]}

HCA_SPECIAL = {"current": 0x8201, "required": 0x8202, "state": 0x8203, "correction": 0x8204}


def parse_key(key: str | int) -> int:
    if isinstance(key, int):
        return key
    return int(key.strip(), 16)


def fmt_key(key: int) -> str:
    return f"0x{key:08X}"


def key_type(key: str | int) -> KeyType | None:
    return KEY_TYPES.get(parse_key(key) >> 16)


def hca_special_key(hca_key: str | int, what: str) -> int:
    """Kľúč špeciálneho parametra okruhu kúrenia (what = current/required/state/correction)."""
    return (HCA_SPECIAL[what] << 16) | (parse_key(hca_key) & 0xFFFF)
