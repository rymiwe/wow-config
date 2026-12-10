"""Dungeon / quest / combined upgrade-source rankings for tools/ah-upgrades.

Reads committed Forever caches under --forever-data (offline). Does not touch the network.

Quest eligibility (fix rounds 1-2):
  Empty Forever/Questie side is not "available to all". Derive faction and class from
  cached fields only: side, races_mask, classes_mask, QuestGuide zone when it is a class
  name (Warlock, Warrior, ...; professions like Blacksmithing are not class locks),
  the quest's world-zone name via tools/ah-upgrades-data/zones.json (Forever Atlas.lua
  names cross-checked with Zones.lua sides; A/H only; contested and B stay unknown),
  quest-explicit-factions.json when a ForeverDB HTML page names Alliance/Horde (beats
  zone derivation; never guessed), and the same fields on prerequisite quests present
  in the cache. When faction is still unknown after derivation, keep the quest, mark
  it, exclude it from the default ranked list and combined top 5, and list it under
  "eligibility unknown (not ranked)". Pass --include-unknown-eligibility to append
  those rows after every known-eligible quest.
  Fix round 4: a known faction that does not match the character is listed under
  "ineligible (faction) (not ranked)" with the faction and its source (explicit
  ForeverDB page, zones.json, or addon side/races_mask). It is not ranked and stays
  out of combined top 5. Level-window filters still run first, so a wrong-faction
  quest outside the window is omitted entirely. Race-mask and class-mask mismatches
  still drop silently.
  A filled side with a null classes_mask (and no class-zone / chain class) means
  unrestricted class, so side=h quests like 96078 stay ranked. A derived class that
  excludes the player drops the quest entirely.

Dungeon ranking (fix round 2):
  Candidates still need instance range overlap with player level ±5. A candidate is
  ranked only when level_min <= player+3 (and level_max >= player-5). Other window
  candidates go under "Soon (not ranked)" and stay out of combined top 5.
  Fix round 3: every listed dungeon with level_min > player level is marked
  "stretch (min N)" in profile tables, Soon, and combined top 5. Ranking membership
  is unchanged.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

EPS = 1e-9

# QuestGuide "zone" strings that are class locks (not world zones, not professions).
CLASS_ZONE_NAMES = {
    "WARRIOR": "WARRIOR",
    "PALADIN": "PALADIN",
    "HUNTER": "HUNTER",
    "ROGUE": "ROGUE",
    "PRIEST": "PRIEST",
    "SHAMAN": "SHAMAN",
    "MAGE": "MAGE",
    "WARLOCK": "WARLOCK",
    "DRUID": "DRUID",
}
# Explicit non-class QuestGuide zones so profession rows stay faction/class-unknown when
# side/masks are empty (Blacksmithing is not a class restriction).
PROFESSION_ZONE_NAMES = {
    "BLACKSMITHING",
    "COOKING",
    "ENGINEERING",
    "FISHING",
    "LEATHERWORKING",
    "TAILORING",
    "HERBALISM",
    "MINING",
    "SKINNING",
    "ALCHEMY",
    "ENCHANTING",
    "FIRST AID",
}

# Classic race bit unions for inferring faction from races_mask when side is empty.
ALLY_RACE_BITS = 1 | 4 | 8 | 64  # Human, Dwarf, Night Elf, Gnome
HORDE_RACE_BITS = 2 | 16 | 32 | 128  # Orc, Undead/Scourge, Tauren, Troll

# Imported-compatible pieces are passed in from ah-upgrades to avoid circular imports.


def default_forever_data() -> Path:
    return Path(__file__).resolve().parent / "ah-upgrades-data"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def apply_raw_spell_stats(stats: dict, raw: dict) -> None:
    """Correct the spell lines of a ForeverDB row from its numbers (gear_stats_raw), in place.

    ForeverDB writes both stat 41 (healing done) and stat 45 (spell power) as "Increases damage and healing done by
    magical spells and effects", so the text alone turns healing-only or healing-plus-damage bonuses into spell power
    (Glowing Eye of Mordresh: 41=20, 42=7, shown by Wowhead Forever as "healing 20 and damage 7"). The numbers tell
    them apart: 45 is spell power, 41 healing, 42 spell damage. A row with no 41, 42 or 45 is left as parsed.
    """
    if "45" in raw or ("41" not in raw and "42" not in raw):
        return
    for k in ("SPELL_POWER", "SPELL_HEALING_DONE", "SPELL_DAMAGE_DONE"):
        stats.pop(k, None)
    if raw.get("41"):
        stats["SPELL_HEALING_DONE"] = int(raw["41"])
    if raw.get("42"):
        stats["SPELL_DAMAGE_DONE"] = int(raw["42"])


class ForeverItemStore:
    """Resolve item stats: Wowhead Forever overlay JSON, then items-gear.json, then --items-cache."""

    def __init__(self, forever_dir: Path, item_cache, parse_tooltip):
        self.dir = forever_dir
        self.overlay = forever_dir / "items"
        gear_path = forever_dir / "items-gear.json"
        self.gear = load_json(gear_path).get("items", {}) if gear_path.exists() else {}
        self.item_cache = item_cache
        self.parse_tooltip = parse_tooltip
        self.memo = {}

    def meta(self, item_id: int):
        """(ClassID, SubclassID, InventoryType) or None."""
        o = self.overlay / f"{item_id}.json"
        if o.exists():
            d = json.loads(o.read_text(encoding="utf-8"))
            if d.get("ClassID") is not None:
                return int(d["ClassID"]), int(d["SubclassID"]), int(d["InventoryType"])
        g = self.gear.get(str(item_id))
        if g:
            return int(g["ClassID"]), int(g["SubclassID"]), int(g["InventoryType"])
        return None

    def get(self, item_id: int, bonus_ids=()):
        key = (item_id, tuple(bonus_ids))
        if key in self.memo:
            return self.memo[key]
        # Prefer external AH tooltip cache when present (exact bonus variants for AH ranks).
        if self.item_cache is not None:
            rec, how = self.item_cache.get(item_id, bonus_ids)
            if rec is not None:
                self.memo[key] = (rec, how or "items-cache")
                return self.memo[key]
        # ForeverDB Gear.lua is the committed item-stat source for dungeon/quest views.
        g = self.gear.get(str(item_id))
        if g:
            parsed = self.parse_tooltip(g["tooltip"])
            parsed["name"] = g.get("name", "")
            apply_raw_spell_stats(parsed["stats"], g.get("gear_stats_raw") or {})
            self.memo[key] = (parsed, "foreverdb-gear")
            return self.memo[key]
        # Optional capped Wowhead Forever overlay (usually absent in the shipped cache).
        o = self.overlay / f"{item_id}.json"
        if o.exists():
            d = json.loads(o.read_text(encoding="utf-8"))
            parsed = self.parse_tooltip(d["tooltip"])
            parsed["name"] = d.get("name", "")
            self.memo[key] = (parsed, "wowhead-forever")
            return self.memo[key]
        self.memo[key] = (None, None)
        return self.memo[key]


def resolve_identity(snap_rec, args):
    """level, class, race, faction, completed set|None, notes."""
    notes = []
    level = args.level
    cls = args.cls.upper()
    race = (args.race or "").upper() or None
    faction = (args.faction or "").capitalize() or None
    completed = None
    if snap_rec:
        if level is None and snap_rec.get("level") is not None:
            level = int(snap_rec["level"])
        if snap_rec.get("class"):
            cls = str(snap_rec["class"]).upper()
        if snap_rec.get("race") and not args.race:
            race = str(snap_rec["race"]).upper()
        if snap_rec.get("faction") and not args.faction:
            faction = str(snap_rec["faction"]).capitalize()
        if "completedQuests" in snap_rec:
            raw = snap_rec["completedQuests"]
            # Lua arrays become {1: id, 2: id, ...} in LuaReader; JSON tests may use a list.
            if isinstance(raw, dict):
                completed = {int(v) for v in raw.values()}
            else:
                completed = {int(x) for x in raw}
        else:
            notes.append("completion unknown: GearSnap snapshot has no completedQuests field")
    else:
        notes.append("no GearSnap record")
    if race is None:
        race = "SCOURGE"
        notes.append("race assumed Scourge (Undead); pass --race or save race in GearSnap")
    if faction is None:
        faction = "Horde"
        notes.append("faction assumed Horde; pass --faction or save faction in GearSnap")
    if level is None:
        raise ValueError("level unknown: pass --level or a GearSnap record with level")
    return int(level), cls, race, faction, completed, notes


def load_zone_sides(forever_dir: Path) -> dict[str, str]:
    """Zone name -> Forever side letter (A/H/C/B) from committed zones.json."""
    path = forever_dir / "zones.json"
    if not path.exists():
        return {}
    doc = load_json(path)
    zones = doc.get("zones") or {}
    out = {}
    for name, side in zones.items():
        if not name:
            continue
        s = str(side or "").strip().upper()
        if s:
            out[str(name)] = s
    return out


def load_explicit_quest_factions(forever_dir: Path) -> dict[int, dict]:
    """Quest id -> {side, source_url, evidence} from quest-explicit-factions.json.

    Only factions a ForeverDB HTML page states explicitly. Missing file means none.
    """
    path = forever_dir / "quest-explicit-factions.json"
    if not path.exists():
        return {}
    doc = load_json(path)
    out = {}
    for key, rec in (doc.get("quests") or {}).items():
        try:
            qid = int(key)
        except (TypeError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        side = str(rec.get("side") or "").strip().lower()
        if side not in ("a", "h"):
            continue
        out[qid] = {
            "side": side,
            "source_url": str(rec.get("source_url") or ""),
            "evidence": str(rec.get("evidence") or ""),
        }
    return out


def side_from_zone(zone: str, zone_sides: dict[str, str]) -> str:
    """Map a QuestGuide world-zone name to Forever side 'a'/'h', or '' if unknown/contested."""
    if not zone or not zone_sides:
        return ""
    key = zone.strip()
    if not key or key.upper() in CLASS_ZONE_NAMES or key.upper() in PROFESSION_ZONE_NAMES:
        return ""
    side = (zone_sides.get(key) or "").upper()
    if side == "A":
        return "a"
    if side == "H":
        return "h"
    return ""


def prereq_chain_status(quest: dict, by_id: dict, completed: set[int], seen=None):
    """Walk the full prereq chain against completedQuests.

    Returns:
      ('ok', None) when every cached ancestor is completed (or there are no prereqs),
      ('needs', id) when a cached ancestor is incomplete (prefers a direct parent),
      ('unknown', None) when any link is missing from the cache.
    Missing links are never treated as satisfied.
    """
    if seen is None:
        seen = set()
    qid = int(quest["id"])
    if qid in seen:
        return "ok", None
    seen.add(qid)
    for pid in quest.get("prereqs") or []:
        pid = int(pid)
        prev = by_id.get(pid)
        if prev is None:
            return "unknown", None
        if pid not in completed:
            return "needs", pid
        st, need = prereq_chain_status(prev, by_id, completed, seen)
        if st != "ok":
            return st, need
    return "ok", None


def side_from_races_mask(mask) -> str:
    """Infer Forever side token from a race mask, or '' when mixed/unknown."""
    if mask is None or mask == 0:
        return ""
    ally = bool(mask & ALLY_RACE_BITS)
    horde = bool(mask & HORDE_RACE_BITS)
    if horde and not ally:
        return "h"
    if ally and not horde:
        return "a"
    return ""


def class_from_zone(zone: str, class_bits: dict) -> int | None:
    """QuestGuide zone class name -> classes_mask bit, else None. Professions are ignored."""
    if not zone:
        return None
    key = zone.strip().upper()
    if key in PROFESSION_ZONE_NAMES:
        return None
    cls = CLASS_ZONE_NAMES.get(key)
    if not cls:
        return None
    bit = class_bits.get(cls)
    return int(bit) if bit is not None else None


def side_ok(quest_side: str, faction: str) -> bool:
    """Known side must match. Empty side is not OK; callers treat it as faction-unknown."""
    if not quest_side:
        return False
    if faction.lower().startswith("h"):
        return quest_side == "h"
    if faction.lower().startswith("a"):
        return quest_side == "a"
    return False


def faction_display(side: str) -> str:
    if side == "a":
        return "Alliance"
    if side == "h":
        return "Horde"
    return side or "?"


def faction_source_label(sources: list[str]) -> str:
    """Human label for how resolve_quest_eligibility learned the side."""
    if "explicit-foreverdb-page" in sources:
        return "explicit (quest-explicit-factions.json / ForeverDB page)"
    if "zone->side" in sources:
        return "zone (zones.json)"
    if "races_mask->side" in sources:
        return "races_mask (addon)"
    if "side" in sources:
        return "side (addon)"
    for tag in sources:
        if tag.startswith("prereq:") and tag.endswith(":side"):
            return f"prereq ({tag})"
    return "unknown"


def mask_ok(mask, bit: int | None) -> bool:
    """Known non-zero mask must include bit. None/0 means unrestricted only when eligibility is known."""
    if mask is None or mask == 0:
        return True
    if bit is None:
        return False
    return bool(mask & bit)


def resolve_quest_eligibility(
    quest: dict,
    by_id: dict,
    class_bits: dict,
    zone_sides: dict[str, str] | None = None,
    seen=None,
    explicit_factions: dict[int, dict] | None = None,
) -> dict:
    """Derive side / classes_mask from the quest and cached prereqs. No outside lore.

    Returns keys:
      side, classes_mask, races_mask,
      faction_known, class_known,
      faction_label ('h'/'a'/'unknown'), class_label ('unrestricted'|'unknown'|class name),
      sources (short tags for gaps/docs).
    """
    if seen is None:
        seen = set()
    if zone_sides is None:
        zone_sides = {}
    if explicit_factions is None:
        explicit_factions = {}
    qid = int(quest["id"])
    if qid in seen:
        return {
            "side": "",
            "classes_mask": None,
            "races_mask": None,
            "faction_known": False,
            "class_known": False,
            "faction_label": "unknown",
            "class_label": "unknown",
            "sources": [],
        }
    seen.add(qid)

    side = (quest.get("side") or "").strip().lower()
    races_mask = quest.get("races_mask")
    classes_mask = quest.get("classes_mask")
    sources = []
    if side in ("a", "h"):
        sources.append("side")
    else:
        side = ""
    # ForeverDB HTML page faction beats zone/races inference when addon side is empty.
    exp = explicit_factions.get(qid)
    if exp and exp.get("side") in ("a", "h"):
        if not side:
            side = exp["side"]
            sources.append("explicit-foreverdb-page")
        elif side != exp["side"]:
            sources.append(
                f"explicit-conflict:addon={side}:page={exp['side']}:{exp.get('source_url') or ''}"
            )
    if races_mask is not None:
        sources.append("races_mask")
        inferred = side_from_races_mask(races_mask)
        if not side and inferred:
            side = inferred
            sources.append("races_mask->side")
    if classes_mask is not None and classes_mask != 0:
        sources.append("classes_mask")
    zone_name = quest.get("zone") or ""
    zone_bit = class_from_zone(zone_name, class_bits)
    if zone_bit is not None:
        sources.append("zone-class")
        classes_mask = zone_bit if classes_mask in (None, 0) else (classes_mask | zone_bit)
    if not side:
        inferred = side_from_zone(zone_name, zone_sides)
        if inferred:
            side = inferred
            sources.append("zone->side")

    for pid in quest.get("prereqs") or []:
        prev = by_id.get(int(pid))
        if not prev:
            continue
        pe = resolve_quest_eligibility(
            prev, by_id, class_bits, zone_sides, seen, explicit_factions
        )
        if not side and pe["side"]:
            side = pe["side"]
            sources.append(f"prereq:{pid}:side")
        if classes_mask in (None, 0) and pe["classes_mask"] not in (None, 0):
            classes_mask = pe["classes_mask"]
            sources.append(f"prereq:{pid}:class")
        if races_mask is None and pe["races_mask"] is not None:
            races_mask = pe["races_mask"]
            sources.append(f"prereq:{pid}:race")
            if not side:
                inferred = side_from_races_mask(races_mask)
                if inferred:
                    side = inferred

    # Filled Forever/Questie side means the row is complete enough that a null class mask
    # is unrestricted. Empty side means incomplete eligibility data unless class was derived.
    faction_known = side in ("a", "h")
    class_known = classes_mask not in (None, 0) or faction_known
    if classes_mask not in (None, 0):
        class_label = "mask"
        for name, bit in class_bits.items():
            if classes_mask == bit:
                class_label = name.title()
                break
    elif faction_known:
        class_label = "unrestricted"
    else:
        class_label = "unknown"
    return {
        "side": side,
        "classes_mask": classes_mask if classes_mask not in (None, 0) else None,
        "races_mask": races_mask,
        "faction_known": faction_known,
        "class_known": class_known,
        "faction_label": side if faction_known else "unknown",
        "class_label": class_label,
        "sources": sources,
    }


def worn_baseline_inflation_notes(worn, store, items_cache_present: bool, scored_slots) -> list[str]:
    """When --items-cache is missing, warn once for worn items with no ForeverDB stats."""
    if items_cache_present:
        return []
    notes = []
    for slot in scored_slots:
        w = worn.get(slot) or {}
        iid = w.get("item_id")
        if not iid:
            continue
        rec, how = store.get(int(iid))
        name = (rec or {}).get("name") if rec else w.get("name")
        label = f"{iid}" + (f" {name}" if name else "")
        stats = (rec or {}).get("stats") if rec else None
        if rec is None or how is None or not stats:
            notes.append(
                f"WARNING: worn item {label} has no stats in the ForeverDB gear cache; "
                "gains against it are overstated"
            )
    return notes


def best_item_gain(
    item_ids,
    store,
    weights,
    base,
    worn,
    prof,
    inv_slots,
    inv_not,
    score,
    slot_baseline,
    replaces_text,
    slot_label,
    *,
    offhand_blocked=False,
    level=0,
    armor_valid_now=None,
    armor_score_multiplier=None,
    unknown_armor=None,
):
    """Best choice among item ids.

    Returns ((gain_by_profile, detail) | None, exclude_reason, excluded_rewards).
    exclude_reason is "two-hand", "armor type", or None when there is no hit
    for a reason that belongs under already-have / no gain (or unknown meta).
    excluded_rewards lists each skipped reward as
    {id, name, slot, reason} ("two-hand" or "armor type").
    """
    best = None
    saw_twohand = False
    saw_armor = False
    saw_scored = False
    excluded_rewards = []
    for iid in item_ids:
        meta = store.meta(iid)
        rec, _how = store.get(iid)
        if meta is None or rec is None:
            continue
        c, sub, inv = meta
        if c not in prof or sub not in prof[c]:
            continue
        if inv in inv_not or inv not in inv_slots:
            continue
        target = inv_slots[inv]
        # AH parity: skip off-hands/shields when worn main hand is a two-hander.
        if offhand_blocked and target == [17]:
            saw_twohand = True
            excluded_rewards.append(
                {
                    "id": iid,
                    "name": rec["name"],
                    "slot": slot_label(target),
                    "reason": "two-hand",
                }
            )
            continue
        gains = {}
        detail = None
        ok = True
        any_profile = False
        for w in weights:
            if armor_valid_now is not None and not armor_valid_now(w, level, c, sub, inv):
                gains[w["profile"]] = 0.0
                continue
            b = slot_baseline(target, base[w["profile"]])
            if b is None:
                ok = False
                break
            mult = 1.0
            if armor_score_multiplier is not None:
                mult = armor_score_multiplier(
                    w, level, c, sub, inv, unknown_armor
                )
            g = score(rec["stats"], w) * mult - b
            gains[w["profile"]] = round(g, 3)
            any_profile = True
        if not ok:
            continue
        if not any_profile:
            if armor_valid_now is not None:
                saw_armor = True
                excluded_rewards.append(
                    {
                        "id": iid,
                        "name": rec["name"],
                        "slot": slot_label(target),
                        "reason": "armor type",
                    }
                )
            continue
        primary = weights[0]["profile"]
        if gains.get(primary, 0) <= EPS and all(v <= EPS for v in gains.values()):
            saw_scored = True
            continue
        worn_proc = False
        if target == ["HAND_2"] or target == ["HAND_1"]:
            worn_proc = bool(worn.get(16, {}).get("chance_on_hit"))
        elif isinstance(target, list):
            worn_proc = any(
                bool(worn.get(s, {}).get("chance_on_hit"))
                for s in target
                if isinstance(s, int)
            )
        detail = {
            "id": iid,
            "name": rec["name"],
            "slot": slot_label(target),
            "target": target,
            "replaces": replaces_text(target, base[primary], worn),
            "gains": gains,
            "req": rec.get("required_level", 0),
            "proc_not_scored": bool(rec.get("chance_on_hit") or worn_proc),
        }
        if best is None or gains[primary] > best[0][primary]:
            best = (gains, detail)
    if best is not None:
        return best, None, excluded_rewards
    if saw_twohand and not saw_scored:
        return None, "two-hand", excluded_rewards
    if saw_armor and not saw_scored:
        return None, "armor type", excluded_rewards
    return None, None, excluded_rewards


def format_excluded_reward_labels(excluded_rewards, *, with_reason=False) -> str:
    """Reward-column text: 'id name (slot)' or 'id name (slot): reason'."""
    parts = []
    for ex in excluded_rewards or []:
        label = f"{ex['id']} {ex['name']} ({ex['slot']})"
        if with_reason and ex.get("reason"):
            label = f"{label}: {ex['reason']}"
        parts.append(label)
    return "; ".join(parts)


def dungeon_level_window(level: int) -> tuple[int, int]:
    """Player level window for instance overlap: [level-5, level+5]."""
    return level - 5, level + 5


def dungeon_in_window(dungeon: dict, level: int) -> bool:
    lo, hi = dungeon_level_window(level)
    return dungeon["level_min"] <= hi and dungeon["level_max"] >= lo


def dungeon_rankable(dungeon: dict, level: int) -> bool:
    """Literal fix2 rule: min <= player+3 and max >= player-5."""
    return dungeon["level_min"] <= level + 3 and dungeon["level_max"] >= level - 5


def rank_dungeons(ctx) -> dict:
    dungeons = load_json(ctx["forever_dir"] / "dungeons.json")["dungeons"]
    level = ctx["level"]
    window_lo, window_hi = dungeon_level_window(level)
    store = ctx["store"]
    rows = []
    soon_rows = []
    gaps = []
    for d in dungeons:
        if not d.get("horde_reachable"):
            continue
        if not dungeon_in_window(d, level):
            continue
        expected = {w["profile"]: 0.0 for w in ctx["weights"]}
        unknown_drops = 0
        classic_only = 0
        scored_rows = 0
        seen_best = {}  # item_id -> best gains for top-3 listing
        drops = []  # fix 7: every scored loot row (not deduplicated), so a caller can drop rows by required level
        for boss in d["bosses"]:
            for loot in boss["loot"]:
                if loot.get("drop_unknown"):
                    unknown_drops += 1
                    continue
                if loot.get("drop_source") == "c":
                    classic_only += 1  # still used, labeled
                p = (loot["drop_pct"] or 0) / 100.0
                if p <= 0:
                    unknown_drops += 1
                    continue
                hit, _excl, _excluded = best_item_gain(
                    [loot["item_id"]], store, ctx["weights"], ctx["base"], ctx["worn"],
                    ctx["prof"], ctx["inv_slots"], ctx["inv_not"], ctx["score"],
                    ctx["slot_baseline"], ctx["replaces_text"], ctx["slot_label"],
                    offhand_blocked=bool(ctx.get("offhand_blocked")),
                    level=int(ctx.get("level") or 0),
                    armor_valid_now=ctx.get("armor_valid_now"),
                    armor_score_multiplier=ctx.get("armor_score_multiplier"),
                    unknown_armor=ctx.get("unknown_armor"),
                )
                if not hit:
                    continue
                gains, detail = hit
                scored_rows += 1
                drops.append({"id": detail["id"], "name": detail.get("name"), "req": detail.get("req", 0),
                              "drop_pct": loot["drop_pct"], "gains": dict(gains), "boss": boss["name"]})
                for profile, g in gains.items():
                    if g > EPS:
                        expected[profile] += p * g
                detail = dict(detail)
                detail["drop_pct"] = loot["drop_pct"]
                detail["drop_source"] = loot["drop_source"]
                detail["boss"] = boss["name"]
                cur = seen_best.get(detail["id"])
                primary = ctx["weights"][0]["profile"]
                if cur is None or detail["gains"][primary] > cur["gains"][primary]:
                    seen_best[detail["id"]] = detail
        items = list(seen_best.values())
        best_single = {}
        for w in ctx["weights"]:
            profile = w["profile"]
            best_single[profile] = round(
                max((it["gains"].get(profile, 0.0) for it in items), default=0.0),
                3,
            )
        row = {
            "id": d["id"],
            "name": d["name"],
            "level_min": d["level_min"],
            "level_max": d["level_max"],
            "zone_side": d.get("zone_side"),
            "expected": {k: round(v, 3) for k, v in expected.items()},
            "best_single": best_single,
            "items": items,
            "drops": drops,
            "unknown_drop_rows": unknown_drops,
            "classic_labeled_rows": classic_only,
            "scored_loot_rows": scored_rows,
        }
        if dungeon_rankable(d, level):
            rows.append(row)
        else:
            soon_rows.append(row)
        if unknown_drops:
            gaps.append(f"{d['name']}: {unknown_drops} loot rows with unknown drop % (pct 0) skipped")
    primary = ctx["weights"][0]["profile"]
    rows.sort(key=lambda r: (-r["expected"][primary], r["id"]))
    soon_rows.sort(key=lambda r: (-r["expected"][primary], r["id"]))
    return {
        "rows": rows,
        "soon_rows": soon_rows,
        "gaps": gaps,
        "window_lo": window_lo,
        "window_hi": window_hi,
        "source": "tools/ah-upgrades-data/dungeons.json",
    }


def rank_quests(ctx) -> dict:
    doc = load_json(ctx["forever_dir"] / "quests.json")
    class_bits = doc.get("class_bits", {})
    race_bits = doc.get("race_bits", {})
    zone_sides = load_zone_sides(ctx["forever_dir"])
    explicit_factions = load_explicit_quest_factions(ctx["forever_dir"])
    cls_bit = class_bits.get(ctx["cls"])
    race_bit = race_bits.get(ctx["race"])
    if race_bit is None and ctx["race"] in ("UNDEAD", "SCOURGE"):
        race_bit = race_bits.get("UNDEAD") or race_bits.get("SCOURGE") or 16
    by_id = {int(q["id"]): q for q in doc["quests"]}
    rows = []
    unknown_rows = []
    already_rows = []
    excluded_twohand_rows = []
    excluded_armor_rows = []
    prereq_rows = []
    ineligible_faction_rows = []
    gaps = []
    completion_unknown = ctx["completed"] is None
    skipped_unknown_level = 0
    worn_ids = {
        w.get("item_id")
        for w in (ctx.get("worn") or {}).values()
        if isinstance(w, dict) and w.get("item_id")
    }
    for q in doc["quests"]:
        q_level = int(q.get("level") or 0)
        q_min = int(q.get("min_level") or 0)
        # No Forever/Questie level: cannot prove the quest is available; leave it out.
        if q_level <= 0 and q_min <= 0:
            skipped_unknown_level += 1
            continue
        if q_min and ctx["level"] < q_min:
            continue
        # Soft level band: skip quests far above the character (more than 5 levels).
        if q_level and q_level > ctx["level"] + 5:
            continue
        elig = resolve_quest_eligibility(
            q, by_id, class_bits, zone_sides, explicit_factions=explicit_factions
        )
        races_mask = elig["races_mask"]
        classes_mask = elig["classes_mask"]
        if elig["faction_known"] and not side_ok(elig["side"], ctx["faction"]):
            ineligible_faction_rows.append(
                {
                    "id": q["id"],
                    "title": q.get("title") or f"quest {q['id']}",
                    "side": elig["side"],
                    "faction": faction_display(elig["side"]),
                    "faction_source": faction_source_label(elig["sources"]),
                }
            )
            continue
        if races_mask is not None and not mask_ok(races_mask, race_bit):
            continue
        if classes_mask is not None and not mask_ok(classes_mask, cls_bit):
            continue
        eligibility_unknown = not elig["faction_known"] or not elig["class_known"]
        status = "available"
        if eligibility_unknown:
            bits = []
            if not elig["faction_known"]:
                bits.append("faction unknown")
            if not elig["class_known"]:
                bits.append("class unknown")
            status = ", ".join(bits)
        if ctx["completed"] is None:
            status = (
                "completion unknown"
                if not eligibility_unknown
                else f"{status}; completion unknown"
            )
        reward_ids = list(q.get("rewards_choice") or []) + list(q.get("rewards_given") or [])
        if not reward_ids:
            continue
        hit, exclude_reason, excluded_rewards = best_item_gain(
            reward_ids, ctx["store"], ctx["weights"], ctx["base"], ctx["worn"],
            ctx["prof"], ctx["inv_slots"], ctx["inv_not"], ctx["score"],
            ctx["slot_baseline"], ctx["replaces_text"], ctx["slot_label"],
            offhand_blocked=bool(ctx.get("offhand_blocked")),
            level=int(ctx.get("level") or 0),
            armor_valid_now=ctx.get("armor_valid_now"),
            armor_score_multiplier=ctx.get("armor_score_multiplier"),
            unknown_armor=ctx.get("unknown_armor"),
        )
        gains = {w["profile"]: 0.0 for w in ctx["weights"]}
        detail = {
            "id": None,
            "name": "-",
            "slot": "-",
            "target": None,
            "replaces": "-",
            "gains": gains,
            "req": 0,
        }
        if hit:
            gains, detail = hit
        elif excluded_rewards:
            # Pure exclude sections omit :reason (status names the rule).
            # Mixed no-gain rows include :reason so the reward column explains why.
            detail = {
                "id": excluded_rewards[0]["id"],
                "name": format_excluded_reward_labels(
                    excluded_rewards, with_reason=exclude_reason is None
                ),
                "slot": "",
                "target": None,
                "replaces": "-",
                "gains": gains,
                "req": 0,
                "excluded_rewards": excluded_rewards,
            }
        row = {
            "id": q["id"],
            "title": q.get("title") or f"quest {q['id']}",
            "level": q.get("level"),
            "min_level": q.get("min_level"),
            "zone": q.get("zone") or "?",
            "chain_length": q.get("chain_length") or 1,
            "elite_or_group": bool(q.get("elite_or_group")),
            "group_size": q.get("group_size"),
            "side": elig["side"] or (q.get("side") or ""),
            "reward_source": q.get("reward_source") or "",
            "forever_new": bool(q.get("forever_new")),
            "status": status,
            "best_reward": detail,
            "gains": gains,
            "race_filter": "mask" if races_mask is not None else "side-only",
            "class_filter": elig["class_label"],
            "eligibility_unknown": eligibility_unknown,
            "eligibility_sources": elig["sources"],
        }
        if ctx["completed"] is not None and q["id"] in ctx["completed"]:
            row["already_reason"] = "completed"
            row["status"] = "completed"
            already_rows.append(row)
            continue
        if ctx["completed"] is not None:
            pst, need = prereq_chain_status(q, by_id, ctx["completed"])
            if pst == "unknown":
                row["status"] = "prereqs unknown"
                prereq_rows.append(row)
                continue
            if pst == "needs":
                row["status"] = f"needs {need} first"
                prereq_rows.append(row)
                continue
        reward_id = detail.get("id")
        if reward_id and reward_id in worn_ids:
            row["already_reason"] = "reward already worn"
            row["status"] = row["already_reason"]
            already_rows.append(row)
            continue
        if not hit:
            if exclude_reason == "two-hand":
                row["status"] = "excluded (two-hand)"
                excluded_twohand_rows.append(row)
                continue
            if exclude_reason == "armor type":
                row["status"] = "excluded (armor type)"
                excluded_armor_rows.append(row)
                continue
            row["already_reason"] = "no gain"
            row["status"] = "no gain"
            already_rows.append(row)
            continue
        # Keep rows with any profile gain path; per-profile render moves zero-gain
        # profiles into that profile's already-have section.
        if eligibility_unknown:
            unknown_rows.append(row)
        else:
            rows.append(row)
    primary = ctx["weights"][0]["profile"]
    rows.sort(key=lambda r: (-r["gains"][primary], r["id"]))
    unknown_rows.sort(key=lambda r: (-r["gains"][primary], r["id"]))
    already_rows.sort(key=lambda r: (r.get("already_reason") or "", r["id"]))
    excluded_twohand_rows.sort(key=lambda r: r["id"])
    excluded_armor_rows.sort(key=lambda r: r["id"])
    prereq_rows.sort(key=lambda r: (r.get("status") or "", r["id"]))
    ineligible_faction_rows.sort(key=lambda r: (r.get("faction") or "", r["id"]))
    if completion_unknown:
        gaps.append("all quests flagged completion unknown (no completedQuests in snapshot)")
    if skipped_unknown_level:
        gaps.append(
            f"{skipped_unknown_level} quests omitted: no Forever/Questie level (availability unknown)"
        )
    if unknown_rows:
        gaps.append(
            f"{len(unknown_rows)} quests held out of default ranking: eligibility unknown "
            "(empty side/masks after deriving zone-class, zone-faction, explicit ForeverDB "
            "page faction, and cached prereqs); "
            "pass --include-unknown-eligibility to append them after known-eligible rows"
        )
    if prereq_rows:
        gaps.append(
            f"{len(prereq_rows)} quests held out: incomplete or unknown prereq chains "
            "(needs <id> first / prereqs unknown)"
        )
    if already_rows:
        gaps.append(
            f"{len(already_rows)} quests listed under already have / completed "
            "(completed, reward already worn, or no scored reward); not ranked"
        )
    if excluded_twohand_rows:
        gaps.append(
            f"{len(excluded_twohand_rows)} quests listed under excluded (two-hand) "
            "(off-hand/shield rewards only while worn main hand is a two-hander); not ranked"
        )
    if excluded_armor_rows:
        gaps.append(
            f"{len(excluded_armor_rows)} quests listed under excluded (armor type) "
            "(Zygor armor rule rejected every reward under this profile); not ranked"
        )
    if ineligible_faction_rows:
        gaps.append(
            f"{len(ineligible_faction_rows)} quests listed under ineligible (faction) "
            "(known faction does not match character); not ranked"
        )
    return {
        "rows": rows,
        "unknown_rows": unknown_rows,
        "already_rows": already_rows,
        "excluded_twohand_rows": excluded_twohand_rows,
        "excluded_armor_rows": excluded_armor_rows,
        "prereq_rows": prereq_rows,
        "ineligible_faction_rows": ineligible_faction_rows,
        "gaps": gaps,
        "completion_unknown": completion_unknown,
        "source": "tools/ah-upgrades-data/quests.json",
    }


def _reward_cell(br: dict) -> str:
    """Table reward column: 'name (slot)', bare name when slot empty, or '- (-)'."""
    name = br.get("name") if br else None
    slot = br.get("slot") if br else None
    if not name or name == "-":
        return "- (-)"
    proc = "proc not scored" if br.get("proc_not_scored") else None
    if slot and slot != "-":
        if proc:
            return f"{name} ({slot}; {proc})"
        return f"{name} ({slot})"
    if proc:
        return f"{name} ({proc})"
    return str(name)


def _quest_table_lines(rows, profile: str) -> list[str]:
    lines = [
        "| rank | quest | zone | level | chain | effort | reward | replaces | gain | status |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        br = r["best_reward"]
        effort = []
        if r["elite_or_group"]:
            effort.append(f"group {r['group_size'] or '?'}")
        effort.append(f"chain {r['chain_length']}")
        lines.append(
            f"| {i} | {r['id']} {r['title']} | {r['zone']} | {r['level']} | "
            f"{r['chain_length']} | {', '.join(effort)} | "
            f"{_reward_cell(br)} | {br['replaces']} | "
            f"{r['gains'].get(profile, 0):+.2f} | {r['status']} |"
        )
    return lines


def _dungeon_table_lines(rows, profile: str, player_level: int) -> list[str]:
    lines = [
        "| rank | dungeon | levels | expected gain | top items (slot / gain / drop %) | notes |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        items = sorted(
            r.get("items") or r.get("top_items") or [],
            key=lambda x: (-x["gains"].get(profile, 0), -x.get("drop_pct", 0), x["id"]),
        )[:3]
        tops = []
        for t in items:
            g = t["gains"].get(profile, 0)
            proc = "; proc not scored" if t.get("proc_not_scored") else ""
            tops.append(
                f"{t['name']} ({t['slot']}{proc}, {g:+.2f}, {t.get('drop_pct', '?')}%"
                f"{'' if t.get('drop_source') == 'f' else ', src=' + str(t.get('drop_source'))})"
            )
        note = []
        if int(r["level_min"]) > int(player_level):
            note.append(f"stretch (min {r['level_min']})")
        if r["unknown_drop_rows"]:
            note.append(f"{r['unknown_drop_rows']} unknown drop%")
        if r["classic_labeled_rows"]:
            note.append(f"{r['classic_labeled_rows']} classic-labeled")
        lines.append(
            f"| {i} | {r['name']} | {r['level_min']}-{r['level_max']} | "
            f"{r['expected'].get(profile, 0):+.3f} | "
            + ("; ".join(tops) if tops else "-")
            + f" | {', '.join(note) or '-'} |"
        )
    return lines


def render_dungeons(ctx, ranked, hdr) -> dict:
    files = {}
    window_lo = ranked.get("window_lo", ctx["level"] - 5)
    window_hi = ranked.get("window_hi", ctx["level"] + 5)
    for w in ctx["weights"]:
        profile = w["profile"]
        rows = sorted(
            ranked["rows"],
            key=lambda r: (-r["expected"].get(profile, 0), r["id"]),
        )
        soon = sorted(
            ranked.get("soon_rows") or [],
            key=lambda r: (-r["expected"].get(profile, 0), r["id"]),
        )
        lines = list(hdr) + [""]
        lines += [
            f"## Dungeons ({profile}): expected score gain per run",
            f"Level window: {window_lo}-{window_hi} (instance range overlaps player level ±5); "
            f"ranked when level_min <= player+3 and level_max >= player-5",
            "",
        ]
        lines += _dungeon_table_lines(rows, profile, ctx["level"])
        if soon:
            lines += [
                "",
                "## Soon (not ranked)",
                "In the level window, but level_min > player+3. Excluded from ranking and combined top 5.",
                "",
            ]
            lines += _dungeon_table_lines(soon, profile, ctx["level"])
        if ranked["gaps"]:
            lines += ["", "Gaps:"] + [f"- {g}" for g in ranked["gaps"][:20]]
        files[f"dungeons-{profile}.md"] = "\n".join(lines) + "\n"
    return files


def render_quests(ctx, ranked, hdr) -> dict:
    files = {}
    include_unknown = bool(ctx.get("include_unknown_eligibility"))
    for w in ctx["weights"]:
        profile = w["profile"]
        known_all = sorted(
            ranked["rows"],
            key=lambda r: (-r["gains"].get(profile, 0), r["id"]),
        )
        known = [r for r in known_all if r["gains"].get(profile, 0) > EPS]
        profile_no_gain = []
        for r in known_all:
            if r["gains"].get(profile, 0) <= EPS:
                profile_no_gain.append(
                    {
                        **r,
                        "already_reason": "no gain",
                        "status": "no gain",
                    }
                )
        unknown_all = sorted(
            ranked.get("unknown_rows") or [],
            key=lambda r: (-r["gains"].get(profile, 0), r["id"]),
        )
        unknown = [r for r in unknown_all if r["gains"].get(profile, 0) > EPS]
        for r in unknown_all:
            if r["gains"].get(profile, 0) <= EPS:
                profile_no_gain.append(
                    {
                        **r,
                        "already_reason": "no gain",
                        "status": "no gain",
                    }
                )
        table_rows = list(known)
        if include_unknown:
            table_rows.extend(unknown)
        lines = list(hdr) + [""]
        lines += [f"## Quests ({profile}): best choice-reward score gain", ""]
        lines += _quest_table_lines(table_rows[: ctx["top"]], profile)
        excluded_twohand = sorted(
            ranked.get("excluded_twohand_rows") or [],
            key=lambda r: r["id"],
        )
        if excluded_twohand:
            lines += [
                "",
                "## excluded (two-hand) (not ranked)",
                "Choice rewards are only off-hand or shield while the worn main hand is a "
                "two-hander. Not ranked; not listed under already have / completed.",
                "",
            ]
            lines += _quest_table_lines(excluded_twohand, profile)
        excluded_armor = sorted(
            ranked.get("excluded_armor_rows") or [],
            key=lambda r: r["id"],
        )
        if excluded_armor:
            lines += [
                "",
                "## excluded (armor type) (not ranked)",
                "Every reward failed the Zygor armor rule under this profile "
                "(Item-ItemScore.lua validity). Not ranked; not listed under already have / completed.",
                "",
            ]
            lines += _quest_table_lines(excluded_armor, profile)
        already = sorted(
            list(ranked.get("already_rows") or []) + profile_no_gain,
            key=lambda r: (r.get("already_reason") or "", r["id"]),
        )
        if already:
            lines += [
                "",
                "## already have / completed (not ranked)",
                "Completed quests, rewards already worn, or choice rewards with no positive "
                "gain under this profile. Listed so they are not mistaken for missing data.",
                "",
            ]
            lines += _quest_table_lines(already, profile)
        prereq_blocked = sorted(
            ranked.get("prereq_rows") or [],
            key=lambda r: (r.get("status") or "", r["id"]),
        )
        if prereq_blocked:
            lines += [
                "",
                "## prereqs incomplete (not ranked)",
                "Available only when every earlier quest in the ForeverDB prereq chain is in "
                "completedQuests. Status is 'needs <id> first' for an incomplete cached link, "
                "or 'prereqs unknown' when a link is missing from the cache (never treated as done).",
                "",
            ]
            lines += _quest_table_lines(prereq_blocked, profile)
        if unknown:
            lines += [
                "",
                "## eligibility unknown (not ranked)",
                "Faction/class could not be derived from Forever side, races/classes masks, "
                "QuestGuide class-zone names, zones.json world-zone faction, "
                "quest-explicit-factions.json, or cached prereqs. "
                "Excluded from default ranking and combined top 5. Pass "
                "--include-unknown-eligibility to append after known rows.",
                "",
            ]
            lines += _quest_table_lines(unknown, profile)
        ineligible = sorted(
            ranked.get("ineligible_faction_rows") or [],
            key=lambda r: (r.get("faction") or "", r["id"]),
        )
        if ineligible:
            lines += [
                "",
                "## ineligible (faction) (not ranked)",
                "Known quest faction does not match this character. Listed with the faction "
                "and where it came from. Not ranked; excluded from combined top 5.",
                "",
                "| quest | faction | faction source |",
                "|---|---|---|",
            ]
            for r in ineligible:
                lines.append(
                    f"| {r['id']} {r['title']} | {r['faction']} | {r['faction_source']} |"
                )
        if ranked["gaps"]:
            lines += ["", "Gaps:"] + [f"- {g}" for g in ranked["gaps"]]
        files[f"quests-{profile}.md"] = "\n".join(lines) + "\n"
    return files


def render_combined(ctx, dungeon_ranked, quest_ranked, ah_budget_rows, hdr) -> dict:
    """Top 5 next actions across AH, dungeons, quests.

    Ranked by each source's best single-item upgrade (dungeons use best loot gain, not
    sum of P(drop)×gain). Expected gain per run is shown in its own column for dungeons.
    Uses the first --weights profile for ranking and the best-single column.
    """
    primary = ctx["weights"][0]["profile"]
    candidates = []
    for r in ah_budget_rows:
        candidates.append({
            "kind": "ah",
            "label": f"AH buy {r['name']}",
            "gain": r["gain"],
            "expected": None,
            "detail": f"{r['slot']} replaces {r['replaces']} for {r.get('price_txt', r.get('price'))}",
            "gains": {primary: r["gain"]},
        })
    for r in dungeon_ranked["rows"]:
        best = (r.get("best_single") or {}).get(primary)
        if best is None:
            items = r.get("items") or r.get("top_items") or []
            best = max((it["gains"].get(primary, 0.0) for it in items), default=0.0)
        detail = f"levels {r['level_min']}-{r['level_max']}"
        if int(r["level_min"]) > int(ctx["level"]):
            detail += f"; stretch (min {r['level_min']})"
        candidates.append({
            "kind": "dungeon",
            "label": f"Run {r['name']}",
            "gain": best,
            "expected": r["expected"].get(primary, 0),
            "detail": detail,
            "gains": r.get("best_single") or {primary: best},
        })
    # Default combined list uses only known-eligible quests with gain under primary.
    for r in quest_ranked["rows"]:
        gain = r["gains"].get(primary, 0)
        if gain <= EPS:
            continue
        candidates.append({
            "kind": "quest",
            "label": f"Quest {r['id']} {r['title']}",
            "gain": gain,
            "expected": None,
            "detail": f"{r['zone']}; chain {r['chain_length']}; {r['status']}",
            "gains": r["gains"],
        })
    candidates = [c for c in candidates if c["gain"] > EPS]
    candidates.sort(key=lambda c: (-c["gain"], c["kind"], c["label"]))
    top = candidates[:5]
    lines = list(hdr) + [
        "",
        "## Combined top 5 next best things to do",
        f"Ranking uses profile {primary} (first --weights file).",
        "Ranked by each source's best single-item upgrade. For dungeons that is the best "
        "loot piece's gain, not the sum of P(drop)×gain. Expected gain per run is a separate "
        "column (dungeons only).",
        "",
    ]
    lines += [
        "| rank | kind | action | best single | expected / run | other profiles | detail |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, c in enumerate(top, 1):
        others = ", ".join(
            f"{p} {c['gains'].get(p, 0):+.3f}"
            for p in [w["profile"] for w in ctx["weights"][1:]]
        ) or "-"
        expected = "-" if c.get("expected") is None else f"{c['expected']:+.3f}"
        lines.append(
            f"| {i} | {c['kind']} | {c['label']} | {c['gain']:+.3f} | {expected} | "
            f"{others} | {c['detail']} |"
        )
    if not top:
        lines.append(
            "| - | - | none | - | - | - | no positive-gain actions in AH/dungeons/quests |"
        )
    return {"combined-top5.md": "\n".join(lines) + "\n"}


def sources_header(ctx) -> list:
    lines = [
        f"Forever data: {ctx['forever_dir']}",
        f"Character: {ctx['cls']} level {ctx['level']}; race {ctx['race']}; faction {ctx['faction']}",
        f"Equipped baseline: {ctx['snap_note']}",
        "Profiles: " + ", ".join(f"{w['profile']} ({w['confidence']})" for w in ctx["weights"]),
    ]
    cov = ctx.get("completed_coverage")
    if cov is not None:
        lines.append(
            "completed ids in cache: "
            f"{cov['reward']} reward quests + {cov['stub']} prereq-only stubs "
            f"of {cov['total']} completed"
        )
    for n in ctx["identity_notes"]:
        lines.append(f"Note: {n}")
    for n in ctx.get("base_notes") or []:
        lines.append(f"Note: {n}")
    return lines
