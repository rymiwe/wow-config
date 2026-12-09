#!/usr/bin/env python3
"""NextUp stage 2: the ranker (P0..P4) and the tools/next-up text/json command, on synthetic fixtures.

Expected to FAIL before tools/next_up_rank.py and tools/next-up exist and PASS after.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
TOOLS = ROOT / "tools"
NOW = 1796854865 + 180  # three minutes after the fixture snapshot


def fail(msg: str) -> None:
    raise AssertionError(msg)


def eq(got, want, what: str) -> None:
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def load(name: str, file: str):
    path = TOOLS / file
    if not path.exists():
        fail(f"{path} is missing")
    sys.path.insert(0, str(TOOLS))
    return SourceFileLoader(name, str(path)).load_module()


def bundle(parse):
    gs = parse.parse_gearsnap(parse.read_lua_file(FIX / "GearSnap.lua")["GearSnapDB"], "Testy")
    aiqh = parse.parse_aiqh(parse.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    zsv = parse.parse_zygor_sv(
        parse.read_lua_file(FIX / "ZygorGuidesViewerForever.lua")["ZygorGuidesViewerClassicSettings"], "Testy")
    guides, _ = parse.parse_guides((FIX / "synthetic-guides.lua").read_text(encoding="utf-8"))
    fdj = {"flight_points": {"camp, greenvale": True}, "hearth": None,
           "runs": [{"dungeon": "Old Crypt", "last_seen": NOW - 3600}, {"dungeon": "Hollow Keep", "last_seen": NOW - 90000}]}
    fdj["flight_points"] = {"camp, frostreach"}
    gear = {
        "profile": "p",
        "dungeons": [
            {"name": "Hollow Keep", "level_min": 38, "level_max": 48, "expected": {"p": 12.0},
             "items": [{"name": "Keep Blade", "slot": "Main hand", "gains": {"p": 14.0}, "drop_pct": 50.0}]},
            {"name": "Old Crypt", "level_min": 38, "level_max": 48, "expected": {"p": 9.0}, "items": []},
            {"name": "Quiet Mine", "level_min": 38, "level_max": 48, "expected": {"p": 1.0}, "items": []},
        ],
        "best_quest_gain": 6.0,
        "ah": [
            {"name": "Cheap Cloak", "slot": "Back", "gain": 3.9, "price_c": 611, "gpg": 63.7, "replaces": "Old Cape"},
            {"name": "Pricey Ring", "slot": "Finger", "gain": 8.0, "price_c": 150000, "gpg": 53.3, "replaces": "Old Ring"},
            {"name": "Other Cloak", "slot": "Back", "gain": 2.5, "price_c": 450, "gpg": 54.9, "replaces": "Old Cape"},
        ],
        "ah_unknown_baseline": 4,
        "price_time": 1796853208,
        "notes": ["baseline note"],
    }
    return {"gearsnap": gs, "aiqh": aiqh, "zygor": zsv, "fdj": fdj, "guides": guides,
            "index": parse.index_guides(guides), "gear": gear}


def test_travel(rank, c) -> None:
    fps = {"camp, greenvale", "booty bay, stranglethorn", "thunder bluff, mulgore"}
    eq(rank.travel_minutes("The Fenlands", "The Fenlands", set(), c), 2, "same zone")
    eq(rank.travel_minutes("The Fenlands", "Stonemarch", set(), c), 8, "same continent")
    eq(rank.travel_minutes("The Fenlands", "Mirefen", set(), c), 15, "other continent")
    eq(rank.travel_minutes("The Fenlands", "Nowhere", set(), c), 15, "unknown zone")
    eq(rank.travel_minutes("The Fenlands", None, set(), c), 15, "no zone")
    eq(rank.travel_minutes("The Fenlands", "Greenvale", fps, c), 4, "a known flight point in the destination zone takes 4 off")
    eq(rank.travel_minutes("Greenvale", "Greenvale", fps, c), 1, "never below the floor")
    eq(rank.fp_in_zone("thunder bluff, mulgore", "Mulgore"), True, "region match")
    eq(rank.fp_in_zone("thunder bluff, mulgore", "Thunder Bluff"), True, "city match")
    eq(rank.fp_in_zone("booty bay, stranglethorn", "Stranglethorn Vale"), True, "prefix match")
    eq(rank.fp_in_zone("tarren mill, hillsbrad", "Hillsbrad Foothills"), True, "prefix match 2")
    eq(rank.fp_in_zone("ratchet, the barrens", "The Barrens"), True, "the-prefixed zone")
    eq(rank.fp_in_zone("ratchet, the barrens", "Durotar"), False, "different zone")


def test_rank(rank, parse, c) -> None:
    b = bundle(parse)
    res = rank.rank_actions(b, c, NOW, top=8)
    kinds = [(r["cls"], r["kind"]) for r in res["rows"]]
    eq(kinds, [("P0", "repair"), ("P0", "equip-set"), ("P1", "turn-in"), ("P2", "cluster"), ("P3", "shop"),
               ("P4", "dungeon")], "row classes in fixed class order")
    eq([r["rank"] for r in res["rows"]], [1, 2, 3, 4, 5, 6], "ranks")
    rows = {r["kind"]: r for r in res["rows"]}
    rep = rows["repair"]
    if "Chest" not in rep["why"] or "14%" not in rep["why"]:
        fail(f"repair row must name the slot and its percent: {rep}")
    sw = rows["equip-set"]
    eq(sw["title"], "Equip your Retribution set", "swap title")
    if "wearing Holy" not in sw["why"] or "3 of" not in sw["why"] or "swapped on purpose" not in sw["why"]:
        fail(f"swap why must say what is worn, how many pieces are in bags, and ask for a sanity check: {sw['why']}")
    t1 = rows["turn-in"]
    if "Ore for the Smith" not in t1["title"] or t1["where"] != "Stonemarch 22.4, 71.6":
        fail(f"P1 row: {t1}")
    eq(t1["detail"]["quests"][0]["npc"], "Smith Torvin", "turn-in npc")
    eq(t1["detail"]["quests"][0]["source"], "guide", "turn-in source")
    cl = rows["cluster"]
    if cl["detail"]["continent"] != "Beta" or "Mirefen" not in cl["where"]:
        fail(f"P2 row must be the Beta cluster: {cl}")
    q = cl["detail"]["ready"][0]
    eq((q["id"], q["npc"], q["zone"], q["source"], q["x"]), (2007, "Postmaster Orrin", "Mirefen", "quest log", None),
       "turn-in with no guide coordinates falls back to the quest-log text")
    eq(cl["notice"], "Zygor is on LEVELING\\Cozy Corner, which does not match your quest log; the log matches "
                    "Greenvale (40-41) (4 quests) and Stonemarch (41-42) (1 quest).", "zygor pointer notice")
    sh = rows["shop"]
    eq([p["name"] for p in sh["detail"]["picks"]], ["Cheap Cloak"], "one pick per slot, over-budget dropped")
    eq(sh["detail"]["budget_c"], 103583, "budget = gold minus the reserve")
    dg = rows["dungeon"]
    eq(dg["title"], "Hollow Keep: finish Keep Cleansing", "dungeon title")
    if "7 of 10 Pale Shard" not in dg["why"]:
        fail(f"dungeon why must show quest progress: {dg['why']}")
    for r in res["rows"]:
        if r["cls"] in ("P1", "P2", "P4") and not (r["score"] and r["score"] > 0):
            fail(f"{r['kind']} needs a positive score")
    # top 5 cuts the list, and says what was cut
    top5 = rank.rank_actions(b, c, NOW, top=5)
    eq([r["kind"] for r in top5["rows"]], ["repair", "equip-set", "turn-in", "cluster", "shop"], "top 5")
    eq([r["kind"] for r in top5["hidden"]], ["dungeon"], "hidden rows")
    # the other P2 cluster, Old Crypt (ran 1 h ago) and Quiet Mine (below the best quest chain) are not rows
    eq(sorted(res["suppressed"]), ["cluster Alpha: beyond the P2 row cap (1)",
                                   "dungeon Old Crypt: ran within the last 24 h and no pending quest",
                                   "dungeon Quiet Mine: expected gain 1.0 does not beat the best quest chain 6.0"],
       "suppressed list")
    eq(res["character"], "Testy", "character")
    eq(res["level"], 42, "level")
    eq(res["freshness"]["aiqh"]["age_s"], 180, "snapshot age")
    eq(res["freshness"]["aiqh"]["label"], "fresh", "fresh label")
    eq(res["freshness"]["prices"]["age_s"], NOW - 1796853208, "price age")
    json.dumps(res)  # must be plain JSON
    # ages and labels
    eq(rank.age_label(29 * 60, c), "fresh", "29 min")
    eq(rank.age_label(31 * 60, c), "aging", "31 min")
    eq(rank.age_label(25 * 3600, c), "stale", "25 h")


def test_degraded(rank, parse, c) -> None:
    b = bundle(parse)
    b["gear"] = None
    b["zygor"] = None
    b["fdj"] = None
    res = rank.rank_actions(b, c, NOW, top=8)
    kinds = [r["kind"] for r in res["rows"]]
    eq(kinds, ["repair", "equip-set", "turn-in", "cluster", "dungeon"], "rows without gear, zygor or journal data")
    dg = res["rows"][-1]
    if "7 of 10 Pale Shard" not in dg["why"] or "expected" in dg["why"]:
        fail(f"a log-driven dungeon row without gear data must show progress and no gain: {dg['why']}")
    joined = " | ".join(res["not_evaluated"])
    for want in ("AH picks", "dungeon", "Zygor", "talent", "spell", "quest XP"):
        if want not in joined:
            fail(f"not_evaluated must mention {want!r}: {joined}")
    eq(res["notices"], [], "no zygor notice without the saved variables")
    # a broken-down world: nothing urgent
    b2 = bundle(parse)
    b2["aiqh"]["quests"] = []
    b2["aiqh"]["gear"] = []
    b2["gear"] = None
    res2 = rank.rank_actions(b2, c, NOW, top=5)
    eq(res2["rows"], [], "empty state has no rows")
    eq(res2["empty_message"], "Nothing urgent. Keep following Zygor.", "empty message")


def test_budget_and_stretch(rank, parse, c) -> None:
    b = bundle(parse)
    b["gear"]["ah"] = [
        {"name": "Big Helm", "slot": "Head", "gain": 5.0, "price_c": 60000, "gpg": 9.0, "replaces": "Old Hat"},
        {"name": "Big Boots", "slot": "Feet", "gain": 4.0, "price_c": 50000, "gpg": 8.0, "replaces": "Old Boots"},
        {"name": "Small Ring", "slot": "Finger", "gain": 1.0, "price_c": 10000, "gpg": 1.0, "replaces": "Old Ring"},
    ]
    b["gear"]["dungeons"].append({"name": "Far Keep", "level_min": 44, "level_max": 54, "expected": {"p": 40.0}, "items": []})
    res = rank.rank_actions(b, c, NOW, top=8)
    shop = next(r for r in res["rows"] if r["kind"] == "shop")
    eq([p["name"] for p in shop["detail"]["picks"]], ["Big Helm", "Small Ring"], "picks must fit the budget together")
    eq(shop["detail"]["total_c"], 70000, "total spend")
    if "about 7g" not in shop["title"]:
        fail(f"title must name the total, not the per-item cap: {shop['title']}")
    if any(r["kind"] == "dungeon" and "Far Keep" in r["title"] for r in res["rows"] + res["hidden"]):
        fail("a dungeon whose minimum level is above yours is not a next action")
    if "dungeon Far Keep: stretch (min level 44, you are 42)" not in res["suppressed"]:
        fail(f"stretch dungeon must be listed as left out: {res['suppressed']}")


def test_cli() -> None:
    cli = TOOLS / "next-up"
    if not cli.exists():
        fail(f"{cli} is missing")
    args = [sys.executable, str(cli), "--gearsnap", str(FIX / "GearSnap.lua"), "--aiqh", str(FIX / "AIQuestHelper.lua"),
            "--zygor-sv", str(FIX / "ZygorGuidesViewerForever.lua"), "--zygor-guides", str(FIX / "synthetic-guides.lua"),
            "--fdj", str(FIX / "ForeverDungeonJournal.lua"), "--character", "Testy",
            "--constants", str(FIX / "constants-test.json"), "--now", str(NOW)]
    before = sorted(p.name for p in FIX.iterdir())
    txt = subprocess.run(args + ["--out", "text"], capture_output=True, text=True, check=False)
    if txt.returncode != 0:
        fail(f"next-up text failed:\n{txt.stdout}\n{txt.stderr}")
    out = txt.stdout
    for want in ("Next up for Testy (L42)", "advice from the 14:21 save, 3 min old", "Equip your Retribution set",
                 "Ore for the Smith", "Not evaluated in v1:", "quest XP"):
        if want not in out:
            fail(f"text output lacks {want!r}:\n{out}")
    js = subprocess.run(args + ["--out", "json"], capture_output=True, text=True, check=False)
    if js.returncode != 0:
        fail(f"next-up json failed:\n{js.stdout}\n{js.stderr}")
    doc = json.loads(js.stdout)
    eq(doc["schema"], 1, "json schema")
    eq(len(doc["rows"]), 5, "json rows are the top 5 by default")
    bad = subprocess.run(args + ["--out", "html"], capture_output=True, text=True, check=False)
    eq(bad.returncode, 2, "bad --out exit code")
    miss = subprocess.run([a if a != str(FIX / "AIQuestHelper.lua") else str(FIX / "nope.lua") for a in args],
                          capture_output=True, text=True, check=False)
    eq(miss.returncode, 2, "missing input exit code")
    if "nope.lua" not in miss.stderr:
        fail(f"a missing input must be named on stderr: {miss.stderr!r}")
    eq(sorted(p.name for p in FIX.iterdir()), before, "the command must not write into the fixtures")


def main() -> None:
    parse = load("next_up_parse", "next_up_parse.py")
    rank = load("next_up_rank", "next_up_rank.py")
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    test_travel(rank, c)
    test_rank(rank, parse, c)
    test_degraded(rank, parse, c)
    test_budget_and_stretch(rank, parse, c)
    test_cli()
    print("test-next-up-rank: ok")


if __name__ == "__main__":
    main()
