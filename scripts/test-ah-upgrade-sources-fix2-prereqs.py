#!/usr/bin/env python3
"""Fix-round-2 item 9: quest prereq chain walk + completed coverage header.

Synthetic fixtures only. Expected to FAIL on c0ac1a8 and PASS after the fix.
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


def ranked_quest_block(text: str, profile: str = "zygor-holy") -> str:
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


def make_world(td: Path, completed: list[int]):
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
        910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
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
        json.dumps({"_credit": "synthetic", "zones": {"Durotar": "H"}}),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps({"_credit": "synthetic", "dungeons": []}), encoding="utf-8"
    )

    def q(
        qid,
        title,
        prereqs,
        *,
        side="h",
        rewards=None,
        level=41,
        stub=False,
    ):
        row = {
            "id": qid,
            "title": title,
            "level": level,
            "min_level": 1,
            "side": side,
            "races_mask": None,
            "classes_mask": None,
            "zone": "Durotar",
            "group_size": None,
            "elite_or_group": False,
            "prereqs": prereqs,
            "rewards_given": [],
            "rewards_choice": [] if stub else (rewards or [940001]),
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1 + len(prereqs),
        }
        if stub:
            row["prereq_stub"] = True
        return row

    # Mirrors Ash/Cole examples in synthetic ids:
    # 95063 needs 94965 (cached, not completed)
    # 79536 needs 78150 (cached, not completed)
    # 94768 needs 94745+94748; 94745 cached stub, 99901 missing -> prereqs unknown for 88099
    quests = [
        q(78150, "Friend of the Library", [], level=20),
        q(79536, "Greater Friend of the Library", [78150], level=35),
        q(94965, "Bloodmaster mid", [], level=44),
        q(95063, "Bloodmaster final", [94965], level=45),
        q(94745, "Carving a Path stub", [], stub=True, level=44),
        q(94768, "Bring Me His Head", [94745, 94748], level=46),
        # 94748 deliberately absent from cache -> 94768 prereqs unknown
        q(88050, "Ready Chain End", [88040], level=41),
        q(88040, "Ready Chain Mid", [], level=40),
    ]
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
    weights = td / "weights"
    weights.mkdir()
    (weights / "zygor-holy.json").write_text(
        json.dumps(
            {
                "profile": "zygor-holy",
                "source": "synthetic",
                "confidence": "measured",
                "white_weight": 0.0,
                "stats": {"INTELLECT": 1.0},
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


def run_tool(td, forever, weights, rank="quests"):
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
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_prereq_chain_needs_and_unknown() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # 88040 completed so 88050 is available; library/bloodmaster prereqs not done.
        forever, weights = make_world(td, completed=[88040, 111, 222, 333])
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        ranked = ranked_quest_block(out.stdout)
        blocked = section_after(out.stdout, "## prereqs incomplete")
        if not blocked:
            # allow alternate heading wording that still names prereqs
            for alt in ("## prereq", "prereqs unknown", "needs "):
                if alt in out.stdout.lower():
                    blocked = out.stdout
                    break
        if "needs" not in out.stdout.lower() and "prereqs unknown" not in out.stdout.lower():
            fail(f"expected prereq status marks in output, got:\n{out.stdout}")

        # Incomplete direct prereq.
        if re.search(r"\|\s*\d+\s*\|\s*95063\s+", ranked):
            fail("95063 must not be ranked when 94965 is incomplete")
        if "95063" not in out.stdout or "needs 94965" not in out.stdout.replace(" ", " "):
            fail("95063 must be marked needs 94965 first")
        if re.search(r"\|\s*\d+\s*\|\s*79536\s+", ranked):
            fail("79536 must not be ranked when 78150 is incomplete")
        if "needs 78150" not in out.stdout:
            fail("79536 must be marked needs 78150 first")

        # Missing cache link on the chain.
        if re.search(r"\|\s*\d+\s*\|\s*94768\s+", ranked):
            fail("94768 must not be ranked when 94748 is missing from cache")
        if "prereqs unknown" not in out.stdout.lower():
            fail("94768 must be marked prereqs unknown")

        # Satisfied chain ranks.
        if not re.search(r"\|\s*\d+\s*\|\s*88050\s+", ranked):
            fail("88050 must rank when 88040 is completed")


def test_completed_coverage_header() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # 4 completed ids; only 88040 and 78150 exist in quest cache (2 of 4).
        forever, weights = make_world(td, completed=[88040, 78150, 111, 222])
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr)
        want = (
            "completed ids in cache: 2 reward quests + 0 prereq-only stubs of 4 completed"
        )
        if want not in out.stdout:
            fail(
                f"header must show {want!r} when snapshot has completedQuests; "
                f"got:\n{out.stdout[:800]}"
            )

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td, completed=[88040])
        # Snapshot with no completedQuests key at all.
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


def main() -> None:
    test_prereq_chain_needs_and_unknown()
    test_completed_coverage_header()
    print("test-ah-upgrade-sources-fix2-prereqs: ok")


if __name__ == "__main__":
    main()
