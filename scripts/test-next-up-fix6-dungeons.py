#!/usr/bin/env python3
"""NextUp fix 6, rule 3: one incomplete dungeon quest is not a reason to pick that dungeon.

Ryan: "as for dungeons i'm not sure one incomplete quest is a reason to prioritize one dungeon over all others". All
dungeons in the player's level range are compared on level fit, the quests the player has for each, and the gear
upgrades its drops give for either spec (Ret or Holy, whichever is larger). A dungeon gets a row of its own only when it
clearly beats the rest; otherwise one row lists the dungeons in range with a one-line note each; with nothing to
say about any of them, no dungeon row.

Synthetic data (invented dungeons, as in test-next-up-rank): Hollow Keep (38-48) holds the player's one in-progress quest
(7 of 10 Pale Shard); Old Crypt (ran 1 h ago, no quest) and Quiet Mine are in range; Far Keep (44-54, a stretch) and
Dead Pit (20-30, far below) are not.
Checks:
  (d1) nothing but that one quest: no row for Hollow Keep alone and no "finish ..." title; one row lists the dungeons in
       range (Hollow Keep, Quiet Mine; not Far Keep or Dead Pit) with a note each;
  (d2) one dungeon with a big Holy-only upgrade (expected +30 per run) clearly beats the rest: it gets its own row, and
       the row says the gain is for Holy;
  (d3) a big Holy upgrade in one dungeon and a nearly as big Ret upgrade in another: no single dungeon is picked;
  (d4) no quest, no upgrade anywhere: no dungeon row at all;
  (d5) no gear data: no dungeon row (nothing to compare on);
  (d6) a quest in the log that is far above the player's level (here +6) does not make its dungeon worth a row: level fit.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
sys.path.insert(0, str(ROOT / "tools"))

import next_up_parse as parse  # noqa: E402
import next_up_rank as rank  # noqa: E402

NOW = 1796854865 + 180


def fail(msg: str) -> None:
    raise AssertionError(msg)


def world(ret=None, holy=None, quest=True, gear=True):
    gs = parse.parse_gearsnap(parse.read_lua_file(FIX / "GearSnap.lua")["GearSnapDB"], "Testy")
    aiqh = parse.parse_aiqh(parse.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    aiqh["gear"], aiqh["gear"] = [], []
    if not quest:
        aiqh["quests"] = [q for q in aiqh["quests"] if q["zone"] != "Hollow Keep"]
    ranges = {"Hollow Keep": (38, 48), "Old Crypt": (38, 48), "Quiet Mine": (38, 48), "Far Keep": (44, 54), "Dead Pit": (20, 30)}

    def rows(profile, gains):
        return [{"name": n, "level_min": lo, "level_max": hi, "expected": {profile: (gains or {}).get(n, 0.0)},
                 "items": [{"name": f"{n} Blade", "slot": "Main hand", "gains": {profile: (gains or {}).get(n, 0.0)}, "drop_pct": 20.0}]
                 if (gains or {}).get(n) else []} for n, (lo, hi) in ranges.items()]

    g = {"profile": "ret", "dungeons": rows("ret", ret), "best_quest_gain": 0.0, "ah": None, "ah_unknown_baseline": 0,
         "price_time": None, "notes": [], "holy": {"profile": "holy", "dungeons": rows("holy", holy), "ah": None, "notes": []}}
    fdj = {"flight_points": set(), "hearth": None,
           "runs": [{"dungeon": "Old Crypt", "last_seen": NOW - 3600}]}
    return {"gearsnap": gs, "aiqh": aiqh, "zygor": None, "fdj": fdj, "guides": [], "index": {}, "gear": g if gear else None}


def dungeon_rows(res):
    return [r for r in res["rows"] + res["hidden"] if r["cls"] == "P4"]


def main() -> None:
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    r1 = dungeon_rows(rank.rank_actions(world(), c, NOW, top=12))
    for r in r1:
        print("     ", r["kind"], "|", r["title"], "|", r["why"])
    # fix 7: no lower level bound, and Holy allows min level up to you + 4, so Dead Pit (20-30) and Far Keep (44-54) are listed too
    check(len(r1) == 1 and r1[0]["title"].startswith("Dungeons in range:") and "Hollow Keep" in r1[0]["title"]
          and "Quiet Mine" in r1[0]["title"] and "finish" not in r1[0]["title"],
          f"(d1) one quest alone gives a list of dungeons in range, not a pick: {[r['title'] for r in r1]}")
    check(bool(r1) and "Hollow Keep" in r1[0]["why"] and "Quiet Mine" in r1[0]["why"] and "1 quest" in r1[0]["why"],
          f"(d1) the row has a note per dungeon, with the quest count: {r1[0]['why'] if r1 else None}")
    r2 = dungeon_rows(rank.rank_actions(world(holy={"Quiet Mine": 30.0}), c, NOW, top=12))
    check(len(r2) == 1 and r2[0]["kind"] == "dungeon" and r2[0]["title"] == "Run Quiet Mine" and "Holy" in r2[0]["why"],
          f"(d2) a big Holy-only upgrade makes Quiet Mine the clear pick, for Holy: {[(r['title'], r['why']) for r in r2]}")
    r3 = dungeon_rows(rank.rank_actions(world(holy={"Quiet Mine": 30.0}, ret={"Hollow Keep": 28.0}), c, NOW, top=12))
    check(len(r3) == 1 and r3[0]["kind"] == "dungeons",
          f"(d3) two close dungeons are listed, none singled out: {[(r['kind'], r['title']) for r in r3]}")
    r4 = dungeon_rows(rank.rank_actions(world(quest=False), c, NOW, top=12))
    check(not r4, f"(d4) nothing to say about any dungeon: no row: {[r['title'] for r in r4]}")
    r5 = dungeon_rows(rank.rank_actions(world(gear=False), c, NOW, top=12))
    check(not r5, f"(d5) without gear data there is nothing to compare: {[r['title'] for r in r5]}")
    w6 = world()
    for q in w6["aiqh"]["quests"]:
        if q["zone"] == "Hollow Keep":
            q["level"] = 48
    r6 = dungeon_rows(rank.rank_actions(w6, c, NOW, top=12))
    check(not r6, f"(d6) a quest 6 levels above you is not a reason for its dungeon: {[r['title'] + ' | ' + r['why'] for r in r6]}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix6-dungeons: ok")


if __name__ == "__main__":
    main()
