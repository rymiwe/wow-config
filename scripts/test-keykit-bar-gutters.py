#!/usr/bin/env python3
"""Fail-first: KeyKit 1.26 24 px horizontal gutters on the 3-block row (layout version 8).

Paladin (formless, no Ctrl) uses the `full` / 3-block table. After version 8:

- Horizontal gutters between the three blocks are at least 24 UI px.
- Vertical gutters (between the two 2-row bars, and above the consumable row)
  stay 12 above the utility row. KeyKit 1.41 (layout version 9): the gap between
  the two 2-row bars of a block is 3, the slot spacing: upper y 130, lower y 52,
  block top 205.
- Stance and pet sit at y 226; stance and hidden Ctrl bars at x 510 (mover
  written even while the Ctrl bars are disabled). Pet stays at 0,226.
- BAR_LAYOUT_VERSION is 9 (tags 9full3 / 9full); STANCE_LAYOUT_VERSION stays 8.
- buttonSize 36, buttonSpacing 3, 6 buttons per row, backdrop/showGrid and
  placeholders are unchanged. ElvUF_* movers are never written.

The `full` table is shared by every formless class without Ctrl binds (see
the proof). This harness runs a Paladin (Wesso) login.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

# Geometry the 1.26 Paladin full3 layout must satisfy (UI px).
BLOCK_W = 6 * 36 + 5 * 3  # 231
BLOCK_H = 36 + 3 + 36     # 75
UTIL_H = 36
HGUTTER = 24
VGUTTER = 12      # above the utility row (unchanged)
ROWGAP = 3        # between the two 2-row bars of a block = buttonSpacing (KeyKit 1.41)
BLOCK_TOP_MAX = 205
STANCE_PET_Y = 226
STANCE_CTRL_X = 510
CTRL_X = STANCE_CTRL_X
WANT_SHIFT, WANT_PLAIN, WANT_ALT = -255, 0, 255
WANT_UPPER, WANT_LOWER = 130, 52

HARNESS = r"""
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local P = "BOTTOM,ElvUIParent,BOTTOM,"
local function at(x, y) return P .. x .. "," .. y end
-- 1.24 / 1.21 Paladin positions, plus stale hidden Ctrl at 351 (live WTF).
local PLAYER, CAST = at(-136, 230), at(-136, 216)
local movers = {
  ElvAB_2 = at(-234, 121), ElvAB_8 = at(-234, 43),
  ElvAB_1 = at(0, 121), ElvAB_3 = at(0, 43),
  ElvAB_4 = at(234, 121), ElvAB_5 = at(234, 43),
  ElvAB_6 = at(-117, 4), ElvAB_7 = at(234, 4),
  ElvAB_9 = at(351, 121), ElvAB_10 = at(351, 43),
  ShiftAB = at(468, 199), PetAB = at(0, 199),
  ElvUF_PlayerMover = PLAYER, ElvUF_PlayerCastbarMover = CAST,
  ElvUF_TargetMover = at(136, 230),
}
local tags6 = { barPet = 1, bar6 = "6full", bar7 = "6full" }
for _, b in ipairs({ "bar1", "bar3", "bar4", "bar5", "bar2", "bar8" }) do tags6[b] = "6full3" end
tags6.stanceBar = "6full3"

local frames = {}
local function obj(name)
  local o = setmetatable({ _scripts = {}, _events = {}, _name = name }, { __index = function(_, k)
    if type(k) == "string" and k:match("^[A-Z]") then return function() end end
  end })
  function o:SetScript(ev, fn) self._scripts[ev] = fn end
  function o:RegisterEvent(ev) self._events[ev] = true end
  function o:UnregisterEvent(ev) self._events[ev] = nil end
  function o:CreateFontString() return obj() end
  function o:CreateTexture() return obj() end
  frames[#frames + 1] = o
  return o
end
function CreateFrame(_, name) local o = obj(name) if name then _G[name] = o end return o end
UIParent = obj("UIParent"); UISpecialFrames = {}; tinsert = table.insert
DEFAULT_CHAT_FRAME = { AddMessage = function() end }
C_Timer = { After = function(_, fn) fn() end }
function InCombatLockdown() return false end
function UnitClass() return "Paladin", "PALADIN" end
function UnitName() return "Wesso" end
function GetRealmName() return "Back" end
function UnitLevel() return 34 end
SlashCmdList = {}
local bindWrites, actionWrites = 0, 0
function GetCurrentBindingSet() return 2 end
function GetBindingAction() return "" end
function GetBindingKey() end
function SetBinding() bindWrites = bindWrites + 1 return true end
SetBindingSpell, SetBindingItem, SetBindingMacro, SetBindingClick = SetBinding, SetBinding, SetBinding, SetBinding
function GetActionInfo() end
function PickupAction() actionWrites = actionWrites + 1 end
function PlaceAction() actionWrites = actionWrites + 1 end
function ClearCursor() end
function GetCursorInfo() end
C_Spell = { GetSpellInfo = function() end, PickupSpell = function() end }
C_Item = { PickupItem = function() end }

local store, writes, setPoints = movers, {}, {}
local moverProxy = setmetatable({}, {
  __index = function(_, k) return store[k] end,
  __newindex = function(_, k, v) writes[#writes + 1] = k store[k] = v end,
})
local E = { db = { actionbar = { barPet = {} }, movers = moverProxy }, myclass = "PALADIN",
            CreatedMovers = { ShiftAB = true, PetAB = true } }
for i = 1, 10 do E.db.actionbar["bar" .. i] = { enabled = true, paging = {} } end
function E:SetMoverPoints(n) setPoints[n] = true end
local AB = { handledBars = {} }
for i = 1, 10 do AB.handledBars["bar" .. i] = true end
function AB:UpdateButtonSettings() end
function AB:PositionAndSizeBarPet() end
function E:GetModule(n) if n == "ActionBars" then return AB end end
ElvUI = { E }

KeyKitDB = { placeholders = true, clearBars = true, personal = {} }
KeyKitCharDB = { direct = {}, barsPlaced = tags6, appliedProfileId = "forever-paladin-holy-optimal-34" }
local ns = {}
for _, f in ipairs({ "Core.lua", "Profiles.lua", "KeyKit.lua" }) do assert(loadfile(dir .. "/" .. f))("KeyKit", ns) end
local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end
fire("ADDON_LOADED", "KeyKit")
check(KeyKitDB.placeholders == true, "placeholders flipped on login")
fire("PLAYER_LOGIN")
check(KeyKitDB.placeholders == true, "placeholders flipped after login")
check(bindWrites == 0, "SetupBars wrote " .. bindWrites .. " key bindings")
check(actionWrites == 0, "SetupBars touched " .. actionWrites .. " action slots")

local OK = { ShiftAB = true, PetAB = true }
for i = 1, 10 do OK["ElvAB_" .. i] = true end
for _, k in ipairs(writes) do
  check(OK[k], "wrote non-KeyKit mover " .. k)
  check(not k:match("^ElvUF_"), "wrote unit-frame mover " .. k)
  check(setPoints[k], "wrote " .. k .. " without SetMoverPoints")
end
check(store.ElvUF_PlayerMover == PLAYER, "player mover changed: " .. tostring(store.ElvUF_PlayerMover))
check(store.ElvUF_PlayerCastbarMover == CAST, "castbar mover changed: " .. tostring(store.ElvUF_PlayerCastbarMover))

local function xy(k)
  local x, y = (store[k] or ""):match(",(-?%d+),(-?%d+)$")
  return tonumber(x), tonumber(y)
end
local sx, su = xy("ElvAB_2"); local _, sl = xy("ElvAB_8")
local px, pu = xy("ElvAB_1"); local _, pl = xy("ElvAB_3")
local ax, au = xy("ElvAB_4"); local _, al = xy("ElvAB_5")
local cx, cu = xy("ElvAB_9"); local _, cl = xy("ElvAB_10")
local _, stanceY = xy("ShiftAB"); local petX, petY = xy("PetAB")
local util6x, util6y = xy("ElvAB_6"); local util7x, util7y = xy("ElvAB_7")

check(sx == -255 and px == 0 and ax == 255,
  ("centers Shift %s Plain %s Alt %s, want -255 0 255"):format(tostring(sx), tostring(px), tostring(ax)))
check(su == 130 and pu == 130 and au == 130, "upper bars not all at y 130")
check(sl == 52 and pl == 52 and al == 52, "lower bars not all at y 52")
check(cx == 510 and cu == 130 and cl == 52,
  ("Ctrl bars at %s,%s / %s, want 510,130 / 52"):format(tostring(cx), tostring(cu), tostring(cl)))
check(E.db.actionbar.bar9.enabled == false and E.db.actionbar.bar10.enabled == false,
  "Ctrl bars must stay disabled on Paladin")
check(stanceY == 226, "stance y = " .. tostring(stanceY) .. ", want 226")
check(store.ShiftAB == at(510, 226), "stance = " .. tostring(store.ShiftAB) .. ", want " .. at(510, 226))
check(petX == 0 and petY == 226, "pet at " .. tostring(store.PetAB) .. ", want " .. at(0, 226))
check(util6x == -117 and util6y == 4 and util7x == 234 and util7y == 4, "utility row moved")

-- Gutters from the placed movers (buttonSize 36, spacing 3, 6 per row).
local W, H, UH, HG, VG, RG = 231, 75, 36, 24, 12, 3
local function gap(a_right, b_left) return b_left - a_right end
local shift_right, plain_left = sx + W/2, px - W/2
local plain_right, alt_left = px + W/2, ax - W/2
local g_sp, g_pa = gap(shift_right, plain_left), gap(plain_right, alt_left)
check(g_sp >= HG, "gutter Shift-Plain = " .. tostring(g_sp) .. ", want >= 24")
check(g_pa >= HG, "gutter Plain-Alt = " .. tostring(g_pa) .. ", want >= 24")
local lower_top, upper_bot = sl + H, su
local g_rows = upper_bot - lower_top
check(g_rows == RG, "gap between the two bars of a block = " .. tostring(g_rows) .. ", want 3 (slot spacing)")
local util_top = util6y + UH
local g_util = sl - util_top
check(g_util == VG, "gap above the consumable row = " .. tostring(g_util) .. ", want 12")
local block_top = su + H
check(block_top <= 205, "block top = " .. tostring(block_top) .. ", want <= 205")

local ab = E.db.actionbar
for _, b in ipairs({ "bar1", "bar2", "bar3", "bar4", "bar5", "bar8" }) do
  local d = ab[b]
  check(d.buttons == 12 and d.buttonsPerRow == 6 and d.buttonSize == 36 and d.buttonSpacing == 3
    and d.backdrop == false and d.showGrid == false and d.point == "TOPLEFT", b .. " shape changed")
end
check(ab.bar6.buttonsPerRow == 12 and ab.bar6.buttonSize == 36 and ab.bar6.buttonSpacing == 3
  and ab.bar6.backdrop == false and ab.bar6.showGrid == false, "bar6 shape changed")
check(ab.bar7.buttonsPerRow == 6 and ab.bar7.buttonSize == 36 and ab.bar7.buttonSpacing == 3
  and ab.bar7.backdrop == false and ab.bar7.showGrid == false, "bar7 shape changed")

local placed = KeyKitCharDB.barsPlaced
check(placed.bar2 == "9full3" and placed.bar1 == "9full3" and placed.bar8 == "9full3",
  "block tags " .. tostring(placed.bar2) .. "/" .. tostring(placed.bar1) .. ", want 9full3")
check(placed.bar6 == "9full" and placed.bar7 == "9full", "utility tags " .. tostring(placed.bar6))
check(placed.stanceBar == "8full3", "stance tag " .. tostring(placed.stanceBar) .. ", want 9full3")
check(placed.bar9 == "9full3" and placed.bar10 == "9full3",
  "hidden Ctrl tags " .. tostring(placed.bar9) .. "/" .. tostring(placed.bar10) .. ", want 9full3")
check(placed.barPet == 2, "pet layout version tag " .. tostring(placed.barPet) .. ", want 2")

-- Second login: already on 8, no further mover writes.
writes, setPoints = {}, {}
fire("PLAYER_LOGIN")
check(#writes == 0, "second login rewrote movers: " .. table.concat(writes, ","))
check(store.ElvUF_PlayerMover == PLAYER and store.ElvUF_PlayerCastbarMover == CAST, "player/castbar moved on second login")

if failures > 0 then os.exit(1) end
print("harness: ok")
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def find_lua() -> str:
    for name in ("lua5.1", "luajit", "lua"):
        path = shutil.which(name)
        if path and subprocess.run([path, "-e", "assert(setfenv and loadstring)"], capture_output=True).returncode == 0:
            return path
    fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
    return ""


def parse_full_movers(src: str) -> dict[str, tuple[int, int]]:
    """Parse BAR_SETUP `full =` coordinates (the 3-block table), plus STANCE_AT.full and PET_AT."""
    out: dict[str, tuple[int, int]] = {}
    # barN  = { mover = "...",  full = "BOTTOM,ElvUIParent,BOTTOM,x,y"
    for m in re.finditer(
        r"\b(bar\d+)\s*=\s*\{[^}]*?\bfull\s*=\s*\"BOTTOM,ElvUIParent,BOTTOM,(-?\d+),(-?\d+)\"",
        src,
        re.S,
    ):
        out[m.group(1)] = (int(m.group(2)), int(m.group(3)))
    sm = re.search(r'STANCE_AT\s*=\s*\{\s*full\s*=\s*"BOTTOM,ElvUIParent,BOTTOM,(-?\d+),(-?\d+)"', src)
    if sm:
        out["stance"] = (int(sm.group(1)), int(sm.group(2)))
    pm = re.search(r'PET_AT\s*=\s*"BOTTOM,ElvUIParent,BOTTOM,(-?\d+),(-?\d+)"', src)
    if pm:
        out["pet"] = (int(pm.group(1)), int(pm.group(2)))
    return out


def assert_source() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 26):
        fail('KeyKit.toc must have "## Version: 1.26" or later')
    src = KEYKIT.read_text(encoding="utf-8")
    for name, want in (("BAR_LAYOUT_VERSION", 9), ("STANCE_LAYOUT_VERSION", 8)):
        v = re.search(rf"^local {name} = (\d+)", src, re.M)
        if not v or int(v.group(1)) != want:
            fail(f"{name} = {v.group(1) if v else '?'}, want {want}")
    # Keep intra-bar size/spacing.
    if not re.search(r"buttonSize\s*=\s*36", src) or not re.search(r"buttonSpacing\s*=\s*3", src):
        fail("buttonSize 36 / buttonSpacing 3 must stay")
    if re.search(r"ElvUF_", src) and re.search(
        r"E\.db\.movers\[.ElvUF_", src
    ):
        fail("SetupBars must not write ElvUF_* movers")
    movers = parse_full_movers(src)
    for key in ("bar1", "bar2", "bar3", "bar4", "bar5", "bar8", "bar9", "bar10", "stance", "pet"):
        if key not in movers:
            fail(f"could not parse `full` (or stance/pet) mover for {key}")
    sx, su = movers["bar2"]
    px, pu = movers["bar1"]
    ax, au = movers["bar4"]
    sl = movers["bar8"][1]
    pl = movers["bar3"][1]
    al = movers["bar5"][1]
    if (sx, px, ax) != (WANT_SHIFT, WANT_PLAIN, WANT_ALT):
        fail(f"full3 centers Shift/Plain/Alt = {sx},{px},{ax}, want {WANT_SHIFT},{WANT_PLAIN},{WANT_ALT}")
    if not (su == pu == au == WANT_UPPER and sl == pl == al == WANT_LOWER):
        fail(f"full3 y upper/lower = {su}/{sl}, want {WANT_UPPER}/{WANT_LOWER}")
    shift_right, plain_left = sx + BLOCK_W / 2, px - BLOCK_W / 2
    plain_right, alt_left = px + BLOCK_W / 2, ax - BLOCK_W / 2
    g_sp, g_pa = plain_left - shift_right, alt_left - plain_right
    if g_sp < HGUTTER or g_pa < HGUTTER:
        fail(f"source gutters Shift-Plain={g_sp}, Plain-Alt={g_pa}, want >= {HGUTTER}")
    g_rows = su - (sl + BLOCK_H)
    if g_rows != ROWGAP:
        fail(f"source gap between the two bars of a block = {g_rows}, want {ROWGAP}")
    g_util = sl - (4 + UTIL_H)
    if g_util != VGUTTER:
        fail(f"source gap above consumable row = {g_util}, want {VGUTTER}")
    block_top = su + BLOCK_H
    if block_top > BLOCK_TOP_MAX:
        fail(f"source block top = {block_top}, want <= {BLOCK_TOP_MAX}")
    if movers["stance"][1] != STANCE_PET_Y or movers["pet"][1] != STANCE_PET_Y:
        fail(f"source stance/pet y = {movers['stance'][1]}/{movers['pet'][1]}, want {STANCE_PET_Y}")
    if movers["stance"][0] != STANCE_CTRL_X:
        fail(f"source stance x = {movers['stance'][0]}, want {STANCE_CTRL_X}")
    if movers["pet"][0] != 0:
        fail(f"source pet x = {movers['pet'][0]}, want 0")
    if movers["bar9"][0] != CTRL_X or movers["bar10"][0] != CTRL_X:
        fail(f"source Ctrl x = {movers['bar9'][0]}/{movers['bar10'][0]}, want {CTRL_X}")
    if movers["bar9"][1] != WANT_UPPER or movers["bar10"][1] != WANT_LOWER:
        fail(f"source Ctrl y = {movers['bar9'][1]}/{movers['bar10'][1]}, want {WANT_UPPER}/{WANT_LOWER}")
    if "scripts/test-keykit-bar-gutters.py" not in CHECK_SH.read_text(encoding="utf-8"):
        fail("keykit-check.sh must run scripts/test-keykit-bar-gutters.py")


def assert_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-gutters-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR)], capture_output=True, text=True)
    if proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        fail("Lua harness failed (see FAIL lines above)")


def main() -> int:
    errors = []
    for step in (assert_source, assert_harness):
        try:
            step()
        except AssertionError as e:
            errors.append(f"{step.__name__}: {e}")
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("test-keykit-bar-gutters: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
