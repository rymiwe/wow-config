#!/usr/bin/env python3
"""Pawn "Forever" class scales, read at run time from Pawn's own ClassicHawsJon.lua.

Pawn (by Vger-Azjol-Nerub; Classic scales curated by HawsJon) ships its stat weights as Lua calls:

    PawnAddPluginScaleFromTemplate(ScaleProviderName, 2, -- Paladin
        3, -- Retribution
        { Strength=1, ..., HitRating=HitRatingPer*0.84, ... })

inside the `elseif PawnCore.IsForever then` branch. This module reads the numbers for one class and spec out of the
installed file and turns them into a tools/ah-upgrades weights profile. The Lua file is read in memory (or written
as derived numbers to a temp JSON); it is never copied into the repo.

Pawn stat -> the stat keys tools/ah-upgrades parse_tooltip produces (PAWN_TO_TOOL). Pawn's Classic scales are
pre-multiplied by the rating-per-percent constants, so a weight is already "per 1%" as the tooltips show it.
Pawn has no armor-type rule, so the profile carries no `itemtypes` (no x0.9/x0.5 and no "invalid past the cap").

    tools/pawn_scale.py PATH/ClassicHawsJon.lua --class 2 --spec 3        # print the profile JSON
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

CLASS_NAMES = {2: "paladin"}
SPEC_NAMES = {(2, 1): "holy", (2, 2): "prot", (2, 3): "ret"}

# Pawn stat name -> the tool's stat key(s). SpellDamage also sets SPELL_POWER: the tooltip line "Increases damage and
# healing done by magical spells and effects by up to N" gives SPELL_HEALING_DONE (Pawn Healing) and SPELL_POWER
# (Pawn SpellDamage), so both halves of the line are scored.
PAWN_TO_TOOL = {
    "Strength": ["STRENGTH"], "Agility": ["AGILITY"], "MeleeDps": ["DAMAGE_PER_SECOND"], "Ap": ["ATTACK_POWER"],
    "HitRating": ["HIT"], "ExpertiseRating": ["EXPERTISE"], "CritRating": ["CRIT_SPELL"], "HasteRating": ["HASTE"],
    "ArmorPenetration": ["ARMOR_PENETRATION"], "Intellect": ["INTELLECT"], "Mana": ["MANA"], "Spirit": ["SPIRIT"],
    "Mp5": ["MANA_REGENERATION"], "SpellDamage": ["SPELL_DAMAGE_DONE", "SPELL_POWER"], "Healing": ["SPELL_HEALING_DONE"],
    "SpellHitRating": ["HIT_SPELL"], "SpellPenetration": ["SPELL_PENETRATION"], "Stamina": ["STAMINA"],
    "Health": ["HEALTH"], "Hp5": ["HEALTH_REGENERATION"], "Armor": ["ARMOR"], "DefenseRating": ["DEFENSE_SKILL"],
    "DodgeRating": ["DODGE"], "ParryRating": ["PARRY"],
}


class PawnError(Exception):
    pass


def _strip_comments(s: str) -> str:
    return re.sub(r"--[^\n]*", "", s)


def read_constants(text: str) -> dict:
    """HitRatingPer = 9.37931 ... from the `if PawnCore.IsClassic or PawnCore.IsForever then` block."""
    m = re.search(r"if\s+PawnCore\.IsClassic\s+or\s+PawnCore\.IsForever\s+then(.*?)\n\s*else\b", text, re.S)
    if not m:
        raise PawnError("no 'IsClassic or IsForever' rating-constant block found")
    consts = {k: float(v) for k, v in re.findall(r"^\s*(\w+Per)\s*=\s*([\d.]+)", _strip_comments(m.group(1)), re.M)}
    if not consts:
        raise PawnError("rating-constant block has no <Stat>Per = number lines")
    return consts


def forever_section(text: str) -> str:
    m = re.search(r"elseif\s+PawnCore\.IsForever\s+then\s*-{3,}(.*?)\n\s*elseif\s+PawnCore\.IsWrath\s+then\s*-{3,}", text, re.S)
    if not m:
        raise PawnError("no 'PawnCore.IsForever' scale section found (expected between IsForever and IsWrath)")
    return m.group(1)


def eval_weight(expr: str, consts: dict):
    """number | Const*number | Const; None for names Pawn uses as flags (PawnIgnoreStatValue)."""
    expr = expr.strip()
    if re.fullmatch(r"-?\d+(?:\.\d+)?", expr):
        return float(expr)
    m = re.fullmatch(r"(\w+)\s*\*\s*(-?\d+(?:\.\d+)?)", expr)
    if m and m.group(1) in consts:
        return round(consts[m.group(1)] * float(m.group(2)), 6)
    if re.fullmatch(r"\w+", expr) and expr not in consts:
        return None
    raise PawnError(f"cannot read weight expression {expr!r}")


def read_scales(text: str) -> dict:
    """{(class_id, spec_id): {Pawn stat: weight}} for the Forever section."""
    consts = read_constants(text)
    out = {}
    pat = re.compile(r"PawnAddPluginScaleFromTemplate\(\s*ScaleProviderName,\s*(\d+),[^\n]*\n\s*(\d+),[^\n]*\n\s*\{(.*?)\}\s*\)", re.S)
    for m in pat.finditer(forever_section(text)):
        weights = {}
        for part in _strip_comments(m.group(3)).replace("\n", " ").split(","):
            part = part.strip()
            if not part:
                continue
            k, _, v = part.partition("=")
            if not _ or not re.fullmatch(r"\w+", k.strip()):
                raise PawnError(f"cannot read scale entry {part!r}")
            w = eval_weight(v, consts)
            if w is not None:
                weights[k.strip()] = w
        out[(int(m.group(1)), int(m.group(2)))] = weights
    return out


def profile_from_lua(path, *, class_id: int, spec_id: int, name: str | None = None) -> dict:
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        raise PawnError(f"{p}: {e}") from e
    scales = read_scales(raw.decode("utf-8", errors="replace"))
    if (class_id, spec_id) not in scales:
        raise PawnError(f"{p}: no Forever scale for class {class_id} spec {spec_id} "
                        f"(found {sorted(scales)})")
    pawn = scales[(class_id, spec_id)]
    stats, unmapped = {}, []
    for k, v in pawn.items():
        keys = PAWN_TO_TOOL.get(k)
        if keys is None:
            if v:
                unmapped.append(f"{k}={v:g}")
            continue
        for key in keys:
            stats[key] = v
    label = name or f"pawn-{CLASS_NAMES.get(class_id, class_id)}-{SPEC_NAMES.get((class_id, spec_id), spec_id)}"
    return {
        "profile": label,
        "source": f"Pawn ClassicHawsJon.lua, Forever scale, class {class_id} spec {spec_id}; read at run time "
                  f"(sha256 {hashlib.sha256(raw).hexdigest()}); numbers only, the file is not copied",
        "confidence": "measured (Pawn's own weights; Ryan's in-game Pawn tooltip values are the check)",
        "white_weight": 0,
        "stats": stats,
        "mapping": [
            "Pawn Classic weights are pre-multiplied by the rating-per-percent constants, so they apply to the tooltip percentages",
            "SPELL_POWER (the damage half of 'damage and healing done by magical spells and effects') uses Pawn SpellDamage; "
            "SPELL_HEALING_DONE uses Pawn Healing",
            "CRIT_SPELL (tool label for 'chance to get a critical strike') uses Pawn CritRating",
            "MeleeDps is applied to the tooltip's damage per second",
            "no armor-type rule (Pawn has none), so no itemtypes",
            "Pawn weights with no tooltip stat in tools/ah-upgrades (not scored): " + (", ".join(sorted(unmapped)) or "none"),
        ],
    }


def write_profile(lua_path, out_path, *, class_id: int, spec_id: int) -> dict:
    prof = profile_from_lua(lua_path, class_id=class_id, spec_id=spec_id)
    Path(out_path).write_text(json.dumps(prof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return prof


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lua", help="Pawn's ClassicHawsJon.lua")
    ap.add_argument("--class", dest="class_id", type=int, required=True, help="2 = Paladin")
    ap.add_argument("--spec", dest="spec_id", type=int, required=True, help="1 Holy, 2 Protection, 3 Retribution")
    a = ap.parse_args(argv)
    try:
        sys.stdout.write(json.dumps(profile_from_lua(a.lua, class_id=a.class_id, spec_id=a.spec_id), indent=2) + "\n")
    except PawnError as e:
        print(f"pawn_scale: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
