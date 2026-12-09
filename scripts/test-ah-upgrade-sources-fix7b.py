#!/usr/bin/env python3
"""Fix-round-7B: --set keeps equipped bonus links; proc note; named set baselines; zygor-holy.

Synthetic fixtures only. Expected to FAIL on 2f6a301 and PASS after the fix.
One test per Ash item (3, 4, 5, 6). Do not commit real GearSnap or Ryan character data.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "ah-upgrades"
WEIGHTS_DIR = ROOT / "tools" / "ah-upgrades-weights"
HOLY_WEIGHTS = WEIGHTS_DIR / "zygor-holy.json"
RET_WEIGHTS = WEIGHTS_DIR / "zygor-ret.json"

BACK_ID = 970436
BACK_BONUS = 12751
BACK_BASE_NAME = "Twilight Cape"
BACK_SUFFIX_NAME = "Twilight Cape of the Bandit"
CAND_CAPE_ID = 970437
CAND_CAPE_NAME = "Scorpashi Cape"

WORN_2H_ID = 287005
WORN_2H_NAME = "Sword of Dismemberment"
CAND_2H_ID = 970501
CAND_2H_NAME = "Plain Steel Greatsword"

# Cole's measured PALADIN [1] Holy stats from Zygor Item-Statweights.lua.
COLE_HOLY_STATS = {
    "AGILITY": 0.05,
    "INTELLECT": 1,
    "MANA": 0.009,
    "SPIRIT": 0.28,
    "MANA_REGENERATION": 1.24,
    "SPELL_HEALING_DONE": 0.54,
    "CRIT_SPELL": 0.46,
    "HASTE": 0.39,
    "STAMINA": 0.5,
    "HEALTH": 0.05,
    "HEALTH_REGENERATION": 0.01,
    "ARMOR": 0.005,
    "DEFENSE_SKILL": 0.05,
    "DODGE": 0.05,
    "PARRY": 0.05,
    "BLOCK": 0.01,
    "FIRE_RESISTANCE": 0.04,
    "FROST_RESISTANCE": 0.04,
    "NATURE_RESISTANCE": 0.04,
    "SHADOW_RESISTANCE": 0.04,
    "ARCANE_RESISTANCE": 0.04,
}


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


def link(item_id: int, name: str = "Item", *, bonus: int | None = None) -> str:
    if bonus is None:
        return f"|cff1eff00|Hitem:{item_id}::::::::41:1486:::|h[{name}]|h|r"
    return (
        f"|cff1eff00|Hitem:{item_id}::::::::41:1486:::1:{bonus}|h[{name}]|h|r"
    )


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


def ret_weights() -> dict:
    return {
        "profile": "zygor-ret",
        "source": "synthetic fix7b",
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
    forever = td / "forever"
    items = forever / "items"
    items.mkdir(parents=True)

    # Base back (weak) vs bonus variant (stronger) vs candidate cape (between).
    catalog = {
        BACK_ID: tooltip(
            BACK_BASE_NAME,
            {"agi": 1, "sta": 1, "cid": 4, "sub": 1, "inv": 16},
            req=30,
        ),
        CAND_CAPE_ID: tooltip(
            CAND_CAPE_NAME,
            {"agi": 8, "sta": 4, "cid": 4, "sub": 1, "inv": 16},
            req=30,
        ),
        WORN_2H_ID: tooltip(
            WORN_2H_NAME,
            {"str": 1, "dps": 20.0, "cid": 2, "sub": 8, "inv": 17},
            req=30,
            extra=(
                "<td>Two-Hand</td>"
                "Chance on hit: Dismember the target, inflicting 335 to 1005 Physical damage."
            ),
        ),
        CAND_2H_ID: tooltip(
            CAND_2H_NAME,
            {"str": 20, "dps": 40.0, "cid": 2, "sub": 8, "inv": 17},
            req=30,
            extra="<td>Two-Hand</td>",
        ),
        950001: tooltip("Worn Plate Helm", {"str": 2, "cid": 4, "sub": 4, "inv": 1}),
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

    cache = td / "cache"
    cache.mkdir()
    for iid, rec in catalog.items():
        (cache / f"{iid}.json").write_text(json.dumps(rec), encoding="utf-8")
    # Exact bonus variant for the worn back: much stronger than base 970436.
    bonus_rec = tooltip(
        BACK_SUFFIX_NAME,
        {"agi": 12, "sta": 8, "cid": 4, "sub": 1, "inv": 16},
        req=30,
    )
    (cache / f"{BACK_ID}_b{BACK_BONUS}.json").write_text(
        json.dumps(bonus_rec), encoding="utf-8"
    )

    (forever / "zones.json").write_text(
        json.dumps({"_credit": "synthetic", "zones": {"The Barrens": "H"}}),
        encoding="utf-8",
    )
    (forever / "dungeons.json").write_text(
        json.dumps({"_credit": "synthetic", "dungeons": []}), encoding="utf-8"
    )
    quests = [
        {
            "id": 96260,
            "title": "Cape Quest",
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
            "rewards_choice": [CAND_CAPE_ID],
            "reward_source": "f",
            "forever_new": True,
            "chain_length": 1,
        },
        {
            "id": 97050,
            "title": "Greatsword Quest",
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
            "rewards_choice": [CAND_2H_ID],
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
    (forever / "quest-explicit-factions.json").write_text(
        json.dumps({"_credit": "synthetic", "factions": {}}), encoding="utf-8"
    )

    weights = td / "weights"
    weights.mkdir()
    (weights / "zygor-ret.json").write_text(
        json.dumps(ret_weights()), encoding="utf-8"
    )

    slots = {s: False for s in range(1, 20)}
    slots[1] = link(950001, "Worn Plate Helm")
    slots[15] = link(BACK_ID, BACK_SUFFIX_NAME, bonus=BACK_BONUS)
    slots[16] = link(WORN_2H_ID, WORN_2H_NAME)
    slots[17] = False

    # Set stores plain ids (GearSnap 1.3 GetItemIDs shape). Same items as worn.
    set_slots = {s: False for s in range(1, 20)}
    set_slots[1] = 950001
    set_slots[15] = BACK_ID
    set_slots[16] = WORN_2H_ID

    rec = {
        "level": level,
        "class": "PALADIN",
        "race": "Scourge",
        "faction": "Horde",
        "time": 1796691897,
        "slots": slots,
        "sets": {"Retribution": set_slots},
        "completedQuests": [],
    }
    (td / "GearSnap.lua").write_text(
        "GearSnapDB = " + lua_value({"Testchar - Testrealm": rec}) + "\n",
        encoding="utf-8",
    )
    return forever, weights


def run_sources(td, forever, weights, rank, *extra):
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


def cape_ranked_gain(blob: str) -> float | None:
    """Positive ranked gain for quest 96260, or None when not ranked."""
    ranked = ranked_quest_block(blob, "zygor-ret")
    m = re.search(
        r"\|\s*\d+\s*\|\s*96260\s+.*?\|\s*([+-]?\d+(?:\.\d+)?)\s*\|",
        ranked,
    )
    return float(m.group(1)) if m else None


def test_item3_set_keeps_equipped_bonus_link() -> None:
    """Item 3: --set with plain set ids must keep the worn link when item ids match."""
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        out_eq = run_sources(td, forever, weights, "quests")
        if out_eq.returncode != 0:
            fail(f"no-set run failed: {out_eq.stderr or out_eq.stdout}")
        out_set = run_sources(td, forever, weights, "quests", "--set", "Retribution")
        if out_set.returncode != 0:
            fail(f"--set run failed: {out_set.stderr or out_set.stdout}")

        g_eq = cape_ranked_gain(out_eq.stdout)
        g_set = cape_ranked_gain(out_set.stdout)
        # Control: worn bonus cape beats the candidate, so no-set leaves 96260 unranked.
        if g_eq is not None and g_eq > 0.01:
            fail(
                "control: no-set should not rank 96260 as a Back upgrade vs the "
                f"suffixed worn cape; got gain {g_eq}:\n"
                + ranked_quest_block(out_eq.stdout, "zygor-ret")
            )
        # Bug: plain set id drops the bonus, so --set ranks 96260. Fix: match no-set.
        if (g_eq is None) != (g_set is None) or (
            g_eq is not None and g_set is not None and abs(g_eq - g_set) > 0.01
        ):
            fail(
                "--set Back baseline must match no-set (keep equipped bonus link when "
                f"set id matches). no-set ranked_gain={g_eq}, --set ranked_gain={g_set}.\n"
                f"no-set ranked:\n{ranked_quest_block(out_eq.stdout, 'zygor-ret')}\n"
                f"--set ranked:\n{ranked_quest_block(out_set.stdout, 'zygor-ret')}"
            )


def test_item4_proc_not_scored_note() -> None:
    """Item 4: weapon rows note chance-on-hit procs are not scored; gains unchanged."""
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        out = run_sources(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        ranked = ranked_quest_block(out.stdout, "zygor-ret")
        if "97050" not in ranked:
            fail(f"greatsword quest 97050 must be ranked:\n{ranked}")
        row = ""
        for line in ranked.splitlines():
            if "97050" in line:
                row = line
                break
        if "proc not scored" not in row.lower():
            fail(
                "weapon row for 97050 must note 'proc not scored' "
                f"(worn MH has Chance on hit):\n{row or ranked}"
            )
        m = re.search(
            r"\|\s*\d+\s*\|\s*97050\s+.*?\|\s*([+-]?\d+(?:\.\d+)?)\s*\|",
            ranked,
        )
        if not m:
            fail(f"97050 gain missing:\n{ranked}")
        # Gains must stay numeric; do not invent proc value into the gain.
        gain = float(m.group(1))
        if gain <= 0:
            fail(f"97050 must keep a positive gear-stat gain, got {gain}:\n{row}")


def test_item5_set_baseline_shows_item_names() -> None:
    """Item 5: --set two-hander note and replaces column use item names, not 'item <id>'."""
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        out = run_sources(td, forever, weights, "quests", "--set", "Retribution")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        blob = out.stdout + "\n" + out.stderr
        if "two-hand" not in blob.lower() and "twohand" not in blob.lower():
            fail(f"--set run must print two-hander note:\n{blob[:2000]}")
        if re.search(r"worn main hand item\s+287005", blob, re.I):
            fail(
                "two-hander note must not say 'item 287005'; want the item name:\n"
                + blob[:2500]
            )
        if WORN_2H_NAME not in blob:
            fail(
                f"two-hander note must name {WORN_2H_NAME!r}:\n{blob[:2500]}"
            )
        ranked = ranked_quest_block(out.stdout, "zygor-ret")
        # Cape row replaces column should not be bare 'item 970436'.
        cape_row = ""
        for line in ranked.splitlines():
            if "96260" in line:
                cape_row = line
                break
        if cape_row and re.search(r"\|\s*item\s+970436\s*\|", cape_row):
            fail(
                "Back replaces column must show the cape name, not 'item 970436':\n"
                + cape_row
            )
        if cape_row and BACK_SUFFIX_NAME not in cape_row and BACK_BASE_NAME not in cape_row:
            fail(
                "Back replaces column must include a cape name "
                f"({BACK_SUFFIX_NAME!r} or {BACK_BASE_NAME!r}):\n{cape_row}"
            )


def test_item6_zygor_holy_weights_file() -> None:
    """Item 6: committed zygor-holy.json matches Cole's stats; not auto-loaded."""
    if not HOLY_WEIGHTS.is_file():
        fail(f"missing {HOLY_WEIGHTS} (commit next to zygor-ret.json)")
    if not RET_WEIGHTS.is_file():
        fail(f"control: missing {RET_WEIGHTS}")
    data = json.loads(HOLY_WEIGHTS.read_text(encoding="utf-8"))
    if data.get("profile") != "zygor-holy":
        fail(f"profile must be zygor-holy, got {data.get('profile')!r}")
    source = str(data.get("source") or "")
    if "Item-Statweights.lua" not in source or "Holy" not in source:
        fail(
            "source must cite Zygor Item-Statweights.lua PALADIN Holy like zygor-ret, "
            f"got: {source!r}"
        )
    stats = data.get("stats") or {}
    missing = [k for k, v in COLE_HOLY_STATS.items() if stats.get(k) != v]
    if missing:
        got = {k: stats.get(k) for k in missing}
        fail(
            "zygor-holy.json stats must match Cole's Zygor Holy weights; "
            f"mismatch keys {missing}. got={got}"
        )

    fixtures = Path(
        "/home/box/agent-data/fleet/handoffs/wow/fixtures/"
        "2026-12-07-wesso/weights/zygor-holy.json"
    )
    if fixtures.is_file():
        want = hashlib.sha256(fixtures.read_bytes()).hexdigest()
        got = hashlib.sha256(HOLY_WEIGHTS.read_bytes()).hexdigest()
        if want != got:
            fail(
                "zygor-holy.json sha256 must match fixtures copy "
                f"({want[:8]}...), got {got[:8]}..."
            )

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        forever, weights = make_world(td)
        # Passing only ret must not pick up the committed holy file from the repo.
        out = run_sources(td, forever, weights, "quests")
        if out.returncode != 0:
            fail(out.stderr or out.stdout)
        if "## Quests (zygor-holy)" in out.stdout:
            fail(
                "tool must not auto-load tools/ah-upgrades-weights/zygor-holy.json "
                "unless passed with --weights"
            )


def main() -> None:
    test_item3_set_keeps_equipped_bonus_link()
    test_item4_proc_not_scored_note()
    test_item5_set_baseline_shows_item_names()
    test_item6_zygor_holy_weights_file()
    print("ok")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
