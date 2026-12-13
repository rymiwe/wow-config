#!/usr/bin/env python3
"""NextUp captures its own snapshot (NextUpSnapshot.lua) and the pipeline reads it from NextUp.lua (Ryan, 2026-12-13).

The addon writes NextUpDB.snapshot from game events, so the Python side no longer needs AI Quest Helper's save. The capture
logic runs here under plain `lua` with a mocked game (scripts/fixtures/next-up/snapshot/harness.lua). Checks:
  (n1) events: the seven spec events are registered and PLAYER_LOGOUT is not; OnEvent is the only script;
  (n2) capture: an immediate capture on PLAYER_ENTERING_WORLD with player, stacked bags, worn gear (stats, durability) and
       quests by zone; later events arm one 1.5 s debounce timer;
  (n3) debounce: a burst of events makes one timer, and the snapshot changes only after it fires;
  (n4) an empty or unloaded save never replaces a good snapshot: an unknown name, level 0, or nothing in bags or worn;
  (n5) a partial read keeps the old part: empty bags keep the old bags, nothing worn keeps the old gear;
  (n6) an empty quest log at login keeps the old quests; after QUEST_LOG_UPDATE an empty log is saved;
  (n7) leaving the world and PLAYER_LOGOUT write nothing, and NextUpDB.done is untouched;
  (n8) another character with nothing loaded keeps the old snapshot; once loaded, theirs is saved;
  (n9) no game action is called;
  (n10) the file the harness saves parses with tools/next_up_parse.py, and tools/next-up ranks from it (a repair row from the
        worn chest at 12/85) with no turn-in or zone row;
  (n11) the watcher accepts GearSnap.lua plus that NextUp.lua with no AIQuestHelper.lua anywhere.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
ADDON = ROOT / "_forever_" / "Interface" / "AddOns" / "NextUp"
HARNESS = FIX / "snapshot" / "harness.lua"
sys.path.insert(0, str(ROOT / "tools"))

import next_up_parse as parse  # noqa: E402

WATCH = SourceFileLoader("next_up_watch_s", str(ROOT / "scripts" / "next-up-watch.py")).load_module()
NOW = 1796860000  # the harness clock

EXPECT = {
    "h1_spec_events": "true",
    "h1_no_logout_event": "true",
    "h1_scripts": "OnEvent",
    "h2_captured_without_timer": "true",
    "h2_player": "Testy|Test Realm|42|PALADIN|123583|The Fenlands",
    "h2_time": str(NOW),
    "h2_potions_stacked": "6",
    "h2_worn_in_bag_list": "true",
    "h2_gear": "1:8201:+14 Intellect:50/50;5:8200:+117 Armor:12/85;16:279886:+48 Spell Power, +5 Stamina:nil/nil",
    "h2_quests": "2001@Stonemarch:1;2004@Hollow Keep:1",
    "h2_debounce_armed": "1.5",
    "h3_one_timer_for_burst": "1",
    "h3_not_yet": "123583",
    "h3_after_delay": "999",
    "h3_next_burst_rearms": "1",
    "h4_unknown_name_kept": "true",
    "h4_level_zero_kept": "true",
    "h4_nothing_loaded_kept_bags": "true",
    "h5_money_fresh": "5",
    "h5_empty_bags_kept": "true",
    "h5_empty_worn_kept": "true",
    "h6_empty_log_at_login_kept": "true",
    "h6_empty_log_after_update_saved": "true",
    "h7_pending_timer_after_leaving": "1",
    "h7_leaving_world_kept": "true",
    "h7_done_untouched": "true",
    "h8_other_character_unloaded_kept": "Testy",
    "h8_other_character_loaded_saved": "Alty",
    "h9_forbidden": "none",
}

problems: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        problems.append(msg)


def run_harness(out: Path) -> dict:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        raise AssertionError("no lua interpreter on PATH")
    p = subprocess.run([lua, str(HARNESS), str(ADDON), str(out)], capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise AssertionError(f"harness failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)


def main() -> None:
    with tempfile.TemporaryDirectory() as t:
        td = Path(t)
        saved = td / "NextUp.lua"
        got = run_harness(saved)
        for key, want in EXPECT.items():
            check(got.get(key) == want, f"({key}) {got.get(key)!r} == {want!r}")
        check(not (set(got) - set(EXPECT) - {"written"}), f"(harness) no unchecked keys: {sorted(set(got) - set(EXPECT) - {'written'})}")

        db = parse.read_lua_file(saved)["NextUpDB"]
        snap = parse.parse_nextup_snapshot(db)
        p = snap["player"]
        check((p["name"], p["realm"], p["level"], p["class"], p["zone"], p["money"]) == ("Testy", "Test Realm", 42, "PALADIN", "The Fenlands", 123583),
              f"(n10) the saved player parses: {p}")
        check(snap["time"] == NOW and not parse.snapshot_is_empty(snap), f"(n10) the save time and a non-empty snapshot: {snap['time']}")
        bags = {b["id"]: b for b in snap["bags"]}
        check(bags.get(1710, {}).get("count") == 6 and bags.get(8201, {}).get("equipped") and not bags.get(1710, {}).get("equipped"),
              f"(n10) bags: potions stacked to 6, worn items marked equipped: {sorted(bags)}")
        check(sorted(snap["equipped_ids"]) == [8200, 8201, 279886], f"(n10) equipped ids: {snap['equipped_ids']}")
        gear = {g["slot"]: g for g in snap["gear"]}
        check(gear.get("Chest", {}).get("dur") == 12 and gear.get("Chest", {}).get("dur_max") == 85 and gear.get("Head", {}).get("stats") == "+14 Intellect",
              f"(n10) gear: slot names, stats, durability: {sorted(gear)}")
        check([(q["id"], q["zone"]) for q in snap["quests"]] == [(2001, "Stonemarch"), (2004, "Hollow Keep")],
              f"(n10) quests with their zones: {[(q['id'], q['zone']) for q in snap['quests']]}")
        done = parse.parse_nextup_done(db)
        check(list(done) == ["quest:2001"], f"(n10) the done log survives next to the snapshot: {list(done)}")

        args = [sys.executable, str(ROOT / "tools" / "next-up"), "--gearsnap", str(FIX / "GearSnap.lua"), "--nextup-sv", str(saved),
                "--constants", str(FIX / "constants-test.json"), "--now", str(NOW + 100)]
        js = subprocess.run(args + ["--out", "json"], capture_output=True, text=True, check=False)
        check(js.returncode == 0, f"(n10) tools/next-up ranks from the saved file: rc {js.returncode} {js.stderr.strip()!r}")
        if js.returncode == 0:
            doc = json.loads(js.stdout)
            rows = doc["rows"] + doc["hidden"]
            check(doc["character"] == "Testy" and doc["level"] == 42 and doc["freshness"]["snapshot"]["time"] == NOW,
                  f"(n10) character, level and save time come from NextUpDB.snapshot: {doc['character']} {doc['level']} {doc['freshness']['snapshot']}")
            check([(r["rank"], r["kind"]) for r in doc["rows"]] == [(1, "repair")], f"(n10) the worn 12/85 chest makes the repair row: {doc['rows']}")
            check(not any(r["cls"] in ("P1", "P2") or r["kind"] in ("turn-in", "zone") for r in rows),
                  f"(n10) no P1 or P2 row, shown or hidden: {[(r['cls'], r['kind']) for r in rows]}")
        txt = subprocess.run(args, capture_output=True, text=True, check=False)
        check(txt.returncode == 0 and "Next up for Testy (L42)" in txt.stdout and "[P1]" not in txt.stdout and "[P2]" not in txt.stdout,
              f"(n10) the text output has no P1 or P2 row: {txt.stdout.splitlines()[:4]}")

        sv = td / "SavedVariables"
        sv.mkdir()
        shutil.copy(FIX / "GearSnap.lua", sv / "GearSnap.lua")
        shutil.copy(saved, sv / "NextUp.lua")
        ok, why = WATCH.make_check(sv)()
        names = sorted(p.name for p in sv.iterdir())
        check(ok and names == ["GearSnap.lua", "NextUp.lua"], f"(n11) the watcher accepts the pair with no AIQuestHelper.lua: {ok} {why!r} {names}")

    if problems:
        raise AssertionError(f"{len(problems)} check(s) failed:\n" + "\n".join(problems))
    print("test-next-up-snapshot: ok")


if __name__ == "__main__":
    main()
