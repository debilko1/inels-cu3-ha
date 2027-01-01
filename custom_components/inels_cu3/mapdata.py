"""Mapa projektu – kontrola a pomocné výpočty (bez závislosti na HA, dá sa testovať samostatne)."""
from __future__ import annotations

from .cu3.keys import parse_key

KINDS = {"light", "dimmer", "switch", "cover", "binary_sensor", "sensor", "counter", "climate", "sysbit",
         "sysint", "group", "trouble", "timer", "ignore", "script"}

# z kontroléra kúrenia stačí pravidelne čítať tieto časti
CLIMATE_POLL_PARTS = ("ctrl_current_ctrl", "ctrl_required_ctrl", "ctrl_required_cool", "ctrl_status",
                      "ctrl_heat_cool", "ctrl_manual_mode", "ctrl_heating_active", "ctrl_cooling_active",
                      "ctrl_window", "ctrl_auto_mode", "ctrl_manual_temp", "current", "required", "state",
                      "correction", "relay")


def validate_map(data) -> tuple[list[dict], list[str]]:
    """Vráti (entity, problémy). Prijme celú mapu (dict s 'entities') alebo len zoznam entít."""
    problems: list[str] = []
    if isinstance(data, dict):
        data = data.get("entities", [])
    if not isinstance(data, list):
        return [], ["chýba zoznam 'entities'"]
    out: list[dict] = []
    seen: set[str] = set()
    for i, e in enumerate(data):
        if not isinstance(e, dict) or "id" not in e or "kind" not in e:
            problems.append(f"položka {i + 1}: chýba id alebo kind")
            continue
        eid = str(e["id"])
        if eid in seen:
            problems.append(f"{eid}: duplicitné id")
            continue
        seen.add(eid)
        kind = e["kind"]
        if kind not in KINDS:
            problems.append(f"{eid}: neznámy druh '{kind}'")
            continue
        keys = {}
        for name, k in (e.get("keys") or {}).items():
            try:
                keys[name] = parse_key(k)
            except (ValueError, TypeError):
                problems.append(f"{eid}: zlý kľúč {name}={k}")
        if kind == "cover" and not ({"up", "down"} <= keys.keys()):
            problems.append(f"{eid}: žalúzia potrebuje kľúče up a down")
        if kind not in ("climate", "cover", "script", "ignore") and "main" not in keys:
            problems.append(f"{eid}: chýba kľúč main")
        out.append({"id": eid, "kind": kind, "name": str(e.get("name") or eid), "room": str(e.get("room") or ""),
                    "keys": keys, "options": dict(e.get("options") or {}),
                    "read_only": bool(e.get("read_only", False))})
    return out, problems


def polled_keys(entities: list[dict]) -> tuple[list[int], set[int]]:
    keys: list[int] = []
    counters: set[int] = set()
    for e in entities:
        if e["kind"] in ("ignore", "script", "timer"):
            continue
        if e["kind"] == "climate":
            keys += [v for n, v in e["keys"].items() if n in CLIMATE_POLL_PARTS]
            continue
        keys += list(e["keys"].values())
        if e["kind"] == "counter":
            counters.add(e["keys"]["main"])
    return keys, counters


def _num(v, default: float) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def scaled(raw: int | None, options: dict) -> float | None:
    """Hodnota pre HA: raw × scale, potom prepočet z aplikácie iHC (d = koef_mult × v + koef_add)."""
    if raw is None:
        return None
    v = raw
    if options.get("scale") is not None:
        if _num(options["scale"], 1) == 0.01:
            v = ((raw & 0xFFFF) ^ 0x8000) - 0x8000 if abs(raw) <= 0xFFFF else raw   # 16-bit so znamienkom
        v = v * _num(options["scale"], 1)
    v = v * _num(options.get("koef_mult", 1), 1) + _num(options.get("koef_add", 0), 0)
    return round(v, 3)


def temp_c(raw: int | None) -> float | None:
    if raw is None:
        return None
    n = raw & 0xFFFF
    if n & 0x8000:
        n -= 0x10000
    return n / 100.0
