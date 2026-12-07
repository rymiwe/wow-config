#!/usr/bin/env python3
"""KeyKit 1.34: Druid Optimal Ctrl-Space forms ring, and unlearned reserved keys.

Fail-first on KeyKit 1.33:
  * Applying a Druid Optimal (forms=true) profile creates a custom OPie ring
    named "KeyKit Druid Forms" bound to CTRL-SPACE, holding only known forms.
  * A key that profile reserves for an unlearned spell is cleared, not left on
    the old bar binding; a later LEARNED_SPELL_IN_TAB / SPELLS_CHANGED (out of
    combat, throttled) binds it as SPELL. Undo restores the previous bind.
  * Paladin, old (non-forms) Druid, Mage, and Warlock profiles are untouched.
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
KK_LUA = KEYKIT / "KeyKit.lua"
RINGS = KEYKIT / "Rings.lua"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

RING_NAME = "KeyKit Druid Forms"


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
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 34):
        fail('KeyKit.toc must have "## Version: 1.34" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "test-keykit-druid-forms-ring.py" not in sh:
        fail("scripts/keykit-check.sh must run test-keykit-druid-forms-ring.py")


def assert_source_guards() -> None:
    rings = RINGS.read_text(encoding="utf-8")
    # Paladin Ctrl-Space rings stay AddDefaultRing defaults; do not edit them.
    if 'AddDefaultRing("PaladinSelfBuffsCtrl"' not in rings:
        fail("PaladinSelfBuffsCtrl AddDefaultRing must stay in Rings.lua")
    if 'hotkey = "CTRL-SPACE"' not in rings:
        fail('PaladinSelfBuffsCtrl must keep hotkey = "CTRL-SPACE"')
    if 'hotkey = "[@mouseover,exists,help] !CTRL-SPACE"' not in rings:
        fail("PaladinUnitMenuCtrl must keep its Ctrl-Space hotkey")
    # A login-time AddDefaultRing for the Druid forms ring would bind every
    # Druid, including old profiles, and break the m4 non-paladin assertion
    # if limit is not honored. The forms ring is Apply-gated SetExternalRing.
    # (A mention of AddDefaultRing in a comment is fine; a call is not.)
    if re.search(r'AddDefaultRing\(\s*"KeyKit Druid Forms"', rings):
        fail("KeyKit Druid Forms must not use AddDefaultRing (Apply-gated only)")
    if re.search(r'AddDefaultRing\(\s*"KeyKitDruidForms"', rings):
        fail("KeyKitDruidForms must not use AddDefaultRing (Apply-gated only)")
    # Do not park form names in RING_SPELLS.druid (that would drop them from
    # the junk drawer for old Druid profiles too).
    block = re.search(r"RING_SPELLS\s*=\s*\{(.*?)\n\}", rings, re.S)
    if block and re.search(r"\bdruid\s*=", block.group(1)):
        fail("RING_SPELLS must not gain a static druid list (old profiles' junk)")
    kk = KK_LUA.read_text(encoding="utf-8")
    if "LEARNED_SPELL_IN_TAB" not in kk and "LEARNED_SPELL_IN_TAB" not in rings:
        fail("LEARNED_SPELL_IN_TAB must be handled so reserved keys come alive")
    if "SPELLS_CHANGED" not in kk and "SPELLS_CHANGED" not in rings:
        fail("SPELLS_CHANGED must be handled so reserved keys come alive")


HARNESS = r'''
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local frames, chat, timers, saveLog = {}, {}, {}, {}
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
-- Deferred: SPELLS_CHANGED is throttled; the test flushes after firing events.
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
function FlushTimers()
  local t = timers
  timers = {}
  for _, fn in ipairs(t) do fn() end
end
local inCombat = false
function InCombatLockdown() return inCombat end
local className, classToken = "Druid", "DRUID"
function UnitClass() return className, classToken end
function UnitName() return "Shiftleft" end
function GetRealmName() return "Back" end
function UnitLevel() return 30 end
SlashCmdList = {}
MAX_ACCOUNT_MACROS, MAX_CHARACTER_MACROS = 120, 18

local bindings = {
  ["SHIFT-`"] = "ACTIONBUTTON1",
  ["SHIFT-3"] = "ACTIONBUTTON4",
  ["SHIFT-C"] = "MULTIACTIONBAR3BUTTON10",
  ["SHIFT-V"] = "MULTIACTIONBAR3BUTTON11",
  ["SHIFT-B"] = "OPENALLBAGS",
  ["SHIFT-Z"] = "ELVUIBAR2BUTTON11",
  ["`"] = "ACTIONBUTTON1",
  ["1"] = "ACTIONBUTTON2",
  ["2"] = "ACTIONBUTTON3",
  ["3"] = "ACTIONBUTTON4",
  ["4"] = "ACTIONBUTTON5",
  ["5"] = "ACTIONBUTTON6",
  ["Q"] = "ACTIONBUTTON8",
  ["Z"] = "ACTIONBUTTON7",
  ["C"] = "MULTIACTIONBAR3BUTTON10",
  ["V"] = "MULTIACTIONBAR3BUTTON11",
  ["B"] = "MULTIACTIONBAR3BUTTON12",
}
local startBindings = {}
for k, v in pairs(bindings) do startBindings[k] = v end
function GetCurrentBindingSet() return 2 end
function GetBindingAction(k) return bindings[k] or "" end
function GetBindingKey(cmd)
  local out = {}
  for k, v in pairs(bindings) do if v == cmd then out[#out + 1] = k end end
  table.sort(out)
  return unpack(out)
end
function SetBinding(k, cmd) bindings[k] = cmd or "" return true end
-- Game: SetBindingSpell fails (and leaves the old bind) if the spell is unknown.
function SetBindingSpell(k, v)
  if not known[v] then return false end
  bindings[k] = "SPELL " .. v
  return true
end
function SetBindingItem(k, v) bindings[k] = "ITEM " .. v return true end
function SetBindingMacro(k, v) bindings[k] = "MACRO " .. v return true end
function SetBindingClick(k, v) bindings[k] = "CLICK " .. v return true end
function SaveBindings(which) saveLog[#saveLog + 1] = which end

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

-- OPie mock: capture AddDefaultRing (Paladin, login) and SetExternalRing (Apply).
local defaultRings, externalRings, externalLog = {}, {}, {}
OPie = {
  CustomRings = {
    AddDefaultRing = function(_, name, desc) defaultRings[name] = desc end,
    SetExternalRing = function(_, name, desc)
      externalLog[#externalLog + 1] = { name = name, desc = desc }
      if desc == nil then externalRings[name] = nil else externalRings[name] = desc end
      return true
    end,
  },
  SetRingOpensAtMousePreference = function() return true end,
}

local moverStore, moverWrites = {}, {}
local movers = setmetatable({}, {
  __index = function(_, k) return moverStore[k] end,
  __newindex = function(_, k, v) moverWrites[#moverWrites + 1] = k moverStore[k] = v end,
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

KeyKitDB = { placeholders = false, clearBars = false }
KeyKitCharDB = { direct = {}, barsPlaced = {} }

local ns = {}
package.path = dir .. "/?.lua;" .. package.path
for _, f in ipairs({ "Core.lua", "Scale.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "Rings.lua", "KeyKit.lua" }) do
  local path = dir .. "/" .. f
  local chunk, err = loadfile(path)
  if chunk then chunk("KeyKit", ns)
  elseif f == "Scale.lua" then
    -- optional in this box
  else
    fail(f .. " failed to load: " .. tostring(err))
  end
end

local n = 3000
local function know(name)
  n = n + 1
  known[name] = n
  ids[n] = name
  return n
end
local function unlearn(name)
  local id = known[name]
  if id then known[name] = nil ids[id] = nil end
end

-- Level 16-17 spellbook: Aquatic and Bear known; Cat 20, Hibernate 18, Travel 30, Moonkin not.
for _, sp in ipairs({ "Aquatic Form", "Bear Form", "Wrath" }) do know(sp) end

local function bind(key, value, extra)
  local b = {
    key = key, base = key:gsub("^SHIFT%-", ""):gsub("^ALT%-", ""):gsub("^CTRL%-", ""),
    layer = (key:find("^SHIFT%-") and "shift") or (key:find("^ALT%-") and "alt")
      or (key:find("^CTRL%-") and "ctrl") or "none",
    label = value, role = "buff", kind = "spell", value = value,
  }
  if extra then for k, v in pairs(extra) do b[k] = v end end
  return b
end

local feral = {
  id = "test-druid-feral-optimal",
  title = "Feral Optimal test",
  class = "druid",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  forms = true,
  binds = {
    bind("SHIFT-`", "Hibernate", { role = "cc" }),
    bind("SHIFT-C", "Cat Form"),
    bind("SHIFT-V", "Aquatic Form", { role = "movement" }),
    bind("SHIFT-B", "Bear Form"),
    bind("SHIFT-Z", "Travel Form", { role = "movement" }),
    bind("Q", "Wrath", { role = "rotation" }),
  },
}
local oldDruid = {
  id = "test-druid-classic",
  title = "Old Druid test",
  class = "druid",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  binds = {
    bind("Q", "Wrath", { role = "rotation" }),
    bind("SHIFT-V", "Aquatic Form", { role = "movement" }),
  },
}
local mageP = {
  id = "test-mage-arcane-optimal",
  title = "Arcane Optimal test",
  class = "mage",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  smart = true,
  binds = {
    bind("SHIFT-`", "Polymorph", { role = "cc" }),
    bind("Q", "Frostbolt", { role = "rotation" }),
  },
}
local paladinP = {
  id = "test-paladin-holy",
  title = "Holy test",
  class = "paladin",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  binds = { bind("Q", "Holy Light", { role = "heal" }) },
}
local lockP = {
  id = "test-warlock-affliction-optimal",
  title = "Affliction Optimal test",
  class = "warlock",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  smart = true,
  binds = { bind("Q", "Shadow Bolt", { role = "rotation" }) },
}
ns.PROFILES = ns.PROFILES or {}
ns.PROFILES[#ns.PROFILES + 1] = feral
ns.PROFILES[#ns.PROFILES + 1] = oldDruid
ns.PROFILES[#ns.PROFILES + 1] = mageP
ns.PROFILES[#ns.PROFILES + 1] = paladinP
ns.PROFILES[#ns.PROFILES + 1] = lockP

local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end
fire("ADDON_LOADED", "KeyKit")
fire("ADDON_LOADED", "OPie")
fire("PLAYER_LOGIN")
FlushTimers()

-- Paladin default rings registered at login; Druid forms ring must not be.
check(defaultRings.PaladinSelfBuffsCtrl
      and defaultRings.PaladinSelfBuffsCtrl.hotkey == "CTRL-SPACE",
      "PaladinSelfBuffsCtrl must still register at ADDON_LOADED")
check(defaultRings.PaladinUnitMenuCtrl ~= nil,
      "PaladinUnitMenuCtrl must still register at ADDON_LOADED")
for name, _ in pairs(defaultRings) do
  check(name ~= "KeyKit Druid Forms" and name ~= "KeyKitDruidForms",
        "AddDefaultRing must not register the Druid forms ring at login: " .. name)
end
local function formsExternal()
  return externalRings["KeyKit Druid Forms"] or externalRings.KeyKitDruidForms
end
check(formsExternal() == nil, "Druid forms ring must not exist at login before Apply")

local function openKK()
  local f = _G.KeyKitFrame or KeyKitFrame
  if not f then
    SlashCmdList.KEYKIT("")
    f = _G.KeyKitFrame or KeyKitFrame
  elseif not f._shown then
    -- /kk toggles; do not hide an already-open frame.
    SlashCmdList.KEYKIT("")
    f = _G.KeyKitFrame or KeyKitFrame
  end
  -- Rebuild the class-filtered list after UnitClass changes.
  if f and f._scripts.OnShow then f._scripts.OnShow(f) end
  return f
end
local function applyProfile(p)
  local f = openKK()
  check(f and f._shown, "/kk did not open the frame")
  if f.charOnly then f.charOnly:SetChecked(true) end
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
local function actionOf(k) return GetBindingAction(k) or "" end
local function isCleared(k)
  local a = actionOf(k)
  return a == "" or a == nil
end

----------------------------------------------------------------
-- 1. Druid Optimal Apply: known keys bind, unknown reserved keys clear,
--    forms ring created with only known forms, CTRL-SPACE, character save.
----------------------------------------------------------------
applyProfile(feral)

check(actionOf("SHIFT-V") == "SPELL Aquatic Form",
      "SHIFT-V (known Aquatic) must be SPELL Aquatic Form, got " .. actionOf("SHIFT-V"))
check(actionOf("SHIFT-B") == "SPELL Bear Form",
      "SHIFT-B (known Bear) must be SPELL Bear Form, got " .. actionOf("SHIFT-B"))
check(isCleared("SHIFT-`"),
      "SHIFT-` (unlearned Hibernate) must be cleared, got " .. actionOf("SHIFT-`"))
check(isCleared("SHIFT-C"),
      "SHIFT-C (unlearned Cat Form) must be cleared, got " .. actionOf("SHIFT-C"))
check(isCleared("SHIFT-Z"),
      "SHIFT-Z (unlearned Travel Form) must be cleared, got " .. actionOf("SHIFT-Z"))

local ring = formsExternal()
check(ring ~= nil, "Applying a Druid Optimal profile must create the forms ring")
if ring then
  check(ring.name == "KeyKit Druid Forms",
        'ring.name must be "KeyKit Druid Forms", got ' .. tostring(ring.name))
  check(ring.hotkey == "CTRL-SPACE",
        "forms ring hotkey must be CTRL-SPACE, got " .. tostring(ring.hotkey))
  check(ring.limit == "DRUID",
        "forms ring limit must be DRUID, got " .. tostring(ring.limit))
  local bodies = {}
  for i, sl in ipairs(ring) do
    bodies[i] = (sl.id or "") .. " " .. tostring(sl.sliceToken)
  end
  local blob = table.concat(bodies, " | ")
  local function hasForm(label, id)
    -- KnownSpellId of the known name; Bear is known, Cat/Travel/Moonkin are not.
    return blob:find(label, 1, true) or (id and blob:find(tostring(id), 1, true))
          or blob:find("{{spell:", 1, true) and false
  end
  -- Only known forms, in order: Bear, (no Cat), (no Travel), Aquatic, (no Moonkin).
  local names = blob:lower()
  check(blob:find("{{spell:", 1, true), "forms ring slices must be /cast {{spell:id}}")
  check(names:find("bear", 1, true) or blob:find(tostring(known["Bear Form"]), 1, true),
        "forms ring must include known Bear Form, slices=" .. blob)
  check(names:find("aquatic", 1, true) or blob:find(tostring(known["Aquatic Form"]), 1, true),
        "forms ring must include known Aquatic Form, slices=" .. blob)
  check(not names:find("cat", 1, true) and not names:find("travel", 1, true)
        and not names:find("moonkin", 1, true),
        "forms ring must not include unlearned Cat/Travel/Moonkin, slices=" .. blob)
  -- Order: Bear before Aquatic (Travel/Cat skipped).
  local bearAt = blob:find("Bear") or blob:find(tostring(known["Bear Form"] or ""), 1, true) or 0
  local aqAt = blob:find("Aquatic") or blob:find(tostring(known["Aquatic Form"] or ""), 1, true) or 0
  if bearAt > 0 and aqAt > 0 then
    check(bearAt < aqAt, "Bear must come before Aquatic in the ring, slices=" .. blob)
  end
end
local sawCharSave = false
for _, which in ipairs(saveLog) do
  if which == 2 then sawCharSave = true end
end
check(sawCharSave, "clears/binds for Druid Optimal must SaveBindings(CHARACTER)")

----------------------------------------------------------------
-- 2. Learn Hibernate out of combat: SHIFT-` becomes SPELL after the event.
--    SPELLS_CHANGED is throttled (two fires, one rebind).
----------------------------------------------------------------
local beforeSets = #saveLog
know("Hibernate")
fire("SPELLS_CHANGED")
fire("LEARNED_SPELL_IN_TAB")
-- Not yet: timers still queued.
check(isCleared("SHIFT-`"),
      "SHIFT-` must stay cleared until the throttled timer runs, got " .. actionOf("SHIFT-`"))
FlushTimers()
check(actionOf("SHIFT-`") == "SPELL Hibernate",
      "after learn+SPELLS_CHANGED, SHIFT-` must be SPELL Hibernate, got " .. actionOf("SHIFT-`"))
-- Still unknown keys stay cleared.
check(isCleared("SHIFT-C"), "SHIFT-C must stay cleared until Cat Form is learned")
check(isCleared("SHIFT-Z"), "SHIFT-Z must stay cleared until Travel Form is learned")

-- Combat deferral: learn Cat in combat, key stays clear, then regen applies it.
inCombat = true
know("Cat Form")
fire("SPELLS_CHANGED")
FlushTimers()
check(isCleared("SHIFT-C"),
      "SHIFT-C must stay cleared while in combat, got " .. actionOf("SHIFT-C"))
inCombat = false
fire("PLAYER_REGEN_ENABLED")
FlushTimers()
check(actionOf("SHIFT-C") == "SPELL Cat Form",
      "after PLAYER_REGEN_ENABLED, SHIFT-C must be SPELL Cat Form, got " .. actionOf("SHIFT-C"))

----------------------------------------------------------------
-- 3. Undo restores the pre-Apply binds and removes the forms ring.
----------------------------------------------------------------
clickUndo()
check(actionOf("SHIFT-`") == startBindings["SHIFT-`"],
      "Undo must restore SHIFT-` to " .. startBindings["SHIFT-`"] .. ", got " .. actionOf("SHIFT-`"))
check(actionOf("SHIFT-C") == startBindings["SHIFT-C"],
      "Undo must restore SHIFT-C to " .. startBindings["SHIFT-C"] .. ", got " .. actionOf("SHIFT-C"))
check(actionOf("SHIFT-Z") == startBindings["SHIFT-Z"],
      "Undo must restore SHIFT-Z to " .. startBindings["SHIFT-Z"] .. ", got " .. actionOf("SHIFT-Z"))
check(actionOf("SHIFT-V") == startBindings["SHIFT-V"],
      "Undo must restore SHIFT-V, got " .. actionOf("SHIFT-V"))
check(actionOf("SHIFT-B") == startBindings["SHIFT-B"],
      "Undo must restore SHIFT-B, got " .. actionOf("SHIFT-B"))
ring = formsExternal()
local ringGone = ring == nil or ring.hotkey == nil or ring.hotkey == "" or ring.hotkey == false
check(ringGone, "Undo must remove the forms ring (or drop its CTRL-SPACE hotkey)")

----------------------------------------------------------------
-- 4. Old (non-forms) Druid profile: no forms ring; unlearned keys not
--    reserved by this profile stay on their current bind. Re-apply start
--    binds first so this is a clean Apply.
----------------------------------------------------------------
for k, v in pairs(startBindings) do bindings[k] = v end
applyProfile(oldDruid)
check(actionOf("SHIFT-`") == startBindings["SHIFT-`"],
      "old Druid profile must leave SHIFT-` (not in profile) on " .. startBindings["SHIFT-`"]
      .. ", got " .. actionOf("SHIFT-`"))
check(formsExternal() == nil or formsExternal().hotkey == nil or formsExternal().hotkey == "",
      "old Druid profile must not bind a KeyKit Druid Forms ring on CTRL-SPACE")
clickUndo()

----------------------------------------------------------------
-- 5. Mage: unlearned reserved key is NOT cleared (Druid Optimal only).
--    No forms ring.
----------------------------------------------------------------
className, classToken = "Mage", "MAGE"
E.myclass = "MAGE"
-- Re-show the list for the new class. Reset binds.
for k, v in pairs(startBindings) do bindings[k] = v end
-- Polymorph is not known.
applyProfile(mageP)
check(actionOf("SHIFT-`") == startBindings["SHIFT-`"],
      "Mage unlearned SHIFT-` must stay on the old bind (not cleared), got " .. actionOf("SHIFT-`"))
check(formsExternal() == nil or formsExternal().hotkey == nil or formsExternal().hotkey == "",
      "Mage Apply must not create the Druid forms ring")
clickUndo()

----------------------------------------------------------------
-- 6. Paladin and Warlock: no forms ring, Paladin defaults untouched.
----------------------------------------------------------------
className, classToken = "Paladin", "PALADIN"
E.myclass = "PALADIN"
for k, v in pairs(startBindings) do bindings[k] = v end
know("Holy Light")
applyProfile(paladinP)
check(defaultRings.PaladinSelfBuffsCtrl
      and defaultRings.PaladinSelfBuffsCtrl.hotkey == "CTRL-SPACE",
      "Paladin Ctrl-Space ring must stay registered after a Paladin Apply")
check(formsExternal() == nil or formsExternal().hotkey == nil or formsExternal().hotkey == "",
      "Paladin Apply must not create the Druid forms ring")
clickUndo()

className, classToken = "Warlock", "WARLOCK"
E.myclass = "WARLOCK"
for k, v in pairs(startBindings) do bindings[k] = v end
know("Shadow Bolt")
applyProfile(lockP)
check(formsExternal() == nil or formsExternal().hotkey == nil or formsExternal().hotkey == "",
      "Warlock Apply must not create the Druid forms ring")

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
        fail("druid forms ring / unlearned-key harness failed")


def main() -> int:
    errors = 0
    for step in (assert_toc_and_check, assert_source_guards, assert_harness):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-druid-forms-ring: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-druid-forms-ring: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
