#!/usr/bin/env python3
"""Fix-round-5: Ret two-hand rule, Zygor armor rule, tooltip stats, zygor-ret weights.

Synthetic fixtures only. Expected to FAIL on 3df6894 and PASS after the fix.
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
WEIGHTS_RET = ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"


def load_ah():
    # tools/ah-upgrades has no .py suffix; SourceFileLoader is required.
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
        "source": "synthetic fix5",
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


def holy_weights() -> dict:
    return {
        "profile": "zygor-holy",
        "source": "synthetic",
        "confidence": "measured",
        "white_weight": 0.0,
        # Holy: positive cloth/leather/mail (no armor penalty). Zygor Item-Statweights.lua Holy.
        "itemtypes": {"CLOTH": 1, "LEATHER": 1, "MAIL": 1, "PLATE": 40, "SHIELD": 1},
        "stats": {"INTELLECT": 1.0, "SPELL_HEALING_DONE": 0.1, "STRENGTH": 0.01},
    }


def make_world(td: Path, *, level=41, worn_mh=950016):
    """Two-hand worn MH; dungeon/quest shields and leather armor as Ret bait."""
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)
    catalog = {
        # worn
        950001: tooltip("Worn Plate Helm", {"str": 2, "cid": 4, "sub": 4, "inv": 1}),
        950016: tooltip(
            "Worn Greatsword",
            {"str": 1, "dps": 20.0, "cid": 2, "sub": 8, "inv": 17},
        ),
        950017: tooltip(
            "Worn Onehand",
            {"str": 1, "dps": 15.0, "cid": 2, "sub": 7, "inv": 21},
        ),
        # dungeon / quest shields (off hand) — strong str so they would rank without the rule
        960010: tooltip(
            "Savage Boars Guard",
            {"str": 40, "cid": 4, "sub": 6, "inv": 14},
            req=30,
        ),
        960011: tooltip(
            "Aegis of the Scarlet Commander",
            {"str": 38, "cid": 4, "sub": 6, "inv": 14},
            req=30,
        ),
        # quest-only shield (sole reward)
        960012: tooltip(
            "Thornwoven Shield",
            {"str": 35, "cid": 4, "sub": 6, "inv": 14},
            req=30,
        ),
        # leather armor (Ret armor rule)
        960020: tooltip(
            "Grimtotem Naturalists Tunic",
            {"str": 50, "agi": 20, "cid": 4, "sub": 2, "inv": 5},
            req=30,
        ),
        960021: tooltip(
            "Bloodstained Pants",
            {"str": 45, "agi": 15, "cid": 4, "sub": 2, "inv": 7},
            req=30,
        ),
        # plate chest that should still rank for Ret
        960030: tooltip(
            "Plate Chest Upgrade",
            {"str": 12, "cid": 4, "sub": 4, "inv": 5},
            req=30,
        ),
        # cloak (excluded from armor rule) with str
        960031: tooltip(
            "Cloak of Strength",
            {"str": 20, "cid": 4, "sub": 1, "inv": 16},
            req=30,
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
                                        "item_id": 960021,
                                        "drop_pct": 18,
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
            "rewards_choice": [960012],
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
        {
            "id": 98002,
            "title": "Cloak Quest",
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
            "rewards_choice": [960031],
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
    (weights / "zygor-holy.json").write_text(json.dumps(holy_weights()), encoding="utf-8")
    slots = {s: False for s in range(1, 20)}
    slots[1] = link(950001)
    slots[5] = False
    slots[7] = False
    slots[15] = False
    slots[16] = link(worn_mh)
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


def run_tool(td, forever, weights, rank, weight_file="zygor-ret.json", *extra):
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
        str(weights / weight_file),
        "--class",
        "PALADIN",
    ]
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_twohand_excludes_offhands_in_sources() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td, worn_mh=950016)
        for rank in ("dungeons", "quests", "combined"):
            out = run_tool(td, forever, weights, rank)
            if out.returncode != 0:
                fail(f"{rank} failed: {out.stderr or out.stdout}")
            blob = out.stdout
            if rank == "dungeons":
                ranked = ranked_dungeon_block(blob, "zygor-ret")
                if "Savage Boars Guard" in ranked or "Aegis of the Scarlet Commander" in ranked:
                    fail(f"two-hand worn: shields must leave dungeon ranked table:\n{ranked}")
                if "Plate Chest Upgrade" not in ranked:
                    fail(f"plate chest must still rank in dungeons:\n{ranked}")
            if rank == "quests":
                ranked = ranked_quest_block(blob, "zygor-ret")
                already = already_quest_block(blob, "zygor-ret")
                if "Thornwoven Shield" in ranked or re.search(r"\|\s*\d+\s*\|\s*97003\s+", ranked):
                    fail(f"quest 97003 sole shield must not be ranked with 2H worn:\n{ranked}")
                # Report destination: existing already-have / no gain (do not invent a section).
                if "97003" not in already and "Thornwoven" not in already and "no gain" not in already.lower():
                    # Accept either row id in already-have or an explicit skip note naming the rule.
                    if "offhand" not in blob.lower() and "two-hand" not in blob.lower() and "twohand" not in blob.lower():
                        fail(
                            "quest 97003 (sole off-hand under two-hand rule) must land in "
                            "## already have (no gain) or be noted via the two-hand skip; "
                            f"already:\n{already}\nstdout head:\n{blob[:1500]}"
                        )
                if not re.search(r"\|\s*\d+\s*\|\s*98001\s+", ranked):
                    fail(f"plate quest 98001 must stay ranked:\n{ranked}")
            if rank == "combined":
                combined = section_after(blob, "## Combined top 5")
                # Combined dump appends dungeon/quest sections under =====; excluded
                # quest rows may name shields. Only the combined table must be clear.
                stop = combined.find("=====")
                combined_only = combined if stop < 0 else combined[:stop]
                for bad in ("Savage Boars Guard", "Aegis of the Scarlet Commander", "Thornwoven Shield"):
                    if bad in combined_only:
                        fail(f"combined top 5 must exclude {bad}:\n{combined_only}")

        # One-hand worn: shields may rank again.
        forever2, weights2 = make_world(td / "oh", worn_mh=950017)
        out = run_tool(td / "oh", forever2, weights2, "dungeons")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        ranked = ranked_dungeon_block(out.stdout, "zygor-ret")
        if "Savage Boars Guard" not in ranked and "Aegis of the Scarlet Commander" not in ranked:
            fail(f"one-hand worn: a shield should be able to rank:\n{ranked}")


def test_armor_rule_ret_excludes_leather_holy_keeps() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        out = run_tool(td, forever, weights, "quests", "zygor-ret.json")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        ranked = ranked_quest_block(out.stdout, "zygor-ret")
        if re.search(r"\|\s*\d+\s*\|\s*92878\s+", ranked) or "Grimtotem" in ranked:
            fail(
                "Ret at 41 must not rank leather quest 92878 (Zygor IsUpgrade rejects "
                f"cloth/leather/mail past level 40):\n{ranked}"
            )
        if "Plate Chest Quest" not in ranked and not re.search(r"\|\s*\d+\s*\|\s*98001\s+", ranked):
            fail(f"plate quest must remain ranked for Ret:\n{ranked}")
        # Cloaks are excluded from Zygor's armor adjustment / validity gate.
        if "Cloak Quest" not in ranked and not re.search(r"\|\s*\d+\s*\|\s*98002\s+", ranked):
            fail(f"cloak quest must remain ranked (INVTYPE_CLOAK excluded):\n{ranked}")

        out_d = run_tool(td, forever, weights, "dungeons", "zygor-ret.json")
        if out_d.returncode != 0:
            fail(out_d.stderr or out_d.stdout)
        d_ranked = ranked_dungeon_block(out_d.stdout, "zygor-ret")
        if "Bloodstained Pants" in d_ranked:
            fail(f"Ret dungeon view must drop leather pants:\n{d_ranked}")

        ah = load_ah()
        w_ret = ret_weights()
        w_holy = holy_weights()
        # Score multiplier path at level 41 (grace): x0.9 when still scored.
        # Validity gate is the upgrade exclusion; multiplier still matches GetItemScore.
        if not hasattr(ah, "armor_score_multiplier") or not hasattr(ah, "armor_valid_now"):
            fail("tools/ah-upgrades must expose armor_score_multiplier and armor_valid_now")
        if ah.armor_valid_now(w_ret, 41, 4, 2, 5) is not False:
            fail("Ret leather at 41 must be armor_valid_now=False (Zygor IsValidItem)")
        if ah.armor_valid_now(w_holy, 41, 4, 2, 5) is not True:
            fail("Holy leather at 41 must stay valid (no negative itemtypes)")
        if ah.armor_valid_now(w_ret, 41, 4, 1, 16) is not True:
            fail("cloak must stay valid under Ret armor rule")
        m = ah.armor_score_multiplier(w_ret, 41, 4, 2, 5)
        if abs(m - 0.9) > 1e-9:
            fail(f"Ret leather at 41 GetItemScore grace multiplier must be 0.9, got {m}")
        if abs(ah.armor_score_multiplier(w_holy, 41, 4, 2, 5) - 1.0) > 1e-9:
            fail("Holy must not apply armor score penalty")
        # Cite Zygor in tool output when the rule fires.
        cite_blob = out.stdout + out.stderr + out_d.stdout + out_d.stderr
        if "Item-ItemScore.lua" not in cite_blob:
            fail(
                "output must cite Zygor Item-ItemScore.lua when Ret armor rule applies; "
                f"head:\n{out.stdout[:1200]}"
            )


def test_parse_tooltip_stats() -> None:
    ah = load_ah()
    parse = ah.parse_tooltip

    ap_html = (
        '<b class="q2">AP Stick</b>Equip: +45 Attack Power.'
        "Requires Level <!--rlvl-->40<br>"
    )
    hit_html = (
        '<b class="q2">Hit Stick</b>Equip: Improves your chance to hit by 1%.'
        "Requires Level <!--rlvl-->40<br>"
    )
    crit_equip = (
        '<b class="q2">Crit Stick</b>Equip: Improves your chance to get a critical strike by 2%.'
        "Requires Level <!--rlvl-->40<br>"
    )
    crit_set = (
        '<b class="q2">Set Piece</b>'
        "<!--set-start-->(6) Set: Improves your chance to get a critical strike by 2%."
        "<!--set-end-->Requires Level <!--rlvl-->40<br>"
    )
    # Real item crit without Equip: prefix (must count once set block is stripped).
    crit_plain = (
        '<b class="q2">Plain Crit</b>Improves your chance to get a critical strike by 1%.'
        "Requires Level <!--rlvl-->40<br>"
    )
    sd_html = (
        '<b class="q2">SD Stick</b>Equip: Increases damage done by up to 22.'
        "Requires Level <!--rlvl-->40<br>"
    )
    heal_html = (
        '<b class="q2">Heal Stick</b>Equip: Increases healing done by up to 40 and damage done by up to 14.'
        "Requires Level <!--rlvl-->40<br>"
    )
    heal_only = (
        '<b class="q2">Heal Only</b>Equip: Increases healing done by up to 55.'
        "Requires Level <!--rlvl-->40<br>"
    )
    cond_ap = (
        '<b class="q2">Cond AP</b>Equip: +20 Attack Power when fighting Undead.'
        "Requires Level <!--rlvl-->40<br>"
    )

    ap = parse(ap_html)["stats"]
    if ap.get("ATTACK_POWER") != 45:
        fail(f"ATTACK_POWER 45 expected, got {ap}")
    hit = parse(hit_html)["stats"]
    if hit.get("HIT") != 1:
        fail(f"HIT 1 expected, got {hit}")
    ce = parse(crit_equip)["stats"]
    if ce.get("CRIT_SPELL") != 2:
        fail(f"Equip crit must parse to CRIT_SPELL, got {ce}")
    cs = parse(crit_set)["stats"]
    if cs.get("CRIT_SPELL") or cs.get("CRIT"):
        fail(f"set-bonus crit must NOT count as item stats, got {cs}")
    cp = parse(crit_plain)["stats"]
    if cp.get("CRIT_SPELL") != 1:
        fail(f"non-Equip item crit (set-stripped) must parse to CRIT_SPELL, got {cp}")
    sd = parse(sd_html)["stats"]
    if sd.get("SPELL_DAMAGE_DONE") != 22:
        fail(f"SPELL_DAMAGE_DONE 22 expected, got {sd}")
    both = parse(heal_html)["stats"]
    if both.get("SPELL_HEALING_DONE") != 40:
        fail(f"Holy SPELL_HEALING_DONE must stay 40, got {both}")
    if both.get("SPELL_DAMAGE_DONE") != 14:
        fail(f"paired damage side must parse SPELL_DAMAGE_DONE 14, got {both}")
    ho = parse(heal_only)["stats"]
    if ho.get("SPELL_HEALING_DONE") != 55:
        fail(f"heal-only must keep SPELL_HEALING_DONE, got {ho}")
    if "SPELL_DAMAGE_DONE" in ho:
        fail(f"heal-only must not invent SPELL_DAMAGE_DONE, got {ho}")
    cap = parse(cond_ap)["stats"]
    if "ATTACK_POWER" in cap:
        fail(f"conditional Attack Power when/against/vs must not parse, got {cap}")


def test_zygor_ret_profile_committed() -> None:
    if not WEIGHTS_RET.is_file():
        fail(f"missing committed Ret weights profile at {WEIGHTS_RET}")
    w = json.loads(WEIGHTS_RET.read_text(encoding="utf-8"))
    if w.get("profile") != "zygor-ret":
        fail(f"profile name must be zygor-ret, got {w.get('profile')!r}")
    for key in ("source", "confidence", "white_weight", "stats", "mapping"):
        if key not in w:
            fail(f"zygor-ret.json lacks {key!r}")
    if "Item-Statweights.lua" not in w["source"] and "Zygor" not in w["source"]:
        fail(f"source must cite Zygor Item-Statweights.lua, got {w['source']!r}")
    stats = w["stats"]
    if abs(float(stats.get("HASTE", -1)) - 0.04) > 1e-9:
        fail(f"HASTE must be Lua-later-wins 0.04, got {stats.get('HASTE')}")
    if abs(float(stats.get("DAMAGE_PER_SECOND", 0)) - 5.4) > 1e-9:
        fail("DAMAGE_PER_SECOND 5.4 required so white_weight is not added")
    if abs(float(stats.get("SPELL_HEALING_DONE", 1)) - 0.0) > 1e-9:
        fail("SPELL_HEALING_DONE must be forced to 0 for Ret")
    itemtypes = w.get("itemtypes") or {}
    for k in ("CLOTH", "LEATHER", "MAIL"):
        if itemtypes.get(k) != -40:
            fail(f"itemtypes[{k}] must be -40 (armor rule modeled), got {itemtypes.get(k)}")
    if itemtypes.get("PLATE") != 40:
        fail(f"itemtypes PLATE must be 40, got {itemtypes.get('PLATE')}")
    # Must not ship Zygor Lua source.
    for p in ROOT.rglob("Item-Statweights.lua"):
        if "ZygorGuidesViewer" in str(p) or p.name == "Item-Statweights.lua":
            # only fail if under this repo commit path excluding ignored game trees
            rel = p.relative_to(ROOT)
            if str(rel).startswith(("tools/", "scripts/", "profiles/")):
                fail(f"do not commit Zygor Lua source: {rel}")


def main() -> None:
    test_parse_tooltip_stats()
    test_twohand_excludes_offhands_in_sources()
    test_armor_rule_ret_excludes_leather_holy_keeps()
    test_zygor_ret_profile_committed()
    print("test-ah-upgrade-sources-fix5: ok")


if __name__ == "__main__":
    main()
