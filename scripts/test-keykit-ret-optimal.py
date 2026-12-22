#!/usr/bin/env python3
"""KeyKit: Retribution Optimal paladin profile (Wesso, Ret 41), option A.

Ryan picked option A (Ash's chat, 2026-12-09 10:18 PT): seals stay on the
Mouse 4 ring only, and no seal goes on G. Spec:
fleet/handoffs/wow/2026-12-09-ret-optimal-binds.md section 2 (key table).

Asserts:
  * 16 forever-paladin-retribution-optimal-NN.json files (steps 01..50)
  * the level-41 binds equal option A's key table
  * no seal on any key in any Retribution Optimal step, and nothing on plain G
  * 879 forever profile JSONs (563 + 16 + 17 Protection Optimal + 283 KeyKit 1.45 Optimal)
  * Profiles.lua carries the Retribution Optimal profiles
  * it is a plain profile: no forms flag, no macro binds, smart flag inert
    (Paladin is not a Macros.lua SMART class), and no spec-swap / auto-apply code
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOREVER_DIR = ROOT / "profiles" / "keybinds" / "forever"
PROFILES = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "Profiles.lua"
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"

STEPS = ["01", "04", "06", "08", "10", "12", "18", "20", "24", "30", "34", "41", "42", "44", "46", "50"]

# Option A, level 41 (spec section 2). (mod, key) -> spell.
EXPECTED_41 = {
    (None, "`"): "Hammer of Justice",
    (None, "Q"): "Judgement",
    (None, "E"): "Holy Strike",
    (None, "R"): "Consecration",
    (None, "T"): "Exorcism",
    (None, "F"): "Flash of Light",
    (None, "C"): "Purify",
    ("shift", "`"): "Repentance",
    ("shift", "F"): "Holy Light",
    ("shift", "G"): "Divine Shield",
    ("shift", "T"): "Blessing of Protection",
    ("alt", "B"): "Divine Intervention",
    ("alt", "F"): "Blessing of Freedom",
    ("alt", "H"): "Hearthstone",
    ("alt", "R"): "Lay on Hands",
    ("alt", "T"): "Redemption",
    ("alt", "X"): "Righteous Fury",
    ("alt", "Z"): "Turn Undead",
}
# Keys the spec lists as empty for Ret Optimal at 41.
EMPTY_41 = [(None, "1"), (None, "2"), (None, "3"), (None, "4"), (None, "G"), (None, "V"), (None, "5"),
            ("shift", "E"), ("shift", "R"), ("shift", "Q")]


def fail(msg: str) -> None:
    raise AssertionError(msg)


def keyname(mod, key) -> str:
    return f"{mod.capitalize()}-{key}" if mod else key


def binds_map(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {(b.get("mod"), b["key"]): b["action"] for b in data["binds"]}


def main() -> None:
    files = sorted(FOREVER_DIR.glob("forever-paladin-retribution-optimal-*.json"))
    got_steps = [f.stem.rsplit("-", 1)[-1] for f in files]
    if got_steps != STEPS:
        fail(f"Retribution Optimal steps must be {STEPS}, found {got_steps}")

    p41 = FOREVER_DIR / "forever-paladin-retribution-optimal-41.json"
    got = binds_map(p41)
    problems = []
    for k, spell in EXPECTED_41.items():
        if got.get(k) != spell:
            problems.append(f"{keyname(*k)}: expected {spell!r}, got {got.get(k)!r}")
    for k in EMPTY_41:
        if k in got:
            problems.append(f"{keyname(*k)}: expected empty, got {got[k]!r}")
    extra = set(got) - set(EXPECTED_41)
    for k in sorted(extra, key=str):
        if k not in EMPTY_41:
            problems.append(f"{keyname(*k)}: unexpected bind {got[k]!r}")
    if problems:
        fail("Retribution Optimal 41 (option A) mismatch:\n  " + "\n  ".join(problems))

    # Seals: only on the M4 ring (Rings.lua), never on a key in any Ret Optimal step.
    for f in files:
        for (mod, key), action in binds_map(f).items():
            if "seal" in action.lower():
                fail(f"{f.name}: seal on a key: {keyname(mod, key)} = {action!r}")
            if mod is None and key == "G":
                fail(f"{f.name}: plain G must stay empty, got {action!r}")

    all_json = list(FOREVER_DIR.glob("*.json"))
    if len(all_json) != 879:
        fail(f"expected 879 forever profile JSONs (563 + 16 Retribution Optimal + 17 Protection Optimal + 283 KeyKit 1.45 Optimal), found {len(all_json)}")

    lua = PROFILES.read_text(encoding="utf-8")
    if 'id = "forever-paladin-retribution-optimal-41"' not in lua:
        fail("Profiles.lua must contain forever-paladin-retribution-optimal-41")
    block = re.search(r'id = "forever-paladin-retribution-optimal-41".*?^  \},', lua, re.M | re.S)
    if block and "forms = true" in block.group(0):
        fail("Retribution Optimal must be a plain profile (no forms flag)")
    if block and 'kind = "macro"' in block.group(0):
        fail("Retribution Optimal must bind spells only (no KeyKit macros)")
    # The generator tags every OPT_IN_SPECS profile smart = true. Macros.lua only
    # acts on smart profiles for SMART classes; Paladin must not be one, so the
    # flag is inert here and Apply stays the plain spell path.
    macros = (KEYKIT_DIR / "Macros.lua").read_text(encoding="utf-8")
    m = re.search(r"^local SMART = \{([^}]*)\}", macros, re.M)
    if not m or "PALADIN" in m.group(1):
        fail(f"Macros.lua SMART must not include PALADIN, got {m.group(0) if m else None!r}")

    # KeyKit 1.42 auto-apply picks the family from the top talent tab for every
    # class (scripts/test-keykit-auto-apply.py). It must stay generic: no code
    # that wires a talent event to Retribution Optimal by name.
    kk = (KEYKIT_DIR / "KeyKit.lua").read_text(encoding="utf-8")
    if "ACTIVE_TALENT_GROUP_CHANGED" not in kk or "ACTIVE_COMBAT_CONFIG_CHANGED" not in kk:
        fail("KeyKit.lua must register the talent events for auto-apply")
    for lua_file in sorted(KEYKIT_DIR.glob("*.lua")):
        text = lua_file.read_text(encoding="utf-8")
        for pat in (r"ACTIVE_TALENT_GROUP_CHANGED.*[Rr]etribution Optimal", r"autoswap", r"auto_swap"):
            if re.search(pat, text):
                fail(f"{lua_file.name}: Retribution-specific swap code matching {pat!r}")

    print("test-keykit-ret-optimal: ok (16 steps, option A binds at 41, no seal on a key, 879 profiles)")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}")
        raise SystemExit(1)
