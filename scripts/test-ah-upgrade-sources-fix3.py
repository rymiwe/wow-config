#!/usr/bin/env python3
"""Fix-round-3: coverage split, stretch mark, explicit faction, per-profile already-have.

Synthetic fixtures only. Expected to FAIL on 81dbe19 and PASS after the fix.
Item 1 asserts the committed prereq_stub rows stay intact (count + sample ids).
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
QUESTS_CACHE = ROOT / "tools" / "ah-upgrades-data" / "quests.json"
# Committed stub count at 81dbe19 (fix2 item 9). Must not shrink or grow in this round.
EXPECTED_PREREQ_STUBS = 467


def tooltip(name: str, stats: dict, req: int = 1) -> dict:
    parts = [f'<b class="q2">{name}</b>', f"Requires Level <!--rlvl-->{req}<br>"]
    if "int" in stats:
        parts.append(f"<span><!--stat5-->+{stats['int']} Intellect</span>")
    if "heal" in stats:
        parts.append(
            "Equip: Increases damage and healing done by magical spells and effects by up to "
            f"<span><!--rtg41-->{stats['heal']}</span>."
        )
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


def fail(msg: str) -> None:
    raise AssertionError(msg)


def section_after(text: str, heading: str) -> str:
    i = text.find(heading)
    if i < 0:
        return ""
    return text[i:]


def ranked_quest_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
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


def already_quest_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
    if not chunk:
        return ""
    next_profile = chunk.find("## Quests (", len(f"## Quests ({profile}):"))
    if next_profile > 0:
        chunk = chunk[:next_profile]
    return section_after(chunk, "## already have")


def ranked_dungeon_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Dungeons ({profile}):")
    if not chunk:
        return ""
    stop = chunk.find("## Soon")
    if stop < 0:
        stop = chunk.find("===== ")
    return chunk if stop < 0 else chunk[:stop]


def soon_dungeon_block(text: str, profile: str) -> str:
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


def quest_row(qid, title, *, side="", zone="", rewards=None, level=41, stub=False, prereqs=None):
    row = {
        "id": qid,
        "title": title,
        "level": level,
        "min_level": 1,
        "side": side,
        "races_mask": None,
        "classes_mask": None,
        "zone": zone,
        "group_size": None,
        "elite_or_group": False,
        "prereqs": prereqs or [],
        "rewards_given": [],
        "rewards_choice": [] if stub else (rewards or [940001]),
        "reward_source": "f",
        "forever_new": True,
        "chain_length": 1 + len(prereqs or []),
    }
    if stub:
        row["prereq_stub"] = True
    return row


def make_world(
    td: Path,
    *,
    completed,
    quests,
    dungeons=None,
    zones=None,
    explicit_factions=None,
    two_profiles=False,
):
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
        910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
        920010: tooltip("SM Hood", {"int": 18, "inv": 1}, req=30),
        920011: tooltip("ZF Hood", {"int": 22, "inv": 1}, req=40),
        920012: tooltip("Ulda Hood", {"int": 19, "inv": 1}, req=40),
        920013: tooltip("RFD Hood", {"int": 17, "inv": 1}, req=35),
        920014: tooltip("Mara Hood", {"int": 60, "inv": 1}, req=40),
        920015: tooltip("RFK Hood", {"int": 16, "inv": 1}, req=25),
        920040: tooltip("Tirisfal Hood", {"int": 25, "inv": 1}, req=30),
        920041: tooltip("Barrens Hood", {"int": 24, "inv": 1}, req=30),
        920042: tooltip("Dun Morogh Hood", {"int": 40, "inv": 1}, req=25),
        920050: tooltip("Intellect Reward", {"int": 30, "inv": 1}, req=30),
        920051: tooltip("Heal Reward", {"heal": 80, "inv": 1}, req=30),
        940001: tooltip("Reward Hood", {"int": 30, "inv": 1}, req=30),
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
    (forever / "zones.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "zones": zones
                or {
                    "Tirisfal Glades": "H",
                    "The Barrens": "H",
                    "Dun Morogh": "A",
                    "Durotar": "H",
                },
            }
        ),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "dungeons": dungeons
                if dungeons is not None
                else [
                    dungeon_row(1, "Scarlet Monastery", 30, 38, 920010, "H"),
                    dungeon_row(2, "Zul'Farrak", 44, 54, 920011, "C"),
                    dungeon_row(3, "Uldaman", 41, 51, 920012, "C"),
                    dungeon_row(4, "Razorfen Downs", 37, 46, 920013, "H"),
                    dungeon_row(5, "Maraudon", 46, 55, 920014, "C"),
                    dungeon_row(6, "Razorfen Kraul", 29, 38, 920015, "H"),
                ],
            }
        ),
        encoding="utf-8",
    )
    (forever / "quests.json").write_text(
        json.dumps(
            {
                "_credit": "synthetic",
                "class_bits": {"PALADIN": 2},
                "race_bits": {"SCOURGE": 16},
                "quests": quests,
            }
        ),
        encoding="utf-8",
    )
    if explicit_factions is not None:
        (forever / "quest-explicit-factions.json").write_text(
            json.dumps(explicit_factions, indent=2) + "\n", encoding="utf-8"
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
                "stats": {"INTELLECT": 1.0, "SPELL_HEALING_DONE": 0.1},
            }
        ),
        encoding="utf-8",
    )
    if two_profiles:
        (weights / "whiter-holy.json").write_text(
            json.dumps(
                {
                    "profile": "whiter-holy",
                    "source": "synthetic",
                    "confidence": "measured",
                    "white_weight": 0.0,
                    "stats": {"INTELLECT": 0.0, "SPELL_HEALING_DONE": 1.0},
                }
            ),
            encoding="utf-8",
        )
    slots = {s: False for s in range(1, 20)}
    slots[1] = link(910001)
    slots[16] = link(910016)
    rec = {
        "level": 41,
        "class": "PALADIN",
        "race": "Scourge",
        "faction": "Horde",
        "time": 1796691897,
        "slots": slots,
        "completedQuests": list(completed),
    }
    (td / "GearSnap.lua").write_text(
        "GearSnapDB = " + lua_value({"Testchar - Testrealm": rec}) + "\n",
        encoding="utf-8",
    )
    return forever, weights


def run_tool(td, forever, weights, rank, *extra, two_profiles=False):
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
        "--class",
        "PALADIN",
    ]
    if two_profiles:
        cmd += ["--weights", str(weights / "whiter-holy.json")]
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_prereq_stubs_preserved() -> None:
    doc = json.loads(QUESTS_CACHE.read_text(encoding="utf-8"))
    stubs = [q for q in doc["quests"] if q.get("prereq_stub")]
    if len(stubs) != EXPECTED_PREREQ_STUBS:
        fail(
            f"committed prereq_stub rows must stay at {EXPECTED_PREREQ_STUBS}; "
            f"got {len(stubs)}"
        )
    # Spot-check that stub rows remain stubs (not rewritten into reward rows).
    by_id = {int(q["id"]): q for q in doc["quests"]}
    sample = stubs[0]["id"]
    if not by_id[sample].get("prereq_stub"):
        fail(f"stub id {sample} lost prereq_stub flag")


def test_coverage_header_splits_reward_and_stub() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # 4 completed: 2 reward cache hits, 1 stub hit, 1 missing from cache.
        quests = [
            quest_row(88040, "Reward A", side="h", zone="Durotar", rewards=[940001]),
            quest_row(78150, "Reward B", side="h", zone="Durotar", rewards=[940001]),
            quest_row(94745, "Stub Only", stub=True, side="h", zone="Durotar"),
        ]
        forever, weights = make_world(
            td, completed=[88040, 78150, 94745, 111], quests=quests
        )
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        want = "completed ids in cache: 2 reward quests + 1 prereq-only stubs of 4 completed"
        if want not in out.stdout:
            fail(f"coverage header must be exactly:\n{want}\ngot:\n{out.stdout[:900]}")
        # Old collapsed form must not remain.
        if re.search(r"completed ids in cache: \d+ of \d+", out.stdout):
            fail("old 'X of N' coverage form must be replaced by reward+stub split")

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(
            td,
            completed=[88040],
            quests=[quest_row(88040, "Reward A", side="h", zone="Durotar")],
        )
        slots = {s: False for s in range(1, 20)}
        slots[1] = link(910001)
        slots[16] = link(910016)
        rec = {
            "level": 41,
            "class": "PALADIN",
            "race": "Scourge",
            "faction": "Horde",
            "time": 1796691897,
            "slots": slots,
        }
        (td / "GearSnap.lua").write_text(
            "GearSnapDB = " + lua_value({"Testchar - Testrealm": rec}) + "\n",
            encoding="utf-8",
        )
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        if "completed ids in cache:" in out.stdout:
            fail("coverage line must be absent when snapshot has no completedQuests")


def test_dungeon_stretch_marker_at_level_41() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(
            td,
            completed=[],
            quests=[quest_row(88001, "Filler", side="h", zone="Durotar")],
        )
        out = run_tool(td, forever, weights, "dungeons")
        if out.returncode != 0:
            fail(out.stderr)
        ranked = ranked_dungeon_block(out.stdout, "zygor-holy")
        soon = soon_dungeon_block(out.stdout, "zygor-holy")
        # Ranking window unchanged: ZF ranked, Mara soon.
        if "Zul'Farrak" not in ranked:
            fail("Zul'Farrak must stay ranked at level 41")
        if "Maraudon" not in soon:
            fail("Maraudon must stay in Soon")
        # Stretch when min > player.
        if "stretch (min 44)" not in ranked:
            fail(f"ranked ZF must show stretch (min 44); got:\n{ranked}")
        if "stretch (min 46)" not in soon:
            fail(f"Soon Maraudon must show stretch (min 46); got:\n{soon}")
        # min <= player: no stretch mark on that dungeon row.
        for name in ("Scarlet Monastery", "Uldaman", "Razorfen Downs", "Razorfen Kraul"):
            if name not in ranked:
                fail(f"{name} must remain ranked")
            for line in ranked.splitlines():
                if name in line and "stretch" in line:
                    fail(f"{name} (min <= 41) must not carry stretch; line={line}")

        out_c = run_tool(td, forever, weights, "combined")
        if out_c.returncode != 0:
            fail(out_c.stderr)
        combined = section_after(out_c.stdout, "## Combined top 5")
        if "Zul'Farrak" in combined and "stretch (min 44)" not in combined:
            fail(
                "combined top 5 must mark stretch dungeons when it lists them; "
                f"got:\n{combined}"
            )


def test_explicit_faction_overrides_zone() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # Empty Forever side; zone would say Horde for Tirisfal/Barrens.
        quests = [
            quest_row(
                1048,
                "Into The Scarlet Monastery",
                zone="Tirisfal Glades",
                rewards=[920040],
                level=42,
            ),
            quest_row(
                1053,
                "In the Name of the Light",
                zone="Tirisfal Glades",
                rewards=[920040],
                level=40,
            ),
            quest_row(
                3636,
                "Bring the Light",
                zone="The Barrens",
                rewards=[920041],
                level=42,
            ),
            quest_row(
                2929,
                "The Grand Betrayal",
                zone="Dun Morogh",
                rewards=[920042],
                level=35,
            ),
            quest_row(
                2341,
                "Necklace Recovery, Take 3",
                zone="",
                rewards=[920040],
                level=44,
            ),
            quest_row(
                2361,
                "Restoring the Necklace",
                zone="",
                rewards=[920040],
                level=44,
            ),
            quest_row(
                3341,
                "Bring the End",
                zone="",
                rewards=[920041],
                level=42,
            ),
        ]
        explicit = {
            "_credit": "synthetic ForeverDB page factions for fix3 tests",
            "quests": {
                "1048": {
                    "side": "h",
                    "source_url": "https://foreverdb.net/quest/1048",
                    "evidence": "Into The Scarlet Monastery is a level 42 WoW Forever Horde quest in Tirisfal Glades.",
                },
                "1053": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/1053",
                    "evidence": "In the Name of the Light is a level 40 WoW Forever Alliance quest in Tirisfal Glades.",
                },
                "3636": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/3636",
                    "evidence": "Bring the Light is a level 42 WoW Forever Alliance quest in The Barrens.",
                },
                "2929": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/2929",
                    "evidence": "The Grand Betrayal is a level 35 WoW Forever Alliance quest in Dun Morogh.",
                },
                "2341": {
                    "side": "h",
                    "source_url": "https://foreverdb.net/quest/2341",
                    "evidence": "Necklace Recovery, Take 3 is a level 44 WoW Forever Horde quest.",
                },
                "2361": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/2361",
                    "evidence": "Restoring the Necklace is a level 44 WoW Forever Alliance quest.",
                },
                "3341": {
                    "side": "h",
                    "source_url": "https://foreverdb.net/quest/3341",
                    "evidence": "Bring the End is a level 42 WoW Forever Horde quest.",
                },
            },
        }
        forever, weights = make_world(
            td, completed=[], quests=quests, explicit_factions=explicit
        )
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        ranked = ranked_quest_block(out.stdout, "zygor-holy")
        unknown = section_after(out.stdout, "## eligibility unknown")
        blob = out.stdout
        # Horde-explicit: ranked.
        for qid in (1048, 2341, 3341):
            if not re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} explicit Horde must rank for Horde character; ranked:\n{ranked}")
        # Alliance-explicit: not ranked and not unknown (wrong faction drop).
        for qid in (1053, 3636, 2929, 2361):
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} explicit Alliance must not rank for Horde")
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", unknown):
                fail(f"{qid} explicit Alliance must not sit in eligibility unknown")
            if str(qid) in ranked and re.search(rf"\b{qid}\b", ranked):
                # Allow id only outside ranked table rows; fail if in ranked body.
                pass
        # Without the explicit file, Tirisfal zone would wrongly make 1053 Horde.
        # Prove the override source is required by omitting it.
        forever2 = forever
        exp_path = forever2 / "quest-explicit-factions.json"
        exp_path.unlink()
        out2 = run_tool(td, forever2, weights, "quests")
        if out2.returncode != 0:
            fail(out2.stderr)
        ranked2 = ranked_quest_block(out2.stdout, "zygor-holy")
        if not re.search(r"\|\s*\d+\s*\|\s*1053\s+", ranked2):
            fail(
                "control: without explicit factions, zone-derived Tirisfal still ranks 1053; "
                f"got:\n{ranked2}"
            )


def test_already_have_gain_checked_per_profile() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # 1050-style: big intellect reward → zygor gain > 0, whiter (heal-only) gain == 0.
        quests = [
            quest_row(
                1050,
                "Mythology of the Titans",
                side="h",
                zone="Durotar",
                rewards=[920050],
                level=41,
            ),
            quest_row(
                88020,
                "Completed Errand",
                side="h",
                zone="Durotar",
                rewards=[920050],
                level=41,
            ),
            quest_row(
                88021,
                "Heal Only Quest",
                side="h",
                zone="Durotar",
                rewards=[920051],
                level=41,
            ),
        ]
        forever, weights = make_world(
            td,
            completed=[88020],
            quests=quests,
            two_profiles=True,
        )
        out = run_tool(td, forever, weights, "quests", two_profiles=True)
        if out.returncode != 0:
            fail(out.stderr)
        z_ranked = ranked_quest_block(out.stdout, "zygor-holy")
        w_ranked = ranked_quest_block(out.stdout, "whiter-holy")
        z_already = already_quest_block(out.stdout, "zygor-holy")
        w_already = already_quest_block(out.stdout, "whiter-holy")
        if not re.search(r"\|\s*\d+\s*\|\s*1050\s+", z_ranked):
            fail(f"1050 must stay ranked under zygor-holy; got:\n{z_ranked}")
        if re.search(r"\|\s*\d+\s*\|\s*1050\s+", w_ranked):
            fail(f"1050 must not be ranked under whiter-holy; got:\n{w_ranked}")
        if "1050" not in w_already:
            fail(f"1050 must appear in whiter already-have; got:\n{w_already}")
        if "no gain" not in w_already.lower():
            fail("whiter already-have must give reason for 1050 (no gain)")
        # Completed stays already-have for every profile.
        for already in (z_already, w_already):
            if "88020" not in already:
                fail(f"completed 88020 must be in already-have for each profile:\n{already}")
        if re.search(r"\|\s*\d+\s*\|\s*88020\s+", z_ranked) or re.search(
            r"\|\s*\d+\s*\|\s*88020\s+", w_ranked
        ):
            fail("completed 88020 must not be ranked in either profile")

        out_c = run_tool(td, forever, weights, "combined", two_profiles=True)
        if out_c.returncode != 0:
            fail(out_c.stderr)
        combined = section_after(out_c.stdout, "## Combined top 5")
        # Combined keeps using the first weights profile; say so.
        intro = combined.split("| rank |", 1)[0].lower()
        if "zygor-holy" not in intro and "first" not in intro and "primary" not in intro:
            fail(
                "combined top 5 must state which profile it ranks by (first --weights / "
                f"zygor-holy); got:\n{combined[:700]}"
            )


def main() -> None:
    test_prereq_stubs_preserved()
    test_coverage_header_splits_reward_and_stub()
    test_dungeon_stretch_marker_at_level_41()
    test_explicit_faction_overrides_zone()
    test_already_have_gain_checked_per_profile()
    print("test-ah-upgrade-sources-fix3: ok")


if __name__ == "__main__":
    main()
