#!/usr/bin/env python3
"""KeyKit 1.35: placeholders on Druid Optimal form pages.

Fail-first on KeyKit 1.34: with "Fill empty keys with placeholders" on,
every empty slot on the cat / prowl / bear pages (73-84, 85-96, 97-108)
must get KK_pad. Real spells on those pages must not be clobbered. A
later learn event must replace the pad with the spell. Undo must lift
the pads. Other classes and old (non-forms) Druid profiles must not
gain pads on those slots.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
TOC = KEYKIT / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

FORM_PAGES = {
    "cat": range(73, 85),
    "prowl": range(85, 97),
    "bear": range(97, 109),
}
ALL_FORM_SLOTS = list(range(73, 109))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def lua51() -> str | None:
    for name in ("lua5.1", "luajit", "lua"):
        try:
            out = subprocess.run([name, "-v"], capture_output=True, text=True)
        except FileNotFoundError:
            continue
        text = (out.stdout or "") + (out.stderr or "")
        if "Lua 5.1" in text or "LuaJIT" in text:
            return name
    return None


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 35):
        fail('KeyKit.toc must have "## Version: 1.35" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "test-keykit-druid-form-page-pads.py" not in sh:
        fail("scripts/keykit-check.sh must run test-keykit-druid-form-page-pads.py")


HARNESS = r'''
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local frames, chat, timers = {}, {}, {}
local function obj(name)
  local f = setmetatable({
    _name = name, _scripts = {}, _events = {}, _shown = false, _checked = false, _text = "",
  }, { __index = function(_, k)
    if type(k) == "string" and k:match("^[A-Z]") then return function() end end
  end })
  function f:GetName() return self._name end
  function f:GetChecked() return self._checked end
  function f:SetChecked(v) self._checked = not not v end
  function f:SetText(t) self._text = t end
  function f:GetText() return self._text end
  function f:Show() self._shown = true if self._scripts.OnShow then self._scripts.OnShow(self) end end
  function f:Hide() self._shown = false end
  function f:IsShown() return self._shown end
  function f:Enable() self._enabled = true end
  function f:Disable() self._enabled = false end
  function f:RegisterEvent(ev) self._events[ev] = true end
  function f:UnregisterEvent(ev) self._events[ev] = nil end
  function f:SetScript(ev, fn) self._scripts[ev] = fn end
  function f:GetScript(ev) return self._scripts[ev] end
  function f:CreateFontString() return obj("fs") end
  function f:CreateTexture() return obj("tex") end
  function f:CreateFrame(...) return CreateFrame(...) end
  function f:GetParent() return UIParent end
  frames[#frames + 1] = f
  return f
end
function CreateFrame(_, name)
  local f = obj(name)
  if type(name) == "string" then _G[name] = f end
  return f
end
_G = _G or {}
UIParent = obj("UIParent"); UISpecialFrames = {}; tinsert = table.insert
DEFAULT_CHAT_FRAME = { AddMessage = function(_, m) chat[#chat + 1] = m end }
print = function(...) chat[#chat + 1] = table.concat({ ... }, " ") end
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
function FlushTimers()
  local t = timers
  timers = {}
  for _, fn in ipairs(t) do fn() end
end
function InCombatLockdown() return false end
local className, classToken = "Druid", "DRUID"
function UnitClass() return className, classToken end
function UnitName() return "Shiftleft" end
function GetRealmName() return "Back" end
function UnitLevel() return 17 end
SlashCmdList = {}
MAX_ACCOUNT_MACROS, MAX_CHARACTER_MACROS = 120, 18

local bindings = {
  ["`"] = "ACTIONBUTTON1", ["1"] = "ACTIONBUTTON2", ["2"] = "ACTIONBUTTON3",
  ["3"] = "ACTIONBUTTON4", ["4"] = "ACTIONBUTTON5", ["5"] = "ACTIONBUTTON6",
  ["Q"] = "ACTIONBUTTON8", ["E"] = "ACTIONBUTTON10", ["R"] = "ACTIONBUTTON11",
  ["T"] = "ACTIONBUTTON12",
  ["SHIFT-`"] = "ACTIONBUTTON1", ["SHIFT-C"] = "MULTIACTIONBAR3BUTTON10",
  ["SHIFT-V"] = "MULTIACTIONBAR3BUTTON11", ["SHIFT-B"] = "OPENALLBAGS",
  ["SHIFT-Z"] = "ELVUIBAR2BUTTON11",
  ["C"] = "MULTIACTIONBAR3BUTTON10", ["V"] = "MULTIACTIONBAR3BUTTON11",
  ["B"] = "MULTIACTIONBAR3BUTTON12",
}
function GetCurrentBindingSet() return 2 end
function GetBindingAction(k) return bindings[k] or "" end
function GetBindingKey(cmd)
  local out = {}
  for k, v in pairs(bindings) do if v == cmd then out[#out + 1] = k end end
  table.sort(out)
  return unpack(out)
end
function SetBinding(k, cmd) bindings[k] = cmd or "" return true end
function SetBindingSpell(k, v)
  if not known[v] then return false end
  bindings[k] = "SPELL " .. v
  return true
end
function SetBindingItem(k, v) bindings[k] = "ITEM " .. v return true end
function SetBindingMacro(k, v) bindings[k] = "MACRO " .. v return true end
function SetBindingClick(k, v) bindings[k] = "CLICK " .. v return true end
function SaveBindings() end

local actions, cursor = {}, nil
function GetActionInfo(s) local a = actions[s] if a then return a.kind, a.id end end
function ClearCursor() cursor = nil end
function GetCursorInfo() return cursor and cursor.kind end
local function swap(s) actions[s], cursor = cursor, actions[s] end
PickupAction = swap
PlaceAction = swap

local macros, createLog = {}, {}
function GetMacroIndexByName(n) for i, m in pairs(macros) do if m.name == n then return i end end return 0 end
function GetMacroInfo(i) local m = macros[i] return m and m.name, m and m.icon, m and m.body end
function GetNumMacros()
  local acc, ch = 0, 0
  for _, m in pairs(macros) do if m.perChar then ch = ch + 1 else acc = acc + 1 end end
  return acc, ch
end
function CreateMacro(n, icon, body, perChar)
  createLog[#createLog + 1] = { name = n, perChar = perChar and true or false, body = body }
  local i = 1 while macros[i] do i = i + 1 end
  macros[i] = { name = n, icon = icon, body = body or "", perChar = perChar and true or false }
  return i
end
function EditMacro(i, n, icon, body)
  local m = macros[i]
  if not m then return end
  if n then m.name = n end
  if icon then m.icon = icon end
  if body then m.body = body end
end
function PickupMacro(i) cursor = { kind = "macro", id = i } end

known, ids = {}, {}
C_Spell = {
  GetSpellInfo = function(n) if known[n] then return { spellID = known[n] } end end,
  PickupSpell = function(id) cursor = { kind = "spell", id = id } end,
}
function IsPlayerSpell(id) return ids[id] ~= nil end
C_Item = { PickupItem = function(v) cursor = { kind = "item", id = v } end }
C_SpellBook = nil

OPie = {
  CustomRings = {
    AddDefaultRing = function() end,
    SetExternalRing = function() return true end,
  },
  SetRingOpensAtMousePreference = function() return true end,
}

local moverStore = {}
local movers = setmetatable({}, {
  __index = function(_, k) return moverStore[k] end,
  __newindex = function(_, k, v) moverStore[k] = v end,
})
local E = {
  db = { actionbar = { barPet = {}, stanceBar = {} }, movers = movers },
  P = { actionbar = { bar1 = { paging = { DRUID = "[bonusbar:1,nostealth] 7; [bonusbar:1,stealth] 8; [bonusbar:2] 10; [bonusbar:3] 9; [bonusbar:4] 10;" } } } },
  myclass = "DRUID",
  CreatedMovers = { ShiftAB = true, PetAB = true },
}
for i = 1, 15 do
  E.db.actionbar["bar" .. i] = { enabled = (i <= 7), paging = { DRUID = E.P.actionbar.bar1.paging.DRUID }, buttons = i == 7 and 6 or 12 }
  E.CreatedMovers["ElvAB_" .. i] = true
end
E.db.actionbar.bar7.buttons = 6
function E:SetMoverPoints() end
local AB = { handledBars = {} }
for i = 1, 15 do AB.handledBars["bar" .. i] = true end
function AB:UpdateButtonSettings() end
function AB:PositionAndSizeBarPet() end
function E:GetModule(name) if name == "ActionBars" then return AB end end
ElvUI = { E }

-- Placeholders on: this is the in-game setting that showed pads on every
-- bar except the form pages.
KeyKitDB = { placeholders = true, clearBars = false }
KeyKitCharDB = { direct = {}, barsPlaced = {} }

local ns = {}
package.path = dir .. "/?.lua;" .. package.path
for _, f in ipairs({ "Core.lua", "Scale.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "Rings.lua", "KeyKit.lua" }) do
  local path = dir .. "/" .. f
  local chunk, err = loadfile(path)
  if chunk then chunk("KeyKit", ns)
  elseif f ~= "Scale.lua" then
    fail(f .. " failed to load: " .. tostring(err))
  end
end

local n = 4000
local function know(name)
  n = n + 1
  known[name] = n
  ids[n] = name
  return n
end

-- Level ~17: Wrath, Claw, and a known bear spell (Growl). Maul is not learned yet.
for _, sp in ipairs({ "Wrath", "Claw", "Growl", "Aquatic Form", "Bear Form" }) do know(sp) end

local function bind(key, value, extra)
  local b = {
    key = key, base = key:gsub("^SHIFT%-", ""):gsub("^ALT%-", ""):gsub("^CTRL%-", ""),
    layer = (key:find("^SHIFT%-") and "shift") or (key:find("^ALT%-") and "alt")
      or (key:find("^CTRL%-") and "ctrl") or "none",
    label = value, role = "rotation", kind = "spell", value = value,
  }
  if extra then for k, v in pairs(extra) do b[k] = v end end
  return b
end

local feral = {
  id = "test-druid-feral-pads",
  title = "Feral Optimal pads test",
  class = "druid",
  levels = "1-60", minLevel = 1, maxLevel = 60,
  forms = true,
  binds = {
    bind("Q", "Wrath"),
    bind("Q", "Claw", { form = "cat" }),
    bind("Q", "Maul", { form = "bear" }),
    bind("`", "Growl", { form = "bear", role = "utility" }),
    bind("SHIFT-V", "Aquatic Form", { role = "movement" }),
    bind("SHIFT-B", "Bear Form", { role = "buff" }),
  },
}
local oldDruid = {
  id = "test-druid-classic-pads",
  title = "Old Druid pads test",
  class = "druid",
  levels = "1-60", minLevel = 1, maxLevel = 60,
  binds = { bind("Q", "Wrath") },
}
local mageP = {
  id = "test-mage-pads",
  title = "Mage pads test",
  class = "mage",
  levels = "1-60", minLevel = 1, maxLevel = 60,
  binds = { bind("Q", "Frostbolt") },
}
local paladinP = {
  id = "test-paladin-pads",
  title = "Paladin pads test",
  class = "paladin",
  levels = "1-60", minLevel = 1, maxLevel = 60,
  binds = { bind("Q", "Holy Light", { role = "heal" }) },
}
ns.PROFILES = ns.PROFILES or {}
ns.PROFILES[#ns.PROFILES + 1] = feral
ns.PROFILES[#ns.PROFILES + 1] = oldDruid
ns.PROFILES[#ns.PROFILES + 1] = mageP
ns.PROFILES[#ns.PROFILES + 1] = paladinP

local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end
fire("ADDON_LOADED", "KeyKit")
fire("ADDON_LOADED", "OPie")
fire("PLAYER_LOGIN")
FlushTimers()

local function openKK()
  local f = _G.KeyKitFrame or KeyKitFrame
  if not f then
    SlashCmdList.KEYKIT("")
    f = _G.KeyKitFrame or KeyKitFrame
  elseif not f._shown then
    SlashCmdList.KEYKIT("")
    f = _G.KeyKitFrame or KeyKitFrame
  end
  if f and f._scripts.OnShow then f._scripts.OnShow(f) end
  return f
end

local function applyProfile(p)
  local f = openKK()
  check(f and f._shown, "/kk did not open the frame")
  if f.charOnly then f.charOnly:SetChecked(true) end
  if f.placeholders then f.placeholders:SetChecked(true) end
  KeyKitDB.placeholders = true
  local picked
  for _, fr in ipairs(frames) do
    if rawget(fr, "profile") and fr.profile.id == p.id and fr._scripts.OnClick then
      picked = fr
    end
  end
  if not picked then
    fail("no list button for " .. p.id .. " (class=" .. classToken .. ")")
    return
  end
  picked._scripts.OnClick(picked)
  if f.apply and f.apply._scripts.OnClick then f.apply._scripts.OnClick(f.apply) end
  FlushTimers()
end

local function clickUndo()
  local f = _G.KeyKitFrame or KeyKitFrame
  if f and f.undo and f.undo._scripts.OnClick then f.undo._scripts.OnClick(f.undo) end
  FlushTimers()
end

local function slotKind(s)
  local a = actions[s]
  if not a then return "empty" end
  if a.kind == "macro" then
    local name = GetMacroInfo(a.id)
    if name == "KK_pad" then return "pad" end
    return "macro:" .. tostring(name)
  end
  if a.kind == "spell" then return "spell:" .. tostring(ids[a.id] or a.id) end
  return a.kind
end

local function formPadCount()
  local n = 0
  for s = 73, 108 do if slotKind(s) == "pad" then n = n + 1 end end
  return n
end

local function clearFormPages()
  for s = 73, 108 do actions[s] = nil end
end

----------------------------------------------------------------
-- 1. Druid Optimal, placeholders on: every empty form-page slot is
--    KK_pad; known form spells are not clobbered.
--    Claw -> cat Q = slot 80; Growl -> bear ` = slot 97; Maul unknown
--    so bear Q = slot 104 starts empty and must be padded.
----------------------------------------------------------------
applyProfile(feral)

check(slotKind(8) == "spell:Wrath", "page-1 Q must be Wrath, got " .. slotKind(8))
check(slotKind(80) == "spell:Claw", "cat Q (slot 80) must be Claw, not a pad, got " .. slotKind(80))
check(slotKind(97) == "spell:Growl", "bear ` (slot 97) must be Growl, not a pad, got " .. slotKind(97))
check(slotKind(104) == "pad",
      "unlearned Maul on bear Q (slot 104) must be a placeholder, got " .. slotKind(104))

for s = 73, 108 do
  local k = slotKind(s)
  if s == 80 then
    check(k == "spell:Claw", "slot 80 clobber? " .. k)
  elseif s == 97 then
    check(k == "spell:Growl", "slot 97 clobber? " .. k)
  else
    check(k == "pad", "empty form-page slot " .. s .. " must be KK_pad, got " .. k)
  end
end

----------------------------------------------------------------
-- 2. Learn Maul: the pad on slot 104 is replaced by the spell.
--    Other pads stay; Claw/Growl stay.
----------------------------------------------------------------
know("Maul")
fire("SPELLS_CHANGED")
fire("LEARNED_SPELL_IN_TAB")
check(slotKind(104) == "pad",
      "slot 104 must stay a pad until the throttled timer runs, got " .. slotKind(104))
FlushTimers()
check(slotKind(104) == "spell:Maul",
      "after learn, bear Q (slot 104) must be Maul (pad replaced), got " .. slotKind(104))
check(slotKind(80) == "spell:Claw", "Claw must still be on slot 80 after learn")
check(slotKind(97) == "spell:Growl", "Growl must still be on slot 97 after learn")
check(slotKind(105) == "pad", "an empty neighbor (slot 105) must stay a pad after learn, got " .. slotKind(105))

----------------------------------------------------------------
-- 3. Undo restores pre-Apply form-page slots (no pads, no spells).
----------------------------------------------------------------
clickUndo()
for s = 73, 108 do
  check(slotKind(s) == "empty",
        "Undo must lift form-page slot " .. s .. ", got " .. slotKind(s))
end

----------------------------------------------------------------
-- 4. Old Druid / Mage / Paladin with placeholders on: no pads on 73-108.
----------------------------------------------------------------
clearFormPages()
applyProfile(oldDruid)
check(formPadCount() == 0,
      "old (non-forms) Druid profile must not seed pads on form pages, got " .. formPadCount())
clickUndo()

className, classToken = "Mage", "MAGE"
E.myclass = "MAGE"
know("Frostbolt")
clearFormPages()
applyProfile(mageP)
check(formPadCount() == 0, "Mage Apply must not seed pads on Druid form pages, got " .. formPadCount())
clickUndo()

className, classToken = "Paladin", "PALADIN"
E.myclass = "PALADIN"
know("Holy Light")
clearFormPages()
applyProfile(paladinP)
check(formPadCount() == 0, "Paladin Apply must not seed pads on Druid form pages, got " .. formPadCount())

if failures > 0 then os.exit(1) end
io.stdout:write("harness: ok\n")
'''


def assert_harness() -> None:
    lua = lua51()
    if not lua:
        fail("need lua5.1, luajit, or lua 5.1 on PATH for the box test")
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(HARNESS)
        path = fh.name
    proc = subprocess.run(
        [lua, path, str(KEYKIT)],
        capture_output=True,
        text=True,
    )
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    if proc.returncode != 0:
        fail("druid form-page placeholder harness failed")


def main() -> int:
    errors = 0
    for step in (assert_toc_and_check, assert_harness):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-druid-form-page-pads: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-druid-form-page-pads: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
