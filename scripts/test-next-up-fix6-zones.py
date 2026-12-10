#!/usr/bin/env python3
"""NextUp fix 6, rule 1: ready turn-ins are breadcrumbs, not the reason to travel.

Ryan: "those completed quests are more like breadcrumbs to take me into the zones for entire questlines, not really
reason to fly around the world just to turn in". The P2 row is therefore a zone, ranked by the zone itself: how well
its level range fits the player's level, how many quests there are open in the log or available to pick up, and whether
the ready turn-ins ("breadcrumbs") start a questline there. Travel time is a cost only.

Synthetic world (scripts/fixtures/next-up/fix6/zone-guides.lua, invented zones), player L42 in The Fenlands (Alpha):
  Nearvale (40-44) Alpha, 6 quests (2 already in the log); Farreach (40-44) Beta, 6 quests, and the ready quest "Old Letter"
  is turned in there; Crumbvale (40-44) Beta, no quests at all, three ready quests are turned in there;
  Lowlands (20-24) and Highpeak (50-52), 9 quests each, far outside the level.
Checks:
  (z1) the best zone is Nearvale: same quest volume as Farreach but no flight; the zones outside the level are not chosen
       even though they have more quests; the row reads "Next zone: Nearvale (40-44)";
  (z2) without Nearvale the row is Farreach, its why lists "starts with: Old Letter" and does not call turn-ins the reason;
  (z3) a zone that holds only ready turn-ins and no quests (Crumbvale) is never a row;
  (z4) travel is a cost: the same zone scores lower on another continent than on the player's;
  (z5) no row says "ready turn-in" as a reason or uses the old "Cross to" / "Head to" wording.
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


def consts() -> dict:
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    c["zone_continent"].update({"Nearvale": "Alpha", "Lowlands": "Alpha", "Highpeak": "Alpha", "Farreach": "Beta",
                                "Crumbvale": "Beta"})
    return c


def world(drop=(), letters=True):
    gs = parse.parse_gearsnap(parse.read_lua_file(FIX / "GearSnap.lua")["GearSnapDB"], "Testy")
    aiqh = parse.parse_aiqh(parse.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    guides, _ = parse.parse_guides((FIX / "fix6" / "zone-guides.lua").read_text(encoding="utf-8"))
    guides = [g for g in guides if g["title"].split(" (")[0] not in drop]
    aiqh["gear"] = []
    aiqh["quests"] = [
        {"id": 3001, "title": "Nearvale Quest 3001", "level": 41, "zone": "Nearvale",
         "objectives": [parse._parse_objective(False, "0/5 Test Wolf")]},
        {"id": 3002, "title": "Nearvale Quest 3002", "level": 41, "zone": "Nearvale",
         "objectives": [parse._parse_objective(False, "1/5 Test Boar")]},
        {"id": 3401, "title": "Old Letter", "level": 41, "zone": "Farreach", "objectives": []},
        {"id": 3301, "title": "Crumb Letter One", "level": 41, "zone": "Crumbvale", "objectives": []},
        {"id": 3302, "title": "Crumb Letter Two", "level": 41, "zone": "Crumbvale", "objectives": []},
        {"id": 3303, "title": "Crumb Letter Three", "level": 41, "zone": "Crumbvale", "objectives": []},
    ]
    if not letters:
        aiqh["quests"] = [q for q in aiqh["quests"] if q["title"] != "Old Letter"]
    return {"gearsnap": gs, "aiqh": aiqh, "zygor": None, "fdj": None, "guides": guides, "index": parse.index_guides(guides),
            "gear": None}


def p2(res):
    return [r for r in res["rows"] + res["hidden"] if r["cls"] == "P2"]


def main() -> None:
    c = consts()
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    res = rank.rank_actions(world(), c, NOW, top=12)
    rows = p2(res)
    for r in rows:
        print("     P2:", r["title"], "|", r["why"])
    check(len(rows) == 1 and rows[0]["title"] == "Next zone: Nearvale (40-44)",
          f"(z1) the P2 row is 'Next zone: Nearvale (40-44)': {[r['title'] for r in rows]}")
    res2 = rank.rank_actions(world(drop=("Nearvale",)), c, NOW, top=12)
    rows2 = p2(res2)
    check(len(rows2) == 1 and rows2[0]["title"] == "Next zone: Farreach (40-44)",
          f"(z2) without Nearvale the row is Farreach: {[r['title'] for r in rows2]}")
    check(bool(rows2) and "starts with: Old Letter" in rows2[0]["why"] and "ready turn-in" not in rows2[0]["why"],
          f"(z2) its why lists the breadcrumb and does not give turn-ins as the reason: {rows2[0]['why'] if rows2 else None}")
    res3 = rank.rank_actions(world(drop=("Nearvale", "Farreach")), c, NOW, top=12)
    check(not p2(res3), f"(z3) a zone with only ready turn-ins, or outside the level, is never a row: {[r['title'] for r in p2(res3)]}")
    near = rank.rank_actions(world(drop=("Farreach",)), c, NOW, top=12)
    far = rank.rank_actions(world(drop=("Nearvale",), letters=False), c, NOW, top=12)
    sn, sf = (p2(near) or [{"score": None}])[0]["score"], (p2(far) or [{"score": None}])[0]["score"]
    check(sn is not None and sf is not None and sn > sf,
          f"(z4) travel is a cost: Nearvale (same continent) scores {sn}, Farreach (other continent, same volume, no breadcrumb) {sf}")
    bad = [r["title"] + " | " + r["why"] for r in p2(res) + rows2 if any(w in (r["title"] + r["why"]) for w in ("ready turn-in", "Cross to", "Head to"))]
    check(not bad, f"(z5) no P2 row uses the old turn-in wording: {bad}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix6-zones: ok")


if __name__ == "__main__":
    main()
