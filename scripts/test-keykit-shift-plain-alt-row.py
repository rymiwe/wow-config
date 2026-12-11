#!/usr/bin/env python3
"""Fail-first: KeyKit 1.21 Shift - Plain - Alt as one centered row.

Runs the real Core.lua, Profiles.lua and KeyKit.lua under a mocked WoW and
ElvUI API (Lua 5.1) and fires ADDON_LOADED and PLAYER_LOGIN, as:

- Wesso (Paladin, formless, no Ctrl profile): three blocks centered on x 0,
  Shift -255, Plain 0, Alt 255 (upper bars y 130, lower y 52 since KeyKit 1.41), stance 510,226,
  24 px horizontal gutters, vertical still 12 (KeyKit 1.26, layout version 8). The first 1.26 login places
  every bar again whatever its saved position, including a stale or dragged one.
- A Hunter on a Ctrl profile: four blocks, Shift -351, Plain -117, Alt 117,
  Ctrl 351, stance 351,199 (the 1.20 / version-6 row, unchanged).
- A Hunter whose last applied profile has no Ctrl: the login keeps its three
  blocks (the block count follows the applied profile, not "any profile").
- Shift-Left (Druid, form class): compact bar 2 -442,4, stance 0,199, Plain
  -117 and Alt 117, unchanged; 1.20's heal still fires only on an exact known
  position of the other layout.

and checks: order, 255 spacing on the three-block row and 234 on four-block,
symmetry, same y, same block shape; placeholders true before login stays true
(no second switch-off, with or without the 1.20 flag); no ElvUF_* mover write
and the player mover stays -136,230; SetupBars writes no key binding and no
action slot; utility positions unchanged, pet at 0,226; nothing written in combat.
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

SCENARIOS = (
    "wesso_upgrade", "wesso_upgrade_flagged", "wesso_second", "wesso_dragged",
    "wesso_after_ctrl", "wesso_combat", "hunter_ctrl", "hunter_noctrl_stable",
    "hunter_switch_to_ctrl", "shiftleft_upgrade", "shiftleft_heal", "shiftleft_dragged",
)

HARNESS = r"""
local dir, scenario = arg[1], arg[2]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL[" .. scenario .. "]: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local P = "BOTTOM,ElvUIParent,BOTTOM,"
local function at(x, y) return P .. x .. "," .. y end
local PLAYER_MOVER, PLAYER_CAST = at(-136, 230), at(-136, 216)
local UTIL6, UTIL7, PET = at(-117, 4), at(234, 4), at(0, 226)
-- Row positions by block count: Shift upper/lower, Plain, Alt, Ctrl.
local ROW = {
  [3] = { shift = -255, plain = 0, alt = 255, ctrl = 510, stance = at(510, 226), uy = 130, ly = 52 },
  [4] = { shift = -351, plain = -117, alt = 117, ctrl = 351, stance = at(351, 199), uy = 121, ly = 43 },
}
local function rowMovers(n)
  local r = ROW[n]
  return {
    ElvAB_2 = at(r.shift, r.uy), ElvAB_8 = at(r.shift, r.ly),
    ElvAB_1 = at(r.plain, r.uy), ElvAB_3 = at(r.plain, r.ly),
    ElvAB_4 = at(r.alt, r.uy), ElvAB_5 = at(r.alt, r.ly),
    ElvAB_9 = at(r.ctrl, r.uy), ElvAB_10 = at(r.ctrl, r.ly), ShiftAB = r.stance,
  }
end
local function baseMovers(n)
  local m = rowMovers(n)
  m.ElvAB_6, m.ElvAB_7, m.PetAB = UTIL6, UTIL7, PET
  m.ElvUF_PlayerMover, m.ElvUF_PlayerCastbarMover = PLAYER_MOVER, PLAYER_CAST
  m.ElvUF_TargetMover, m.ElvUF_PetMover = at(136, 230), at(-400, 230)
  return m
end
local function formTags(v, n)
  local t = { barPet = 1 }
  for _, b in ipairs({ "bar1", "bar3", "bar4", "bar5", "bar6", "bar7", "bar2", "bar8", "stanceBar" }) do t[b] = v end
  return t
end

local cfg = {
  class = "PALADIN", name = "Wesso", realm = "Back",
  account = { placeholders = true, clearBars = true, personal = {} },
  char = { direct = {}, barsPlaced = formTags("5full") }, -- as saved by 1.20
  movers = baseMovers(4),                                   -- 1.20 row
  combat = false, expectN = 3, expectWrites = nil,
}
-- 1.26 tags as SetupBars writes them.
local function tags126(n)
  local t = { barPet = 2, bar6 = "9full", bar7 = "9full" }
  for _, b in ipairs({ "bar1", "bar3", "bar4", "bar5", "bar2", "bar8" }) do t[b] = "9full" .. n end
  t.bar9, t.bar10 = "9full" .. n, "9full" .. n
  t.stanceBar = "8full" .. n  -- stance keeps layout version 8
  return t
end
local function compactTags126()
  return { barPet = 2, bar6 = "9full", bar7 = "9full", bar1 = "9full2", bar3 = "9full2", bar4 = "9full2",
           bar5 = "9full2", bar2 = "9compact", stanceBar = "8compact", bar9 = "9full2", bar10 = "9full2" }
end
local function compactMovers()
  local m = baseMovers(4)          -- Plain -117 / Alt 117 are the form classes' spots
  m.ElvAB_2, m.ShiftAB = at(-442, 4), at(0, 199)
  return m
end

if scenario == "wesso_upgrade" then
  -- A stale bar 2 (far left) and a dragged bar 8: 1.26 places them anyway.
  cfg.movers.ElvAB_2 = at(-700, 121); cfg.movers.ElvAB_8 = at(-650, 60)
  cfg.expectWrites = 12  -- six block bars, hidden Ctrl 9/10, stance, bars 6/7, pet
elseif scenario == "wesso_upgrade_flagged" then
  cfg.account.padsOffDefault = true; cfg.expectWrites = 12
elseif scenario == "wesso_combat" then
  cfg.combat = true; cfg.expectWrites = 0
elseif scenario == "wesso_second" then
  cfg.char.barsPlaced = tags126(3); cfg.movers = baseMovers(3); cfg.expectWrites = 0
elseif scenario == "wesso_dragged" then
  cfg.char.barsPlaced = tags126(3); cfg.movers = baseMovers(3)
  cfg.movers.ElvAB_2 = at(-500, 300); cfg.movers.ShiftAB = at(600, 240); cfg.expectWrites = 0
elseif scenario == "wesso_after_ctrl" then
  -- A Ctrl character left the four-block row on the account movers.
  cfg.char.barsPlaced = tags126(3); cfg.movers = baseMovers(4); cfg.expectWrites = 9
elseif scenario == "hunter_ctrl" then
  cfg.class, cfg.name = "HUNTER", "Hunt"; cfg.expectN = 4
  cfg.char.appliedProfileId = "forever-hunter-marksmanship-30"
  cfg.movers.ElvAB_2 = at(-700, 121); cfg.expectWrites = 12
elseif scenario == "hunter_noctrl_stable" then
  cfg.class, cfg.name = "HUNTER", "Hunt"
  cfg.char.appliedProfileId = "forever-hunter-marksmanship-06"
  cfg.char.barsPlaced = tags126(3); cfg.movers = baseMovers(3); cfg.expectWrites = 0
elseif scenario == "hunter_switch_to_ctrl" then
  -- Placed for three blocks (one bar dragged), then a Ctrl profile was applied:
  -- the block count changed, so the row is placed again for four.
  cfg.class, cfg.name = "HUNTER", "Hunt"; cfg.expectN = 4
  cfg.char.appliedProfileId = "forever-hunter-marksmanship-30"
  cfg.char.barsPlaced = tags126(3); cfg.movers = baseMovers(3)
  cfg.movers.ElvAB_2 = at(-260, 150); cfg.expectWrites = 9
elseif scenario == "shiftleft_upgrade" then
  cfg.class, cfg.name, cfg.realm = "DRUID", "Shift", "Left"; cfg.expectN = 2
  cfg.char.barsPlaced = formTags("5full"); cfg.char.barsPlaced.bar2 = "5compact"
  cfg.char.barsPlaced.stanceBar = "5compact"; cfg.char.barsPlaced.bar8 = nil
  cfg.movers = compactMovers(); cfg.expectWrites = 11
elseif scenario == "shiftleft_heal" then
  cfg.class, cfg.name, cfg.realm = "DRUID", "Shift", "Left"; cfg.expectN = 2
  cfg.char.barsPlaced = compactTags126(); cfg.movers = baseMovers(3)   -- Wesso's row
  cfg.expectWrites = 8
elseif scenario == "shiftleft_dragged" then
  cfg.class, cfg.name, cfg.realm = "DRUID", "Shift", "Left"; cfg.expectN = 2
  cfg.char.barsPlaced = compactTags126(); cfg.movers = compactMovers()
  cfg.movers.ElvAB_2 = at(-300, 300); cfg.movers.ElvAB_1 = at(-117, 150); cfg.expectWrites = 0
end

------------------------------------------------------------------ WoW mocks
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
function InCombatLockdown() return cfg.combat end
function UnitClass() return cfg.class:sub(1, 1) .. cfg.class:sub(2):lower(), cfg.class end
function UnitName() return cfg.name end
function GetRealmName() return cfg.realm end
function UnitLevel() return 32 end
SlashCmdList = {}
local bindWrites = 0
function GetCurrentBindingSet() return 2 end
function GetBindingAction() return "" end
function GetBindingKey() end
function SetBinding() bindWrites = bindWrites + 1 return true end
SetBindingSpell, SetBindingItem, SetBindingMacro, SetBindingClick = SetBinding, SetBinding, SetBinding, SetBinding
local actionWrites = 0
function GetActionInfo() end
function PickupAction() actionWrites = actionWrites + 1 end
function PlaceAction() actionWrites = actionWrites + 1 end
function ClearCursor() end
function GetCursorInfo() end
C_Spell = { GetSpellInfo = function() end, PickupSpell = function() end }
C_Item = { PickupItem = function() end }

local store, writes, setPoints = cfg.movers, {}, {}
local movers = setmetatable({}, {
  __index = function(_, k) return store[k] end,
  __newindex = function(_, k, v) writes[#writes + 1] = k store[k] = v end,
})
local E = { db = { actionbar = { barPet = {} }, movers = movers }, myclass = cfg.class,
            CreatedMovers = { ShiftAB = true, PetAB = true } }
for i = 1, 10 do E.db.actionbar["bar" .. i] = { enabled = true, paging = {} } end
function E:SetMoverPoints(n) setPoints[n] = true end
local AB = { handledBars = {} }
for i = 1, 10 do AB.handledBars["bar" .. i] = true end
function AB:UpdateButtonSettings() end
function AB:PositionAndSizeBarPet() end
function E:GetModule(n) if n == "ActionBars" then return AB end end
ElvUI = { E }

KeyKitDB, KeyKitCharDB = cfg.account, cfg.char
local ns = {}
for _, f in ipairs({ "Core.lua", "Profiles.lua", "KeyKit.lua" }) do assert(loadfile(dir .. "/" .. f))("KeyKit", ns) end
local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end

fire("ADDON_LOADED", "KeyKit")
check(KeyKitDB.placeholders == true, "placeholders after load = " .. tostring(KeyKitDB.placeholders) .. ", want true")
fire("PLAYER_LOGIN")
check(KeyKitDB.placeholders == true, "placeholders after login = " .. tostring(KeyKitDB.placeholders))
check(bindWrites == 0, "SetupBars wrote " .. bindWrites .. " key bindings")
check(actionWrites == 0, "SetupBars touched " .. actionWrites .. " action slots")

-- Never a unit-frame or non-KeyKit mover.
local OK = { ShiftAB = true, PetAB = true }
for i = 1, 10 do OK["ElvAB_" .. i] = true end
for _, k in ipairs(writes) do check(OK[k], "wrote mover " .. k) end
check(store.ElvUF_PlayerMover == PLAYER_MOVER, "player mover now " .. tostring(store.ElvUF_PlayerMover))
check(store.ElvUF_PlayerCastbarMover == PLAYER_CAST, "player castbar mover changed")
check(store.ElvAB_6 == UTIL6 and store.ElvAB_7 == UTIL7, "utility row moved")
check(store.PetAB == PET, "pet bar moved")
for _, k in ipairs(writes) do check(setPoints[k], "wrote " .. k .. " without SetMoverPoints") end
if cfg.expectWrites then
  check(#writes == cfg.expectWrites, ("mover writes %d, want %d: %s"):format(#writes, cfg.expectWrites, table.concat(writes, ",")))
end

local function xy(k) local x, y = (store[k] or ""):match(",(-?%d+),(-?%d+)$") return tonumber(x), tonumber(y) end
local ab = E.db.actionbar
if scenario == "wesso_combat" then
  -- nothing else to check: no writes at all
elseif scenario == "wesso_dragged" then
  check(store.ElvAB_2 == at(-500, 300) and store.ShiftAB == at(600, 240), "dragged bars moved")
elseif scenario == "shiftleft_dragged" then
  check(store.ElvAB_2 == at(-300, 300) and store.ElvAB_1 == at(-117, 150), "dragged bars moved")
elseif cfg.expectN == 2 then
  check(store.ElvAB_2 == at(-442, 4), "form class bar 2 = " .. tostring(store.ElvAB_2))
  check(store.ShiftAB == at(0, 199), "form class stance = " .. tostring(store.ShiftAB))
  check(store.ElvAB_1 == at(-117, 121) and store.ElvAB_4 == at(117, 121), "form class Plain/Alt moved: "
    .. tostring(store.ElvAB_1) .. " / " .. tostring(store.ElvAB_4))
  check(ab.bar8.enabled == false and ab.bar2.buttonsPerRow == 4, "form class compact Shift bar changed")
  check(KeyKitCharDB.barsPlaced.bar2 == "9compact", "form class bar 2 tag " .. tostring(KeyKitCharDB.barsPlaced.bar2))
else
  local n = cfg.expectN
  local r = ROW[n]
  local sx, su = xy("ElvAB_2"); local _, sl = xy("ElvAB_8")
  local px, pu = xy("ElvAB_1"); local _, pl = xy("ElvAB_3")
  local ax, au = xy("ElvAB_4"); local _, al = xy("ElvAB_5")
  check(sx == r.shift and px == r.plain and ax == r.alt,
    ("centers Shift %s Plain %s Alt %s, want %d %d %d"):format(tostring(sx), tostring(px), tostring(ax), r.shift, r.plain, r.alt))
  check(sx and px and ax and sx < px and px < ax, "order is not Shift < Plain < Alt")
  local space, uy, ly = r.shift and (r.plain - r.shift), r.uy, r.ly
  check(sx and px and ax and px - sx == space and ax - px == space, "spacing is not " .. tostring(space))
  check(su == uy and pu == uy and au == uy, "upper bars not all at y " .. uy)
  check(sl == ly and pl == ly and al == ly, "lower bars not all at y " .. ly)
  check(xy("ElvAB_8") == r.shift and xy("ElvAB_3") == r.plain and xy("ElvAB_5") == r.alt, "lower bars not under upper bars")
  check(store.ShiftAB == r.stance, "stance = " .. tostring(store.ShiftAB) .. ", want " .. r.stance)
  if n == 3 then
    check(px == 0 and sx == -ax, "row not symmetric about x 0")
    check(xy("ElvAB_9") == r.ctrl and xy("ElvAB_10") == r.ctrl, "hidden Ctrl bars not at " .. r.ctrl)
    check(ab.bar9.enabled == false and ab.bar10.enabled == false, "Ctrl bars shown without a Ctrl profile")
  else
    check(xy("ElvAB_9") == 351 and xy("ElvAB_10") == 351, "Ctrl block not at 351")
    check(ab.bar9.enabled == true, "Ctrl block hidden on a Ctrl profile")
  end
  for _, b in ipairs({ "bar1", "bar2", "bar3", "bar4", "bar5", "bar8" }) do
    local d = ab[b]
    check(d.buttons == 12 and d.buttonsPerRow == 6 and d.buttonSize == 36 and d.buttonSpacing == 3
      and d.backdrop == false and d.showGrid == false and d.point == "TOPLEFT", b .. " shape changed")
  end
  check(KeyKitCharDB.barsPlaced.bar2 == "9full" .. n and KeyKitCharDB.barsPlaced.stanceBar == "8full" .. n,
    "tags " .. tostring(KeyKitCharDB.barsPlaced.bar2) .. "/" .. tostring(KeyKitCharDB.barsPlaced.stanceBar))
end
io.stdout:write(("%s: writes [%s]\n"):format(scenario, table.concat(writes, ",")))
if failures > 0 then os.exit(1) end
"""


def fail(msg: str) -> None:
    print(f"FAIL: {msg}", file=sys.stderr)


def lua51() -> str | None:
    for name in ("lua5.1", "luajit", "lua"):
        path = shutil.which(name)
        if path and subprocess.run([path, "-e", "assert(loadfile and unpack)"], capture_output=True).returncode == 0:
            return path
    return None


def assert_source() -> int:
    bad = 0
    m = re.search(r"^## Version:\s*(\d+)\.(\d+)", TOC.read_text(), re.M)
    if not m or (int(m.group(1)), int(m.group(2))) < (1, 21):
        fail(f"KeyKit.toc version {m.group(0) if m else '?'} < 1.21"); bad += 1
    src = KEYKIT.read_text()
    for name, want in (("BAR_LAYOUT_VERSION", 9), ("STANCE_LAYOUT_VERSION", 8), ("PET_LAYOUT_VERSION", 2)):
        v = re.search(rf"^local {name} = (\d+)", src, re.M)
        if not v or int(v.group(1)) != want:
            fail(f"{name} = {v.group(1) if v else '?'}, want {want}"); bad += 1
    if "scripts/test-keykit-shift-plain-alt-row.py" not in CHECK_SH.read_text():
        fail("keykit-check.sh does not run test-keykit-shift-plain-alt-row.py"); bad += 1
    return bad


def main() -> int:
    bad = assert_source()
    lua = lua51()
    if not lua:
        fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
        return 1
    with tempfile.TemporaryDirectory(prefix="kk-row-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS)
        for sc in SCENARIOS:
            proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR), sc], capture_output=True, text=True)
            if proc.stdout.strip():
                print(proc.stdout.strip())
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                bad += 1
    if bad:
        print(f"test-keykit-shift-plain-alt-row: FAILED ({bad})", file=sys.stderr)
        return 1
    print("test-keykit-shift-plain-alt-row: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
