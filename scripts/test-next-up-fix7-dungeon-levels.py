#!/usr/bin/env python3
"""NextUp fix 7: dungeon level rule (Ryan 2026-12-09 11:08 PM PT).

Ryan: "honestly not sure i really care about a minimum level of the dungeon, just the upgrades available from it / a max,
however, makes sense / i would attempt to heal a maradaun at 42, but probably wouldn't tank it and wouldn't want to run it if
i'm too underleveled to equip gear from it".
Spec: no lower bound; upper bound per spec: Holy (healer) allows dungeons whose minimum level is up to his level + 4, Ret caps at
+1; only drops with required level <= his level + 1 count; the why line keeps the Holy/Ret split and says which role the dungeon
is suggested for ("heal it" / "run it as Ret").

Synthetic data (invented dungeons, player level 42). Gear numbers are per drop row (drops: drop %, gain per spec, required level):
  Low Chapel (30-38)   Holy drops +40 at 50 % (req 0)            -> low dungeon, qualifies on its upgrades
  Mid Halls (41-51)    Ret drops +10 at 50 % (req 0)             -> both specs may run it
  High Keep (46-55)    Holy +60 at 50 % and Ret +50 at 50 % (req 0) -> min 46 = 42 + 4: Holy may, Ret may not
  Too High (48-58)     Holy +90 at 50 % (req 0)                  -> min 48 = 42 + 6: nobody
  Late Gear (37-46)    Holy +80 at 50 %, but required level 47   -> upgrades all above 43: no gear credit
Checks:
  (l1) the low dungeon is a candidate;
  (l2) High Keep is a candidate for Holy only, and its Ret gain is not credited;
  (l3) Too High is left out;
  (l4) Late Gear gets no gear credit and is not a candidate;
  (l5) the dungeon row for the winner (High Keep, Holy only) says the Holy gain and "heal it", and no Ret gain;
  (l6) when the top dungeon is best for Ret, the why says "run it as Ret".
"""
from __future__ import annotations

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


def drop(pct, ret=0.0, holy=0.0, req=0, name="Drop"):
    return {"name": name, "drop_pct": pct, "req": req, "gains": {"ret": ret, "holy": holy}}


DUNGEONS = {
    "Low Chapel": (30, 38, [], [drop(50, holy=40, name="Chapel Mace")]),
    "Mid Halls": (41, 51, [drop(50, ret=10, name="Halls Blade")], []),
    "High Keep": (46, 55, [drop(50, ret=50, name="Keep Sword")], [drop(50, holy=60, name="Keep Staff")]),
    "Too High": (48, 58, [], [drop(50, holy=90, name="High Wand")]),
    "Late Gear": (37, 46, [], [drop(50, holy=80, req=47, name="Late Robe")]),
}


def world(ret_mid=10):
    gs = parse.parse_gearsnap(parse.read_lua_file(FIX / "GearSnap.lua")["GearSnapDB"], "Testy")
    aiqh = parse.parse_aiqh(parse.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    aiqh["gear"] = []
    aiqh["quests"] = [q for q in aiqh["quests"] if q["zone"] not in DUNGEONS and q["zone"] != "Hollow Keep"]

    def rows(profile, idx):
        out = []
        for n, (lo, hi, ret_d, holy_d) in DUNGEONS.items():
            ds = (ret_d, holy_d)[idx]
            if n == "Mid Halls" and idx == 0:
                ds = [drop(50, ret=ret_mid, name="Halls Blade")]
            out.append({"name": n, "level_min": lo, "level_max": hi,
                        "expected": {profile: sum(d["drop_pct"] / 100 * d["gains"][profile] for d in ds)},
                        "items": [dict(d, gains={profile: d["gains"][profile]}) for d in ds],
                        "drops": [dict(d, gains={profile: d["gains"][profile]}) for d in ds]})
        return out

    g = {"profile": "ret", "dungeons": rows("ret", 0), "best_quest_gain": 0.0, "ah": None, "ah_unknown_baseline": 0,
         "price_time": None, "notes": [],
         "holy": {"profile": "holy", "dungeons": rows("holy", 1), "ah": None, "notes": []}}
    return {"gearsnap": gs, "aiqh": aiqh, "zygor": None, "fdj": {"flight_points": set(), "hearth": None, "runs": []},
            "guides": [], "index": {}, "gear": g}


def main() -> None:
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    res = rank.rank_actions(world(), c, NOW, top=12)
    d4 = [r for r in res["rows"] + res["hidden"] if r["cls"] == "P4"]
    for r in d4:
        print("     ", r["kind"], "|", r["title"], "|", r["why"])
    cands = set()
    for r in d4:
        cands |= set(r["detail"].get("dungeons") or [])
    left_out = " | ".join(res["suppressed"])
    check("Low Chapel" in cands, f"(l1) low dungeon is a candidate: {sorted(cands)}")
    hk = None
    for r in d4:
        hk = (r["detail"].get("roles") or {}).get("High Keep", hk)
    check("High Keep" in cands and hk == ["Holy"], f"(l2) High Keep (min 46) is a candidate for Holy only: {sorted(cands)}, roles {hk}")
    check("Too High" not in cands and "Too High" in left_out, f"(l3) Too High (min 48) is left out: {sorted(cands)}; {left_out}")
    check("Late Gear" not in cands, f"(l4) Late Gear (required level 47 drops only) gets no gear credit: {sorted(cands)}")
    why = " ".join(r["why"] for r in d4)
    title = " ".join(r["title"] for r in d4)
    check(title == "Run High Keep" and "suggested: heal it" in why and "+30.0 per run for Holy" in why and "Ret +" not in why,
          f"(l5) top dungeon is High Keep (Holy only), suggested to heal it, with the Holy gain and no Ret credit: {title} | {why}")
    res6 = rank.rank_actions(world(ret_mid=80), c, NOW, top=12)
    d6 = [r for r in res6["rows"] + res6["hidden"] if r["cls"] == "P4"]
    t6 = " ".join(r["title"] for r in d6)
    w6 = " ".join(r["why"] for r in d6)
    mid_note = w6.split("Mid Halls (41-51):")[1].split("; High Keep")[0] if "Mid Halls (41-51):" in w6 else ""
    check(t6.startswith("Dungeons in range: Mid Halls") and "run it as Ret" in mid_note,
          f"(l6) top dungeon is Mid Halls, suggested to run it as Ret: {t6} | {w6}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix7-dungeon-levels: ok")


if __name__ == "__main__":
    main()
