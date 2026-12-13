"""NextUp fix 2: item stats from the worn-gear stat lines in the NextUp snapshot.

BLD's item cache has no <id>_b<bonus>.json suffix files, and some ForeverDB rows (items-gear.json) carry a
tooltip that leaves stats out (Blightleaf Rope: no armor, no health per 5; Dragonclaw Ring: no health per 5).
The NextUp snapshot (NextUpDB.snapshot.gear, written by NextUpSnapshot.lua from the game's item stats) lists every
equipped item with its full stat line, suffix included:
  Back  7436    Twilight Cape of the Bandit  "+23 Armor, +3 Agility, +6 Stamina, +7 Attack Power"
  Waist 273039  Blightleaf Rope              "+10 Intellect, +28 Armor, +5 Health Per 5 Sec., +7 Spell Power"

This module turns that stat line into the tool's stat keys and writes tooltip-shaped JSON files into a
temporary items-cache that both the baseline choice (next_up_baseline) and tools/ah-upgrades read, so the
two agree on the baseline. Rules:
  - only an item whose name in the gear text equals the owned item's full name is used (a suffixed name
    never lends its stats to the base item, and the reverse);
  - the gear text is used only when the cached record is missing at least one stat the gear text lists
    (a missing bonus variant, or a ForeverDB row with fields left out). A cached record that already has
    every listed stat is left alone;
  - "+N Spell Power" is the combined "damage and healing done by magical spells and effects by up to N" line, so it
    is stored as both SPELL_HEALING_DONE and SPELL_POWER (the keys tools/ah-upgrades parse_tooltip gives that line).
    Zygor Ret and Holy weights carry no SPELL_POWER weight and weight SPELL_HEALING_DONE as before; the Pawn Ret scale
    weights SPELL_POWER with Pawn's SpellDamage (0.5), so the +7 on Blightleaf Rope is worth 3.5 there.
"""
from __future__ import annotations

import json
import shutil
import re
from pathlib import Path

# stat line label -> the Wowhead tooltip line that carries it, so the overlay goes through the
# same tools/ah-upgrades parse_tooltip as every other tooltip.
STAT_WORDS = {
    "strength": "STRENGTH", "agility": "AGILITY", "stamina": "STAMINA", "intellect": "INTELLECT",
    "spirit": "SPIRIT", "armor": "ARMOR", "attack power": "ATTACK_POWER",
    "health per 5 sec.": "HEALTH_REGENERATION", "health per 5 sec": "HEALTH_REGENERATION",
    "mana per 5 sec.": "MANA_REGENERATION", "mana per 5 sec": "MANA_REGENERATION",
    "spell power": "SPELL_POWER",
    "spell healing": "SPELL_HEALING_DONE",
    "spell damage": "SPELL_DAMAGE_DONE",
}
STAT_RE = re.compile(r"^\+(\d+(?:\.\d+)?)\s+(.+?)\.?$", re.I)
DPS_RE = re.compile(r"^\+?(\d+(?:\.\d+)?)\s+damage per second$", re.I)


def parse_stats_text(text: str) -> tuple[dict, list[str]]:
    """({STAT: value}, [pieces not understood])."""
    stats: dict = {}
    unknown: list[str] = []
    for piece in (text or "").split(","):
        piece = piece.strip()
        if not piece or piece == "-":
            continue
        m = DPS_RE.match(piece)
        if m:
            stats["DAMAGE_PER_SECOND"] = float(m.group(1))
            continue
        m = STAT_RE.match(piece)
        key = STAT_WORDS.get(m.group(2).strip().lower().rstrip(".")) if m else None
        if key is None and m:
            key = STAT_WORDS.get(m.group(2).strip().lower())
        if not m or key is None:
            unknown.append(piece)
            continue
        v = float(m.group(1))
        stats[key] = stats.get(key, 0) + (v if "." in m.group(1) else int(v))
    if "SPELL_POWER" in stats:  # "+N Spell Power" is the combined line: healing and damage halves, same N
        stats["SPELL_HEALING_DONE"] = stats.get("SPELL_HEALING_DONE", 0) + stats["SPELL_POWER"]
    return stats, unknown


def _marker_html(name: str, stats: dict) -> str:
    parts = [f'<!--nstart--><b class="q2">{name}</b><!--nend-->']
    if "ARMOR" in stats:
        parts.append(f'<span><!--amr-->{stats["ARMOR"]} Armor</span>')
    for key, marker in (("AGILITY", 3), ("STRENGTH", 4), ("INTELLECT", 5), ("SPIRIT", 6), ("STAMINA", 7)):
        if key in stats:
            parts.append(f"<span><!--stat{marker}-->+{stats[key]} {key.title()}</span>")
    if "DAMAGE_PER_SECOND" in stats:
        parts.append(f'<span><!--dps-->({stats["DAMAGE_PER_SECOND"]} damage per second)</span>')
    if "HEALTH_REGENERATION" in stats:
        parts.append(f'Restores {stats["HEALTH_REGENERATION"]} health per 5 sec.')
    if "MANA_REGENERATION" in stats:
        parts.append(f'Restores {stats["MANA_REGENERATION"]} mana per 5 sec.')
    if "ATTACK_POWER" in stats:
        parts.append(f'Equip: +{stats["ATTACK_POWER"]} Attack Power.')
    if "CRIT_SPELL" in stats:
        parts.append(f'Equip: Improves your chance to get a critical strike by {stats["CRIT_SPELL"]}%.')
    if "HIT" in stats:
        parts.append(f'Equip: Improves your chance to hit by {stats["HIT"]}%.')
    if "SPELL_POWER" in stats:
        parts.append("Equip: Increases damage and healing done by magical spells and effects by up to "
                     f'{stats["SPELL_POWER"]}.')
    heal_only = stats.get("SPELL_HEALING_DONE", 0) - stats.get("SPELL_POWER", 0)
    if "SPELL_DAMAGE_DONE" in stats and heal_only:
        parts.append(f'Equip: Increases healing done by up to {heal_only} and damage done by up to '
                     f'{stats["SPELL_DAMAGE_DONE"]}.')
    elif "SPELL_DAMAGE_DONE" in stats:
        parts.append(f'Equip: Increases damage done by up to {stats["SPELL_DAMAGE_DONE"]}.')
    elif heal_only:
        parts.append(f'Equip: Increases healing done by up to {heal_only}.')
    return "<table><tr><td>" + "<br>".join(parts) + "</td></tr></table>"


def gear_text_items(gear_rows: list[dict]) -> dict[int, dict]:
    """id -> {"name", "stats", "unknown"} for equipped items with a stat line."""
    out: dict[int, dict] = {}
    for g in gear_rows or []:
        if not g.get("id") or not g.get("stats"):
            continue
        stats, unknown = parse_stats_text(g["stats"])
        if stats:
            out[int(g["id"])] = {"name": g.get("name") or "", "stats": stats, "unknown": unknown}
    return out


GEAR_TEXT_BONUS = 990000001  # private bonus id: "suffix stats from the gear text, real bonus id unknown"


def copy_cache_files(src: Path, out_dir: Path, skip=()) -> None:
    """Plain copies of the files in src that out_dir lacks. No symlinks: Windows refuses them without a privilege."""
    for p in Path(src).iterdir():
        if p.is_file() and p.name not in skip and not (out_dir / p.name).exists():
            shutil.copyfile(p, out_dir / p.name)


def build_overlay_cache(items, gear_rows: list[dict], owned: dict[int, dict],
                        out_dir: Path, base_cache: Path | None,
                        kinds: tuple = ("suffix", "plain")) -> tuple[Path | None, dict, list[str]]:
    """Temp items-cache = base cache + gear-text records where the cached record lacks listed stats.

    owned: id -> {"names": set of full owned names, "bonuses": set of bonus ids on owned links}.
    Returns (cache dir or base_cache, suffix_bonus: id -> bonus id to put on the baseline link, notes).
    """
    gt = gear_text_items(gear_rows)
    notes: list[str] = []
    writes: dict[str, dict] = {}
    suffix_bonus: dict[int, int] = {}
    for iid, g in sorted(gt.items()):
        own = owned.get(iid) or {"names": set(), "bonuses": set()}
        if own["names"] and g["name"] and g["name"] not in own["names"]:
            continue
        bonuses = sorted(own["bonuses"])
        base_rec, base_how = items.rec(iid, ())
        suffixed = bool(bonuses) or bool(base_rec and base_rec.get("random_suffix"))
        targets: list = []  # (file name, record the file would replace, how)
        if suffixed:
            if "suffix" not in kinds:
                continue
            # Suffix item: only a bonus-variant file is written, so the base item (and any AH listing of it)
            # keeps its own stats.
            if bonuses:
                for b in bonuses:
                    rec, how = items.rec(iid, (b,))
                    if how == "base" or rec is None:
                        targets.append((f"{iid}_b{b}.json", rec, how))
            elif base_rec and base_rec.get("random_suffix") and len(own["names"]) == 1:
                # No owned link carries the bonus id. Only safe when every owned copy has the gear-text name.
                targets.append((f"{iid}_b{GEAR_TEXT_BONUS}.json", base_rec, base_how))
        else:
            if "plain" not in kinds:
                continue
            # Plain item whose cached record (often a ForeverDB row) leaves out stats the gear text lists.
            targets.append((f"{iid}.json", base_rec, base_how))
        for fname, rec, how in targets:
            have = (rec or {}).get("stats") or {}
            missing = [k for k in g["stats"] if k not in have]
            if not missing:
                continue
            merged = dict(have)
            merged.update(g["stats"])
            writes[fname] = {"name": g["name"], "tooltip": _marker_html(g["name"], merged),
                             "_source": "NextUp snapshot worn gear stats"}
            m = re.fullmatch(r"\d+_b(\d+)\.json", fname)
            if m:
                suffix_bonus[iid] = int(m.group(1))
            notes.append(f"stats for {iid} {g['name']} taken from the worn-gear stats in the NextUp snapshot "
                         f"(cached record{' via ' + how if how else ''} lacks {', '.join(missing)})")
    if not writes or not base_cache:
        # Without an external items-cache the AH view is off (it needs --items-cache); do not switch it on.
        return base_cache, suffix_bonus if base_cache else {}, notes if base_cache else []
    out_dir.mkdir(parents=True, exist_ok=True)
    if base_cache:
        copy_cache_files(base_cache, out_dir, skip=writes)
    for fname, d in writes.items():
        (out_dir / fname).write_text(json.dumps(d), encoding="utf-8")
    return out_dir, suffix_bonus, notes
