#!/usr/bin/env python3
"""Fix-round-7: tooltip Two-Hand fallback without --item-csv; excluded rows name rewards.

Synthetic fixtures only. Expected to FAIL on bb66681 and PASS after the fix.
Real Ret GearSnap and cache-merged were unreachable from this host
(/home/box/agent-data/fleet/handoffs/... missing). Do not commit real GearSnap.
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

# Cole's real MH id; absent from ForeverDB items-gear, present in items-cache tooltip.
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
        "source": "synthetic fix7",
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


def make_world(td: Path, *, level=41):
    """Worn 2H only in items-cache tooltip (Two-Hand). No Item.csv required for the rule."""
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        950001: tooltip("Worn Plate Helm", {"str": 2, "cid": 4, "sub": 4, "inv": 1}),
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
        960020: tooltip(
            "Grimtotem Naturalists Tunic",
            {"str": 50, "agi": 20, "cid": 4, "sub": 2, "inv": 5},
            req=30,
        ),
        960030: tooltip(
            "Plate Chest Upgrade", {"str": 12, "cid": 4, "sub": 4, "inv": 5}, req=30
        ),
        # Weak plate chest: scores but no gain vs empty? Use tiny stats so mixed quest
        # lands as no-gain when paired with excluded shields (already wearing better).
        960031: tooltip(
            "Worn Plate Scrap", {"str": 1, "cid": 4, "sub": 4, "inv": 5}, req=30
        ),
        950017: tooltip(
            "Worn Onehand", {"str": 1, "dps": 15.0, "cid": 2, "sub": 7, "inv": 21}
        ),
        # Mixed-quest bait that scores but loses to worn 2H baseline (no gain).
        276886: tooltip(
            "Cholaruks Trophy Sword",
            {"str": 1, "dps": 1.0, "cid": 2, "sub": 7, "inv": 21},
            req=30,
        ),
        276887: tooltip(
            "Big Bad Basher",
            {"str": 1, "dps": 1.0, "cid": 2, "sub": 1, "inv": 17},
            req=30,
            extra="<td>Two-Hand</td>",
        ),
        276888: tooltip(
            "Quilboar Toothpick",
            {"str": 1, "dps": 1.0, "cid": 2, "sub": 15, "inv": 13},
            req=30,
        ),
        276889: tooltip(
            "Thornwoven Shield", {"str": 35, "cid": 4, "sub": 6, "inv": 14}, req=30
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

    # items-cache: worn 2H with Cole's <td>Two-Hand</td>; not in gear cache.
    cache = td / "cache"
    cache.mkdir()
    worn_2h = {
        "name": WORN_2H_NAME,
        "quality": 3,
        "icon": "inv_sword_2h_01",
        "tooltip": (
            f'<b class="q3">{WORN_2H_NAME}</b><br>'
            "<table><tr><td>Two-Hand</td></tr></table>"
            "<!--dps-->(20.0 damage per second)"
            "<span><!--stat4-->+1 Strength</span>"
        ),
        "spells": [],
    }
    (cache / f"{WORN_2H_ID}.json").write_text(json.dumps(worn_2h), encoding="utf-8")
    for iid, rec in catalog.items():
        (cache / f"{iid}.json").write_text(json.dumps(rec), encoding="utf-8")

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
            "title": "Cholaruk the Ravener",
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
            "rewards_choice": [276886, 276887, 276888, 276889],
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
    # Weak worn chest so dungeon/quest 960030 still ranks; weapons still lose to worn 2H.
    slots[5] = link(960031, "Worn Plate Scrap")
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
    return forever, weights


def run_sources(td, forever, weights, rank, *extra):
    """Sources views without --item-csv; --items-cache present for tooltip fallback."""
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
        "--items-cache",
        str(td / "cache"),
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


def test_tooltip_twohand_without_item_csv() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)

        ah = load_ah()
        store = ah.sources.ForeverItemStore(forever, None, ah.parse_tooltip)
        if store.meta(WORN_2H_ID) is not None:
            fail("fixture broken: worn 2H must be absent from Forever gear cache")
        cache_path = td / "cache" / f"{WORN_2H_ID}.json"
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if "Two-Hand" not in (raw.get("tooltip") or ""):
            fail("fixture broken: items-cache tooltip must contain Two-Hand")

        for rank in ("dungeons", "quests", "combined"):
            out = run_sources(td, forever, weights, rank)
            if out.returncode != 0:
                fail(f"{rank} without --item-csv failed: {out.stderr or out.stdout}")
            blob = out.stdout
            assert_twohand_note(blob, f"{rank} (no --item-csv)")

            if rank == "dungeons":
                ranked = ranked_dungeon_block(blob, "zygor-ret")
                assert_no_shields(ranked, "dungeons ranked")
                if "Plate Chest Upgrade" not in ranked:
                    fail(f"plate chest must still rank in dungeons:\n{ranked}")
            if rank == "quests":
                ranked = ranked_quest_block(blob, "zygor-ret")
                assert_no_shields(ranked, "quests ranked")
                for bad_id in (1049, 97386):
                    if re.search(rf"\|\s*\d+\s*\|\s*{bad_id}\s+", ranked):
                        fail(f"quest {bad_id} must not be ranked under 2H:\n{ranked}")
                if not re.search(r"\|\s*\d+\s*\|\s*98001\s+", ranked):
                    fail(f"plate quest 98001 must stay ranked:\n{ranked}")
            if rank == "combined":
                combined = section_after(blob, "## Combined top 5")
                stop = combined.find("=====")
                combined_only = combined if stop < 0 else combined[:stop]
                assert_no_shields(combined_only, "combined top 5")


def test_excluded_rows_name_rewards() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        out = run_sources(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        blob = out.stdout
        th = excluded_twohand_block(blob, "zygor-ret")
        ar = excluded_armor_block(blob, "zygor-ret")
        already = already_quest_block(blob, "zygor-ret")

        # Pure shield quests name the excluded reward (id, name, slot).
        for qid, iid, name in (
            (1049, 960013, "Vile Protector"),
            (97386, 960014, "Ogre Bone"),
        ):
            if str(qid) not in th:
                fail(f"quest {qid} must be under excluded (two-hand):\n{th}")
            row_hit = False
            for line in th.splitlines():
                if str(qid) in line and name in line:
                    row_hit = True
                    if str(iid) not in line:
                        fail(
                            f"excluded row for {qid} must include item id {iid}:\n{line}"
                        )
                    if "Off hand" not in line and "off hand" not in line.lower():
                        fail(f"excluded row for {qid} must name Off hand slot:\n{line}")
                    if re.search(r"\|\s*-\s*\(-\s*\)\s*\|", line) or " - (-) " in line:
                        fail(f"excluded row must not show '- (-)':\n{line}")
                    break
            if not row_hit:
                fail(f"excluded (two-hand) row for {qid} must name {name}:\n{th}")

        if "92878" not in ar and "Grimtotem" not in ar:
            fail(f"leather quest 92878 must be under excluded (armor type):\n{ar}")
        leather_named = False
        for line in ar.splitlines():
            if "92878" in line or "Grimtotem" in line:
                if "960020" in line and "Grimtotem" in line:
                    leather_named = True
                if re.search(r"\|\s*-\s*\(-\s*\)\s*\|", line) or "| - (-) |" in line:
                    fail(f"armor excluded row must not show '- (-)':\n{line}")
        if not leather_named:
            fail(
                "excluded (armor type) row must name reward id+name "
                f"(960020 Grimtotem...):\n{ar}"
            )

        # Mixed 97003: already-have / no gain, but names excluded rewards + why.
        if "97003" not in already:
            fail(
                "mixed quest 97003 must sit under already have / completed "
                f"(not pure two-hand exclude):\n already=\n{already}\n th=\n{th}"
            )
        mixed_line = ""
        for line in already.splitlines():
            if "97003" in line:
                mixed_line = line
                break
        if not mixed_line:
            fail(f"97003 row missing from already have:\n{already}")
        if "276889" not in mixed_line:
            fail(
                "97003 must name excluded shield 276889 in reward/status detail:\n"
                f"{mixed_line}"
            )
        if "two-hand" not in mixed_line.lower() and "twohand" not in mixed_line.lower():
            fail(f"97003 must say why the shield was excluded (two-hand):\n{mixed_line}")
        if re.search(r"\|\s*-\s*\(-\s*\)\s*\|", mixed_line) or "| - (-) |" in mixed_line:
            fail(f"97003 must not show bare '- (-)':\n{mixed_line}")


def main() -> None:
    test_tooltip_twohand_without_item_csv()
    test_excluded_rows_name_rewards()
    print("ok")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
