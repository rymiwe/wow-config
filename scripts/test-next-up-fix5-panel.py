#!/usr/bin/env python3
"""NextUp fix 5, item 4: the in-game panel shows the ranked advice after a /reload.

Before: `next-up-handoff.py write` recorded only seq, generated_at, from_sv_time and a note, so a /reload showed no advice.
Now: `next-up-handoff.py write --addon-dir DIR --note N -- <next-up arguments>` runs the ranker once (in this process, no
program is started) and writes the ranked rows into NextUpData.lua (schema 3 since fix 8; fix 5 wrote schema 2): rank, class (P0 to P4), title, where, why,
notice; plus the notes, the save time and the price time. NextUp.lua draws them in a plain text window (/nextup toggles
it; Escape closes it) on the first PLAYER_ENTERING_WORLD of a session. It is advice only: nothing secure, and no
scripts other than OnEvent, the window's drag and, since fix 8, the row clicks (checked in test-next-up-fix8-lua.py).

Checks, with synthetic worlds:
  (p1) the data file's rows equal `next-up --out json` rows for a P0/P1/P2/P4 world and for a P3 (prices) world;
  (p2) the P3 row carries its prices; from_sv_time is the AI Quest Helper save time; the file is under 20 KB;
  (p3) a refused run (an empty save with no fallback) writes status "refused" with the reason and no rows, so a
       reload never shows the older advice as if it were current;
  (p4) a write without `--` keeps the stage 0 file (schema 1, no rows);
  (p5) in a Lua harness, the window text holds every row's title, where and why, the age of the save, and the
       refusal message; /nextup hides and shows it; only OnEvent/OnDragStart/OnDragStop scripts are set.
"""
from __future__ import annotations

import io
import json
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
CLI = ROOT / "tools" / "next-up"
HANDOFF = ROOT / "scripts" / "next-up-handoff.py"
LUA = ROOT / "_forever_" / "Interface" / "AddOns" / "NextUp" / "NextUp.lua"
AH = ROOT / "tools" / "ah-upgrades"
NOW = 1796859638 + 600


def fail(msg: str) -> None:
    raise AssertionError(msg)


WORLD_A = ["--gearsnap", FIX / "GearSnap.lua", "--aiqh", FIX / "AIQuestHelper.lua", "--zygor-sv", FIX / "ZygorGuidesViewerForever.lua",
           "--zygor-guides", FIX / "synthetic-guides.lua", "--fdj", FIX / "ForeverDungeonJournal.lua", "--character", "Testy",
           "--constants", FIX / "constants-test.json", "--now", NOW]
W4 = FIX / "fix4" / "world"
WORLD_B = ["--gearsnap", W4 / "GearSnap.lua", "--aiqh", W4 / "AIQuestHelper.lua", "--character", "Testy",
           "--pawn-lua", FIX / "fix4" / "pawn-ret-weights.lua", "--forever-data", W4 / "forever-data",
           "--prices", W4 / "tsm_AppData.lua", "--items-cache", W4 / "items-cache", "--item-csv", W4 / "Item.csv",
           "--constants", floor_off_constants(), "--now", NOW, "--top", 8]
E = FIX / "fix5" / "empty"
WORLD_EMPTY = ["--gearsnap", E / "GearSnap-empty.lua", "--aiqh", E / "AIQuestHelper-empty.lua", "--character", "Testy", "--now", NOW]


def cli_json(args) -> dict:
    r = subprocess.run([sys.executable, str(CLI)] + [str(a) for a in args] + ["--out", "json"], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed: {r.stderr}")
    return json.loads(r.stdout)


def handoff_write(addon: Path, args, note="reload") -> tuple[int, str]:
    h = SourceFileLoader("next_up_handoff_t", str(HANDOFF)).load_module()
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            rc = h.main(["write", "--addon-dir", str(addon), "--note", note, "--"] + [str(a) for a in args])
    except SystemExit as e:  # argparse rejected the arguments
        rc = int(e.code or 0)
    return rc, out.getvalue()


def read_data(addon: Path) -> dict:
    LuaReader = SourceFileLoader("ah", str(AH)).load_module().LuaReader
    return LuaReader((addon / "NextUpData.lua").read_text(encoding="utf-8")).parse_file()["NextUpData"]


def lua_list(t) -> list:
    return [t[k] for k in sorted(t)] if isinstance(t, dict) else list(t or [])


HARNESS = r"""
local events, handler, printed, scripts, frames, strs, slash = {}, nil, {}, {}, {}, {}, nil
local loose = { __index = function() return function() end end }  -- any frame method not listed below does nothing
UIParent = {}
UISpecialFrames = {}
function tinsert(t, v) t[#t + 1] = v end
SlashCmdList = {}
function CreateFrame(kind, name)
  local f = { shown = false, name = name }
  frames[#frames + 1] = f
  function f:RegisterEvent(e) events[#events + 1] = e end
  function f:SetScript(k, fn) scripts[k] = fn and true or nil; if k == "OnEvent" and not handler then handler = fn end end
  function f:SetSize() end
  function f:SetPoint() end
  function f:SetMovable() end
  function f:EnableMouse() end
  function f:RegisterForDrag() end
  function f:StartMoving() end
  function f:StopMovingOrSizing() end
  function f:SetFrameStrata() end
  function f:Show() self.shown = true end
  function f:Hide() self.shown = false end
  function f:IsShown() return self.shown end
  function f:CreateTexture() return setmetatable({}, loose) end
  function f:CreateFontString()
    local s = { text = "" }
    function s:SetText(x) self.text = x end
    function s:GetStringHeight() return 14 end
    strs[#strs + 1] = s
    return setmetatable(s, loose)
  end
  return setmetatable(f, loose)
end
function time() return 1796860000 end
function GetTime() return 1.5 end
function print(...) printed[#printed + 1] = table.concat({ ... }, " ") end
local function boot(data)
  events, handler, printed, scripts, frames, strs = {}, nil, {}, {}, {}, {}
  NextUpData = data
  NextUpDB = nil
  dofile(CORE_PATH)
  dofile(LUA_PATH)
end
local function enter()
  handler(nil, "ADDON_LOADED", "NextUp")
  handler(nil, "PLAYER_ENTERING_WORLD", true, false)
end
local function panel_text()
  local parts, panel = {}, nil
  for _, f in ipairs(frames) do if f.name == "NextUpPanel" then panel = f end end
  for _, s in ipairs(strs) do if s.text ~= "" then parts[#parts + 1] = s.text end end
  if not panel or #parts == 0 then return nil, nil end
  return table.concat(parts, "\n"), panel
end
local function emit(tag, v) io.write(tag, "=", tostring(v), "\n") end

boot({ schema = 2, seq = 3, generated_at = 1796859900, from_sv_time = 1796859000, character = "Testy", level = 42,
       status = "ok", note = "t",
       rows = { { rank = 1, cls = "P3", title = "Buy 1 auction upgrade, about 99s 99c", where = "auction house",
                  why = "Test Dark Leather Cloak 99s 99c (+3.29 over empty)" },
                { rank = 2, cls = "P4", title = "Run Test Dungeon", where = "Test Dungeon (entrance: Test Zone)",
                  why = "expected +6.7 per run", notice = "a pipe | in text" } },
       notes = { "Ret scale: test" } })
enter()
local text, frame = panel_text()
emit("panel_exists", text ~= nil)
emit("shown", frame and frame.shown)
for _, want in ipairs({ "Testy", "Buy 1 auction upgrade, about 99s 99c", "auction house", "99s 99c (+3.29 over empty)",
                        "Run Test Dungeon", "Test Dungeon (entrance: Test Zone)", "expected +6.7 per run", "P3", "P4",
                        "Ret scale: test", "16 min", "a pipe || in text" }) do
  emit("has[" .. want .. "]", text ~= nil and text:find(want, 1, true) ~= nil)
end
emit("slash_registered", type(SlashCmdList["NEXTUP"]) == "function" and SLASH_NEXTUP1 == "/nextup")
if type(SlashCmdList["NEXTUP"]) == "function" and frame then
  SlashCmdList["NEXTUP"]("")
  emit("after_toggle_shown", frame.shown)
  SlashCmdList["NEXTUP"]("")
  emit("after_second_toggle_shown", frame.shown)
  emit("escape_closes", #UISpecialFrames == 1 and UISpecialFrames[1] == frame.name)
end
local kinds = {}
for k in pairs(scripts) do kinds[#kinds + 1] = k end
table.sort(kinds)
emit("scripts", table.concat(kinds, ","))

boot({ schema = 2, seq = 4, generated_at = 1796859900, from_sv_time = 1796859000, character = "Testy", level = 42,
       status = "refused", message = "the 16:26 AI Quest Helper save is empty", rows = {}, notes = {} })
enter()
text = panel_text()
emit("refused_has_message", text ~= nil and text:find("the 16:26 AI Quest Helper save is empty", 1, true) ~= nil)

boot({ schema = 1, seq = 7, generated_at = 1796859900, from_sv_time = 0, note = "stage 0" })
enter()
emit("stage0_panel", panel_text() ~= nil)
emit("stage0_printed", #printed)
"""


def lua_checks() -> list[str]:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        fail("lua not found; the panel cannot be checked")
    with tempfile.TemporaryDirectory() as td:
        h = Path(td) / "harness.lua"
        h.write_text(f'LUA_PATH = "{LUA.as_posix()}"\nCORE_PATH = "{LUA.with_name("NextUpCore.lua").as_posix()}"\n' + HARNESS, encoding="utf-8")
        r = subprocess.run([lua, str(h)], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        return [f"lua harness failed: {r.stderr.strip()[:400]}"]
    got = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    want = {"panel_exists": "true", "shown": "true", "slash_registered": "true", "after_toggle_shown": "false",
            "after_second_toggle_shown": "true", "escape_closes": "true", "scripts": "OnDragStart,OnDragStop,OnEvent",
            "refused_has_message": "true", "stage0_panel": "false", "stage0_printed": "1"}
    for k in ("Testy", "Buy 1 auction upgrade, about 99s 99c", "auction house", "99s 99c (+3.29 over empty)", "Run Test Dungeon",
              "Test Dungeon (entrance: Test Zone)", "expected +6.7 per run", "P3", "P4", "Ret scale: test", "16 min",
              "a pipe || in text"):
        want[f"has[{k}]"] = "true"
    return [f"lua: {k} = {got.get(k)!r}, wanted {v!r}" for k, v in want.items() if got.get(k) != v]


def main() -> None:
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    for name, world in (("P0/P1/P2/P4 world", WORLD_A), ("P3 world", WORLD_B)):
        want = cli_json(world)
        with tempfile.TemporaryDirectory() as td:
            addon = Path(td) / "Interface" / "AddOns" / "NextUp"
            try:
                rc, out = handoff_write(addon, world)
                data = read_data(addon) if rc == 0 else {}
            except Exception as e:  # the file or the option may not exist yet
                rc, out, data = -1, "", {}
                print(f"     ({name}: {type(e).__name__}: {e})")
            rows = [(r["cls"], r["title"], r["where"], r["why"]) for r in want["rows"]]
            got = [(r.get("cls"), r.get("title"), r.get("where"), r.get("why")) for r in lua_list(data.get("rows"))]
            check(rc == 0 and data.get("schema") == 3 and data.get("status") == "ok" and got == rows and rows,
                  f"(p1) {name}: NextUpData.lua rows equal next-up's {len(rows)} rows (rc {rc}, schema {data.get('schema')}, got {len(got)})")
            if name == "P3 world":
                p3 = [r for r in lua_list(data.get("rows")) if r.get("cls") == "P3"]
                check(bool(p3) and "99s 99c" in (p3[0].get("why") or "") + (p3[0].get("title") or ""),
                      f"(p2) the P3 row carries its prices: {p3[:1]}")
            t = want["freshness"]["aiqh"]["time"]
            check(data.get("from_sv_time") == t, f"(p2) {name}: from_sv_time is the AI Quest Helper save time ({data.get('from_sv_time')} vs {t})")
            size = (addon / "NextUpData.lua").stat().st_size if (addon / "NextUpData.lua").exists() else 0
            check(0 < size < 20 * 1024, f"(p2) {name}: data file is {size} bytes (under 20480)")
    with tempfile.TemporaryDirectory() as td:
        addon = Path(td) / "Interface" / "AddOns" / "NextUp"
        try:
            rc, _ = handoff_write(addon, WORLD_EMPTY)
            data = read_data(addon)
        except Exception as e:
            rc, data = -1, {}
            print(f"     (refused case: {type(e).__name__}: {e})")
        check(rc == 0 and data.get("status") == "refused" and "empty" in (data.get("message") or "") and not lua_list(data.get("rows")),
              f"(p3) an empty save with no fallback writes status refused with the reason and no rows (rc {rc}, status {data.get('status')})")
    with tempfile.TemporaryDirectory() as td:
        addon = Path(td) / "Interface" / "AddOns" / "NextUp"
        h = SourceFileLoader("next_up_handoff_t2", str(HANDOFF)).load_module()
        with redirect_stdout(io.StringIO()):
            rc = h.main(["write", "--addon-dir", str(addon), "--note", "manual"])
        data = read_data(addon)
        check(rc == 0 and data.get("schema") == 1 and "rows" not in data and data.get("note") == "manual",
              f"(p4) a write without -- keeps the stage 0 file: {data}")
    problems += lua_checks()
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix5-panel: ok")


if __name__ == "__main__":
    main()
