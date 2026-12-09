#!/usr/bin/env python3
"""Fix-round-6: two-hand via Item.csv when gear cache misses; excluded quest sections.

Synthetic fixtures only. Expected to FAIL on 4550aa7 and PASS after the fix.
Does not commit Ryan character data. Real Ret GearSnap was unreachable from this host.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "ah-upgrades"

# Cole's real MH id; present in Item.csv, absent from items-gear.json on box.
WORN_2H_ID = 287005
WORN_2H_NAME = "Sword of Dismemberment"


def load_ah():
    return SourceFileLoader("ah_upgrades_tool", str(TOOL)).load_module()


def tooltip(name: str, stats: dict, req: int = 1, extra: str = "") -> dict:
    parts = [f'<b class="q2">{name}</b>', f"Requires Level <!--rlvl-->{req}<br>"]
    if "str" in stats:
        parts.append(f"<span><!--stat4-->+{stats['str']} Strength</span>")
    if "agi" in stats:
        parts.append(f"<span><!--stat3-->+{stats['agi']} Agility</span>")
    if "int" in stats:
        parts.append(f"<span><!--stat5-->+{stats['int']} Intellect</span>")
    if "sta" in stats:
        parts.append(f"<span><!--stat7-->+{stats['sta']} Stamina</span>")
    if "dps" in stats:
        parts.append(f"<!--dps-->({stats['dps']} damage per second)")
    if "armor" in stats:
        parts.append(f"<!--amr-->{stats['armor']}")
    if extra:
        parts.append(extra)
    return {
        "name": name,
        "quality": 2,
        "tooltip": "<table><tr><td>" + "".join(parts) + "</td></tr></table>",
        "ClassID": stats.get("cid", 4),
        "SubclassID": stats.get("sub", 4),
        "InventoryType": stats.get("inv", 1),
    }


def lua_value(v, indent=0):
    pad = "\t" * indent
    if isinstance(v, dict):
        rows = []
        for k in sorted(v, key=lambda x: (isinstance(x, str), x)):
            key = f"[{k}]" if isinstance(k, int) else f'["{k}"]'
            rows.append(f"{pad}\t{key} = {lua_value(v[k], indent + 1)},")
        return "{\n" + "\n".join(rows) + f"\n{pad}}}"
    if isinstance(v, list):
        return "{" + ", ".join(lua_value(x) for x in v) + "}"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(v)


def link(item_id: int, name: str = "Item") -> str:
    return f"|cff1eff00|Hitem:{item_id}::::::::41:1486:::|h[{name}]|h|r"


def fail(msg: str) -> None:
    raise AssertionError(msg)


def section_after(text: str, heading: str) -> str:
    i = text.find(heading)
    if i < 0:
        return ""
    return text[i:]


def quest_section(text: str, profile: str, heading: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
    if not chunk:
        return ""
    next_profile = chunk.find("## Quests (", len(f"## Quests ({profile}):"))
    if next_profile > 0:
        chunk = chunk[:next_profile]
    block = section_after(chunk, heading)
    if not block:
        return ""
    stop = -1
    for marker in (
        "## excluded (two-hand)",
        "## excluded (armor type)",
        "## already have",
        "## prereqs incomplete",
        "## eligibility unknown",
        "## ineligible (faction)",
        "Gaps:",
        "===== ",
    ):
        if marker == heading or heading.startswith(marker.rstrip()):
            # Find the *next* occurrence of any sibling section.
            i = block.find(marker, len(heading))
        else:
            i = block.find(marker)
        if i >= 0 and (stop < 0 or i < stop):
            stop = i
    return block if stop < 0 else block[:stop]


def ranked_quest_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
    if not chunk:
        return ""
    stop = -1
    for marker in (
        "## excluded (two-hand)",
        "## excluded (armor type)",
        "## ineligible (faction)",
        "## eligibility unknown",
        "## already have",
        "## prereqs incomplete",
        "===== ",
    ):
        i = chunk.find(marker)
        if i >= 0 and (stop < 0 or i < stop):
            stop = i
    return chunk if stop < 0 else chunk[:stop]


def already_quest_block(text: str, profile: str) -> str:
    return quest_section(text, profile, "## already have / completed (not ranked)")


def excluded_twohand_block(text: str, profile: str) -> str:
    return quest_section(text, profile, "## excluded (two-hand) (not ranked)")


def excluded_armor_block(text: str, profile: str) -> str:
    return quest_section(text, profile, "## excluded (armor type) (not ranked)")


def ranked_dungeon_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Dungeons ({profile}):")
    if not chunk:
        return ""
    stop = -1
    for marker in ("## Soon", "## Gaps", "===== ", f"## Dungeons ("):
        if marker == f"## Dungeons ({profile}):":
            continue
        i = chunk.find(marker, 1)
        if i >= 0 and (stop < 0 or i < stop):
            stop = i
    return chunk if stop < 0 else chunk[:stop]


def ret_weights() -> dict:
    return {
        "profile": "zygor-ret",
        "source": "synthetic fix6",
        "confidence": "measured",
        "white_weight": 0,
        "itemtypes": {
            "CLOTH": -40,
            "LEATHER": -40,
            "MAIL": -40,
            "PLATE": 40,
            "SHIELD": 1,
        },
        "stats": {
            "STRENGTH": 1.0,
            "AGILITY": 0.64,
            "DAMAGE_PER_SECOND": 5.4,
            "ATTACK_POWER": 0.41,
            "HIT": 0.84,
            "CRIT": 0.66,
            "CRIT_SPELL": 0.66,
            "SPELL_DAMAGE_DONE": 0.33,
            "STAMINA": 0.5,
            "SPELL_HEALING_DONE": 0.0,
        },
    }


def write_item_csv(path: Path, rows: list[tuple[int, int, int, int]]) -> None:
    lines = ["ID,ClassID,SubclassID,InventoryType"]
    for iid, cid, sub, inv in rows:
        lines.append(f"{iid},{cid},{sub},{inv}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def b32(n: int) -> str:
    digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, 32)
        out.append(digits[r])
    return "".join(reversed(out))


def make_world(td: Path, *, level=41):
    """Worn 2H only in Item.csv (not gear cache). Shields/leather bait for Ret."""
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    # Gear-cache catalog: everything EXCEPT the worn two-hander (Cole's miss).
    catalog = {
        950001: tooltip("Worn Plate Helm", {"str": 2, "cid": 4, "sub": 4, "inv": 1}),
        # Off-hand / shield bait (must leave every Ret ranked view under 2H rule)
        960010: tooltip(
            "Savage Boars Guard", {"str": 40, "cid": 4, "sub": 6, "inv": 14}, req=30
        ),
        960011: tooltip(
            "Aegis of the Scarlet Commander",
            {"str": 38, "cid": 4, "sub": 6, "inv": 14},
            req=30,
        ),
        960012: tooltip(
            "Combat Shield", {"str": 36, "cid": 4, "sub": 6, "inv": 14}, req=30
        ),
        960013: tooltip(
            "Vile Protector", {"str": 34, "cid": 4, "sub": 6, "inv": 14}, req=30
        ),
        960014: tooltip(
            "Ogre Bone", {"str": 33, "cid": 4, "sub": 6, "inv": 14}, req=30
        ),
        960015: tooltip(
            "Thornwoven Shield", {"str": 35, "cid": 4, "sub": 6, "inv": 14}, req=30
        ),
        # Leather (armor rule) + plate that should still rank
        960020: tooltip(
            "Grimtotem Naturalists Tunic",
            {"str": 50, "agi": 20, "cid": 4, "sub": 2, "inv": 5},
            req=30,
        ),
        960030: tooltip(
            "Plate Chest Upgrade", {"str": 12, "cid": 4, "sub": 4, "inv": 5}, req=30
        ),
        # One-hand MH in cache for the negative control (optional AH item)
        950017: tooltip(
            "Worn Onehand", {"str": 1, "dps": 15.0, "cid": 2, "sub": 7, "inv": 21}
        ),
    }
    for iid, rec in catalog.items():
        (items / f"{iid}.json").write_text(json.dumps(rec), encoding="utf-8")
    gear_items = {
        str(iid): {
            "name": rec["name"],
            "quality": 2,
            "tooltip": rec["tooltip"],
            "ClassID": rec["ClassID"],
            "SubclassID": rec["SubclassID"],
            "InventoryType": rec["InventoryType"],
            "stats_source": "synthetic",
            "gear_stats_raw": {},
        }
        for iid, rec in catalog.items()
    }
    (forever / "items-gear.json").write_text(
        json.dumps({"_credit": "synthetic", "items": gear_items}), encoding="utf-8"
    )
    # Worn 2H meta lives only here (and in AH items-cache for AH view stats).
    csv_rows = [
        (WORN_2H_ID, 2, 8, 17),  # InventoryType 17 = two-hand
        (950001, 4, 4, 1),
        (950017, 2, 7, 21),
        (960010, 4, 6, 14),
        (960011, 4, 6, 14),
        (960012, 4, 6, 14),
        (960013, 4, 6, 14),
        (960014, 4, 6, 14),
        (960015, 4, 6, 14),
        (960020, 4, 2, 5),
        (960030, 4, 4, 5),
    ]
    write_item_csv(td / "Item.csv", csv_rows)

    # AH cache: include worn 2H tooltip so AH baseline can score it; gear store still misses it.
    cache = td / "cache"
    cache.mkdir()
    worn_2h = tooltip(
        WORN_2H_NAME, {"str": 1, "dps": 20.0, "cid": 2, "sub": 8, "inv": 17}, req=30
    )
    (cache / f"{WORN_2H_ID}.json").write_text(json.dumps(worn_2h), encoding="utf-8")
    for iid, rec in catalog.items():
        (cache / f"{iid}.json").write_text(json.dumps(rec), encoding="utf-8")

    # Tiny TSM dump so --rank slot / combined AH half can run.
    snap = 1700000000
    ah_ids = [960010, 960011, 960012, 960013, 960014, 960015, 960030]
    rows = [f"{{{iid},{b32(2000)},{b32(3)},{b32(2000)}}}" for iid in ah_ids]
    (td / "AppData.lua").write_text(
        'select(2, ...).LoadData("AUCTIONDB_NON_COMMODITY_DATA","Normal-Horde",[[return {downloadTime='
        f"{snap},fields={{\"itemString\",\"minBuyout\",\"numAuctions\",\"marketValueRecent\"}},"
        f"data={{{','.join(rows)}}}}}]])\n",
        encoding="utf-8",
    )

    (forever / "zones.json").write_text(
        json.dumps({"_credit": "synthetic", "zones": {"The Barrens": "H"}}),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "dungeons": [
                    {
                        "id": 189,
                        "name": "Scarlet Monastery",
                        "level_min": 36,
                        "level_max": 45,
                        "horde_reachable": True,
                        "bosses": [
                            {
                                "name": "Herod",
                                "loot": [
                                    {
                                        "item_id": 960011,
                                        "drop_pct": 20,
                                        "drop_source": "f",
                                    },
                                    {
                                        "item_id": 960030,
                                        "drop_pct": 15,
                                        "drop_source": "f",
                                    },
                                    {
                                        "item_id": 960012,
                                        "drop_pct": 10,
                                        "drop_source": "f",
                                    },
                                ],
                            }
                        ],
                    },
                    {
                        "id": 1296,
                        "name": "Razorfen Downs",
                        "level_min": 37,
                        "level_max": 46,
                        "horde_reachable": True,
                        "bosses": [
                            {
                                "name": "Glutton",
                                "loot": [
                                    {
                                        "item_id": 960010,
                                        "drop_pct": 25,
                                        "drop_source": "f",
                                    },
                                    {
                                        "item_id": 960013,
                                        "drop_pct": 12,
                                        "drop_source": "f",
                                    },
                                    {
                                        "item_id": 960014,
                                        "drop_pct": 11,
                                        "drop_source": "f",
                                    },
                                ],
                            }
                        ],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    quests = [
        {
            "id": 97003,
            "title": "Thornwoven Only",
            "level": 40,
            "min_level": 1,
            "side": "h",
            "races_mask": None,
            "classes_mask": None,
            "zone": "The Barrens",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": [],
            "rewards_given": [],
            "rewards_choice": [960015],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
        {
            "id": 1049,
            "title": "Vile Protector Quest",
            "level": 40,
            "min_level": 1,
            "side": "h",
            "races_mask": None,
            "classes_mask": None,
            "zone": "The Barrens",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": [],
            "rewards_given": [],
            "rewards_choice": [960013],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
        {
            "id": 97386,
            "title": "Ogre Bone Quest",
            "level": 40,
            "min_level": 1,
            "side": "h",
            "races_mask": None,
            "classes_mask": None,
            "zone": "The Barrens",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": [],
            "rewards_given": [],
            "rewards_choice": [960014],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
        {
            "id": 92878,
            "title": "Grimtotem Tunic Quest",
            "level": 40,
            "min_level": 1,
            "side": "h",
            "races_mask": None,
            "classes_mask": None,
            "zone": "The Barrens",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": [],
            "rewards_given": [],
            "rewards_choice": [960020],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
        {
            "id": 98001,
            "title": "Plate Chest Quest",
            "level": 40,
            "min_level": 1,
            "side": "h",
            "races_mask": None,
            "classes_mask": None,
            "zone": "The Barrens",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": [],
            "rewards_given": [],
            "rewards_choice": [960030],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
    ]
    (forever / "quests.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "class_bits": {"PALADIN": 2},
                "race_bits": {"SCOURGE": 16, "HUMAN": 1},
                "quests": quests,
            }
        ),
        encoding="utf-8",
    )
    weights = td / "weights"
    weights.mkdir()
    (weights / "zygor-ret.json").write_text(json.dumps(ret_weights()), encoding="utf-8")

    slots = {s: False for s in range(1, 20)}
    slots[1] = link(950001, "Worn Plate Helm")
    slots[5] = False
    slots[7] = False
    slots[15] = False
    slots[16] = link(WORN_2H_ID, WORN_2H_NAME)
    slots[17] = False
    rec = {
        "level": level,
        "class": "PALADIN",
        "race": "Scourge",
        "faction": "Horde",
        "time": 1796691897,
        "slots": slots,
        "completedQuests": [],
    }
    (td / "GearSnap.lua").write_text(
        "GearSnapDB = " + lua_value({"Testchar - Testrealm": rec}) + "\n",
        encoding="utf-8",
    )
    return forever, weights, snap


def run_tool(td, forever, weights, rank, *extra, snap=1700000000):
    cmd = [
        sys.executable,
        str(TOOL),
        "--rank",
        rank,
        "--gearsnap",
        str(td / "GearSnap.lua"),
        "--character",
        "Testchar",
        "--forever-data",
        str(forever),
        "--weights",
        str(weights / "zygor-ret.json"),
        "--class",
        "PALADIN",
        "--item-csv",
        str(td / "Item.csv"),
    ]
    if rank in ("slot", "gpg", "combined"):
        cmd += [
            "--prices",
            str(td / "AppData.lua"),
            "--items-cache",
            str(td / "cache"),
            "--now",
            str(snap + 3600),
        ]
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


SHIELD_NAMES = (
    "Savage Boars Guard",
    "Aegis of the Scarlet Commander",
    "Combat Shield",
    "Vile Protector",
    "Ogre Bone",
    "Thornwoven Shield",
)


def assert_twohand_note(blob: str, where: str) -> None:
    low = blob.lower()
    if "two-hand" not in low and "twohand" not in low:
        fail(f"{where}: two-hander note missing:\n{blob[:2000]}")
    if str(WORN_2H_ID) not in blob and WORN_2H_NAME not in blob:
        fail(
            f"{where}: two-hander note must name worn MH "
            f"{WORN_2H_NAME!r} or id {WORN_2H_ID}:\n{blob[:2000]}"
        )


def assert_no_shields(blob: str, where: str) -> None:
    for name in SHIELD_NAMES:
        if name in blob:
            fail(f"{where}: shield {name!r} must not appear:\n{blob}")


def test_shared_meta_helper_exists() -> None:
    ah = load_ah()
    if not hasattr(ah, "item_meta"):
        fail("tools/ah-upgrades must expose shared item_meta helper for all views")
    # Callable lookup then mapping fallback (gear miss -> Item.csv).
    def miss(_iid):
        return None

    csv_map = {WORN_2H_ID: (2, 8, 17)}
    got = ah.item_meta(WORN_2H_ID, miss, csv_map)
    if got != (2, 8, 17):
        fail(f"item_meta must fall back to Item.csv mapping, got {got}")
    if ah.item_meta(WORN_2H_ID, lambda i: (2, 8, 17), csv_map) != (2, 8, 17):
        fail("item_meta must prefer the first hit")
    if ah.item_meta(None, csv_map) is not None:
        fail("item_meta(None) must be None")


def test_twohand_item_csv_fallback_all_views() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights, snap = make_world(td)

        # Prove the synthetic miss: store.meta(WORN_2H_ID) is None, Item.csv hits.
        ah = load_ah()
        store = ah.sources.ForeverItemStore(forever, None, ah.parse_tooltip)
        if store.meta(WORN_2H_ID) is not None:
            fail("fixture broken: worn 2H must be absent from Forever gear cache")
        item_csv = ah.read_item_csv(td / "Item.csv")
        if item_csv.get(WORN_2H_ID) != (2, 8, 17):
            fail(f"fixture broken: Item.csv must carry InventoryType 17 for {WORN_2H_ID}")

        for rank in ("dungeons", "quests", "combined", "slot"):
            out = run_tool(td, forever, weights, rank, snap=snap)
            if out.returncode != 0:
                fail(f"{rank} failed: {out.stderr or out.stdout}")
            blob = out.stdout
            assert_twohand_note(blob, rank)

            if rank == "dungeons":
                ranked = ranked_dungeon_block(blob, "zygor-ret")
                assert_no_shields(ranked, "dungeons ranked")
                if "Plate Chest Upgrade" not in ranked:
                    fail(f"plate chest must still rank in dungeons:\n{ranked}")
                # Dungeon loot excluded by the rule is omitted from the ranked table
                # (no dedicated excluded section). Report-only: do not invent one.
            if rank == "quests":
                ranked = ranked_quest_block(blob, "zygor-ret")
                assert_no_shields(ranked, "quests ranked")
                for bad_id in (97003, 1049, 97386):
                    if re.search(rf"\|\s*\d+\s*\|\s*{bad_id}\s+", ranked):
                        fail(f"quest {bad_id} must not be ranked under 2H:\n{ranked}")
                if not re.search(r"\|\s*\d+\s*\|\s*98001\s+", ranked):
                    fail(f"plate quest 98001 must stay ranked:\n{ranked}")
            if rank == "combined":
                combined = section_after(blob, "## Combined top 5")
                # Combined file is followed by dungeon/quest dumps under =====; only the
                # combined table must be shield-free (excluded quest titles may name shields).
                stop = combined.find("=====")
                combined_only = combined if stop < 0 else combined[:stop]
                assert_no_shields(combined_only, "combined top 5")
            if rank == "slot":
                # AH budget table only (header notes are fine).
                ah_table = section_after(blob, "## zygor-ret")
                stop = ah_table.find("=====")
                ah_only = ah_table if stop < 0 else ah_table[:stop]
                assert_no_shields(ah_only, "AH slot view")
                if "offhand_with_twohand_baseline" not in blob:
                    fail("AH view must count offhand_with_twohand_baseline skips")

        # Without --item-csv, sources cannot see the cache-miss 2H (optional flag).
        out = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "--rank",
                "quests",
                "--gearsnap",
                str(td / "GearSnap.lua"),
                "--character",
                "Testchar",
                "--forever-data",
                str(forever),
                "--weights",
                str(weights / "zygor-ret.json"),
                "--class",
                "PALADIN",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode != 0:
            fail(f"quests without --item-csv failed: {out.stderr or out.stdout}")
        # Documented behaviour: no csv -> no two-hand detection for cache-miss MH.
        if "two-hand" in out.stdout.lower() or "twohand" in out.stdout.lower():
            fail(
                "without --item-csv, cache-miss worn 2H must not produce a two-hand note; "
                f"got:\n{out.stdout[:1500]}"
            )


def test_excluded_quest_sections() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights, snap = make_world(td)
        out = run_tool(td, forever, weights, "quests", snap=snap)
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        blob = out.stdout
        th = excluded_twohand_block(blob, "zygor-ret")
        ar = excluded_armor_block(blob, "zygor-ret")
        already = already_quest_block(blob, "zygor-ret")
        if "## excluded (two-hand) (not ranked)" not in blob:
            fail(
                "quests excluded by two-hand rule need "
                "'## excluded (two-hand) (not ranked)'; "
                f"head:\n{blob[:2500]}"
            )
        if "## excluded (armor type) (not ranked)" not in blob:
            fail(
                "quests excluded by armor rule need "
                "'## excluded (armor type) (not ranked)'; "
                f"head:\n{blob[:2500]}"
            )
        for qid, name in (
            (97003, "Thornwoven"),
            (1049, "Vile Protector"),
            (97386, "Ogre Bone"),
        ):
            if str(qid) not in th and name not in th:
                fail(f"quest {qid} ({name}) must be under excluded (two-hand):\n{th}")
            if str(qid) in already or name in already:
                fail(
                    f"quest {qid} must not sit under already have / completed as no gain:\n"
                    f"{already}"
                )
        if "92878" not in ar and "Grimtotem" not in ar:
            fail(f"leather quest 92878 must be under excluded (armor type):\n{ar}")
        if "92878" in already or "Grimtotem" in already:
            fail(
                "leather quest must not sit under already have / completed as no gain:\n"
                f"{already}"
            )
        if "no gain" in th.lower() or "no gain" in ar.lower():
            # Status column may say the exclusion reason; 'no gain' belongs to already-have.
            if re.search(r"\|\s*no gain\s*\|", th) or re.search(r"\|\s*no gain\s*\|", ar):
                fail("excluded sections must not use status 'no gain'")


def main() -> None:
    test_shared_meta_helper_exists()
    test_twohand_item_csv_fallback_all_views()
    test_excluded_quest_sections()
    print("ok")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
