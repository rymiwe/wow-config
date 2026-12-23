#!/usr/bin/env python3
"""KeyKit: Retribution Optimal paladin profile (Wesso, Ret 41), option A.

Ryan picked option A (Ash's chat, 2026-12-09 10:18 PT): seals stay on the
Mouse 4 ring only, and no seal goes on G. Spec:
fleet/handoffs/wow/2026-12-09-ret-optimal-binds.md section 2 (key table).

KeyKit 1.46 adds plain Z = Mount (KK_ZPAL) from level 40 on Retribution and
Protection Optimal, the same per-character mount macro Mage and Warlock get.

Asserts:
  * 17 forever-paladin-retribution-optimal-NN.json files (steps 01..50, 40 new)
  * the level-41 binds equal option A's key table plus Z Mount
  * no seal on any key in any Retribution Optimal step, and nothing on plain G
  * 880 forever profile JSONs (563 + 17 + 17 Protection Optimal + 283 KeyKit 1.45 Optimal)
  * Profiles.lua carries the Retribution Optimal profiles
  * no forms flag; Z (KK_ZPAL) is the only macro bind; Paladin is a Macros.lua
    SMART class; no spec-swap / auto-apply code
  * Retribution and Protection Optimal: plain Z is Mount on every step from 40,
    rendered as kind = "macro", value = "KK_ZPAL"; no plain Z below 40
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOREVER_DIR = ROOT / "profiles" / "keybinds" / "forever"
PROFILES = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "Profiles.lua"
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"

STEPS = ["01", "04", "06", "08", "10", "12", "18", "20", "24", "30", "34", "40", "41", "42", "44", "46", "50"]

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
    ("shift", "5"): "Blessing of Protection",
    ("alt", "B"): "Divine Intervention",
    ("alt", "F"): "Blessing of Freedom",
    ("alt", "H"): "Hearthstone",
    ("alt", "R"): "Lay on Hands",
    ("alt", "T"): "Redemption",
    ("alt", "X"): "Righteous Fury",
    ("alt", "Z"): "Turn Undead",
    (None, "Z"): "Mount",
}
# Keys the spec lists as empty for Ret Optimal at 41.
EMPTY_41 = [(None, "1"), (None, "2"), (None, "3"), (None, "4"), (None, "G"), (None, "V"), (None, "5"),
            ("shift", "E"), ("shift", "R"), ("shift", "Q"), ("shift", "T")]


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
    if len(all_json) != 880:
        fail(f"expected 880 forever profile JSONs (563 + 17 Retribution Optimal + 17 Protection Optimal + 283 KeyKit 1.45 Optimal), found {len(all_json)}")

    lua = PROFILES.read_text(encoding="utf-8")
    if 'id = "forever-paladin-retribution-optimal-41"' not in lua:
        fail("Profiles.lua must contain forever-paladin-retribution-optimal-41")
    block = re.search(r'id = "forever-paladin-retribution-optimal-41".*?^  \},', lua, re.M | re.S)
    if block and "forms = true" in block.group(0):
        fail("Retribution Optimal must be a plain profile (no forms flag)")
    if block:
        macro_rows = re.findall(r'^\s*\{[^\n]*kind = "macro"[^\n]*\},$', block.group(0), re.M)
        if len(macro_rows) != 1 or 'key = "Z"' not in macro_rows[0] or 'value = "KK_ZPAL"' not in macro_rows[0]:
            fail(f"Retribution Optimal 41: the only macro bind must be Z = KK_ZPAL, got {macro_rows}")
    # The generator tags every OPT_IN_SPECS profile smart = true. Macros.lua acts
    # on smart profiles for SMART classes; Paladin is one since 1.46 (Z mount).
    macros = (KEYKIT_DIR / "Macros.lua").read_text(encoding="utf-8")
    m = re.search(r"^local SMART = \{([^}]*)\}", macros, re.M)
    if not m or "PALADIN" not in m.group(1):
        fail(f"Macros.lua SMART must include PALADIN, got {m.group(0) if m else None!r}")

    # Z = Mount from 40 on Retribution and Protection Optimal (JSON and Profiles.lua).
    for spec in ("retribution", "protection"):
        spec_files = sorted(FOREVER_DIR.glob(f"forever-paladin-{spec}-optimal-*.json"))
        high = [f for f in spec_files if int(f.stem.rsplit("-", 1)[-1]) >= 40]
        if not high:
            fail(f"{spec.capitalize()} Optimal has no step at 40 or above")
        for f in spec_files:
            lvl = int(f.stem.rsplit("-", 1)[-1])
            z = binds_map(f).get((None, "Z"))
            if lvl >= 40 and z != "Mount":
                fail(f"{f.name}: plain Z must be Mount from 40, got {z!r}")
            if lvl < 40 and z is not None:
                fail(f"{f.name}: plain Z must stay empty below 40, got {z!r}")
            row = re.search(rf'id = "{re.escape(f.stem)}".*?^  \}},', lua, re.M | re.S)
            if not row:
                fail(f"Profiles.lua must contain {f.stem}")
            zrow = re.search(r'^\s*\{ key = "Z", [^\n]*$', row.group(0), re.M)
            if lvl >= 40:
                if not zrow or 'kind = "macro"' not in zrow.group(0) or 'value = "KK_ZPAL"' not in zrow.group(0):
                    fail(f"Profiles.lua {f.stem}: Z must be macro KK_ZPAL, got {zrow.group(0) if zrow else None!r}")
            elif zrow:
                fail(f"Profiles.lua {f.stem}: no plain Z below 40, got {zrow.group(0)!r}")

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

    print("test-keykit-ret-optimal: ok (17 steps, option A binds + Z Mount at 41, Ret/Prot Z = KK_ZPAL from 40, 880 profiles)")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}")
        raise SystemExit(1)
