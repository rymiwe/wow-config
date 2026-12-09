#!/usr/bin/env python3
"""Fix-round-2 items 7-8: combined single-upgrade scale, already-have quests.

Synthetic fixtures only. Expected to FAIL on 759da06 and PASS after the fix.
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


def write_catalog(forever: Path, catalog: dict) -> None:
    items = forever / "items"
    items.mkdir(parents=True)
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


def write_weights(td: Path) -> Path:
    weights = td / "weights"
    weights.mkdir()
    (weights / "zygor-holy.json").write_text(
        json.dumps(
            {
                "profile": "zygor-holy",
                "source": "synthetic",
                "confidence": "measured",
                "white_weight": 0.0,
                "stats": {"INTELLECT": 1.0, "SPELL_HEALING_DONE": 0.5, "STAMINA": 0.2},
            }
        ),
        encoding="utf-8",
    )
    return weights


def write_gearsnap(td: Path, slots: dict, completed=None) -> None:
    full = {s: False for s in range(1, 20)}
    full.update(slots)
    rec = {
        "level": 41,
        "class": "PALADIN",
        "race": "Scourge",
        "faction": "Horde",
        "time": 1796691897,
        "slots": full,
        "completedQuests": list(completed or []),
    }
    (td / "GearSnap.lua").write_text(
        "GearSnapDB = " + lua_value({"Testchar - Testrealm": rec}) + "\n",
        encoding="utf-8",
    )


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


def ranked_quest_block(text: str, profile: str = "zygor-holy") -> str:
    hdr = f"## Quests ({profile}):"
    chunk = section_after(text, hdr)
    if not chunk:
        return ""
    for stop_h in (
        "## eligibility unknown",
        "## already have",
        "===== ",
    ):
        stop = chunk.find(stop_h)
        if stop >= 0:
            chunk = chunk[:stop]
            break
    return chunk


def test_combined_ranks_by_best_single_upgrade() -> None:
    """A quest with a bigger single-item gain must beat a dungeon that only wins on E[sum].

    Dungeon: five 100% drops of +10 int each -> expected sum 50, best single 10.
    Quest: one reward of +40 int. Combined must rank the quest above the dungeon when
    using best-single scale, and show expected gain/run in its own column.
    """
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever = td / "forever"
        catalog = {
            910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
            910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
            930010: tooltip("Dungeon Chip", {"int": 12, "inv": 1}, req=30),  # +10 vs worn
            930040: tooltip("Quest Hood", {"int": 42, "inv": 1}, req=30),  # +40 vs worn
        }
        write_catalog(forever, catalog)
        (forever / "zones.json").write_text(
            json.dumps({"_credit": "synthetic", "zones": {"Durotar": "H"}}),
            encoding="utf-8",
        )
        bosses = []
        for i in range(5):
            bosses.append(
                {
                    "npc": i + 1,
                    "name": f"Boss {i + 1}",
                    "loot": [
                        {
                            "item_id": 930010,
                            "drop_pct": 100.0,
                            "drop_source": "f",
                            "kills": 10,
                            "drop_unknown": False,
                        }
                    ],
                }
            )
        (forever / "dungeons.json").write_text(
            json.dumps(
                {
                    "_credit": "synthetic",
                    "dungeons": [
                        {
                            "id": 1,
                            "name": "Sum Heavy Dungeon",
                            "level_min": 40,
                            "level_max": 45,
                            "zone_id": 1,
                            "zone_side": "C",
                            "horde_reachable": True,
                            "forever_flag": True,
                            "bosses": bosses,
                            "trash": [],
                        }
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
                    "quests": [
                        {
                            "id": 88001,
                            "title": "Single Upgrade Quest",
                            "level": 41,
                            "min_level": 30,
                            "side": "h",
                            "races_mask": None,
                            "classes_mask": None,
                            "zone": "Durotar",
                            "group_size": None,
                            "elite_or_group": False,
                            "prereqs": [],
                            "rewards_given": [],
                            "rewards_choice": [930040],
                            "reward_source": "f",
                            "forever_new": False,
                            "chain_length": 1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        weights = write_weights(td)
        write_gearsnap(td, {1: link(910001), 16: link(910016)}, completed=[])
        out = run_tool(td, forever, weights, "combined")
        if out.returncode != 0:
            fail(f"combined failed: {out.stderr}\n{out.stdout}")
        combined = section_after(out.stdout, "## Combined top 5")
        if not combined:
            fail("missing Combined top 5 section")
        # Intro text before the markdown table must state the ranking rule.
        intro = combined.split("| rank |", 1)[0].lower()
        if "best single" not in intro and "single-item" not in intro and "single item" not in intro:
            fail(
                "combined section intro must document ranking by each source's best "
                f"single-item upgrade; got:\n{combined[:600]}"
            )
        # Separate column for dungeon expected gain/run (not the rank key).
        table_hdr = ""
        for line in combined.splitlines():
            if line.startswith("| rank |"):
                table_hdr = line.lower()
                break
        if "expected" not in table_hdr:
            fail(f"combined table header must include an expected-gain column; got: {table_hdr!r}")
        q_pos = combined.find("Quest 88001")
        d_pos = combined.find("Sum Heavy Dungeon")
        if q_pos < 0:
            fail(f"quest must appear in combined top 5:\n{combined}")
        if d_pos < 0:
            fail(f"dungeon may still appear, but must be present or at least ranked below; got:\n{combined}")
        if not (q_pos < d_pos):
            fail(
                "Single Upgrade Quest (best +40) must rank above Sum Heavy Dungeon "
                f"(best single +10, high expected sum); got:\n{combined}"
            )


def test_already_have_or_completed_quests_section() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever = td / "forever"
        catalog = {
            910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
            279886: tooltip(
                "Sacrificial Sword",
                {"spi": 5, "sta": 8, "cid": 2, "sub": 7, "inv": 21},
                req=30,
            ),
            920023: tooltip("Known Horde Hood", {"int": 12, "inv": 1}, req=30),
            920099: tooltip("Weak Hood", {"int": 1, "inv": 1}, req=30),  # worse than worn
        }
        write_catalog(forever, catalog)
        gear = json.loads((forever / "items-gear.json").read_text(encoding="utf-8"))
        gear["items"]["279886"]["gear_stats_raw"] = {"6": 5, "7": 8}
        (forever / "items-gear.json").write_text(json.dumps(gear), encoding="utf-8")
        (forever / "zones.json").write_text(
            json.dumps({"_credit": "synthetic", "zones": {"Durotar": "H", "Stranglethorn Vale": "C"}}),
            encoding="utf-8",
        )
        (forever / "dungeons.json").write_text(
            json.dumps({"_credit": "synthetic", "dungeons": []}),
            encoding="utf-8",
        )
        (forever / "quests.json").write_text(
            json.dumps(
                {
                    "_credit": "synthetic",
                    "class_bits": {"PALADIN": 2},
                    "race_bits": {"SCOURGE": 16},
                    "quests": [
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
                            "rewards_choice": [279886],
                            "reward_source": "f",
                            "forever_new": True,
                            "chain_length": 5,
                        },
                        {
                            "id": 88010,
                            "title": "Already Done Errand",
                            "level": 41,
                            "min_level": 30,
                            "side": "h",
                            "races_mask": None,
                            "classes_mask": None,
                            "zone": "Durotar",
                            "group_size": None,
                            "elite_or_group": False,
                            "prereqs": [],
                            "rewards_given": [],
                            "rewards_choice": [920023],
                            "reward_source": "f",
                            "forever_new": False,
                            "chain_length": 1,
                        },
                        {
                            "id": 88011,
                            "title": "No Gain Hood Quest",
                            "level": 41,
                            "min_level": 30,
                            "side": "h",
                            "races_mask": None,
                            "classes_mask": None,
                            "zone": "Durotar",
                            "group_size": None,
                            "elite_or_group": False,
                            "prereqs": [],
                            "rewards_given": [],
                            "rewards_choice": [920099],
                            "reward_source": "f",
                            "forever_new": False,
                            "chain_length": 1,
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        weights = write_weights(td)
        # MH is already Sacrificial Sword (96078 reward). 88010 is completed.
        write_gearsnap(
            td,
            {1: link(910001), 16: link(279886)},
            completed=[88010],
        )
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        ranked = ranked_quest_block(out.stdout)
        already = section_after(out.stdout, "## already have")
        if not already:
            fail("expected an 'already have / completed' section")
        for qid in (96078, 88010, 88011):
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} must stay out of the ranked quest table, got:\n{ranked}")
            if str(qid) not in already:
                fail(f"{qid} must appear in already-have section:\n{already}")
        if "completed" not in already.lower():
            fail("completed quest must state reason 'completed'")
        if "already worn" not in already.lower() and "reward already worn" not in already.lower():
            fail("96078-style case must state reward already worn")
        if "no gain" not in already.lower():
            fail("worse-reward quest must state reason 'no gain'")
        # Must not look like a silent data gap for these ids.
        gaps = section_after(out.stdout, "Gaps:")
        for qid in (96078, 88010, 88011):
            if gaps and str(qid) in gaps and str(qid) not in already:
                fail(f"{qid} listed only as a gap, not in already-have")


def main() -> None:
    test_combined_ranks_by_best_single_upgrade()
    test_already_have_or_completed_quests_section()
    print("test-ah-upgrade-sources-fix2-scale: ok")


if __name__ == "__main__":
    main()
