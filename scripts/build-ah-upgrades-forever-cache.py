#!/usr/bin/env python3
"""One-time builder: ForeverDB addon Lua -> offline JSON for ah-upgrades.

Reads local ForeverDB files (default /tmp/fdb from the addon-data download). Item stats come from
ForeverDB Gear.lua (preferred). Runtime tools never call the network.

Optional --fetch-wowhead is a narrow escape hatch only: Horde-reachable dungeon boss loot and quest
choice rewards for character levels ~30-50, hard-capped (default 300), rate-limited. Prefer not to
use it; missing ForeverDB stats (e.g. unconfirmed caster spell power) are reported as data gaps.

Derived data is GPL-3.0 with ForeverDB.net's LICENSE.txt section 7(b) attribution.

Explicit quest factions that the addon Lua leaves empty (side='') live in
tools/ah-upgrades-data/quest-explicit-factions.json. Each row cites a ForeverDB
HTML quest page URL and the lead sentence that names Alliance or Horde. The
addon export never carries those page-only sides; do not bulk-scrape pages into
this file. Add a handful of rows only when a ForeverDB page states the faction
explicitly. ah-upgrades prefers that file over zones.json zone derivation.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tools" / "ah-upgrades-data"
UA = "wow-config-ah-upgrades/1.0 (one-time Forever cache build; https://github.com/rymiwe/wow-config)"
FETCH_DATE = date.today().isoformat()

# Forever / Questie class masks (from Forever starter quests in QuestForever.lua).
CLASS_BITS = {
    "WARRIOR": 1, "PALADIN": 2, "HUNTER": 4, "ROGUE": 8, "PRIEST": 16,
    "SHAMAN": 64, "MAGE": 128, "WARLOCK": 256, "DRUID": 1024,
}
# Classic race bits (+ Forever skyborne 256/512 noted in QuestQuestie.lua).
RACE_BITS = {
    "HUMAN": 1, "ORC": 2, "DWARF": 4, "NIGHTELF": 8, "UNDEAD": 16, "SCOURGE": 16,
    "TAUREN": 32, "GNOME": 64, "TROLL": 128,
}

# ForeverDB Gear.lua stat ids -> ah-upgrades score keys / tooltip markers.
GEAR_STAT = {
    3: ("AGILITY", "3"), 4: ("STRENGTH", "4"), 5: ("INTELLECT", "5"),
    6: ("SPIRIT", "6"), 7: ("STAMINA", "7"),
}

CREDIT = {
    "_credit": "Data from ForeverDB.net (https://foreverdb.net)",
    "_license": "GPL-3.0 with ForeverDB LICENSE.txt section 7(b) attribution",
    "_license_files": [
        "FOREVERDB-LICENSE.txt",
        "FOREVERDB-NOTICE.txt",
        "FOREVERDB-COPYING.txt",
    ],
}


def parse_lua_string_table(text: str, start_marker: str, end_marker: str | None = None) -> dict[int, str]:
    i = text.find(start_marker)
    if i < 0:
        raise SystemExit(f"missing {start_marker}")
    chunk = text[i:]
    if end_marker:
        j = chunk.find(end_marker)
        if j > 0:
            chunk = chunk[:j]
    return {int(k): v for k, v in re.findall(r'\[(\d+)\]="((?:[^"\\]|\\.)*)"', chunk)}


def load_zones(path: Path) -> dict[int, dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    out = {}
    for k, v in parse_lua_string_table(text, "ns.zoneData").items():
        parts = v.split("|")
        out[k] = {
            "side": parts[1] if len(parts) > 1 else "",
            "dungeons": parts[8] if len(parts) > 8 else "",
        }
    return out


def build_named_zones(fdb: Path, zones_by_uimap: dict[int, dict]) -> dict:
    """Zone display name -> side from Atlas.lua zones[], cross-checked with Zones.lua."""
    atlas = fdb / "zip" / "ForeverDB" / "Data" / "Atlas.lua"
    if not atlas.exists():
        atlas = fdb / "Atlas.lua"
    text = atlas.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"zones=\{\{(.*?)\}\}", text, re.S)
    if not m:
        raise SystemExit(f"missing Atlas.lua zones[] in {atlas}")
    blob = "{" + m.group(1) + "}"
    named = {}
    for mm in re.finditer(
        r'\{(\d+),"([^"]+)",[^,]*,[^,]*,[^,]*,[^,]*,"([A-Z])"',
        blob,
    ):
        uid, name, side = int(mm.group(1)), mm.group(2), mm.group(3)
        zs = (zones_by_uimap.get(uid) or {}).get("side") or ""
        if zs and zs != side:
            raise SystemExit(f"Atlas/Zones side mismatch uiMap={uid} {name}: {side} vs {zs}")
        named[name] = side
    return {
        **CREDIT,
        "_fetch_date": FETCH_DATE,
        "_source_atlas": str(atlas),
        "_source_zones_url": "https://foreverdb.net/downloads/addon-data/Zones.lua",
        "_source_note": (
            "Zones.lua maps uiMap->side (field 2) with no names. Names come from "
            "Atlas.lua zones[]. Contested (C) and both/neutral (B) do not resolve quest faction."
        ),
        "_row_count": len(named),
        "zones": dict(sorted(named.items())),
    }


def load_search_names(path: Path) -> dict[int, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_lua_string_table(text, "ns.searchItemNames")


def load_gear(path: Path) -> dict[int, dict]:
    """Gear.lua: inv;class;subclass;ilvl;stats;?;? with stats as id:value pairs."""
    text = path.read_text(encoding="utf-8", errors="replace")
    i = text.find("ns.gear")
    out = {}
    for k, v in re.findall(r'\[(\d+)\]="([^"]*)"', text[i:]):
        parts = v.split(";")
        if len(parts) < 5:
            continue
        stats = {}
        if parts[4]:
            for pair in parts[4].split(","):
                if ":" not in pair:
                    continue
                sid, sval = pair.split(":", 1)
                try:
                    stats[int(sid)] = int(sval)
                except ValueError:
                    continue
        try:
            out[int(k)] = {
                "InventoryType": int(parts[0] or 0),
                "ClassID": int(parts[1] or 0),
                "SubclassID": int(parts[2] or 0),
                "item_level": int(parts[3] or 0) if parts[3] else 0,
                "gear_stats": stats,
            }
        except ValueError:
            continue
    return out


def synth_tooltip(name: str, quality: int, gear: dict, required_level: int = 0) -> str:
    """Minimal Wowhead-like tooltip HTML that parse_tooltip() understands."""
    q = max(0, min(quality, 5))
    parts = [f'<b class="q{q}">{name}</b>']
    if required_level:
        parts.append(f"Requires Level <!--rlvl-->{required_level}<br>")
    for sid, val in sorted(gear.get("gear_stats", {}).items()):
        if sid in GEAR_STAT:
            key, marker = GEAR_STAT[sid]
            label = key.title().replace("_", " ")
            parts.append(f"<span><!--stat{marker}-->+{val} {label}</span>")
        elif sid == 41:
            parts.append(
                "Equip: Increases damage and healing done by magical spells and effects by up to "
                f"<span><!--rtg41-->{val}</span>."
            )
        elif sid == 42:
            parts.append(
                f"Equip: Increases damage done by magical spells and effects by up to {val}."
            )
        elif sid == 43:
            parts.append(f"Equip: Restores +{val} mana per 5 sec.")
        elif sid == 45:
            parts.append(
                "Equip: Increases damage and healing done by magical spells and effects by up to "
                f"<span><!--rtg41-->{val}</span>."
            )
    return "<table><tr><td>" + "".join(parts) + "</td></tr></table>"


def parse_loot_blob(blob: str) -> list[dict]:
    """item:pct:src[:h[:kills[:seen]]] -> rows. pct 0 = unknown (kept, flagged)."""
    rows = []
    for part in blob.split(";"):
        if not part:
            continue
        bits = part.split(":")
        if not bits[0].isdigit():
            continue
        iid = int(bits[0])
        try:
            pct = float(bits[1]) if len(bits) > 1 and bits[1] != "" else None
        except ValueError:
            pct = None
        src = bits[2] if len(bits) > 2 else ""
        kills = None
        if len(bits) > 4 and bits[4].isdigit():
            kills = int(bits[4])
        rows.append({
            "item_id": iid,
            "drop_pct": pct,
            "drop_source": src,  # f = Forever seen, c = Classic (labeled)
            "kills": kills,
            "drop_unknown": pct is None or pct == 0,
        })
    return rows


def build_dungeons(fdb: Path, zones: dict) -> dict:
    text = (fdb / "Loot.lua").read_text(encoding="utf-8", errors="replace")
    dungeons = []
    for m in re.finditer(
        r'\{ id = (\d+), name = "([^"]+)", kind = "(\w+)", lv = "([^"]+)", zone = (\d+)([^\{]*)'
        r"bosses = \{(.*?)\n      \},",
        text,
        re.S,
    ):
        did, name, kind, lv, zone_s, flags, bosses = m.groups()
        if kind != "dungeon":
            continue
        zone = int(zone_s)
        side = zones.get(zone, {}).get("side", "")
        if "-" in lv:
            lo, hi = (int(x) for x in lv.split("-", 1))
        else:
            lo = hi = int(lv)
        boss_rows = []
        for bm in re.finditer(
            r'\{ npc = (\d+), name = "([^"]+)", loot = "([^"]*)" \}', bosses
        ):
            boss_rows.append({
                "npc": int(bm.group(1)),
                "name": bm.group(2),
                "loot": parse_loot_blob(bm.group(3)),
            })
        trash = []
        tm = re.search(r'trash = "([^"]*)"', flags + bosses)
        if tm:
            trash = parse_loot_blob(tm.group(1))
        dungeons.append({
            "id": int(did),
            "name": name,
            "level_min": lo,
            "level_max": hi,
            "zone_id": zone,
            "zone_side": side,  # A / H / C from ForeverDB Zones.lua
            "horde_reachable": side in ("H", "C"),
            "forever_flag": "forever = true" in flags,
            "bosses": boss_rows,
            "trash": trash,
        })
    return {
        **CREDIT,
        "_source_url": "https://foreverdb.net/downloads/addon-data/Loot.lua",
        "_source_zones_url": "https://foreverdb.net/downloads/addon-data/Zones.lua",
        "_fetch_date": FETCH_DATE,
        "_row_count": len(dungeons),
        "dungeons": dungeons,
    }


def chain_length(qid: int, prereqs: dict[int, list[int]], seen=None) -> int:
    if seen is None:
        seen = set()
    if qid in seen:
        return 0
    seen.add(qid)
    prev = prereqs.get(qid, [])
    if not prev:
        return 1
    return 1 + max(chain_length(p, prereqs, seen) for p in prev)


def build_quests(fdb: Path) -> dict:
    qg = (fdb / "QuestGuide.lua").read_text(encoding="utf-8", errors="replace")
    qf = (fdb / "QuestForever.lua").read_text(encoding="utf-8", errors="replace")
    qq = (fdb / "QuestQuestie.lua").read_text(encoding="utf-8", errors="replace")
    guide = parse_lua_string_table(qg, "ns.qgQuests", "ns.qgItems")
    titles = parse_lua_string_table(qg, "ns.qgTitles") if "ns.qgTitles" in qg else {}
    forever = parse_lua_string_table(qf, "ns.qfQuests", "ns.qfInfer")
    questie = parse_lua_string_table(qq, "ns.qqQuests", "ns.qqNpc")
    strings = []
    sm = re.search(r"ns\.qgS\s*=\s*\{(.*?)\n\}", qg, re.S)
    if sm:
        strings = re.findall(r'"((?:[^"\\]|\\.)*)"', sm.group(1))

    def zone_name(idx: str) -> str:
        if not idx or not idx.isdigit():
            return ""
        i = int(idx)  # Lua 1-based index into ns.qgS
        return strings[i - 1] if 1 <= i <= len(strings) else ""

    prereqs: dict[int, list[int]] = {}
    quests = []
    # Prefer Forever ids; include QuestGuide reward rows even if Forever string missing.
    ids = sorted(set(guide) | set(forever) | set(questie))
    for qid in ids:
        gparts = guide.get(qid, "").split("|") if qid in guide else []
        fparts = forever.get(qid, "").split("|") if qid in forever else []
        qparts = questie.get(qid, "").split("|") if qid in questie else []

        title = (fparts[0] if fparts else "") or (qparts[0] if qparts else "") or titles.get(qid, "")
        try:
            level = int(fparts[1]) if fparts and fparts[1] else (int(qparts[1]) if qparts and qparts[1] else 0)
        except ValueError:
            level = 0
        try:
            min_level = int(fparts[2]) if fparts and fparts[2] else (int(qparts[2]) if qparts and qparts[2] else 0)
        except ValueError:
            min_level = 0

        side = ""
        if fparts and len(fparts) > 10 and fparts[10] in ("a", "h"):
            side = fparts[10]
        elif qparts and len(qparts) > 10 and qparts[10] in ("a", "h"):
            side = qparts[10]

        races_mask = None
        if qparts and len(qparts) > 3 and qparts[3].isdigit():
            races_mask = int(qparts[3])
        classes_mask = None
        if fparts and len(fparts) > 12 and fparts[12].isdigit():
            classes_mask = int(fparts[12])
        elif qparts and len(qparts) > 8 and qparts[8].isdigit():
            classes_mask = int(qparts[8])

        def item_list(field: str) -> list[int]:
            out = []
            for tok in field.split():
                iid = tok.split(":")[0]
                if iid.isdigit():
                    out.append(int(iid))
            return out

        given = item_list(gparts[7]) if len(gparts) > 7 else []
        choice = item_list(gparts[8]) if len(gparts) > 8 else []
        reward_src = gparts[9] if len(gparts) > 9 else ""
        group = gparts[15] if len(gparts) > 15 and gparts[15] else ""
        zone = zone_name(gparts[0]) if gparts else ""

        prev = []
        # Forever qfQuests: prereq id(s) at field 8; 0 means none.
        if fparts and len(fparts) > 8 and fparts[8] and fparts[8] != "0":
            for tok in re.split(r"[, ]+", fparts[8]):
                if tok.isdigit() and int(tok) > 0:
                    prev.append(int(tok))
        if gparts and len(gparts) > 11 and gparts[11]:
            for tok in re.split(r"[, ]+", gparts[11].replace("f", "")):
                if tok.isdigit():
                    prev.append(int(tok))
        prev = sorted(set(prev))
        if prev:
            prereqs[qid] = prev

        if not (given or choice or title):
            continue
        quests.append({
            "id": qid,
            "title": title,
            "level": level,
            "min_level": min_level,
            "side": side,
            "races_mask": races_mask,
            "classes_mask": classes_mask,
            "zone": zone,
            "group_size": int(group) if group.isdigit() else None,
            "elite_or_group": bool(group and group != "0"),
            "prereqs": prev,
            "rewards_given": given,
            "rewards_choice": choice,
            "reward_source": reward_src,  # f Forever / c Classic (labeled)
            "forever_new": bool(fparts and len(fparts) > 7 and fparts[7] == "1"),
        })

    for q in quests:
        q["chain_length"] = chain_length(q["id"], prereqs)

    return {
        **CREDIT,
        "_source_url": "https://foreverdb.net/downloads/addon-data/QuestGuide.lua",
        "_source_forever_url": "https://foreverdb.net/downloads/addon-data/QuestForever.lua",
        "_source_questie_url": "https://foreverdb.net/downloads/addon-data/QuestQuestie.lua",
        "_questie_note": "QuestieDB (GPL-3.0) via ForeverDB; races/classes masks when Forever omits them",
        "_fetch_date": FETCH_DATE,
        "_row_count": len(quests),
        "class_bits": CLASS_BITS,
        "race_bits": RACE_BITS,
        "quests": quests,
    }


def build_items_from_gear(gear: dict, names: dict, item_ids: set[int]) -> dict:
    items = {}
    for iid in sorted(item_ids):
        g = gear.get(iid)
        if not g:
            continue
        name = names.get(iid, f"item {iid}")
        # quality unknown from Gear.lua alone
        tip = synth_tooltip(name, 2, g, required_level=0)
        items[str(iid)] = {
            "name": name,
            "quality": 2,
            "tooltip": tip,
            "ClassID": g["ClassID"],
            "SubclassID": g["SubclassID"],
            "InventoryType": g["InventoryType"],
            "stats_source": "foreverdb-gear",
            "gear_stats_raw": {str(k): v for k, v in g["gear_stats"].items()},
        }
    return {
        **CREDIT,
        "_source_url": "https://foreverdb.net/downloads/addon-data/Gear.lua",
        "_source_names_url": "https://foreverdb.net/downloads/addon-data/SearchNames.lua",
        "_fetch_date": FETCH_DATE,
        "_row_count": len(items),
        "_note": (
            "Stats synthesized from ForeverDB Gear.lua. Some Forever-only spell effects are missing "
            "there (e.g. item 279886 +48 spell power on Wowhead Forever); prefer items/*.json overlays."
        ),
        "items": items,
    }


def wowhead_xml(item_id: int) -> dict | None:
    url = f"https://www.wowhead.com/forever/item={item_id}&xml"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8", "replace")
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        return None
    if "<error>" in body or "<item " not in body:
        return None
    def cdata(tag: str) -> str:
        m = re.search(rf"<{tag}><!\[CDATA\[(.*?)\]\]></{tag}>", body, re.S)
        return m.group(1) if m else ""
    name = cdata("name")
    tip = cdata("htmlTooltip")
    qm = re.search(r'<quality id="(\d+)">', body)
    cm = re.search(r'<class id="(\d+)">', body)
    sm = re.search(r'<subclass id="(\d+)">', body)
    im = re.search(r'<inventorySlot id="(\d+)">', body)
    if not tip:
        return None
    return {
        "name": name,
        "quality": int(qm.group(1)) if qm else 0,
        "tooltip": tip,
        "ClassID": int(cm.group(1)) if cm else 0,
        "SubclassID": int(sm.group(1)) if sm else 0,
        "InventoryType": int(im.group(1)) if im else 0,
        "icon": "",
        "spells": [],
        "_source_url": url,
        "_fetch_date": FETCH_DATE,
        "stats_source": "wowhead-forever-xml",
    }


def collect_needed_ids(dungeons: dict, quests: dict, gear: dict, extra: set[int]) -> set[int]:
    ids = set(extra)
    for d in dungeons["dungeons"]:
        if not d["horde_reachable"]:
            continue
        for b in d["bosses"]:
            for row in b["loot"]:
                ids.add(row["item_id"])
        for row in d["trash"]:
            ids.add(row["item_id"])
    for q in quests["quests"]:
        ids.update(q["rewards_choice"])
        ids.update(q["rewards_given"])
    return {i for i in ids if i in gear}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fdb", type=Path, default=Path("/tmp/fdb"))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--fetch-wowhead", action="store_true",
                    help="narrow escape hatch: Wowhead Forever XML for level 30-50 Horde loot/rewards only")
    ap.add_argument("--sleep", type=float, default=0.5, help="seconds between Wowhead requests")
    ap.add_argument("--limit", type=int, default=300,
                    help="hard cap on Wowhead fetches (default 300; never bulk-scrape)")
    ap.add_argument("--extra-item", type=int, action="append", default=[],
                    help="always include this item id in items-gear.json (repeatable)")
    args = ap.parse_args()
    fdb = args.fdb
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "items").mkdir(exist_ok=True)

    zones = load_zones(fdb / "Zones.lua")
    names = load_search_names(fdb / "zip" / "ForeverDB" / "Data" / "SearchNames.lua")
    if not names:
        names = load_search_names(fdb / "SearchNames.lua") if (fdb / "SearchNames.lua").exists() else {}
    gear = load_gear(fdb / "Gear.lua")

    dungeons = build_dungeons(fdb, zones)
    quests = build_quests(fdb)
    named_zones = build_named_zones(fdb, zones)
    needed = collect_needed_ids(dungeons, quests, gear, set(args.extra_item))
    needed |= {i for i in args.extra_item if i in gear}
    # Only loot/reward (plus --extra-item) gear rows: keeps the committed cache small.
    items_doc = build_items_from_gear(gear, names, needed)

    (out / "dungeons.json").write_text(json.dumps(dungeons, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "quests.json").write_text(json.dumps(quests, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "zones.json").write_text(json.dumps(named_zones, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "items-gear.json").write_text(json.dumps(items_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    explicit_path = out / "quest-explicit-factions.json"
    explicit_count = 0
    if explicit_path.exists():
        explicit_doc = json.loads(explicit_path.read_text(encoding="utf-8"))
        explicit_count = len(explicit_doc.get("quests") or {})
        print(
            f"kept {explicit_path.name} ({explicit_count} hand-curated ForeverDB page "
            "factions; not rebuilt from addon Lua)"
        )
    else:
        print(
            f"note: {explicit_path.name} missing; addon side fields alone drive faction "
            "(zone derivation still applies at runtime)"
        )

    meta = {
        **CREDIT,
        "_fetch_date": FETCH_DATE,
        "foreverdb_build": "1.60.1.71309",
        "foreverdb_data_version": json.loads((fdb / "manifest.json").read_text()).get("data", {}).get("version"),
        "dungeon_count": dungeons["_row_count"],
        "quest_count": quests["_row_count"],
        "zone_count": named_zones["_row_count"],
        "items_gear_count": items_doc["_row_count"],
        "needed_loot_reward_gear_ids": len(needed),
        "explicit_quest_faction_count": explicit_count,
        "explicit_quest_factions_file": "quest-explicit-factions.json",
        "class_bits": CLASS_BITS,
        "race_bits": RACE_BITS,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote dungeons={dungeons['_row_count']} quests={quests['_row_count']} "
          f"zones={named_zones['_row_count']} items-gear={items_doc['_row_count']} needed={len(needed)}")

    if not args.fetch_wowhead:
        print("skipping Wowhead (Gear.lua is the item-stat source); pass --fetch-wowhead only for a capped gap fill")
        return 0

    # Narrow set: Horde-reachable dungeons whose level band overlaps 30-50, boss loot only;
    # plus quest choice rewards with quest level in 30-50.
    narrow: set[int] = set()
    for d in dungeons["dungeons"]:
        if not d.get("horde_reachable"):
            continue
        if d["level_max"] < 30 or d["level_min"] > 50:
            continue
        for b in d["bosses"]:
            for row in b["loot"]:
                narrow.add(row["item_id"])
    for q in quests["quests"]:
        lv = q.get("level") or 0
        if 30 <= lv <= 50 and (not q.get("side") or q.get("side") == "h"):
            narrow.update(q.get("rewards_choice") or [])
    todo = sorted(i for i in narrow if i in gear)
    cap = max(1, min(args.limit, 300))
    if len(todo) > cap:
        print(f"wowhead candidates {len(todo)} capped to {cap}")
        todo = todo[:cap]
    print(f"wowhead targeted fetch count={len(todo)} (Gear.lua remains primary)")
    ok = fail = 0
    for i, iid in enumerate(todo, 1):
        dest = out / "items" / f"{iid}.json"
        if dest.exists():
            ok += 1
            continue
        rec = wowhead_xml(iid)
        if rec is None:
            fail += 1
            print(f"[{i}/{len(todo)}] FAIL {iid}")
        else:
            dest.write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            ok += 1
            print(f"[{i}/{len(todo)}] ok {iid} {rec['name']}")
        time.sleep(args.sleep)
    print(f"wowhead overlays fetched_ok={ok} fail={fail} requested={len(todo)}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
