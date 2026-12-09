#!/usr/bin/env python3
"""Fix-round-4: wrong-faction quests list under ineligible (faction), not silent drop.

Synthetic fixtures only. Expected to FAIL on c95dd83 and PASS after the fix.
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


def ranked_quest_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
    if not chunk:
        return ""
    stop = -1
    for marker in (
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


def ineligible_faction_block(text: str, profile: str) -> str:
    chunk = section_after(text, f"## Quests ({profile}):")
    if not chunk:
        return ""
    next_profile = chunk.find("## Quests (", len(f"## Quests ({profile}):"))
    if next_profile > 0:
        chunk = chunk[:next_profile]
    return section_after(chunk, "## ineligible (faction)")


def quest_row(
    qid,
    title,
    *,
    side="",
    zone="",
    rewards=None,
    level=41,
    races_mask=None,
    classes_mask=None,
):
    return {
        "id": qid,
        "title": title,
        "level": level,
        "min_level": 1,
        "side": side,
        "races_mask": races_mask,
        "classes_mask": classes_mask,
        "zone": zone,
        "group_size": None,
        "elite_or_group": False,
        "prereqs": [],
        "rewards_given": [],
        "rewards_choice": rewards or [940001],
        "reward_source": "f",
        "forever_new": True,
        "chain_length": 1,
    }


def make_world(td: Path, *, quests, explicit_factions=None, level=41):
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        910001: tooltip("Worn Hood", {"int": 2, "inv": 1}),
        910016: tooltip("Worn Sword", {"int": 1, "cid": 2, "sub": 7, "inv": 21}),
        920040: tooltip("Tirisfal Hood", {"int": 25, "inv": 1}, req=30),
        920041: tooltip("Barrens Hood", {"int": 24, "inv": 1}, req=30),
        920042: tooltip("Dun Morogh Hood", {"int": 40, "inv": 1}, req=25),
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
                "zones": {
                    "Tirisfal Glades": "H",
                    "The Barrens": "H",
                    "Dun Morogh": "A",
                    "Durotar": "H",
                    "Elwynn Forest": "A",
                },
            }
        ),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps({"_credit": "synthetic", "dungeons": []}), encoding="utf-8"
    )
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
    slots = {s: False for s in range(1, 20)}
    slots[1] = link(910001)
    slots[16] = link(910016)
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


def run_tool(td, forever, weights, rank, *extra):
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
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def assert_ineligible_row(block: str, qid: int, title: str, faction: str, source_needle: str) -> None:
    if f"## ineligible (faction)" not in block and "ineligible (faction)" not in block:
        fail(f"missing ## ineligible (faction) section; got:\n{block[:800]}")
    # Prefer a table row that carries id + title together.
    lines = [ln for ln in block.splitlines() if re.search(rf"\b{qid}\b", ln)]
    if not lines:
        fail(f"{qid} missing from ineligible (faction) section:\n{block}")
    blob = "\n".join(lines)
    if title not in blob:
        fail(f"{qid} row must include title {title!r}; got:\n{blob}")
    if faction.lower() not in blob.lower():
        fail(f"{qid} row must name faction {faction!r}; got:\n{blob}")
    if source_needle.lower() not in blob.lower():
        fail(
            f"{qid} row must cite faction source containing {source_needle!r}; got:\n{blob}"
        )


def test_wrong_faction_lists_ineligible_with_source() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # HUMAN race bit = 1 (Alliance-only mask).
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
                88010,
                "Addon Side Alliance",
                side="a",
                zone="",
                rewards=[920040],
                level=40,
            ),
            quest_row(
                88011,
                "Races Mask Alliance",
                side="",
                zone="",
                races_mask=1,
                rewards=[920040],
                level=40,
            ),
            quest_row(
                88012,
                "Zone Alliance Only",
                side="",
                zone="Elwynn Forest",
                rewards=[920040],
                level=40,
            ),
            quest_row(
                88099,
                "Far Above Level Alliance",
                side="a",
                zone="",
                rewards=[920040],
                level=55,
            ),
        ]
        explicit = {
            "_credit": "synthetic ForeverDB page factions for fix4 tests",
            "quests": {
                "1048": {
                    "side": "h",
                    "source_url": "https://foreverdb.net/quest/1048",
                    "evidence": "Horde page",
                },
                "1053": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/1053",
                    "evidence": "Alliance page",
                },
                "3636": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/3636",
                    "evidence": "Alliance page",
                },
                "2929": {
                    "side": "a",
                    "source_url": "https://foreverdb.net/quest/2929",
                    "evidence": "Alliance page",
                },
            },
        }
        forever, weights = make_world(td, quests=quests, explicit_factions=explicit)
        out = run_tool(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        ranked = ranked_quest_block(out.stdout, "zygor-holy")
        inelig = ineligible_faction_block(out.stdout, "zygor-holy")
        if not inelig:
            fail(
                "expected ## ineligible (faction) (not ranked) under quests; "
                f"stdout:\n{out.stdout[:1200]}"
            )
        if "not ranked" not in inelig.lower():
            fail("ineligible (faction) heading must say not ranked")

        # Matching faction still ranks.
        if not re.search(r"\|\s*\d+\s*\|\s*1048\s+", ranked):
            fail(f"1048 Horde-explicit must remain ranked; ranked:\n{ranked}")

        # Explicit Alliance: listed ineligible with ForeverDB/explicit provenance.
        for qid, title in (
            (1053, "In the Name of the Light"),
            (3636, "Bring the Light"),
            (2929, "The Grand Betrayal"),
        ):
            if re.search(rf"\|\s*\d+\s*\|\s*{qid}\s+", ranked):
                fail(f"{qid} must not be ranked")
            assert_ineligible_row(
                inelig,
                qid,
                title,
                "Alliance",
                "explicit (quest-explicit-factions.json / ForeverDB page)",
            )

        # Addon side / races_mask / zone derivation each cite their source.
        assert_ineligible_row(
            inelig, 88010, "Addon Side Alliance", "Alliance", "side (addon)"
        )
        assert_ineligible_row(
            inelig, 88011, "Races Mask Alliance", "Alliance", "races_mask (addon)"
        )
        assert_ineligible_row(
            inelig, 88012, "Zone Alliance Only", "Alliance", "zone (zones.json)"
        )

        # Level window still runs before faction listing: far-above quest stays out.
        if "88099" in inelig or "Far Above Level Alliance" in inelig:
            fail(
                "wrong-faction quest outside the level window must stay omitted "
                f"(level filter before faction list); got:\n{inelig}"
            )

        out_c = run_tool(td, forever, weights, "combined")
        if out_c.returncode != 0:
            fail(out_c.stderr or out_c.stdout)
        combined = section_after(out_c.stdout, "## Combined top 5")
        for qid in (1053, 3636, 2929, 88010, 88011, 88012):
            if f"Quest {qid}" in combined:
                fail(f"{qid} must stay out of combined top 5; got:\n{combined}")


def main() -> None:
    test_wrong_faction_lists_ineligible_with_source()
    print("test-ah-upgrade-sources-fix4: ok")


if __name__ == "__main__":
    main()
