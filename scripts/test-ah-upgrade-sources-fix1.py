#!/usr/bin/env python3
"""Fix-round-1 behavior tests for ah-upgrades sources.

Synthetic fixtures only. Expected to FAIL on 594bfaf and PASS after the fix.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "ah-upgrades"


def tooltip(name: str, stats: dict, req: int = 1) -> dict:
    parts = [f'<b class="q2">{name}</b>', f"Requires Level <!--rlvl-->{req}<br>"]
    if "int" in stats:
        parts.append(f"<span><!--stat5-->+{stats['int']} Intellect</span>")
    if "sta" in stats:
        parts.append(f"<span><!--stat7-->+{stats['sta']} Stamina</span>")
    if "heal" in stats:
        parts.append(
            "Equip: Increases damage and healing done by magical spells and effects by up to "
            f"<span><!--rtg41-->{stats['heal']}</span>."
        )
    if "spi" in stats:
        parts.append(f"<span><!--stat6-->+{stats['spi']} Spirit</span>")
    return {
        "name": name,
        "quality": 2,
        "tooltip": "<table><tr><td>" + "".join(parts) + "</td></tr></table>",
        "ClassID": stats.get("cid", 4),
        "SubclassID": stats.get("sub", 1),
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


def link(item_id: int) -> str:
    return f"|cff1eff00|Hitem:{item_id}::::::::41:1486:::|h[Item]|h|r"


def make_fix1_world(td: Path):
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
        910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
        # ForeverDB-like incomplete sword: spirit/sta only, no +48 heal.
        279886: tooltip(
            "Sacrificial Sword",
            {"spi": 5, "sta": 8, "cid": 2, "sub": 7, "inv": 21},
            req=30,
        ),
        920001: tooltip("Dungeon Hood", {"int": 20, "inv": 1}, req=30),
        920010: tooltip("SM Hood", {"int": 18, "inv": 1}, req=30),
        920011: tooltip("ZF Hood", {"int": 22, "inv": 1}, req=40),
        920012: tooltip("Ulda Hood", {"int": 19, "inv": 1}, req=40),
        920013: tooltip("RFD Hood", {"int": 17, "inv": 1}, req=35),
        920020: tooltip("Necklace Hood", {"int": 40, "inv": 1}, req=37),
        920021: tooltip("Restore Hood", {"int": 38, "inv": 1}, req=37),
        920022: tooltip("Warlock Robe", {"int": 45, "inv": 1}, req=31),
        920023: tooltip("Known Horde Hood", {"int": 12, "inv": 1}, req=30),
        920024: tooltip("Prof Hood", {"int": 30, "inv": 1}, req=30),
        # Profile-sort pair: zygor prefers intellect, whiter prefers heal.
        920030: tooltip("Intellect Pick", {"int": 50, "inv": 1}, req=30),
        920031: tooltip("Heal Pick", {"heal": 80, "inv": 1}, req=30),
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
    # Match real Forever gap: Sacrificial Sword has primary stats, no spell power.
    gear_items["279886"]["gear_stats_raw"] = {"6": 5, "7": 8}
    (forever / "items-gear.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "_fetch_date": "2026-12-08",
                "_row_count": len(gear_items),
                "items": gear_items,
            }
        ),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "_fetch_date": "2026-12-08",
                "_row_count": 5,
                "dungeons": [
                    {
                        "id": 1,
                        "name": "Scarlet Monastery",
                        "level_min": 30,
                        "level_max": 38,
                        "zone_id": 1,
                        "zone_side": "H",
                        "horde_reachable": True,
                        "forever_flag": True,
                        "bosses": [
                            {
                                "npc": 1,
                                "name": "Boss SM",
                                "loot": [
                                    {
                                        "item_id": 920010,
                                        "drop_pct": 50.0,
                                        "drop_source": "f",
                                        "kills": 10,
                                        "drop_unknown": False,
                                    }
                                ],
                            }
                        ],
                        "trash": [],
                    },
                    {
                        "id": 2,
                        "name": "Zul'Farrak",
                        "level_min": 44,
                        "level_max": 54,
                        "zone_id": 2,
                        "zone_side": "C",
                        "horde_reachable": True,
                        "forever_flag": True,
                        "bosses": [
                            {
                                "npc": 2,
                                "name": "Boss ZF",
                                "loot": [
                                    {
                                        "item_id": 920011,
                                        "drop_pct": 40.0,
                                        "drop_source": "f",
                                        "kills": 10,
                                        "drop_unknown": False,
                                    }
                                ],
                            }
                        ],
                        "trash": [],
                    },
                    {
                        "id": 3,
                        "name": "Uldaman",
                        "level_min": 41,
                        "level_max": 51,
                        "zone_id": 3,
                        "zone_side": "C",
                        "horde_reachable": True,
                        "forever_flag": True,
                        "bosses": [
                            {
                                "npc": 3,
                                "name": "Boss U",
                                "loot": [
                                    {
                                        "item_id": 920012,
                                        "drop_pct": 40.0,
                                        "drop_source": "f",
                                        "kills": 10,
                                        "drop_unknown": False,
                                    }
                                ],
                            }
                        ],
                        "trash": [],
                    },
                    {
                        "id": 4,
                        "name": "Razorfen Downs",
                        "level_min": 37,
                        "level_max": 46,
                        "zone_id": 4,
                        "zone_side": "H",
                        "horde_reachable": True,
                        "forever_flag": True,
                        "bosses": [
                            {
                                "npc": 4,
                                "name": "Boss R",
                                "loot": [
                                    {
                                        "item_id": 920013,
                                        "drop_pct": 40.0,
                                        "drop_source": "f",
                                        "kills": 10,
                                        "drop_unknown": False,
                                    }
                                ],
                            }
                        ],
                        "trash": [],
                    },
                    {
                        "id": 5,
                        "name": "Far Above Dungeon",
                        "level_min": 55,
                        "level_max": 60,
                        "zone_id": 5,
                        "zone_side": "H",
                        "horde_reachable": True,
                        "forever_flag": False,
                        "bosses": [
                            {
                                "npc": 5,
                                "name": "Boss F",
                                "loot": [
                                    {
                                        "item_id": 920001,
                                        "drop_pct": 100.0,
                                        "drop_source": "f",
                                        "kills": 1,
                                        "drop_unknown": False,
                                    }
                                ],
                            }
                        ],
                        "trash": [],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    (forever / "quests.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "_fetch_date": "2026-12-08",
                "_row_count": 7,
                "class_bits": {
                    "PALADIN": 2,
                    "MAGE": 128,
                    "WARLOCK": 256,
                    "WARRIOR": 1,
                },
                "race_bits": {
                    "SCOURGE": 16,
                    "UNDEAD": 16,
                    "ORC": 2,
                    "HUMAN": 1,
                },
                "quests": [
                    {
                        "id": 2341,
                        "title": "Necklace Recovery, Take 3",
                        "level": 44,
                        "min_level": 37,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [2340],
                        "rewards_given": [],
                        "rewards_choice": [920020],
                        "reward_source": "f",
                        "forever_new": True,
                        "chain_length": 7,
                    },
                    {
                        "id": 2361,
                        "title": "Restoring the Necklace",
                        "level": 44,
                        "min_level": 37,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [2204],
                        "rewards_given": [],
                        "rewards_choice": [920021],
                        "reward_source": "f",
                        "forever_new": True,
                        "chain_length": 6,
                    },
                    {
                        "id": 4786,
                        "title": "The Completed Robe",
                        "level": 38,
                        "min_level": 31,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Warlock",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [4784],
                        "rewards_given": [],
                        "rewards_choice": [920022],
                        "reward_source": "f",
                        "forever_new": True,
                        "chain_length": 7,
                    },
                    {
                        "id": 96078,
                        "title": "A Tale Spun Around the Fire",
                        "level": 40,
                        "min_level": 30,
                        "side": "h",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Stranglethorn Vale",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920023],
                        "reward_source": "f",
                        "forever_new": True,
                        "chain_length": 1,
                    },
                    {
                        "id": 5001,
                        "title": "Blacksmithing Errand",
                        "level": 40,
                        "min_level": 30,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Blacksmithing",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920024],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                    {
                        "id": 7001,
                        "title": "Intellect Heavy Quest",
                        "level": 41,
                        "min_level": 30,
                        "side": "h",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Test Zone",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920030],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                    {
                        "id": 7002,
                        "title": "Heal Heavy Quest",
                        "level": 41,
                        "min_level": 30,
                        "side": "h",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Test Zone",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920031],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    weights = td / "weights"
    weights.mkdir()
    (weights / "zygor-holy.json").write_text(
        json.dumps(
            {
                "profile": "zygor-holy",
                "source": "synthetic",
                "confidence": "measured",
                "white_weight": 0.0,
                "stats": {
                    "INTELLECT": 1.0,
                    "SPELL_HEALING_DONE": 0.5,
                    "STAMINA": 0.2,
                },
            }
        ),
        encoding="utf-8",
    )
    (weights / "whiter-holy.json").write_text(
        json.dumps(
            {
                "profile": "whiter-holy",
                "source": "synthetic",
                "confidence": "measured",
                "white_weight": 0.0,
                "stats": {
                    "INTELLECT": 0.2,
                    "SPELL_HEALING_DONE": 1.0,
                    "STAMINA": 0.1,
                },
            }
        ),
        encoding="utf-8",
    )
    slots = {s: False for s in range(1, 20)}
    slots[1] = link(910001)
    slots[16] = link(279886)
    rec = {
        "level": 41,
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


def run_tool(td: Path, forever: Path, weights: Path, rank: str, *extra) -> subprocess.CompletedProcess:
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
        str(weights / "zygor-holy.json"),
        "--weights",
        str(weights / "whiter-holy.json"),
        "--class",
        "PALADIN",
    ] + list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def fail(msg: str) -> None:
    raise AssertionError(msg)


def section_after(text: str, heading: str) -> str:
    i = text.find(heading)
    if i < 0:
        return ""
    return text[i:]


def ranked_quest_block(text: str, profile: str) -> str:
    """Quest table for one profile, stopping before held-out sections."""
    hdr = f"## Quests ({profile}):"
    chunk = section_after(text, hdr)
    if not chunk:
        return ""
    stop = -1
    for marker in (
        "## eligibility unknown",
        "## already have",
        "## prereqs incomplete",
        "===== ",
    ):
        i = chunk.find(marker)
        if i >= 0 and (stop < 0 or i < stop):
            stop = i
    return chunk if stop < 0 else chunk[:stop]


def test_quest_eligibility_unknown_and_warlock_zone() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix1_world(td)
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(f"quests failed: {out.stderr}\n{out.stdout}")
        ranked = ranked_quest_block(out.stdout, "zygor-holy")
        for qid, title in (
            (2341, "Necklace Recovery, Take 3"),
            (2361, "Restoring the Necklace"),
            (4786, "The Completed Robe"),
        ):
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} must be absent from default ranked quest list, got:\n{ranked}")
            if title in ranked and f"{qid} " in ranked:
                fail(f"{qid} title leaked into ranked list:\n{ranked}")
        if "96078" not in ranked:
            fail("96078 must remain in the default ranked quest list")
        if "faction unknown" not in out.stdout and "eligibility unknown" not in out.stdout.lower():
            fail("unknown-eligibility section/markers missing from quests output")
        if "2341" not in out.stdout or "2361" not in out.stdout:
            fail("2341/2361 must still appear outside the ranked list")
        if "prereqs unknown" not in out.stdout.lower():
            fail("2341/2361 with missing prereq links must be marked prereqs unknown")
        if "4786" in ranked_quest_block(out.stdout, "zygor-holy"):
            fail("4786 Warlock-zone quest must not be ranked for a Paladin")

        out_inc = run_tool(
            td, forever, weights, "quests", "--include-unknown-eligibility"
        )
        if out_inc.returncode != 0:
            fail(out_inc.stderr)
        # Flag appends eligibility-unknowns; prereq-blocked rows stay in their section.
        if "2341" not in out_inc.stdout:
            fail("2341 must remain visible under prereqs incomplete")

        out_c = run_tool(td, forever, weights, "combined")
        if out_c.returncode != 0:
            fail(out_c.stderr)
        combined = section_after(out_c.stdout, "## Combined top 5")
        for qid in (2341, 2361, 4786):
            if f"Quest {qid}" in combined:
                fail(f"{qid} must be absent from combined top 5, got:\n{combined}")


def test_dungeon_level_window_overlap() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix1_world(td)
        out = run_tool(td, forever, weights, "dungeons")
        if out.returncode != 0:
            fail(f"dungeons failed: {out.stderr}\n{out.stdout}")
        text = out.stdout
        for name in (
            "Scarlet Monastery",
            "Zul'Farrak",
            "Uldaman",
            "Razorfen Downs",
        ):
            if name not in text:
                fail(f"expected {name} at level 41 with overlap window, got:\n{text}")
        if "Far Above Dungeon" in text:
            fail("Far Above Dungeon must stay filtered out")
        if "36-46" not in text and "[36, 46]" not in text and "level window" not in text.lower():
            fail("output must show the player dungeon level window around 41")


def test_quest_tables_sorted_per_profile() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix1_world(td)
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        zygor = ranked_quest_block(out.stdout, "zygor-holy")
        whiter = ranked_quest_block(out.stdout, "whiter-holy")
        if "Intellect Heavy Quest" not in zygor or "Heal Heavy Quest" not in zygor:
            fail("both sort fixtures must appear in zygor table")
        if "Intellect Heavy Quest" not in whiter or "Heal Heavy Quest" not in whiter:
            fail("both sort fixtures must appear in whiter table")
        z_int = zygor.find("Intellect Heavy Quest")
        z_heal = zygor.find("Heal Heavy Quest")
        w_int = whiter.find("Intellect Heavy Quest")
        w_heal = whiter.find("Heal Heavy Quest")
        if not (z_int < z_heal):
            fail("zygor-holy table must rank Intellect Heavy above Heal Heavy")
        if not (w_heal < w_int):
            fail("whiter-holy table must rank Heal Heavy above Intellect Heavy (own gain sort)")


def test_mainhand_inflation_warning_without_items_cache() -> None:
    """Fix1 kept a MH warning; fix2 only warns for worn items with no ForeverDB stats at all.

    279886 has spirit/sta in the gear cache, so it must not warn. An empty-stats worn
    item would warn once on stderr (covered in fix2).
    """
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix1_world(td)
        for p in (forever / "items").glob("*.json"):
            p.unlink()
        out = run_tool(td, forever, weights, "dungeons")
        if out.returncode != 0:
            fail(out.stderr)
        blob = out.stdout + "\n" + out.stderr
        if "may omit" in blob.lower() or "unconfirmed effects" in blob.lower():
            fail("fix2 dropped the 'may omit unconfirmed effects' warning")
        # 279886 has ForeverDB primary stats; no no-stats warning for it.
        for line in blob.splitlines():
            if "279886" in line and "WARNING:" in line and "no stats" in line.lower():
                fail(f"279886 has gear stats and must not get a no-stats warning: {line}")


def main() -> None:
    test_quest_eligibility_unknown_and_warlock_zone()
    test_dungeon_level_window_overlap()
    test_quest_tables_sorted_per_profile()
    test_mainhand_inflation_warning_without_items_cache()
    print("test-ah-upgrade-sources-fix1: ok")


if __name__ == "__main__":
    main()
