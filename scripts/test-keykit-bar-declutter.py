#!/usr/bin/env python3
"""Fail-first: KeyKit 1.20 bar declutter (Option A of the 4K bar declutter design).

Runs the real Core.lua, Profiles.lua and KeyKit.lua under a mocked WoW and
ElvUI API (Lua 5.1), as Wesso (Paladin, formless) and Shift-Left (Druid, form
class), and checks:

- Placeholders: off for a fresh account; a saved choice is kept (1.21 dropped
  1.20's one-time switch-off: an account saved with placeholders = true stays
  on, ticked or re-ticked). With the box off, Apply lifts every
  KK_pad off every KeyKit bar (also with "Clear these bars first" off), keeps
  them in the Undo snapshot, and leaves items on the utility row (bars 6, 7).
- SetupBars: showGrid = false on bars 6 and 7 and the pet bar as well as the
  blocks; pet bar visibility is ElvUI's Forever pet rule. Block bars stay
  point TOPLEFT. With pads gone, the only drawn buttons on the blocks are the
  ones Apply filled (ElvUI/LibActionButton hide an empty button with alpha 0
  when showGrid is false; the button keeps its grid place, ElvUI does not
  repack, so this test checks hidden, not moved).
- Mover heal: bar 2 (ElvAB_2) and the stance bar (ShiftAB) are moved to this
  character's spot only when they sit exactly on the other class kind's spot
  (the 2026-11-29 20:05 checkpoint shape: ElvAB_2 -442,4 and ShiftAB 0,199,
  here under Wesso's 1.26 tags and 1.26 centered positions; the 1.26 layout
  itself is tested in test-keykit-shift-plain-alt-row.py). A dragged position and the character's own
  position are left alone; in combat nothing is written; a form class is
  healed the other way.
- No unit-frame mover (ElvUF_*) and no non-KeyKit mover is ever written, and
  SetupBars changes no key binding.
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
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

PET_VISIBILITY = "[novehicleui,pet,nooverridebar,nopossessbar] show; hide"
SCENARIOS = ("wesso_live", "wesso_noclear", "fresh", "reticked", "dragged", "own", "combat", "shiftleft")

HARNESS = r"""
local dir, scenario, PET_VIS = arg[1], arg[2], arg[3]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL[" .. scenario .. "]: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

------------------------------------------------------------------ fixtures
local P = "BOTTOM,ElvUIParent,BOTTOM,"
-- 1.26 positions for Wesso (three centered blocks, 24 px horizontal gutters, no Ctrl).
local FULL2, COMPACT2 = P .. "-255,130", P .. "-442,4"
local STANCE_FULL, STANCE_COMPACT = P .. "510,226", P .. "0,199"
local PLAYER_MOVER, PLAYER_CAST = P .. "-136,230", P .. "-136,216"
-- Account movers in the 059f4bb shape (20:05 PT, after Shift-Left: bar 2 and the
-- stance bar on the compact spots), with the other bars at Wesso's 1.26 spots.
local function liveMovers()
  return {
    ElvAB_1 = P .. "0,130", ElvAB_3 = P .. "0,52", ElvAB_4 = P .. "255,130",
    ElvAB_5 = P .. "255,52", ElvAB_6 = P .. "-117,4", ElvAB_7 = P .. "234,4",
    ElvAB_8 = P .. "-255,52", ElvAB_9 = P .. "510,130", ElvAB_10 = P .. "510,52",
    ElvAB_2 = COMPACT2, ShiftAB = STANCE_COMPACT, PetAB = P .. "0,226",
    ElvUF_PlayerMover = PLAYER_MOVER, ElvUF_PlayerCastbarMover = PLAYER_CAST,
    ElvUF_TargetCastbarMover = P .. "136,216", ElvUF_PetMover = P .. "-400,230",
    ElvUF_TargetTargetMover = P .. "400,230",
  }
end
-- 1.26 tags (layout version 8, block count in the tag).
local function tags(kind)
  local n = kind == "full" and "3" or "2"
  local t = { barPet = 2, bar6 = "9full", bar7 = "9full" }
  for _, b in ipairs({ "bar1", "bar3", "bar4", "bar5" }) do t[b] = "9full" .. n end
  t.bar2 = kind == "full" and "9full3" or "9compact"
  t.stanceBar = (kind == "full" and "8full3" or "8compact")  -- stance keeps layout version 8
  if kind == "full" then
    t.bar8, t.bar9, t.bar10 = "9full3", "9full3", "9full3"
  else
    t.bar9, t.bar10 = "9full2", "9full2"
  end
  return t
end

local cfg = {
  class = "PALADIN", name = "Wesso", realm = "Back", profile = "forever-paladin-holy-optimal-30",
  account = { placeholders = true, clearBars = true, personal = {} },
  char = { barsPlaced = tags("full"), direct = {} },
  movers = liveMovers(), apply = true, combat = false,
}
-- Ryan unticked the box (the sweep scenarios need it off).
if scenario == "wesso_live" then cfg.account.placeholders = false end
if scenario == "wesso_noclear" then cfg.account.clearBars = false cfg.account.placeholders = false end
if scenario == "fresh" then cfg.account = nil cfg.char = nil cfg.apply = false end
if scenario == "reticked" then cfg.account.padsOffDefault = true end
if scenario == "dragged" then
  cfg.movers.ElvAB_2 = P .. "-500,300"; cfg.movers.ShiftAB = P .. "351,240"; cfg.apply = false
end
if scenario == "own" then cfg.movers.ElvAB_2 = FULL2; cfg.movers.ShiftAB = STANCE_FULL; cfg.apply = false end
if scenario == "combat" then cfg.combat = true; cfg.apply = false end
if scenario == "shiftleft" then
  cfg.class, cfg.name, cfg.realm, cfg.profile = "DRUID", "Shift", "Left", nil
  cfg.char = { barsPlaced = tags("compact"), direct = {} }
  cfg.movers.ElvAB_2 = FULL2; cfg.movers.ShiftAB = STANCE_FULL; cfg.apply = false
  -- Plain and Alt at the form class's own spots, so only bar 2 and stance heal.
  cfg.movers.ElvAB_1 = P .. "-117,121"; cfg.movers.ElvAB_3 = P .. "-117,43"
  cfg.movers.ElvAB_4 = P .. "117,121"; cfg.movers.ElvAB_5 = P .. "117,43"
  cfg.movers.ElvAB_9 = P .. "351,121"; cfg.movers.ElvAB_10 = P .. "351,43"
end

------------------------------------------------------------------ WoW mocks
local frames, chat = {}, {}
local function newObj(name)
  local o = { _scripts = {}, _events = {}, _shown = false, _checked = false, _name = name }
  return setmetatable(o, { __index = function(t, k)
    if type(k) == "string" and k:match("^[A-Z]") then return function() end end
  end })
end
local function obj(name)
  local o = newObj(name)
  function o:SetScript(ev, fn) self._scripts[ev] = fn end
  function o:GetScript(ev) return self._scripts[ev] end
  function o:RegisterEvent(ev) self._events[ev] = true end
  function o:UnregisterEvent(ev) self._events[ev] = nil end
  function o:Show() self._shown = true if self._scripts.OnShow then self._scripts.OnShow(self) end end
  function o:Hide() self._shown = false end
  function o:IsShown() return self._shown end
  function o:SetChecked(v) self._checked = v and true or false end
  function o:GetChecked() return self._checked end
  function o:SetText(t) self._text = t end
  function o:GetText() return self._text end
  function o:CreateFontString() return obj() end
  function o:CreateTexture() return obj() end
  frames[#frames + 1] = o
  return o
end
function CreateFrame(_, name) local o = obj(name) if name then _G[name] = o end return o end
UIParent = obj("UIParent"); UISpecialFrames = {}; tinsert = table.insert
DEFAULT_CHAT_FRAME = { AddMessage = function(_, m) chat[#chat + 1] = m end }
print = function(...) chat[#chat + 1] = table.concat({ ... }, " ") end
C_Timer = { After = function(_, fn) fn() end }
function InCombatLockdown() return cfg.combat end
function UnitClass() return cfg.class:sub(1, 1) .. cfg.class:sub(2):lower(), cfg.class end
function UnitName() return cfg.name end
function GetRealmName() return cfg.realm end
function UnitLevel() return 32 end
SlashCmdList = {}
local bindings, bindWrites = {}, 0
function GetCurrentBindingSet() return 2 end
function GetBindingAction(k) return bindings[k] or "" end
function GetBindingKey(cmd)
  local out = {}
  for k, v in pairs(bindings) do if v == cmd then out[#out + 1] = k end end
  table.sort(out)
  return unpack(out)
end
function SetBinding(k, cmd) bindWrites = bindWrites + 1 bindings[k] = cmd return true end
function SetBindingSpell(k, v) bindWrites = bindWrites + 1 bindings[k] = "SPELL " .. v return true end
function SetBindingItem(k, v) bindWrites = bindWrites + 1 bindings[k] = "ITEM " .. v return true end
function SetBindingMacro(k, v) bindWrites = bindWrites + 1 bindings[k] = "MACRO " .. v return true end
function SetBindingClick(k, v) bindWrites = bindWrites + 1 bindings[k] = "CLICK " .. v return true end
function SaveBindings() end

-- Action slots and the cursor. Pickup/Place swap the cursor with the slot.
local actions, cursor = {}, nil
function GetActionInfo(s) local a = actions[s] if a then return a.kind, a.id end end
function ClearCursor() cursor = nil end
function GetCursorInfo() return cursor and cursor.kind end
local function swap(s) actions[s], cursor = cursor, actions[s] end
PickupAction = swap
PlaceAction = swap
local macros = {}
function GetMacroIndexByName(n) for i, m in pairs(macros) do if m == n then return i end end return 0 end
function GetMacroInfo(i) return macros[i] end
function GetNumMacros() local c = 0 for _ in pairs(macros) do c = c + 1 end return c, 0 end
function CreateMacro(n) local i = 1 while macros[i] do i = i + 1 end macros[i] = n return i end
function PickupMacro(i) cursor = { kind = "macro", id = i } end
local known, ids = {}, {}
C_Spell = {
  GetSpellInfo = function(n) if known[n] then return { spellID = known[n] } end end,
  PickupSpell = function(id) cursor = { kind = "spell", id = id } end,
}
function IsPlayerSpell() return true end
C_Item = { PickupItem = function(v) cursor = { kind = "item", id = v } end }

------------------------------------------------------------------ ElvUI mock
local moverStore, moverWrites, setPoints = cfg.movers, {}, {}
local movers = setmetatable({}, {
  __index = function(_, k) return moverStore[k] end,
  __newindex = function(_, k, v) moverWrites[#moverWrites + 1] = k moverStore[k] = v end,
})
local E = { db = { actionbar = { barPet = {}, stanceBar = {} }, movers = movers }, myclass = cfg.class,
            CreatedMovers = { ShiftAB = true, PetAB = true } }
for i = 1, 10 do E.db.actionbar["bar" .. i] = { enabled = true, paging = {} } E.CreatedMovers["ElvAB_" .. i] = true end
-- Live utility row: no showGrid key (ElvUI default true).
E.db.actionbar.bar6 = { enabled = true, buttonSize = 36, buttonSpacing = 3 }
E.db.actionbar.bar7 = { enabled = true, buttonsPerRow = 6, buttons = 6, buttonSpacing = 3, buttonSize = 36 }
function E:SetMoverPoints(n) setPoints[#setPoints + 1] = n end
local AB = { handledBars = {}, updated = {} }
for i = 1, 10 do AB.handledBars["bar" .. i] = true end
function AB:UpdateButtonSettings(n) self.updated[#self.updated + 1] = n end
function AB:PositionAndSizeBarPet() self.petSized = true end
function E:GetModule(name) if name == "ActionBars" then return AB end end
ElvUI = { E }

------------------------------------------------------------------ load
KeyKitDB, KeyKitCharDB = cfg.account, cfg.char
local ns = {}
for _, f in ipairs({ "Core.lua", "Profiles.lua", "KeyKit.lua" }) do
  local chunk = assert(loadfile(dir .. "/" .. f))
  chunk("KeyKit", ns)
end
local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end

-- Bars as Wesso had them after 1.18 Apply with placeholders on: profile
-- spells, KK_pad on empty template keys (and a stray one on the Ctrl block,
-- left from an earlier profile), manual items on the utility row.
local profile
for _, p in ipairs(ns.PROFILES) do if p.id == cfg.profile then profile = p end end
local PAD = CreateMacro("KK_pad")
local padSlots = { 2, 3, 4, 5, 6, 26, 27, 32, 13, 14, 15, 85, 86, 37, 38, 97, 110 }
local manual = { [61] = { kind = "item", id = "Hearthstone" }, [62] = { kind = "item", id = "Refreshing Spring Water" },
                 [73] = { kind = "item", id = "Brown Horse Bridle" } }
for _, s in ipairs(padSlots) do actions[s] = { kind = "macro", id = PAD } end
for s, a in pairs(manual) do actions[s] = a end
if profile then
  local n = 1000
  for _, b in ipairs(profile.binds) do
    if b.kind == "spell" and not known[b.value] then n = n + 1 known[b.value] = n ids[n] = b.value end
  end
end

------------------------------------------------------------------ login
fire("ADDON_LOADED", "KeyKit")
local wantPads = { wesso_live = false, wesso_noclear = false, fresh = false, reticked = true,
                   dragged = true, own = true, combat = true, shiftleft = true }
check(KeyKitDB.placeholders == wantPads[scenario],
  "placeholders after load = " .. tostring(KeyKitDB.placeholders) .. ", want " .. tostring(wantPads[scenario]))
-- A second load (next /reload) must not flip a re-ticked box back off.
if scenario == "reticked" then
  fire("ADDON_LOADED", "KeyKit")
end

local actionsBefore = {}
for s, a in pairs(actions) do actionsBefore[s] = a end
bindWrites = 0
fire("PLAYER_LOGIN")
check(bindWrites == 0, "SetupBars wrote " .. bindWrites .. " key bindings")
for s, a in pairs(actionsBefore) do check(actions[s] == a, "SetupBars changed action slot " .. s) end

local ab = E.db.actionbar
local KEYKIT_MOVERS = { ShiftAB = true, PetAB = true }
for i = 1, 10 do KEYKIT_MOVERS["ElvAB_" .. i] = true end
local function checkMoverWrites()
  for _, k in ipairs(moverWrites) do
    check(KEYKIT_MOVERS[k], "wrote non-KeyKit mover " .. k)
    check(not k:match("^ElvUF_"), "wrote unit-frame mover " .. k)
  end
  check(moverStore.ElvUF_PlayerMover == PLAYER_MOVER, "player mover changed: " .. tostring(moverStore.ElvUF_PlayerMover))
  check(moverStore.ElvUF_PlayerCastbarMover == PLAYER_CAST, "player castbar mover changed")
end
checkMoverWrites()
local loginWrites = table.concat(moverWrites, ",")

if scenario == "combat" then
  check(#moverWrites == 0, "mover writes in combat: " .. table.concat(moverWrites, ","))
  check(ab.bar6.showGrid == nil and ab.barPet.visibility == nil, "bar settings changed in combat")
  check(#AB.updated == 0, "bars updated in combat")
else
  for _, b in ipairs({ "bar6", "bar7" }) do
    check(ab[b].showGrid == false, b .. ".showGrid = " .. tostring(ab[b].showGrid) .. ", want false")
  end
  check(ab.barPet.showGrid == false, "barPet.showGrid = " .. tostring(ab.barPet.showGrid) .. ", want false")
  check(ab.barPet.visibility == PET_VIS, "barPet.visibility = " .. tostring(ab.barPet.visibility))
  check(AB.petSized, "pet bar not refreshed after its settings changed")
  local blocks = cfg.class == "PALADIN" and { 1, 2, 3, 4, 5, 8 } or { 1, 2, 3, 4, 5 }
  for _, i in ipairs(blocks) do
    local b = ab["bar" .. i]
    check(b.showGrid == false and b.point == "TOPLEFT", "bar" .. i .. " showGrid/point " .. tostring(b.showGrid) .. "/" .. tostring(b.point))
  end
  check(ab.bar6.point == nil and ab.bar7.point == nil, "utility row point changed")
end

if scenario == "wesso_live" or scenario == "wesso_noclear" or scenario == "reticked" then
  check(moverStore.ElvAB_2 == FULL2, "ElvAB_2 not healed to full: " .. tostring(moverStore.ElvAB_2))
  check(moverStore.ShiftAB == STANCE_FULL, "ShiftAB not healed to full: " .. tostring(moverStore.ShiftAB))
  local sp = table.concat(setPoints, ",")
  check(sp:find("ElvAB_2") and sp:find("ShiftAB"), "SetMoverPoints not called for healed movers: " .. sp)
  check(KeyKitCharDB.barsPlaced.bar2 == "9full3" and KeyKitCharDB.barsPlaced.stanceBar == "8full3", "tags changed")
  local n = 0 for _ in ipairs(moverWrites) do n = n + 1 end
  check(n == 2, "expected 2 mover writes (ElvAB_2, ShiftAB), got " .. table.concat(moverWrites, ","))
elseif scenario == "dragged" then
  check(moverStore.ElvAB_2 == P .. "-500,300", "dragged ElvAB_2 moved: " .. tostring(moverStore.ElvAB_2))
  check(moverStore.ShiftAB == P .. "351,240", "dragged ShiftAB moved")
  check(#moverWrites == 0, "mover writes on dragged bars: " .. table.concat(moverWrites, ","))
elseif scenario == "own" then
  check(#moverWrites == 0 and #setPoints == 0, "own-tag positions rewritten: " .. table.concat(moverWrites, ","))
elseif scenario == "shiftleft" then
  check(moverStore.ElvAB_2 == COMPACT2, "form class ElvAB_2 not healed to compact: " .. tostring(moverStore.ElvAB_2))
  check(moverStore.ShiftAB == STANCE_COMPACT, "form class ShiftAB not healed to compact")
  check(#moverWrites == 2, "expected 2 mover writes, got " .. table.concat(moverWrites, ","))
elseif scenario == "fresh" then
  check(KeyKitCharDB and KeyKitCharDB.barsPlaced.bar2 == "9full3", "fresh character bar2 not placed")
end

------------------------------------------------------------------ Apply
local function drawn(barN)
  local b = ab["bar" .. barN]
  local out = {}
  if b.enabled == false then return out end
  for i = 1, (b.buttons or 12) do
    local s = (barN - 1) * 12 + i
    if actions[s] or b.showGrid ~= false then out[#out + 1] = s end
  end
  return out
end
local function padCount()
  local c = 0
  for s = 1, 180 do local a = actions[s] if a and a.kind == "macro" and macros[a.id] == "KK_pad" then c = c + 1 end end
  return c
end

if cfg.apply then
  check(profile ~= nil, "profile " .. tostring(cfg.profile) .. " missing")
  SlashCmdList.KEYKIT("")
  local f = KeyKitFrame
  check(f and f._shown, "/kk did not open the frame")
  check(f.placeholders:GetChecked() == wantPads[scenario], "placeholders checkbox shows " .. tostring(f.placeholders:GetChecked()))
  local picked
  for _, fr in ipairs(frames) do
    if rawget(fr, "profile") == profile and fr._scripts.OnClick then picked = fr end
  end
  check(picked ~= nil, "no list button for the profile")
  if picked then picked._scripts.OnClick(picked) end
  moverWrites = {}
  f.apply._scripts.OnClick(f.apply)
  local all = table.concat(chat, "\n")
  check(not all:find("failed"), "Apply failed: " .. all)
  local placed = tonumber((all:match("placed (%d+) on bars")))
  check(placed and placed > 0, "no 'placed N on bars' line: " .. all)
  checkMoverWrites()
  check(#moverWrites == 0, "Apply wrote movers again: " .. table.concat(moverWrites, ","))
  for s, a in pairs(manual) do check(actions[s] == a, "utility row slot " .. s .. " changed") end
  if scenario == "reticked" then
    check(padCount() > 0, "re-ticked placeholders: Apply placed no pads")
  else
    check(padCount() == 0, padCount() .. " KK_pad slots left after Apply with placeholders off")
    check(all:find("Removed %d+ placeholders"), "no 'Removed N placeholders' in status: " .. all)
    for _, s in ipairs({ 97, 110 }) do
      local u = KeyKitCharDB.undo and KeyKitCharDB.undo.slots[s]
      check(u and u.kind == "macro" and u.id == PAD, "Undo snapshot lacks the pad lifted from slot " .. s)
    end
    -- Empty slots hidden: on the blocks (enabled bars), the only drawn buttons hold a spell.
    local shown = 0
    for _, i in ipairs({ 1, 2, 3, 4, 5, 8, 9, 10 }) do
      for _, s in ipairs(drawn(i)) do
        shown = shown + 1
        check(actions[s] and actions[s].kind == "spell", "block slot " .. s .. " drawn without a spell")
      end
    end
    check(shown == placed, ("drawn block buttons %d ~= placed %d"):format(shown, placed))
    -- Utility row: only the manual items are drawn.
    check(#drawn(6) == 2 and #drawn(7) == 1, ("utility drawn %d+%d, want 2+1"):format(#drawn(6), #drawn(7)))
    io.stdout:write(("apply: placed %d, drawn block buttons %d, utility drawn %d+%d, pads left %d\n"):format(
      placed, shown, #drawn(6), #drawn(7), padCount()))
  end
end

io.stdout:write(("%s: login mover writes [%s]\n"):format(scenario, loginWrites))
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
    if not m or (int(m.group(1)), int(m.group(2))) < (1, 20):
        fail(f"KeyKit.toc version {m.group(0) if m else '?'} < 1.20"); bad += 1
    if "scripts/test-keykit-bar-declutter.py" not in CHECK_SH.read_text():
        fail("keykit-check.sh does not run test-keykit-bar-declutter.py"); bad += 1
    return bad


def main() -> int:
    bad = assert_source()
    lua = lua51()
    if not lua:
        fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
        return 1
    with tempfile.TemporaryDirectory(prefix="kk-declutter-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS)
        for sc in SCENARIOS:
            proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR), sc, PET_VISIBILITY],
                                  capture_output=True, text=True)
            if proc.stdout.strip():
                print(proc.stdout.strip())
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                bad += 1
    if bad:
        print(f"test-keykit-bar-declutter: FAILED ({bad})", file=sys.stderr)
        return 1
    print("test-keykit-bar-declutter: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
