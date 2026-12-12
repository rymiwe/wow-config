#!/usr/bin/env python3
"""NextUp fix 8: every row is one plain left-click, and rows hide themselves when the game says they are done (Ryan 2026-12-10).

Ryan: "i'm not really sure the point of having the next-up text in the game unless it's interactive in some way".
Spec: the fleet handoff wow/2026-12-10-nextup-interactive-fix8.md. The window logic is plain Lua (NextUpCore.lua) so it runs
here under `lua` with mocked frames and a mocked game (scripts/fixtures/next-up/fix8/harness.lua); the Python pipeline
writes NextUpData.lua for a synthetic world and the harness loads that file too.

Checks (the harness prints key=value lines):
  (s1) the window shows the save age, every row and every item line; every clickable row has a "left-click: ..." hint; a row with
       nothing to do says "no click action"; /nextup and Escape still work; only OnEvent, OnMouseUp, OnEnter, OnLeave, OnDragStart,
       OnDragStop scripts are set; no timer is created;
  (s2) one plain left-click acts, nothing else does (right button, shift, ctrl, alt: no call):
       zone row: C_Map.SetUserWaypoint + supertracking; else TomTom if installed; else the coordinates in chat;
       auction line: house closed -> "open the auction house first" and no search; open -> the item name goes into the search box
       and the search starts (Blizzard window, or Auctionator if present, or the old window); never a bid, buyout or post;
       quest row: the quest is tracked; dungeon row: the quest is tracked, else the map opens at the entrance;
  (s3) hide when done, from game events, no reload: an item in bags or worn hides its auction line (and the list row when every
       line is gone); a quest turned in or gone from the log hides its row; arriving in the zone hides the zone row; each is logged
       in NextUpDB.done with a time and reason; the events take no game action and start no timer; an empty quest log right after
       login hides nothing; after a reload, rows logged after the save stay hidden and rows logged before it come back;
  (s4) the NextUpData.lua the pipeline wrote for the synthetic world loads, shows clickable rows with hints, and its item line
       searches by item name.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
ADDON = ROOT / "_forever_" / "Interface" / "AddOns" / "NextUp"
HARNESS = FIX / "fix8" / "harness.lua"
HANDOFF = ROOT / "scripts" / "next-up-handoff.py"
NOW = 1796859638 + 600
W4 = FIX / "fix4" / "world"
PIPE_ARGS = ["--gearsnap", W4 / "GearSnap.lua", "--aiqh", W4 / "AIQuestHelper.lua", "--character", "Testy",
             "--pawn-lua", FIX / "fix4" / "pawn-ret-weights.lua", "--forever-data", W4 / "forever-data",
             "--prices", W4 / "tsm_AppData.lua", "--items-cache", W4 / "items-cache", "--item-csv", W4 / "Item.csv",
             "--constants", floor_off_constants(), "--now", NOW, "--top", 8]


def fail(msg: str) -> None:
    raise AssertionError(msg)


def pipeline_file(td: Path) -> Path:
    addon = td / "Interface" / "AddOns" / "NextUp"
    h = SourceFileLoader("next_up_handoff_t", str(HANDOFF)).load_module()
    with redirect_stdout(io.StringIO()):
        rc = h.main(["write", "--addon-dir", str(addon), "--note", "reload", "--"] + [str(a) for a in PIPE_ARGS])
    if rc != 0:
        fail(f"the handoff write failed with {rc}")
    return addon / "NextUpData.lua"


def run_harness(pipe: Path) -> dict:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        fail("lua not found; the panel cannot be checked")
    r = subprocess.run([lua, str(HARNESS), str(ADDON), str(pipe)], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"lua harness failed: {r.stderr.strip()[:800]}")
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def main() -> None:
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        try:
            pipe = pipeline_file(Path(td))
        except Exception as e:  # noqa: BLE001
            print(f"     (pipeline: {type(e).__name__}: {e})")
            pipe = Path(td) / "missing.lua"
        try:
            got = run_harness(pipe)
        except AssertionError as e:
            fail(str(e))
    for k, v in got.items():
        print(f"{k} = {v}")

    def want(key: str, expected: str) -> None:
        if got.get(key) != expected:
            problems.append(f"{key} = {got.get(key)!r}, wanted {expected!r}")

    for k in ("s1_header", "s1_has_rows", "s1_item_lines", "s1_extra_shown", "s1_every_clickable_has_hint", "s1_hint_zone",
              "s1_hint_auction", "s1_hint_quest", "s1_nothing_to_click_row", "s1_p0_hint", "s1_slash", "s1_escape", "s1_slash_hides",
              "s1_slash_shows", "s1_no_timers", "s2_waypoint_chat", "s2_chat_coords", "s2_ah_closed_msg", "s3_start_all_visible",
              "s3_bag_hides_item_line", "s3_bag_logged", "s3_equipped_hides_line_and_header", "s3_equipped_logged",
              "s3_turned_in_hides_row", "s3_turned_in_logged", "s3_gone_from_log_hides_row", "s3_gone_logged",
              "s3_zone_arrival_hides_row", "s3_zone_logged", "s3_untouched_row_still_there", "s3_events_took_no_action",
              "s3_empty_log_hides_nothing", "s3_reload_hides_logged_after_save", "s3_reload_shows_logged_before_save",
              "s4_all_hints"):
        want(k, "true")
    want("s1_scripts_on_events_only", "ok")
    want("s1_clickables", "6")  # quest row, zone row, two auction lines, two dungeon rows; the repair row and the list header are not
    want("s2_waypoint_calls", "SetUserWaypoint(7,0.224,0.716);SuperTrack(true)")
    want("s2_modified_clicks_do_nothing", "0")
    want("s2_tomtom_calls", "TomTom(7,0.224,0.716)")
    want("s2_chat_calls", "0")
    want("s2_ah_closed_calls", "0")
    want("s2_ah_blizzard_calls", "AH.SetText(Test Cloak);AH.StartSearch()")
    want("s2_ah_auctionator_calls", "Auctionator.MultiSearch(Test Cloak)")
    want("s2_ah_old_calls", "Browse.SetText(Test Cloak);AuctionFrameBrowse_Search()")
    want("s2_quest_calls", "AddQuestWatch(2001)")
    want("s2_dungeon_quest_calls", "AddQuestWatch(2004)")
    want("s2_dungeon_map_calls", "OpenWorldMap(7)")
    want("s2_dungeon_quest_gone_map_calls", "OpenWorldMap(8)")
    for k in ("s2_forbidden", "s2_forbidden_all", "s3_forbidden", "s4_forbidden"):
        want(k, "none")
    if got.get("s4_rows_from_pipeline") in (None, "0"):
        problems.append(f"s4_rows_from_pipeline = {got.get('s4_rows_from_pipeline')!r}, wanted rows from the pipeline's NextUpData.lua")
    if not (got.get("s4_item_click") or "").startswith(("AH.SetText(Test ", "Auctionator")):
        problems.append(f"s4_item_click = {got.get('s4_item_click')!r}, wanted the item name put into the search box")
    if problems:
        fail("%d check(s) failed:\n" % len(problems) + "\n".join(problems))
    print("test-next-up-fix8-lua: ok")


if __name__ == "__main__":
    main()
