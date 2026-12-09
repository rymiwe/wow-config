#!/usr/bin/env python3
"""NextUp stage 1: saved-variable readers and the guide-text parser, on synthetic fixtures only.

Fixtures (scripts/fixtures/next-up/) are invented: no real quest, NPC or guide text is committed.
Expected to FAIL before tools/next_up_parse.py exists and PASS after.
"""
from __future__ import annotations

from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
PARSE = ROOT / "tools" / "next_up_parse.py"


def fail(msg: str) -> None:
    raise AssertionError(msg)


def eq(got, want, what: str) -> None:
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def load():
    if not PARSE.exists():
        fail(f"{PARSE} is missing")
    return SourceFileLoader("next_up_parse", str(PARSE)).load_module()


def test_gearsnap(p) -> None:
    db = p.read_lua_file(FIX / "GearSnap.lua")["GearSnapDB"]
    rec = p.parse_gearsnap(db, "Testy")
    eq(rec["key"], "Testy - Fakerealm", "gearsnap key")
    eq((rec["level"], rec["class"], rec["race"], rec["faction"], rec["time"]),
       (42, "PALADIN", "Scourge", "Horde", 1796854865), "gearsnap identity")
    eq(sorted(rec["completed"])[:4], [2, 8, 24, 100], "completed ids")
    eq(len(rec["completed"]), 9, "completed count")
    eq(sorted(rec["sets"]), ["Holy", "Retribution"], "set names")
    eq(rec["sets"]["Retribution"][:3], [7719, 15690, 14830], "ret set head")
    eq(rec["sets"]["Retribution"][16], None, "an empty slot is None")
    eq(len(rec["sets"]["Holy"]), 19, "set length")
    eq(rec["slot_item_ids"][1], 8201, "slot link parsed to item id")
    eq(rec["slot_item_ids"][2], None, "empty slot")
    eq(rec["slot_item_ids"][16], 279886, "slot 16 id")
    # a character that is not there
    eq(p.parse_gearsnap(db, "Nobody"), None, "unknown character")
    # no name given and two records: ambiguous, so None (caller must say which)
    eq(p.parse_gearsnap(db, None), None, "ambiguous record")


def test_aiqh(p) -> None:
    db = p.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"]
    snap = p.parse_aiqh(db, tz="America/Los_Angeles")
    eq(snap["time_text"], "2026-12-09 14:21:05", "time text")
    eq(snap["time"], 1796854865, "time epoch (14:21:05 PST = 22:21:05 UTC)")
    pl = snap["player"]
    eq((pl["name"], pl["level"], pl["zone"], pl["subzone"], pl["money"], pl["xp"], pl["xp_max"], pl["rested"]),
       ("Testy", 42, "The Fenlands", "Test Road", 123583, 16805, 101000, 7570), "player")
    eq((pl["x"], pl["y"], pl["map"], pl["class"]), (47, 59.5, 1413, "PALADIN"), "player position")
    qs = {q["id"]: q for q in snap["quests"]}
    eq(sorted(qs), [2001, 2002, 2003, 2004, 2007], "quest ids")
    eq((qs[2001]["title"], qs[2001]["level"], qs[2001]["zone"]), ("Ore for the Smith", 41, "Stonemarch"), "quest 2001")
    eq(qs[2001]["objectives"], [{"done": True, "text": "6/6 Iron Nugget", "have": 6, "need": 6, "name": "Iron Nugget"}],
       "objective with counts")
    eq(qs[2002]["objectives"], [], "no objective lines")
    eq([(o["done"], o["text"]) for o in qs[2003]["objectives"]],
       [(False, "0/1 Rusty Lantern"), (True, "Speak with the keeper")], "mixed objectives")
    eq(qs[2003]["objectives"][1]["have"], None, "an objective without a count has no count")
    eq((qs[2004]["zone"], qs[2004]["objectives"][0]["have"], qs[2004]["objectives"][0]["need"]),
       ("Hollow Keep", 7, 10), "dungeon quest progress")
    eq(qs[2007]["objectives"][0]["done"], True, "delivery objective done")
    eq(p.quest_state(qs[2001]), "ready", "all objectives done")
    eq(p.quest_state(qs[2002]), "ready-inferred", "no objective lines")
    eq(p.quest_state(qs[2003]), "open", "an open objective")
    eq(p.quest_state(qs[2004]), "open", "7/10 is open")
    bags = {b["id"]: b for b in snap["bags"]}
    eq(bags[1710]["count"], 6, "bag count")
    eq(bags[4197]["equipped"], True, "equipped marker")
    eq(bags[14821]["equipped"], False, "bag item not equipped")
    eq(sorted(snap["equipped_ids"]), [4197, 8201], "equipped ids from the bag list")
    gear = {g["slot"]: g for g in snap["gear"]}
    eq((gear["Chest"]["id"], gear["Chest"]["dur"], gear["Chest"]["dur_max"]), (8200, 12, 85), "worn durability")
    eq(gear["Neck"]["dur"], None, "no durability")
    eq(gear["Ranged"]["id"], None, "empty slot")
    eq(gear["Main hand"]["id"], 279886, "main hand id")
    # a snapshot with no questLog text must not crash
    eq(p.parse_aiqh({"snapshot": {"player": {"name": "X"}, "time": "2026-12-09 01:00:00"}})["quests"], [], "no quest log")


def test_zygor_sv(p) -> None:
    db = p.read_lua_file(FIX / "ZygorGuidesViewerForever.lua")["ZygorGuidesViewerClassicSettings"]
    z = p.parse_zygor_sv(db, "Testy")
    eq(z["char_key"], "Testy Back", "picks the key with guide history, newest login")
    eq(z["current_guide"], "LEVELING\\Cozy Corner", "first history entry is the current guide")
    eq(z["current_step"], 1, "current step")
    eq([h["guide"] for h in z["history"]],
       ["LEVELING\\Cozy Corner", "LEVELING\\Greenvale (40-41)", "LEVELING\\Frostreach (30-31)"], "history order")
    eq([t["title"] for t in z["tabs"]], ["LEVELING\\Greenvale (40-41)", "LEVELING\\Cozy Corner"], "tabs")
    eq(z["notifications"], ["You have new skills available.", "You have 9 upgrades available."], "notification titles")
    eq(z["timeperlevel"], {41: 41710, 42: 8421}, "per-level seconds, integer levels only")
    eq(z["lastlogin"], 1796854000, "lastlogin")
    eq(p.parse_zygor_sv(db, "Nobody"), None, "no matching character")


def test_dungeon_journal(p) -> None:
    db = p.read_lua_file(FIX / "ForeverDungeonJournal.lua")["ForeverDungeonJournalCharacterDB"]
    j = p.parse_dungeon_journal(db)
    eq(sorted(j["flight_points"]), ["booty bay, stranglethorn", "ratchet, the barrens", "thunder bluff, mulgore"],
       "flight points")
    eq((j["hearth"]["name"], j["hearth"]["map_id"]), ("Test Camp", 1415), "hearth")
    eq([(r["dungeon"], r["last_seen"]) for r in j["runs"]],
       [("Razorfen Downs", 1796594261), ("The Drowned City", 1796716741)], "runs")
    eq(p.parse_dungeon_journal({})["runs"], [], "empty journal")


def test_guides(p) -> None:
    text = (FIX / "synthetic-guides.lua").read_text(encoding="utf-8")
    guides, warnings = p.parse_guides(text)
    eq([g["title"] for g in guides], ["Greenvale (40-41)", "Stonemarch (41-42)", "Frostreach (30-31)"],
       "guide order (the unterminated guide is dropped)")
    eq(len(warnings), 1, "one warning for the broken guide")
    if "Broken Guide (1-2)" not in warnings[0]:
        fail(f"warning must name the broken guide: {warnings}")
    g = guides[0]
    eq((g["category"], g["level_min"], g["level_max"], g["next"]),
       ("leveling", 40, 41, "Leveling Guides\\Stonemarch (41-42)"), "guide header")
    eq(len(g["steps"]), 5, "step count")
    accept = g["steps"][0]["actions"][0]
    eq((accept["kind"], accept["quest_id"], accept["title"], accept["npc"], accept["npc_id"]),
       ("accept", 2002, "Greeting from Mira", "Mira Teststone", 9001), "accept action")
    eq((accept["zone"], accept["x"], accept["y"], accept["conditional"]), ("Greenvale", 41.10, 52.20, False), "accept goto")
    step2 = g["steps"][1]["actions"]
    eq([(a["kind"], a["quest_id"]) for a in step2], [("turnin", 2003), ("accept", 2005)], "step 2 actions")
    eq((step2[0]["zone"], step2[0]["x"], step2[0]["y"]), ("Greenvale", 60.5, 33.25), "map floor suffix /0 is dropped")
    eq(step2[1]["conditional"], True, "|only if on the line marks it conditional")
    eq(step2[0]["conditional"], False, "a turnin whose own line has no condition is unconditional")
    eq(g["steps"][3]["actions"][0]["x"], None, "a turnin with no coordinates keeps x None")
    eq(g["steps"][3]["actions"][0]["zone"], None, "and no zone")
    eq(g["steps"][4]["actions"][0]["zone"], "Hollow Keep", "zone names may contain spaces")
    eq(g["steps"][4]["actions"][0]["npc"], "Warden Pell", "npc from the talk line above, tip line in between")
    st = guides[1]["steps"][0]["actions"]
    eq([(a["kind"], a["quest_id"], a["zone"], a["x"], a["y"]) for a in st],
       [("turnin", 2001, "Stonemarch", 22.4, 71.6), ("accept", 2005, "Stonemarch", 22.4, 71.6)],
       "a standalone goto line gives the step's actions their coordinates; an action's own goto wins")
    eq(st[0]["npc"], "Smith Torvin", "npc through a tip line")
    # index
    idx = p.index_guides(guides)
    eq(sorted(idx), [2001, 2002, 2003, 2004, 2005, 2007, 2008], "indexed quest ids")
    eq([(e["guide"], e["step"]) for e in idx[2005]["accept"]], [("Greenvale (40-41)", 2), ("Stonemarch (41-42)", 1)],
       "an id can be accepted in two guides, in file order")
    eq([(e["guide"], e["step"]) for e in idx[2005]["turnin"]], [("Stonemarch (41-42)", 2)], "turnin entry")
    eq(idx[2007]["turnin"][0]["x"], None, "unresolved turn-in kept, not guessed")
    # guide keys line up between the guide file and the saved variables
    eq(p.guide_key("LEVELING\\Greenvale (40-41)"), p.guide_key("Leveling Guides\\Greenvale (40-41)"), "guide key")
    eq(p.guide_key("DUNGEONS\\Dungeon Quests\\The Drowned City Quests"), "dungeons|the drowned city quests", "dungeon key")
    # robustness: junk before, comments, CRLF
    guides2, _ = p.parse_guides("-- comment\r\n" + text.replace("\n", "\r\n"))
    eq(len(guides2), 3, "CRLF input")
    eq(p.parse_guides("")[0], [], "empty text")


def test_lua_errors(p) -> None:
    try:
        p.read_lua_text("GearSnapDB = {\n[\"a\"] = ")
    except p.ParseError:
        pass
    else:
        fail("a truncated Lua file must raise ParseError")
    try:
        p.read_lua_file(FIX / "does-not-exist.lua")
    except p.ParseError:
        pass
    else:
        fail("a missing file must raise ParseError")


def main() -> None:
    p = load()
    test_lua_errors(p)
    test_gearsnap(p)
    test_aiqh(p)
    test_zygor_sv(p)
    test_dungeon_journal(p)
    test_guides(p)
    print("test-next-up-parse: ok")


if __name__ == "__main__":
    main()
