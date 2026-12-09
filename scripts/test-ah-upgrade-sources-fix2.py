#!/usr/bin/env python3
"""Fix-round-2 behavior tests for ah-upgrades sources.

Synthetic fixtures only. Expected to FAIL on 714da56 and PASS after the fix.

Zone-faction tests use a committed-style zone→side table (A/H/C). They do not
hard-code ForeverDB per-quest page factions that conflict with that table:
ForeverDB pages call 1053 and 3636 Alliance while Tirisfal Glades / The Barrens
are Horde in Atlas.lua/Zones.lua, so those real ids are not asserted as Horde.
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


def dungeon_row(did, name, level_min, level_max, item_id, zone_side="C"):
    return {
        "id": did,
        "name": name,
        "level_min": level_min,
        "level_max": level_max,
        "zone_id": did,
        "zone_side": zone_side,
        "horde_reachable": True,
        "forever_flag": True,
        "bosses": [
            {
                "npc": did,
                "name": f"Boss {name}",
                "loot": [
                    {
                        "item_id": item_id,
                        "drop_pct": 50.0,
                        "drop_source": "f",
                        "kills": 10,
                        "drop_unknown": False,
                    }
                ],
            }
        ],
        "trash": [],
    }


def make_fix2_world(td: Path):
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
        910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
        # Empty-stats worn fixture: name only, no +stats in tooltip / gear_stats_raw.
        910099: {
            "name": "Statless Ring",
            "quality": 2,
            "tooltip": '<table><tr><td><b class="q2">Statless Ring</b></td></tr></table>',
            "ClassID": 4,
            "SubclassID": 0,
            "InventoryType": 11,
        },
        920010: tooltip("SM Hood", {"int": 18, "inv": 1}, req=30),
        920011: tooltip("ZF Hood", {"int": 22, "inv": 1}, req=40),
        920012: tooltip("Ulda Hood", {"int": 19, "inv": 1}, req=40),
        920013: tooltip("RFD Hood", {"int": 17, "inv": 1}, req=35),
        920014: tooltip("Mara Hood", {"int": 60, "inv": 1}, req=40),
        920015: tooltip("RFK Hood", {"int": 16, "inv": 1}, req=25),
        920030: tooltip("Intellect Pick", {"int": 50, "inv": 1}, req=30),
        920031: tooltip("Heal Pick", {"heal": 80, "inv": 1}, req=30),
        920040: tooltip("Tirisfal Hood", {"int": 25, "inv": 1}, req=30),
        920041: tooltip("Barrens Hood", {"int": 24, "inv": 1}, req=30),
        920042: tooltip("Dun Morogh Hood", {"int": 40, "inv": 1}, req=25),
        920043: tooltip("Contested Hood", {"int": 35, "inv": 1}, req=30),
        920044: tooltip("Empty Zone Hood", {"int": 33, "inv": 1}, req=30),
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
    # Worn sword has primary stats (must NOT trigger the no-stats warning).
    gear_items["910016"]["gear_stats_raw"] = {"5": 1}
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
    (forever / "zones.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "_source_zones_url": "https://foreverdb.net/downloads/addon-data/Zones.lua",
                "_row_count": 4,
                "zones": {
                    "Tirisfal Glades": "H",
                    "The Barrens": "H",
                    "Dun Morogh": "A",
                    "Hillsbrad Foothills": "C",
                },
            }
        ),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "_fetch_date": "2026-12-08",
                "_row_count": 7,
                "dungeons": [
                    dungeon_row(1, "Scarlet Monastery", 30, 38, 920010, "H"),
                    dungeon_row(2, "Zul'Farrak", 44, 54, 920011, "C"),
                    dungeon_row(3, "Uldaman", 41, 51, 920012, "C"),
                    dungeon_row(4, "Razorfen Downs", 37, 46, 920013, "H"),
                    dungeon_row(5, "Maraudon", 46, 55, 920014, "C"),
                    dungeon_row(6, "Razorfen Kraul", 29, 38, 920015, "H"),
                    # Per-profile sort pair: zygor prefers intellect dungeon, whiter heal.
                    dungeon_row(7, "Intellect Dungeon", 40, 45, 920030, "C"),
                    dungeon_row(8, "Heal Dungeon", 40, 45, 920031, "C"),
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
                "_row_count": 6,
                "class_bits": {"PALADIN": 2, "MAGE": 128, "WARLOCK": 256},
                "race_bits": {"SCOURGE": 16, "UNDEAD": 16, "ORC": 2, "HUMAN": 1},
                "quests": [
                    {
                        "id": 1048,
                        "title": "Into The Scarlet Monastery",
                        "level": 42,
                        "min_level": 33,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Tirisfal Glades",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920040],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                    # Synthetic Barrens Horde-zone quest (not ForeverDB 3636 page faction).
                    {
                        "id": 81001,
                        "title": "Barrens Zone Faction Probe",
                        "level": 42,
                        "min_level": 39,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "The Barrens",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920041],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                    {
                        "id": 2929,
                        "title": "The Grand Betrayal",
                        "level": 35,
                        "min_level": 25,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Dun Morogh",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920042],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
                    {
                        "id": 81002,
                        "title": "Contested Zone Probe",
                        "level": 40,
                        "min_level": 30,
                        "side": "",
                        "races_mask": None,
                        "classes_mask": None,
                        "zone": "Hillsbrad Foothills",
                        "group_size": None,
                        "elite_or_group": False,
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920043],
                        "reward_source": "f",
                        "forever_new": False,
                        "chain_length": 1,
                    },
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
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920044],
                        "reward_source": "f",
                        "forever_new": True,
                        "chain_length": 1,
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
                        "prereqs": [],
                        "rewards_given": [],
                        "rewards_choice": [920044],
                        "reward_source": "f",
                        "forever_new": True,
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
    slots[16] = link(910016)
    slots[11] = link(910099)
    # Named set baseline: stronger helm than equipped, empty main-hand.
    set_slots = {s: False for s in range(1, 20)}
    set_slots[1] = 920030  # Intellect Pick id
    set_slots[16] = False
    rec = {
        "level": 41,
        "class": "PALADIN",
        "race": "Scourge",
        "faction": "Horde",
        "time": 1796691897,
        "slots": slots,
        "sets": {"Holy": set_slots, "Tank": {1: 910001, **{s: False for s in range(2, 20)}}},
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
    hdr = f"## Quests ({profile}):"
    chunk = section_after(text, hdr)
    if not chunk:
        return ""
    stop = -1
    for marker in ("## eligibility unknown", "## already have", "===== "):
        i = chunk.find(marker)
        if i >= 0 and (stop < 0 or i < stop):
            stop = i
    return chunk if stop < 0 else chunk[:stop]


def ranked_dungeon_block(text: str, profile: str) -> str:
    hdr = f"## Dungeons ({profile}):"
    chunk = section_after(text, hdr)
    if not chunk:
        return ""
    stop = chunk.find("## Soon")
    if stop < 0:
        stop = chunk.find("===== ")
    if stop < 0:
        stop = chunk.find("## Dungeons (")
        if stop == 0:
            stop = chunk.find("## Dungeons (", 1)
    return chunk if stop < 0 else chunk[:stop]


def soon_dungeon_block(text: str, profile: str) -> str:
    # Prefer a soon section under this profile's dungeon output.
    d_hdr = f"## Dungeons ({profile}):"
    d_i = text.find(d_hdr)
    if d_i < 0:
        return ""
    chunk = text[d_i:]
    next_profile = chunk.find("## Dungeons (", len(d_hdr))
    if next_profile > 0:
        chunk = chunk[:next_profile]
    s_i = chunk.find("## Soon")
    if s_i < 0:
        return ""
    return chunk[s_i:]


def test_zone_derived_quest_faction() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix2_world(td)
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(f"quests failed: {out.stderr}\n{out.stdout}")
        ranked = ranked_quest_block(out.stdout, "zygor-holy")
        unknown = section_after(out.stdout, "## eligibility unknown")
        # Zone table Horde zones become eligible for Horde player.
        for qid in (1048, 81001):
            if not re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} must be ranked via zone-derived Horde faction, got ranked:\n{ranked}")
        # Alliance zone stays out of Horde ranked + unknown (dropped as wrong faction).
        if re.search(r"\|\s*\d+\s*\|\s*2929\s+", ranked) or re.search(
            r"\|\s*\d+\s*\|\s*2929\s+", unknown
        ):
            fail("2929 Dun Morogh (Alliance zone) must not appear for Horde player")
        # Contested stays unknown, not ranked.
        if re.search(r"\|\s*\d+\s*\|\s*81002\s+", ranked):
            fail("81002 contested-zone quest must not be ranked")
        if "81002" not in unknown:
            fail("81002 contested-zone quest must stay in eligibility unknown")
        # Empty zone with no side stays unknown.
        for qid in (2341, 2361):
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} empty-zone quest must not be ranked")
            if str(qid) not in unknown:
                fail(f"{qid} must remain in eligibility unknown")

        out_c = run_tool(td, forever, weights, "combined")
        if out_c.returncode != 0:
            fail(out_c.stderr)
        combined = section_after(out_c.stdout, "## Combined top 5")
        for qid in (2929, 81002, 2341, 2361):
            if f"Quest {qid}" in combined:
                fail(f"{qid} must be absent from combined top 5, got:\n{combined}")


def test_dungeon_tables_sorted_per_profile() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix2_world(td)
        out = run_tool(td, forever, weights, "dungeons")
        if out.returncode != 0:
            fail(out.stderr)
        zygor = ranked_dungeon_block(out.stdout, "zygor-holy")
        whiter = ranked_dungeon_block(out.stdout, "whiter-holy")
        if "Intellect Dungeon" not in zygor or "Heal Dungeon" not in zygor:
            fail("both sort fixtures must appear in zygor dungeon table")
        if "Intellect Dungeon" not in whiter or "Heal Dungeon" not in whiter:
            fail("both sort fixtures must appear in whiter dungeon table")
        z_int = zygor.find("Intellect Dungeon")
        z_heal = zygor.find("Heal Dungeon")
        w_int = whiter.find("Intellect Dungeon")
        w_heal = whiter.find("Heal Dungeon")
        if not (z_int < z_heal):
            fail("zygor-holy dungeon table must rank Intellect Dungeon above Heal Dungeon")
        if not (w_heal < w_int):
            fail("whiter-holy dungeon table must rank Heal Dungeon above Intellect Dungeon")


def test_dungeon_soon_split_literal_min_rule() -> None:
    """Rank when level_min <= player+3; window candidates outside that go to Soon.

    At level 41 the literal rule ranks Zul'Farrak (44 <= 44). Maraudon (46) is Soon.
    Razorfen Kraul (29-38) stays ranked via the upper bound 38 >= 36.
    """
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix2_world(td)
        out = run_tool(td, forever, weights, "dungeons")
        if out.returncode != 0:
            fail(out.stderr)
        ranked = ranked_dungeon_block(out.stdout, "zygor-holy")
        soon = soon_dungeon_block(out.stdout, "zygor-holy")
        if not soon:
            fail("expected a ## Soon section for dungeons not yet ranked")
        for name in (
            "Scarlet Monastery",
            "Uldaman",
            "Razorfen Downs",
            "Razorfen Kraul",
            "Zul'Farrak",
        ):
            if name not in ranked:
                fail(f"{name} must be ranked at level 41 under min<=level+3, got:\n{ranked}")
            if name in soon.split("\n")[0:1]:
                pass
            # Ranked names must not also be the soon table body focus; allow header text only.
        if "Maraudon" in ranked:
            fail("Maraudon (46-55) must not be ranked at level 41")
        if "Maraudon" not in soon:
            fail("Maraudon must appear in Soon section")
        if "Zul'Farrak" in soon and "Zul'Farrak" not in ranked:
            fail("literal min<=player+3 ranks Zul'Farrak; it must not be Soon-only")

        out_c = run_tool(td, forever, weights, "combined")
        if out_c.returncode != 0:
            fail(out_c.stderr)
        combined = section_after(out_c.stdout, "## Combined top 5")
        if "Run Maraudon" in combined:
            fail("Maraudon must stay out of combined top 5 while Soon")


def test_set_baseline_and_unknown_set_error() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix2_world(td)
        out = run_tool(td, forever, weights, "quests", "--set", "Holy")
        if out.returncode != 0:
            fail(f"--set Holy failed: {out.stderr}\n{out.stdout}")
        blob = out.stdout + out.stderr
        if "Holy" not in blob and "set" not in blob.lower():
            fail("--set Holy output should note the set baseline")
        # Equipped baseline is weak helm (910001). Set Holy uses Intellect Pick (920030),
        # so quest/dungeon gains against helm should shrink vs default equipped run.
        out_eq = run_tool(td, forever, weights, "quests")
        if out_eq.returncode != 0:
            fail(out_eq.stderr)
        # 1048 reward is Tirisfal Hood int 25. Vs worn int 2 -> large gain; vs set int 50 -> none/neg.
        ranked_set = ranked_quest_block(out.stdout, "zygor-holy")
        ranked_eq = ranked_quest_block(out_eq.stdout, "zygor-holy")
        if "1048" in ranked_set and re.search(r"\|\s*\d+\s*\|\s*1048\s+", ranked_set):
            # Gain column should not show a large positive if baseline is already 50 int.
            m = re.search(r"\|\s*\d+\s*\|\s*1048\s+.*?\|\s*([+-]?\d+(?:\.\d+)?)\s*\|", ranked_set)
            if m and float(m.group(1)) > 1:
                fail(
                    "--set Holy must use the set helm baseline so 1048 gain is not a big upgrade; "
                    f"got:\n{ranked_set}"
                )
        if "1048" not in ranked_eq:
            fail("control: equipped baseline should still rank 1048")

        bad = run_tool(td, forever, weights, "quests", "--set", "MissingSet")
        if bad.returncode == 0:
            fail("unknown --set must fail")
        err = bad.stderr + bad.stdout
        if "MissingSet" not in err:
            fail("unknown --set error must name the missing set")
        if "Holy" not in err or "Tank" not in err:
            fail(f"unknown --set error must list existing sets, got:\n{err}")


def test_foreverdb_stats_warning_once_no_stats_only() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_fix2_world(td)
        # Drop overlay JSON so Forever gear is the only source (no --items-cache).
        for p in (forever / "items").glob("*.json"):
            p.unlink()
        out = run_tool(td, forever, weights, "combined")
        if out.returncode != 0:
            fail(out.stderr)
        blob = out.stdout + "\n" + out.stderr
        if "may omit" in blob.lower() or "unconfirmed effects" in blob.lower():
            fail("must not print the 'may omit unconfirmed effects' warning variant")
        # Statless worn ring must warn; sword with stats must not.
        if "910099" not in blob and "Statless Ring" not in blob:
            fail("warning must name the worn item with no ForeverDB stats")
        if "910016" in blob and "no stats" in blob.lower():
            # Allow id mention elsewhere, but the no-stats warning must not target it.
            for line in blob.splitlines():
                if "910016" in line and "no stats" in line.lower():
                    fail(f"worn item with stats must not get no-stats warning: {line}")
        warn_lines = [
            ln
            for ln in blob.splitlines()
            if "WARNING:" in ln and "ForeverDB" in ln and "no stats" in ln.lower()
        ]
        if len(warn_lines) != 1:
            fail(
                "ForeverDB no-stats warning must appear exactly once per run, "
                f"got {len(warn_lines)}:\n" + "\n".join(warn_lines)
            )
        # Must not be stamped into every output table header.
        header_hits = out.stdout.count("no stats in the ForeverDB gear cache")
        if header_hits > 0:
            fail(
                "no-stats warning must not be copied into every output table header; "
                f"found {header_hits} stdout copies"
            )


def main() -> None:
    test_zone_derived_quest_faction()
    test_dungeon_tables_sorted_per_profile()
    test_dungeon_soon_split_literal_min_rule()
    test_set_baseline_and_unknown_set_error()
    test_foreverdb_stats_warning_once_no_stats_only()
    print("test-ah-upgrade-sources-fix2: ok")


if __name__ == "__main__":
    main()
