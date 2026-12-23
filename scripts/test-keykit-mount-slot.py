#!/usr/bin/env python3
"""KeyKit 1.40: keep a hand-placed mount when Apply clears bars or pads keys.

Fail-first on KeyKit 1.39 (Wesso, 2026-12-09): applying Retribution Optimal 42
with "Clear these bars first" and placeholders on wiped Summon Warhorse from
plain Z (slot 32, MULTIACTIONBAR3BUTTON8) and put KK_pad there. Undo could not
put the mount back, because PickupThing only knew spell, item and macro.

KeyKit 1.46 puts Mount (KK_ZPAL) on plain Z from level 40 on Retribution and
Protection Optimal, so the "profile assigns nothing to Z" cases below use Ret
Optimal 34.

Runs the real KeyKit Lua files in a stubbed WoW API (Lua 5.1) and asserts:
  1. Ret Optimal 34 Apply (clear + placeholders on) leaves a mount on plain Z
     (slot 32) alone when the profile assigns nothing to Z.
  2. Undo after that Apply leaves the mount on slot 32.
  3. A profile that does assign Z still replaces the mount; the Undo snapshot
     records summonmount/2923; Undo restores it through C_MountJournal.Pickup
     with the displayed-list index of mount ID 2923.
  4. With clear off, placeholder fill does not pad over the mount.
  5. An empty plain Z still gets KK_pad.
  6. A class mount dragged from the Spellbook (GetActionInfo "spell", e.g.
     Summon Warhorse, Charger, Felsteed, Dreadsteed) also survives clear; a non-mount spell
     on Z is still cleared.
  7. Macros.MountName() on a Paladin: KeyKitCharDB.mount, then Summon
     Charger, then Summon Warhorse, then the Mount Journal.
  8. Ret Optimal 42 and Protection Optimal 40 Apply create the per-character
     KK_ZPAL mount macro and put it on plain Z.
  9. KeyKit 1.47 (fail-first on 1.46): KK_ZPAL's #showtooltip names the mount.
     A bare #showtooltip reads the next /cast's [nomounted,outdoors,nocombat],
     so Z showed a red ? when mounted, indoors or in combat. A KK_ZPAL saved
     with the 1.46 body is edited in place (never re-created) by Apply, by the
     level-up refresh, and by /kk zsafe on (whose body names the mount too).
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"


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
local className, classToken = "Paladin", "PALADIN"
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
  -- Wesso bindings-cache.wtf (2026-12-09): plain Z is the right bar, button 8.
  ["F"] = "MULTIACTIONBAR3BUTTON5", ["Z"] = "MULTIACTIONBAR3BUTTON8",
  ["X"] = "MULTIACTIONBAR3BUTTON9",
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
-- In game a mount put down on a button is reported by GetActionInfo as
-- "summonmount"; on the cursor it is "mount".
PlaceAction = function(s)
  swap(s)
  if actions[s] and actions[s].kind == "mount" then actions[s] = { kind = "summonmount", id = actions[s].id } end
end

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
-- WoW's PickupMacro takes an index or a name (profile macro binds pass the name).
function PickupMacro(i)
  if type(i) == "string" then i = GetMacroIndexByName(i) end
  cursor = { kind = "macro", id = i }
end

known, ids = {}, {}
C_Spell = {
  GetSpellInfo = function(n) if known[n] then return { spellID = known[n] } end end,
  GetSpellName = function(id) return ids[id] end,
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


-- Mount journal stub. Displayed-list index and mount ID differ on purpose:
-- Summon Warhorse is mount ID 2923 (60.tools), here at displayed index 3.
-- C_MountJournal.Pickup takes the displayed index (warcraft.wiki.gg), and a
-- mount on the cursor reports "mount" plus its mount ID.
local displayed = { 1111, 2222, 2923, 3333 }
local pickupCalls = {}
C_MountJournal = {
  GetMountIDs = function() return { 1111, 2222, 2923, 3333 } end,
  GetNumDisplayedMounts = function() return #displayed end,
  GetDisplayedMountID = function(i) return displayed[i] end,
  GetMountInfoByID = function(id)
    for _, m in ipairs(displayed) do
      if m == id then return "Mount " .. id, 13819, 1, false, true, 0, false, false, nil, false, true, id end
    end
  end,
  Pickup = function(i)
    pickupCalls[#pickupCalls + 1] = i
    local id = displayed[i]
    if id then cursor = { kind = "mount", id = id } end
  end,
}

KeyKitDB = { placeholders = true, clearBars = true }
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
for _, sp in ipairs({ "Hammer of Justice", "Judgement", "Holy Strike", "Consecration", "Exorcism",
  "Flash of Light", "Purify", "Cleanse", "Repentance", "Blessing of Protection", "Holy Light", "Divine Shield",
  "Lay on Hands", "Redemption", "Blessing of Freedom", "Turn Undead", "Righteous Fury",
  "Divine Intervention" }) do know(sp) end

-- A test profile that does put a spell on plain Z (slot 32).
local zProfile = {
  id = "test-paladin-z-assigned",
  title = "Paladin test: spell on Z",
  class = "paladin",
  levels = "1-60", minLevel = 1, maxLevel = 60,
  binds = {
    { key = "F", base = "F", layer = "none", label = "Flash of Light", role = "heal", kind = "spell", value = "Flash of Light" },
    { key = "Z", base = "Z", layer = "none", label = "Judgement", role = "rotation", kind = "spell", value = "Judgement" },
  },
}
ns.PROFILES = ns.PROFILES or {}
ns.PROFILES[#ns.PROFILES + 1] = zProfile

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


local function findProfile(id)
  for _, p in ipairs(ns.PROFILES or {}) do if p.id == id then return p end end
end

local function apply(id)
  local p = findProfile(id)
  if not p then fail("profile not found: " .. id) return end
  applyProfile(p)
end

local function slotDesc(s)
  local a = actions[s]
  if not a then return "empty" end
  if a.kind == "macro" then return "macro:" .. tostring(GetMacroInfo(a.id)) end
  if a.kind == "spell" then return "spell:" .. tostring(ids[a.id] or a.id) end
  return a.kind .. ":" .. tostring(a.id)
end

local function mountOn(s) actions[s] = { kind = "summonmount", id = 2923 } end

local RET = "forever-paladin-retribution-optimal-34"   -- assigns nothing to plain Z

----------------------------------------------------------------
-- 1. Ret Optimal 34 Apply, clear + placeholders on, mount on plain Z
--    (slot 32). The profile assigns nothing to Z: the mount stays.
----------------------------------------------------------------
mountOn(32)
apply(RET)
io.stdout:write("after Ret Optimal 34 Apply: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) == "summonmount:2923",
      "1: mount on plain Z (slot 32) must survive Ret Optimal 34 Apply, got " .. slotDesc(32))
check(slotDesc(29):find("^spell:") ~= nil, "1: F (slot 29) must hold the profile spell, got " .. slotDesc(29))
check(slotDesc(34):find("^spell:") ~= nil, "1: C (slot 34) must hold the profile spell, got " .. slotDesc(34))

----------------------------------------------------------------
-- 2. Undo after that Apply: slot 32 still the mount.
----------------------------------------------------------------
clickUndo()
io.stdout:write("after Undo: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) == "summonmount:2923", "2: Undo must leave the mount on slot 32, got " .. slotDesc(32))

----------------------------------------------------------------
-- 3. Undo snapshot + restore of a mount: a profile that assigns Z
--    replaces the mount (as today); Undo must put the mount back via
--    C_MountJournal.Pickup(<displayed index of mount 2923> = 3).
----------------------------------------------------------------
mountOn(32)
pickupCalls = {}
apply("test-paladin-z-assigned")
io.stdout:write("after Z-assigned Apply: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) == "spell:Judgement",
      "3: a slot the profile assigns is still replaced, got " .. slotDesc(32))
local snap = KeyKitCharDB.undo
local saved = snap and snap.slots and snap.slots[32]
io.stdout:write("undo snapshot slot 32 = " .. tostring(saved and saved.kind) .. "/" .. tostring(saved and saved.id) .. "\n")
check(saved and saved.kind == "summonmount" and saved.id == 2923, "3: undo snapshot must record slot 32 as summonmount/2923")
clickUndo()
io.stdout:write("after Undo: slot 32 = " .. slotDesc(32) .. "; C_MountJournal.Pickup calls = " .. table.concat(pickupCalls, ",") .. "\n")
check(slotDesc(32) == "summonmount:2923", "3: Undo must restore the mount on slot 32, got " .. slotDesc(32))
check(#pickupCalls == 1 and pickupCalls[1] == 3,
      "3: Undo must call C_MountJournal.Pickup with displayed index 3 for mount ID 2923, got " .. table.concat(pickupCalls, ","))

----------------------------------------------------------------
-- 4. Placeholders step alone (clear off): mount on Z is not padded.
----------------------------------------------------------------
KeyKitDB.clearBars = false
mountOn(32)
apply(RET)
io.stdout:write("clear off, after Ret Optimal 34 Apply: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) == "summonmount:2923", "4: placeholder fill must not pad over the mount, got " .. slotDesc(32))
clickUndo()

----------------------------------------------------------------
-- 5. Empty plain Z is still padded (normal placeholder behavior).
----------------------------------------------------------------
actions[32] = nil
apply(RET)
io.stdout:write("empty Z, after Apply: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) == "macro:KK_pad", "5: an empty plain Z still gets KK_pad, got " .. slotDesc(32))
clickUndo()

----------------------------------------------------------------
-- 6. Spellbook class mounts report "spell", not "summonmount".
--    Clear keeps them on a slot the profile leaves empty; a
--    non-mount spell there is still cleared.
----------------------------------------------------------------
KeyKitDB.clearBars = true
for _, mountSpell in ipairs({ "Summon Warhorse", "Summon Charger", "Summon Felsteed", "Summon Dreadsteed" }) do
  local id = known[mountSpell] or know(mountSpell)
  actions[32] = { kind = "spell", id = id }
  apply(RET)
  io.stdout:write("Spellbook " .. mountSpell .. " on Z, after Ret Optimal 34 Apply: slot 32 = " .. slotDesc(32) .. "\n")
  check(slotDesc(32) == "spell:" .. mountSpell,
        "6: Spellbook " .. mountSpell .. " on plain Z must survive clear, got " .. slotDesc(32))
  clickUndo()
end
actions[32] = { kind = "spell", id = known["Judgement"] }
apply(RET)
io.stdout:write("Judgement on Z, after Ret Optimal 34 Apply: slot 32 = " .. slotDesc(32) .. "\n")
check(slotDesc(32) ~= "spell:Judgement", "6: a non-mount spell on plain Z must still be cleared, got " .. slotDesc(32))
clickUndo()

----------------------------------------------------------------
-- 7. Paladin MountName priority: /kk mount > Summon Charger >
--    Summon Warhorse > Mount Journal.
----------------------------------------------------------------
local function forget(name)
  local id = known[name]
  if id then known[name] = nil; ids[id] = nil end
end
check(ns.Macros and ns.Macros.MountName, "7: ns.Macros.MountName missing")
KeyKitCharDB.mount = "Swift Test Steed"
check(ns.Macros.MountName() == "Swift Test Steed",
      "7: KeyKitCharDB.mount must win, got " .. tostring(ns.Macros.MountName()))
KeyKitCharDB.mount = nil
check(ns.Macros.MountName() == "Summon Charger",
      "7: Summon Charger must beat Summon Warhorse, got " .. tostring(ns.Macros.MountName()))
forget("Summon Charger")
check(ns.Macros.MountName() == "Summon Warhorse",
      "7: Summon Warhorse when Charger is not known, got " .. tostring(ns.Macros.MountName()))
forget("Summon Warhorse")
check(ns.Macros.MountName() == "Mount 1111",
      "7: Mount Journal when no class mount is known, got " .. tostring(ns.Macros.MountName()))

----------------------------------------------------------------
-- 8. Ret Optimal 42 / Protection Optimal 40 Apply: per-character
--    KK_ZPAL with the class mount, on plain Z.
----------------------------------------------------------------
know("Summon Warhorse")
know("Summon Charger")
local zpalBody = "#showtooltip Summon Charger\n/cast [nomounted,outdoors,nocombat] Summon Charger\n/dismount [mounted]"
for _, id in ipairs({ "forever-paladin-retribution-optimal-42", "forever-paladin-protection-optimal-40" }) do
  actions[32] = nil
  apply(id)
  local idx = GetMacroIndexByName("KK_ZPAL")
  local m = idx and macros[idx]
  io.stdout:write(id .. ": slot 32 = " .. slotDesc(32) .. "; Z binding = " .. tostring(GetBindingAction("Z")) .. "\n")
  check(m ~= nil, "8: " .. id .. " Apply must create KK_ZPAL")
  check(m and m.perChar, "8: KK_ZPAL must be per-character")
  check(m and m.body == zpalBody, "8: KK_ZPAL body must cast Summon Charger, got " .. tostring(m and m.body))
  check(slotDesc(32) == "macro:KK_ZPAL", "8: " .. id .. " must put KK_ZPAL on plain Z (slot 32), got " .. slotDesc(32))
  clickUndo()
end
local zpalCreates = 0
for _, c in ipairs(createLog) do if c.name == "KK_ZPAL" then zpalCreates = zpalCreates + 1 end end
check(zpalCreates == 1, "8: KK_ZPAL must be created once and edited after, created " .. zpalCreates .. " times")

----------------------------------------------------------------
-- 9. KeyKit 1.47: #showtooltip names the mount. A KK_ZPAL saved with the
--    1.46 body is edited in place by Apply, level-up and /kk zsafe.
----------------------------------------------------------------
local oldZpal = "#showtooltip\n/cast [nomounted,outdoors,nocombat] Summon Charger\n/dismount [mounted]"
local zsafeBody = "#showtooltip Summon Charger\n/use Summon Charger"
local function zpal()
  local idx = GetMacroIndexByName("KK_ZPAL")
  return idx and idx > 0 and macros[idx] or nil
end
check(zpal() ~= nil, "9: KK_ZPAL must exist after section 8")
if zpal() then
  zpal().body = oldZpal
  apply("forever-paladin-retribution-optimal-42")
  io.stdout:write("9a Apply over a 1.46 KK_ZPAL: body = " .. string.format("%q", zpal().body) .. "\n")
  check(zpal().body == zpalBody, "9a: Apply must rewrite a 1.46 KK_ZPAL, got " .. tostring(zpal().body))

  local autoWas = KeyKitCharDB.autoApply
  KeyKitCharDB.autoApply = false   -- only the Macros.lua level-up refresh may touch KK_ZPAL here
  zpal().body = oldZpal
  fire("PLAYER_LEVEL_UP")
  FlushTimers()
  io.stdout:write("9b PLAYER_LEVEL_UP over a 1.46 KK_ZPAL: body = " .. string.format("%q", zpal().body) .. "\n")
  check(zpal().body == zpalBody, "9b: level-up refresh must rewrite a 1.46 KK_ZPAL, got " .. tostring(zpal().body))

  zpal().body = "#showtooltip\n/use Summon Charger"
  SlashCmdList.KEYKIT("zsafe on")
  io.stdout:write("9c /kk zsafe on: body = " .. string.format("%q", zpal().body) .. "\n")
  check(zpal().body == zsafeBody, "9c: zsafe body must name the mount in #showtooltip, got " .. tostring(zpal().body))
  SlashCmdList.KEYKIT("zsafe off")
  check(zpal().body == zpalBody, "9c: zsafe off must restore the default body, got " .. tostring(zpal().body))
  KeyKitCharDB.autoApply = autoWas
  clickUndo()
end
local zpalCreates9 = 0
for _, c in ipairs(createLog) do if c.name == "KK_ZPAL" then zpalCreates9 = zpalCreates9 + 1 end end
check(zpalCreates9 == 1, "9: KK_ZPAL must be edited in place, never re-created; created " .. zpalCreates9 .. " times")

if failures > 0 then os.exit(1) end
io.stdout:write("harness: ok\n")
'''


def main() -> int:
    lua = lua51()
    if not lua:
        print("FAIL: need lua5.1, luajit, or lua 5.1 on PATH for the box test", file=sys.stderr)
        return 1
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(HARNESS)
        path = fh.name
    proc = subprocess.run([lua, path, str(KEYKIT)], capture_output=True, text=True)
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    if proc.returncode != 0:
        print("test-keykit-mount-slot: FAIL", file=sys.stderr)
        return 1
    print("test-keykit-mount-slot: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
