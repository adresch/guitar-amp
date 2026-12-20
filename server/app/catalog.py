"""The amp's block catalog (app/assets/firmware_catalog.json) and preset validation.

Presets are stored and exchanged in a readable, key-based form instead of the amp's 520-byte
binary layout, so they survive catalog changes:

    {"name": "Brown sound", "tempo_bpm": 120, "level_db": 0,
     "slots": [{"block": "amp.albion", "enabled": true, "params": {"drive": 7.5, ...}}, ...]}

The app turns this into the binary preset with the catalog the amp itself reports.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

SLOT_COUNT = 8
CPU_BUDGET = 900          # sum of cpuCost over all used slots, enabled or not (protocol §3.3)
NAME_MAX = 23             # char[24] with its terminating zero
TEMPO_MIN, TEMPO_MAX = 30.0, 300.0
LEVEL_MIN, LEVEL_MAX = -20.0, 6.0

UNIT_FILE, UNIT_ENUM = 7, 6


@dataclass(frozen=True)
class Param:
    key: str
    name: str
    unit: int
    curve: int
    flags: int
    min: float
    max: float
    default: float
    labels: tuple[str, ...]

    def clamp(self, v: float) -> float:
        x = min(max(float(v), self.min), self.max)
        if self.curve == 2 or self.unit in (UNIT_ENUM, UNIT_FILE):
            x = float(round(x))
        return x


@dataclass(frozen=True)
class Block:
    type_id: int
    key: str
    name: str
    cpu: int
    params: tuple[Param, ...]

    @property
    def category(self) -> int:
        return self.type_id >> 8

    @property
    def needs_file(self) -> bool:
        """A block that does nothing without a file on the amp (the Capture amp)."""
        return any(p.unit == UNIT_FILE and p.min > 0 for p in self.params) or self.key == "amp.capture"

    def param(self, key: str) -> Param | None:
        return next((p for p in self.params if p.key == key), None)


class Catalog:
    def __init__(self, data: dict):
        self.blocks: dict[str, Block] = {}
        for b in data["blocks"]:
            params = tuple(
                Param(p["key"], p["name"], p["unit"], p["curve"], p["flags"], float(p["min"]),
                      float(p["max"]), float(p["def"]), tuple(p.get("enum") or ()))
                for p in b["params"])
            self.blocks[b["key"]] = Block(b["typeId"], b["key"], b["name"], b["cpuCost"], params)

    def blocks_matching(self, text: str) -> list[str]:
        """Keys of the blocks whose name (or key) contains [text], for searching the library by amp or pedal."""
        t = text.strip().lower()
        return [b.key for b in self.blocks.values() if t and (t in b.name.lower() or t in b.key.lower())]

    @classmethod
    def load(cls) -> "Catalog":
        here = Path(__file__).resolve().parent
        candidates = [os.environ.get("CATALOG_PATH"), here / "firmware_catalog.json",
                      here.parents[1] / "app" / "assets" / "firmware_catalog.json"]
        for c in candidates:
            if c and Path(c).is_file():
                return cls(json.loads(Path(c).read_text(encoding="utf-8")))
        raise FileNotFoundError("firmware_catalog.json not found (set CATALOG_PATH)")

    # ------------------------------------------------------------------ validation
    def normalize(self, preset: dict, *, strict: bool) -> tuple[dict, list[str]]:
        """Checks a key-based preset against the catalog and the amp's chain limits.

        Returns the cleaned preset (every parameter filled in, values clamped) and a list of problems.
        With strict=True (Claude's output) unknown blocks and parameters are problems to report back;
        with strict=False (presets saved from the amp) they are dropped quietly.
        """
        errors: list[str] = []
        name = str(preset.get("name") or "Untitled").strip()[:NAME_MAX] or "Untitled"
        tempo = _num(preset.get("tempo_bpm"), 120.0)
        level = _num(preset.get("level_db"), 0.0)
        out_slots = []
        slots = preset.get("slots") or []
        if len(slots) > SLOT_COUNT:
            errors.append(f"The chain has {len(slots)} blocks; the amp has only {SLOT_COUNT} slots.")
            slots = slots[:SLOT_COUNT]
        amps = cabs = cpu = 0
        for i, s in enumerate(slots):
            key = str(s.get("block") or "")
            b = self.blocks.get(key)
            if b is None:
                if strict:
                    errors.append(f"Slot {i + 1}: unknown block `{key}`.")
                continue
            if strict and b.needs_file:
                errors.append(f"Slot {i + 1}: `{key}` needs a capture file on the amp; use a modelled amp.")
                continue
            given = s.get("params") or {}
            if isinstance(given, list):         # Claude's form: [{"key":..., "value":...}]
                given = {str(p.get("key")): p.get("value") for p in given if isinstance(p, dict)}
            values = {}
            for p in b.params:
                v = given.get(p.key)
                values[p.key] = p.clamp(_num(v, p.default)) if p.unit != UNIT_FILE or not strict else p.default
            if strict:
                for k in given:
                    if b.param(k) is None:
                        errors.append(f"Slot {i + 1}: `{key}` has no parameter `{k}`.")
            amps += b.category == 3
            cabs += b.category == 4
            cpu += b.cpu
            out_slots.append({"block": key, "enabled": bool(s.get("enabled", True)), "params": values})
        if amps > 1:
            errors.append("The chain has more than one amp block; the amp allows one.")
        if cabs > 1:
            errors.append("The chain has more than one cab block; the amp allows one.")
        if cpu > CPU_BUDGET:
            errors.append(f"The chain costs {cpu} CPU; the limit is {CPU_BUDGET} (bypassed blocks count too). "
                          "Remove or swap blocks.")
        return {
            "name": name,
            "tempo_bpm": min(max(tempo, TEMPO_MIN), TEMPO_MAX),
            "level_db": min(max(level, LEVEL_MIN), LEVEL_MAX),
            "slots": out_slots,
        }, errors

    def cpu_cost(self, preset: dict) -> int:
        return sum(self.blocks[s["block"]].cpu for s in preset["slots"] if s["block"] in self.blocks)


def _num(v, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if x == x and abs(x) != float("inf") else default
