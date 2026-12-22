#!/usr/bin/env python3
"""KeyKit 1.42: auto-apply the active talent tab's Optimal profile and level row.

Fail-first on KeyKit 1.41: nothing applied on its own. After a spec swap, a
level-up or a trainer visit Ryan opened /kk, found the row and pressed Apply.

Runs the real KeyKit Lua files in a stubbed WoW API (Lua 5.1), with a
controllable clock for C_Timer.After and stubs for the Forever talent API
(C_SpecializationInfo, C_ClassTalents, C_Traits). Every case boots a fresh Lua
state, so cases do not share saved variables.

  1  login with the right row on: nothing changes, no chat
  2  swap to the Retribution group: Ret Optimal 46 after the debounce, one line
  3  swap back: Holy Optimal 46, one line
  4  talent event burst: one apply, one line; ACTIVE_TALENT_GROUP_CHANGED alone works
  5  level-up into a new row applies; inside the same row does nothing
  6  reload (PLAYER_ENTERING_WORLD) with the right row on: no apply, undo kept
  7  swap in combat: nothing until PLAYER_REGEN_ENABLED, then one apply
  8  no points, a tie, no C_Traits, an unmapped tab: nothing
  9  Protection points: Protection Optimal 46 (Holy Shield, Swift Judgement, Bulwark)
  10 Druid "Feral" tab: Feral Optimal row, forms on
  11 manual Apply of plain Holy stores the override; Holy Optimal clears it
  12 Undo holds the row until the target changes (level-up)
  13 a hand-placed mount on plain Z survives an auto-apply to a row that
     leaves Z empty (level 39: Holy Optimal 34 -> Ret Optimal 34)
  14 Mouse 5: Purify, then Cleanse after learning it (same row)
  15 /kk auto off: swap and level-up change nothing
  16 default: plain profile off, Optimal profile on; /kk auto reports it
  17 the /kk window was never opened: auto-apply works without it
  18 Druid Optimal pending binds still flush on SPELLS_CHANGED

KeyKit 1.44 (fail-first on 1.43): Forever 1.60.1 counts points through
C_Traits.GetTreeNodes/GetNodeInfo, and GetGroupCurrencyInfo gave nothing.

  19 no GetGroupCurrencyInfo, nodes hold Protection: Protection Optimal 46
  20 GetGroupCurrencyInfo {} or unknown keys: Ret / Holy Optimal 46 from nodes
  21 a hidden node and a node listed twice in one tab are not miscounted
  22 /kk auto says "on / off / reset" with no |r, and why nothing applies
  23 /reload SPELLS_CHANGED with nothing learned: no apply, hand-placed spell
     kept, no chat; learning Cleanse re-applies (Mouse 5 KK_M5Cleanse) once
  24 manual Apply during a talent tie stores autoFamily for the group

KeyKit 1.45: an Optimal family for every remaining class and spec.

  25 Warrior, Priest, Mage, Warlock, Hunter, Rogue, Shaman: each talent tab
     auto-applies "<tab> Optimal" at 60, one line, Z holds the class mount
     macro, and Mouse 5 holds the mouseover dispel (Priest, Mage, Shaman)
  26 opt-in only: a new-class character on a plain profile with auto-apply
     unset changes nothing on a respec
  27 Priest spec swap: Holy Optimal <-> Shadow Optimal, one line each

KeyKit 1.46 (fail-first on 1.45): Ret and Protection Optimal put Mount
(KK_ZPAL) on plain Z from 40.

  28 Dual Spec swap to the Protection group at 46: Protection Optimal 46 puts
     the per-character KK_ZPAL mount macro on plain Z
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"

CASES = [
    ("1", ["1"]), ("2", ["2"]), ("3", ["3"]), ("4", ["4"]), ("5", ["5"]),
    ("6", ["6"]), ("7", ["7"]), ("8", ["8"]), ("9", ["9"]), ("10", ["10"]),
    ("11", ["11"]), ("12", ["12"]), ("13", ["13"]), ("14", ["14"]),
    ("15", ["15"]), ("16", ["16a", "16b"]), ("17", ["17"]), ("18", ["18"]),
    ("19", ["19"]), ("20", ["20a", "20b"]), ("21", ["21"]), ("22", ["22"]),
    ("23", ["23"]), ("24", ["24"]),
    ("25", [f"25|{cls}|{tab}" for cls, tabs in (
        ("WARRIOR", ("Arms", "Fury", "Protection")),
        ("PRIEST", ("Discipline", "Holy", "Shadow")),
        ("MAGE", ("Arcane", "Fire", "Frost")),
        ("WARLOCK", ("Affliction", "Demonology", "Destruction")),
        ("HUNTER", ("Beast Mastery", "Marksmanship", "Survival")),
        ("ROGUE", ("Assassination", "Combat", "Subtlety")),
        ("SHAMAN", ("Elemental", "Enhancement", "Restoration")),
    ) for tab in tabs]),
    ("26", ["26"]), ("27", ["27"]), ("28", ["28"]),
]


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
local dir, CASE = arg[1], arg[2]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL[" .. CASE .. "]: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

---------------------------------------------------------------- clock
local now, timers = 0, {}
C_Timer = { After = function(d, fn) timers[#timers + 1] = { due = now + (tonumber(d) or 0), fn = fn } end }
function GetTime() return now end
local function advance(dt)
  local limit = now + dt
  while true do
    local bi
    for i, t in ipairs(timers) do
      if t.due <= limit and (not bi or t.due < timers[bi].due) then bi = i end
    end
    if not bi then break end
    local t = table.remove(timers, bi)
    if t.due > now then now = t.due end
    local ok, err = pcall(t.fn)
    if not ok then fail("timer callback error: " .. tostring(err)) end
  end
  now = limit
end

---------------------------------------------------------------- frames, chat
local frames, chat = {}, {}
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
  function f:GetParent() return UIParent end
  frames[#frames + 1] = f
  return f
end
function CreateFrame(_, name)
  local f = obj(name)
  if type(name) == "string" then _G[name] = f end
  return f
end
UIParent = obj("UIParent"); UISpecialFrames = {}; tinsert = table.insert
DEFAULT_CHAT_FRAME = { AddMessage = function(_, m) chat[#chat + 1] = m end }
print = function(...) chat[#chat + 1] = table.concat({ ... }, " ") end
SlashCmdList = {}
MAX_ACCOUNT_MACROS, MAX_CHARACTER_MACROS = 120, 18

---------------------------------------------------------------- player
local classToken, level, group, combat = "PALADIN", 46, 1, false
function UnitClass() return classToken:sub(1, 1) .. classToken:sub(2):lower(), classToken end
function UnitName() return "Wesso" end
function GetRealmName() return "Forever" end
function UnitLevel() return level end
function InCombatLockdown() return combat end

---------------------------------------------------------------- talents
-- Forever: talent points live in one CamelotCombat config per spec group;
-- tabs are trait groups. A tab with nothing spent is missing from the
-- currency result.
local TABS = {
  PALADIN = { { 1001, "Holy" }, { 1002, "Protection" }, { 1003, "Retribution" } },
  DRUID = { { 2001, "Balance" }, { 2002, "Feral" }, { 2003, "Restoration" } },
  WARRIOR = { { 3001, "Arms" }, { 3002, "Fury" }, { 3003, "Protection" } },
  PRIEST = { { 4001, "Discipline" }, { 4002, "Holy" }, { 4003, "Shadow" } },
  MAGE = { { 5001, "Arcane" }, { 5002, "Fire" }, { 5003, "Frost" } },
  WARLOCK = { { 6001, "Affliction" }, { 6002, "Demonology" }, { 6003, "Destruction" } },
  HUNTER = { { 7001, "Beast Mastery" }, { 7002, "Marksmanship" }, { 7003, "Survival" } },
  ROGUE = { { 8001, "Assassination" }, { 8002, "Combat" }, { 8003, "Subtlety" } },
  SHAMAN = { { 9001, "Elemental" }, { 9002, "Enhancement" }, { 9003, "Restoration" } },
}
local points = { [1] = {}, [2] = {} }      -- points[group][tab name]
local displayOverride = nil                -- groupID -> displayName
local REAL_TRAITS = {
  GetConfigInfo = function(id) return { ID = id, type = 4, treeIDs = { 1117 } } end,
  GetGroupDisplayInfoByTreeID = function()
    local out = {}
    for i, t in ipairs(TABS[classToken]) do
      out[i] = { groupID = t[1], displayName = (displayOverride and displayOverride[t[1]]) or t[2], orderIndex = i }
    end
    return out
  end,
  GetGroupCurrencyInfo = function(configID, ids)
    local g = configID - 500
    local out = {}
    for _, id in ipairs(ids) do
      for _, t in ipairs(TABS[classToken]) do
        local n = t[1] == id and points[g] and points[g][t[2]]
        if n and n > 0 then out[#out + 1] = { traitNodeGroupID = id, spent = n } end
      end
    end
    return out
  end,
}
-- Forever 1.60.1 also exposes the tree's nodes. By default each tab is one
-- visible node holding that tab's points; a case can set nodes[group] to its
-- own list (hidden nodes, multi-group nodes, activeRank only).
local nodes = {}
local function nodeList(g)
  if nodes[g] then return nodes[g] end
  local out = {}
  for _, t in ipairs(TABS[classToken]) do
    out[#out + 1] = { groupIDs = { t[1] }, ranksPurchased = points[g] and points[g][t[2]] or 0, isVisible = true }
  end
  return out
end
REAL_TRAITS.GetTreeNodes = function()
  local ids = {}
  for i = 1, 12 do ids[i] = 9000 + i end
  return ids
end
REAL_TRAITS.GetNodeInfo = function(configID, nodeID)
  return nodeList(configID - 500)[nodeID - 9000]
    or { ID = nodeID, ranksPurchased = 0, activeRank = 0, isVisible = true, groupIDs = {} }
end
local traitsOn = false
C_SpecializationInfo = {
  GetActiveSpecGroup = function() return group end,
  GetNumSpecGroups = function() return 2 end,
  GetCombatConfigIDForSpecGroup = function(g) return 500 + g end,
}
C_ClassTalents = { GetActiveConfigID = function() return 500 + group end }
local function setTraits(on)
  traitsOn = on
  C_Traits = on and REAL_TRAITS or nil
end

---------------------------------------------------------------- spells
local RACIAL = {}
for _, n in ipairs({ "Will to Survive", "Stoneform", "Escape Artist", "Eureka!", "Elune's Light",
  "Blood Fury", "Shatter Curse", "War Stomp", "Berserking", "Will of the Forsaken", "Read Ley Line",
  "Read Leyline", "Perception", "Find Treasure", "Shadowmeld", "Rapid Regeneration", "Cannibalize",
  "Cultivation", "Skysight", "Walk on Air", "Seal of Command" }) do RACIAL[n] = true end
local unknown, cleanseKnown = {}, false
local spellIds, spellNames, nextId = {}, { [4987] = "Cleanse" }, 100000
local function isKnown(name)
  if name == "Cleanse" then return cleanseKnown end
  return not RACIAL[name] and not unknown[name]
end
local function sid(name)
  if name == "Cleanse" then return 4987 end
  if not spellIds[name] then
    nextId = nextId + 1
    spellIds[name], spellNames[nextId] = nextId, name
  end
  return spellIds[name]
end
local cursor
C_Spell = {
  GetSpellInfo = function(n) if type(n) == "string" and isKnown(n) then return { spellID = sid(n), name = n } end end,
  PickupSpell = function(id) cursor = { kind = "spell", id = id } end,
}
function IsPlayerSpell(id) local n = spellNames[id] return n ~= nil and isKnown(n) end
function IsSpellKnown(id) return IsPlayerSpell(id) end
C_Item = { PickupItem = function(v) cursor = { kind = "item", id = v } end }
C_SpellBook = nil

---------------------------------------------------------------- bindings, slots, macros
local bindings, saveCount = {}, 0
function GetCurrentBindingSet() return 2 end
function GetBindingAction(k) return bindings[k] or "" end
function GetBindingKey(cmd)
  local out = {}
  for k, v in pairs(bindings) do if v == cmd then out[#out + 1] = k end end
  table.sort(out)
  return unpack(out)
end
function SetBinding(k, cmd) bindings[k] = cmd or "" return true end
function SetBindingSpell(k, v) if not isKnown(v) then return false end bindings[k] = "SPELL " .. v return true end
function SetBindingItem(k, v) bindings[k] = "ITEM " .. v return true end
function SetBindingMacro(k, v) bindings[k] = "MACRO " .. v return true end
function SetBindingClick(k, v) bindings[k] = "CLICK " .. v return true end
function SaveBindings() saveCount = saveCount + 1 end

local actions = {}
function GetActionInfo(s) local a = actions[s] if a then return a.kind, a.id end end
function ClearCursor() cursor = nil end
function GetCursorInfo() return cursor and cursor.kind end
local function swap(s) actions[s], cursor = cursor, actions[s] end
PickupAction = swap
PlaceAction = function(s)
  swap(s)
  if actions[s] and actions[s].kind == "mount" then actions[s] = { kind = "summonmount", id = actions[s].id } end
end

local macros = {}
function GetMacroIndexByName(n) for i, m in pairs(macros) do if m.name == n then return i end end return 0 end
function GetMacroInfo(i) local m = macros[i] return m and m.name, m and m.icon, m and m.body end
function GetNumMacros()
  local acc, ch = 0, 0
  for _, m in pairs(macros) do if m.perChar then ch = ch + 1 else acc = acc + 1 end end
  return acc, ch
end
function CreateMacro(n, icon, body, perChar)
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

local displayed = { 1111, 2222, 2923, 3333 }
C_MountJournal = {
  GetMountIDs = function() return displayed end,
  GetNumDisplayedMounts = function() return #displayed end,
  GetDisplayedMountID = function(i) return displayed[i] end,
  GetMountInfoByID = function(id) return "Mount " .. id, 13819, 1, false, true, 0, false, false, nil, false, true, id end,
  Pickup = function(i) local id = displayed[i] if id then cursor = { kind = "mount", id = id } end end,
}

OPie = {
  CustomRings = { AddDefaultRing = function() end, SetExternalRing = function() return true end },
  SetRingOpensAtMousePreference = function() return true end,
}

---------------------------------------------------------------- ElvUI
local moverStore = {}
local E = {
  db = { actionbar = { barPet = {}, stanceBar = {} }, movers = moverStore },
  P = { actionbar = { bar1 = { paging = { DRUID = "[bonusbar:1,nostealth] 7; [bonusbar:1,stealth] 8; [bonusbar:2] 10; [bonusbar:3] 9; [bonusbar:4] 10;" } } } },
  CreatedMovers = { ShiftAB = true, PetAB = true },
}
for i = 1, 15 do
  E.db.actionbar["bar" .. i] = { enabled = (i <= 7), paging = { DRUID = E.P.actionbar.bar1.paging.DRUID }, buttons = 12 }
  E.CreatedMovers["ElvAB_" .. i] = true
end
function E:SetMoverPoints() end
local AB = { handledBars = {} }
for i = 1, 15 do AB.handledBars["bar" .. i] = true end
function AB:UpdateButtonSettings() end
function AB:PositionAndSizeBarPet() end
function E:GetModule(name) if name == "ActionBars" then return AB end end
ElvUI = { E }

---------------------------------------------------------------- helpers
local ns = {}
local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then
      local ok, err = pcall(fr._scripts.OnEvent, fr, ev, ...)
      if not ok then fail(ev .. " handler error: " .. tostring(err)) end
    end
  end
end
local function strip(s) return (s:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")) end
local mark = 0
local function markNow() mark = #chat; saveCount = 0 end
local function lines()
  local out = {}
  for i = mark + 1, #chat do out[#out + 1] = strip(chat[i]) end
  return out
end
local function linesText() return table.concat(lines(), " || ") end
local function ap() return KeyKitCharDB.appliedProfileId end
local function findProfile(id)
  for _, p in ipairs(ns.PROFILES or {}) do if p.id == id then return p end end
end
local function rowFor(spec)
  local cls = classToken:lower()
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.class == cls and p.spec == spec and level >= p.minLevel and level <= p.maxLevel then return p end
  end
end
local function keyHolds(key)
  local a = bindings[key]
  if not a or a == "" then return "unbound" end
  local sp = a:match("^SPELL (.+)$")
  if sp then return sp end
  local mac = a:match("^MACRO (.+)$")
  if mac then return "macro:" .. mac end
  local slot = ns.SlotForCommand and ns.SlotForCommand(a)
  if not slot then return a end
  local s = actions[slot]
  if not s then return "empty" end
  if s.kind == "spell" then return spellNames[s.id] or tostring(s.id) end
  if s.kind == "macro" then return "macro:" .. tostring(GetMacroInfo(s.id)) end
  return s.kind .. ":" .. tostring(s.id)
end
local function copy(t) local o = {} for k, v in pairs(t) do o[k] = v end return o end
local function state()
  local s = {}
  for k, v in pairs(bindings) do s["k:" .. k] = v end
  for slot, a in pairs(actions) do s["s:" .. slot] = a.kind .. ":" .. tostring(a.id) end
  return s
end
local function sameState(a, b)
  for k, v in pairs(a) do if b[k] ~= v then return false, k end end
  for k, v in pairs(b) do if a[k] ~= v then return false, k end end
  return true
end

local function boot(o)
  o = o or {}
  classToken = o.class or "PALADIN"
  level = o.level or 46
  group = o.group or 1
  points = o.points or { [1] = { Holy = 31 }, [2] = { Retribution = 31 } }
  E.myclass = classToken
  setTraits(o.traits ~= false)
  KeyKitDB = { placeholders = true, clearBars = true }
  KeyKitCharDB = o.char or { direct = {}, barsPlaced = {} }
  for _, f in ipairs({ "Core.lua", "Scale.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "Rings.lua", "KeyKit.lua" }) do
    local chunk, err = loadfile(dir .. "/" .. f)
    if chunk then chunk("KeyKit", ns)
    elseif f ~= "Scale.lua" then fail(f .. " failed to load: " .. tostring(err)) end
  end
  -- The wow-config bindings template, as on a fresh install.
  for k, v in pairs(ns.BAR_KEYS or {}) do bindings[k] = v end
  if classToken ~= "DRUID" then
    for k, v in pairs(ns.FORMLESS_KEYS or {}) do bindings[k] = v end
  end
  markNow()
  fire("ADDON_LOADED", "KeyKit")
  fire("ADDON_LOADED", "OPie")
  fire("PLAYER_LOGIN")
  fire("PLAYER_ENTERING_WORLD", true, false)
  advance(10)
end

local function openKK()
  local f = _G.KeyKitFrame
  if not f or not f._shown then SlashCmdList.KEYKIT("") f = _G.KeyKitFrame end
  if f and f._scripts.OnShow then f._scripts.OnShow(f) end
  return f
end
local function closeKK() local f = _G.KeyKitFrame if f then f:Hide() end end
local function manualApply(id)
  local p = findProfile(id)
  if not p then fail("profile not found: " .. tostring(id)) return end
  local f = openKK()
  local picked
  for _, fr in ipairs(frames) do
    if rawget(fr, "profile") and fr.profile.id == p.id and fr._scripts.OnClick then picked = fr end
  end
  if not picked then fail("no list button for " .. p.id) return end
  picked._scripts.OnClick(picked)
  f.apply._scripts.OnClick(f.apply)
  advance(1)
  closeKK()
end
local function clickUndo()
  local f = openKK()
  f.undo._scripts.OnClick(f.undo)
  advance(1)
  closeKK()
end
-- Start a session with `id` applied by hand, talents off while applying, then
-- talents on. Since 1.44 a manual Apply with no talent pick stores an
-- override, so drop it: these cases follow the talent pick.
local function startWith(id, o)
  o = o or {}
  o.traits = false
  boot(o)
  if id then manualApply(id) end
  KeyKitCharDB.autoFamily = nil
  setTraits(true)
  markNow()
end
-- A /reload: fresh Lua state for the addon, saved variables, bindings, bar
-- slots and macros kept, then the reload's events.
local function reload()
  for i = #frames, 1, -1 do frames[i] = nil end
  _G.KeyKitFrame = nil
  ns = {}
  for _, f in ipairs({ "Core.lua", "Scale.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "Rings.lua", "KeyKit.lua" }) do
    local chunk = loadfile(dir .. "/" .. f)
    if chunk then chunk("KeyKit", ns) end
  end
  fire("ADDON_LOADED", "KeyKit")
  fire("ADDON_LOADED", "OPie")
  fire("SPELLS_CHANGED")
  fire("PLAYER_LOGIN")
  fire("PLAYER_ENTERING_WORLD", false, true)
  fire("SPELLS_CHANGED")
  advance(10)
end
-- The chat line's text after Print's colored "KeyKit:" prefix, escapes kept.
local function rawBody(i)
  return ((chat[i] or ""):gsub("^|c%x%x%x%x%x%x%x%xKeyKit:|r ", ""))
end
local function swapTo(g, ...)
  group = g
  local evs = { ... }
  if #evs == 0 then evs = { "ACTIVE_COMBAT_CONFIG_CHANGED", "PLAYER_TALENT_UPDATE" } end
  for _, ev in ipairs(evs) do fire(ev) end
end
local function expectLines(want, label)
  local got = lines()
  local ok = #got == #want
  for i = 1, #want do if got[i] ~= want[i] then ok = false end end
  check(ok, label .. ": chat must be [" .. table.concat(want, " || ") .. "], got [" .. linesText() .. "]")
end

local HOLY46, RET46 = "forever-paladin-holy-optimal-46", "forever-paladin-retribution-optimal-46"

local cases = {}

cases["1"] = function()
  startWith(HOLY46)
  local before, undo = state(), KeyKitCharDB.undo
  -- What a login fires once the bars already hold the row.
  fire("SPELLS_CHANGED")
  fire("PLAYER_ENTERING_WORLD", true, false)
  fire("SPELLS_CHANGED")
  advance(10)
  local same, k = sameState(before, state())
  check(same, "login must change no binding or slot, first difference at " .. tostring(k))
  check(ap() == HOLY46, "appliedProfileId must stay " .. HOLY46 .. ", got " .. tostring(ap()))
  check(KeyKitCharDB.undo == undo, "char.undo must be unchanged")
  expectLines({}, "1")
end

cases["2"] = function()
  startWith(HOLY46)
  check(keyHolds("1") == "Hammer of the Righteous", "setup: 1 must hold Hammer of the Righteous, got " .. keyHolds("1"))
  check(keyHolds("3") == "Holy Shock", "setup: 3 must hold Holy Shock, got " .. keyHolds("3"))
  check(keyHolds("SHIFT-R") == "Divine Favor", "setup: Shift-R must hold Divine Favor, got " .. keyHolds("SHIFT-R"))
  swapTo(2)
  advance(1)
  check(ap() == HOLY46, "no apply before the 2 s debounce ends, got " .. tostring(ap()))
  advance(10)
  check(ap() == RET46, "appliedProfileId must be " .. RET46 .. ", got " .. tostring(ap()))
  check(keyHolds("1") ~= "Hammer of the Righteous", "1 must no longer hold Hammer of the Righteous")
  check(keyHolds("3") ~= "Holy Shock", "3 must no longer hold Holy Shock")
  check(keyHolds("SHIFT-R") ~= "Divine Favor", "Shift-R must no longer hold Divine Favor")
  check(keyHolds("SHIFT-`") == "Repentance", "Shift-` must hold Repentance, got " .. keyHolds("SHIFT-`"))
  expectLines({ "KeyKit: Ret Optimal 46 applied." }, "2")
end

cases["3"] = function()
  startWith(HOLY46)
  swapTo(2)
  advance(10)
  check(ap() == RET46, "setup: Ret Optimal 46 must be on after the swap, got " .. tostring(ap()))
  markNow()
  swapTo(1)
  advance(10)
  check(ap() == HOLY46, "appliedProfileId must be " .. HOLY46 .. ", got " .. tostring(ap()))
  check(keyHolds("1") == "Hammer of the Righteous", "1 must hold Hammer of the Righteous again, got " .. keyHolds("1"))
  check(keyHolds("SHIFT-R") == "Divine Favor", "Shift-R must hold Divine Favor again, got " .. keyHolds("SHIFT-R"))
  expectLines({ "KeyKit: Holy Optimal 46 applied." }, "3")
end

cases["4"] = function()
  startWith(HOLY46)
  group = 2
  fire("ACTIVE_COMBAT_CONFIG_CHANGED"); advance(0.2)
  fire("PLAYER_TALENT_UPDATE"); advance(0.2)
  fire("SPELLS_CHANGED"); advance(0.2)
  fire("SPELLS_CHANGED"); advance(0.2)
  fire("SPELLS_CHANGED")
  advance(10)
  check(saveCount == 1, "a burst must give exactly one apply (SaveBindings calls), got " .. saveCount)
  check(ap() == RET46, "burst: appliedProfileId must be " .. RET46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Ret Optimal 46 applied." }, "4 burst")
  markNow()
  swapTo(1, "ACTIVE_TALENT_GROUP_CHANGED")
  advance(10)
  check(ap() == HOLY46, "ACTIVE_TALENT_GROUP_CHANGED alone must apply " .. HOLY46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy Optimal 46 applied." }, "4 ATGC")
end

cases["5"] = function()
  startWith("forever-paladin-holy-optimal-44", { level = 45 })
  level = 46
  fire("PLAYER_LEVEL_UP", 46)
  advance(5)
  check(ap() == HOLY46, "level 46 must apply " .. HOLY46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy Optimal 46 applied." }, "5 new row")
  markNow()
  level = 47
  fire("PLAYER_LEVEL_UP", 47)
  advance(5)
  check(ap() == HOLY46, "level 47 stays in " .. HOLY46 .. ", got " .. tostring(ap()))
  check(saveCount == 0, "a level-up inside the row must not apply, SaveBindings calls " .. saveCount)
  expectLines({}, "5 same row")
end

cases["6"] = function()
  startWith(HOLY46)
  local before, undo = state(), KeyKitCharDB.undo
  fire("PLAYER_ENTERING_WORLD", false, true)
  advance(10)
  check(saveCount == 0, "reload must not apply, SaveBindings calls " .. saveCount)
  check(KeyKitCharDB.undo == undo, "char.undo must be unchanged")
  check(sameState(before, state()), "reload must change no binding or slot")
  expectLines({}, "6")
end

cases["7"] = function()
  startWith(HOLY46)
  combat = true
  swapTo(2)
  advance(10)
  check(ap() == HOLY46 and saveCount == 0, "nothing may change in combat, got " .. tostring(ap()) .. ", saves " .. saveCount)
  expectLines({}, "7 in combat")
  combat = false
  fire("PLAYER_REGEN_ENABLED")
  advance(5)
  check(ap() == RET46, "after combat " .. RET46 .. " must apply, got " .. tostring(ap()))
  check(saveCount == 1, "after combat exactly one apply, SaveBindings calls " .. saveCount)
  expectLines({ "KeyKit: Ret Optimal 46 applied." }, "7 after combat")
end

cases["8"] = function()
  startWith(HOLY46)
  local function nothing(label)
    advance(10)
    check(ap() == HOLY46, label .. ": appliedProfileId must stay " .. HOLY46 .. ", got " .. tostring(ap()))
    check(saveCount == 0, label .. ": no apply, SaveBindings calls " .. saveCount)
    expectLines({}, "8 " .. label)
    markNow()
  end
  points[2] = {}
  swapTo(2)
  nothing("no points")
  points[2] = { Holy = 10, Retribution = 10 }
  swapTo(2)
  nothing("tie")
  points[2] = { Retribution = 31 }
  setTraits(false)
  swapTo(2)
  nothing("no C_Traits")
  setTraits(true)
  displayOverride = { [1001] = "Alpha", [1002] = "Beta", [1003] = "Gamma" }
  swapTo(2)
  nothing("unmapped tab")
end

cases["9"] = function()
  startWith(HOLY46)
  points[2] = { Protection = 31 }
  swapTo(2)
  advance(10)
  local want = rowFor("Protection Optimal")
  check(want and want.id == "forever-paladin-protection-optimal-46", "setup: Protection Optimal row at 46 is protection-optimal-46")
  local holds = {}
  for _, b in ipairs(want and want.binds or {}) do holds[b.key] = b.value end
  for key, spell in pairs({ ["1"] = "Hammer of the Righteous", ["2"] = "Holy Shield",
      ["SHIFT-Q"] = "Swift Judgement", ["SHIFT-R"] = "Templar's Bulwark" }) do
    check(holds[key] == spell, "setup: Protection Optimal 46 " .. key .. " must be " .. spell .. ", got " .. tostring(holds[key]))
  end
  check(ap() == "forever-paladin-protection-optimal-46", "appliedProfileId must be forever-paladin-protection-optimal-46, got " .. tostring(ap()))
  expectLines({ "KeyKit: Protection Optimal 46 applied." }, "9")
end

cases["10"] = function()
  -- Plain Balance 16 differs from Feral Optimal 16 (Balance Optimal 16 has the
  -- same binds, so applying over it changes nothing and prints nothing).
  startWith("forever-druid-balance-16", { class = "DRUID", level = 16, points = { [1] = { Balance = 11 }, [2] = {} },
    char = { direct = {}, barsPlaced = {}, autoApply = true } })
  points[1] = { Feral = 11 }
  fire("CHARACTER_POINTS_CHANGED")
  fire("TRAIT_CONFIG_UPDATED")
  advance(10)
  check(ap() == "forever-druid-feral-optimal-16", "appliedProfileId must be forever-druid-feral-optimal-16, got " .. tostring(ap()))
  check(KeyKitCharDB.formsActive == true, "formsActive must be true after Feral Optimal")
  expectLines({ "KeyKit: Feral Optimal 16 applied." }, "10")
end

cases["11"] = function()
  boot({ char = { direct = {}, barsPlaced = {}, autoApply = true } })
  manualApply("forever-paladin-holy-44")
  check(KeyKitCharDB.autoFamily and KeyKitCharDB.autoFamily[1] == "Holy",
    "manual Apply of plain Holy must store autoFamily[1] = Holy, got " .. tostring(KeyKitCharDB.autoFamily and KeyKitCharDB.autoFamily[1]))
  markNow()
  swapTo(1)
  advance(10)
  check(ap() == "forever-paladin-holy-44", "override keeps plain Holy, got " .. tostring(ap()))
  expectLines({}, "11 override kept")
  level = 50
  fire("PLAYER_LEVEL_UP", 50)
  advance(5)
  check(ap() == "forever-paladin-holy-50", "override moves only the row: forever-paladin-holy-50, got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy 50 applied." }, "11 override row")
  manualApply(rowFor("Holy Optimal").id)
  check(not (KeyKitCharDB.autoFamily and KeyKitCharDB.autoFamily[1]),
    "manual Apply of Holy Optimal must clear autoFamily[1]")
end

cases["12"] = function()
  startWith(HOLY46)
  swapTo(2)
  advance(10)
  check(ap() == RET46, "setup: auto-apply Ret Optimal 46, got " .. tostring(ap()))
  clickUndo()
  check(keyHolds("1") == "Hammer of the Righteous", "Undo must restore 1 = Hammer of the Righteous, got " .. keyHolds("1"))
  check(ap() == HOLY46, "Undo must put back appliedProfileId " .. HOLY46 .. ", got " .. tostring(ap()))
  markNow()
  fire("PLAYER_ENTERING_WORLD", false, false)
  swapTo(2)
  advance(10)
  check(saveCount == 0 and ap() == HOLY46, "held row must not re-apply, got " .. tostring(ap()) .. ", saves " .. saveCount)
  expectLines({}, "12 held")
  level = 50
  fire("PLAYER_LEVEL_UP", 50)
  advance(5)
  check(ap() == "forever-paladin-retribution-optimal-50", "a new row resumes auto-apply, got " .. tostring(ap()))
  expectLines({ "KeyKit: Ret Optimal 50 applied." }, "12 resumed")
end

cases["13"] = function()
  -- Below 40: Ret Optimal puts Mount (KK_ZPAL) on Z from 40, so use the
  -- level-39 rows, which leave plain Z empty.
  local HOLY34, RET34 = "forever-paladin-holy-optimal-34", "forever-paladin-retribution-optimal-34"
  boot({ traits = false, level = 39 })
  actions[32] = { kind = "summonmount", id = 2923 }
  manualApply(HOLY34)
  KeyKitCharDB.autoFamily = nil
  setTraits(true)
  check(keyHolds("Z") == "summonmount:2923", "setup: Warhorse on plain Z, got " .. keyHolds("Z"))
  markNow()
  swapTo(2)
  advance(10)
  check(ap() == RET34, "auto-apply Ret Optimal 34, got " .. tostring(ap()))
  local a = actions[32]
  check(a and a.kind == "summonmount" and a.id == 2923, "Warhorse on slot 32 must survive the auto-apply")
end

cases["14"] = function()
  startWith(HOLY46)
  check(bindings["BUTTON5"] == "MACRO KK_M5Purify", "without Cleanse Mouse 5 is KK_M5Purify, got " .. tostring(bindings["BUTTON5"]))
  cleanseKnown = true
  fire("LEARNED_SPELL_IN_TAB", 4987)
  fire("SPELLS_CHANGED")
  advance(5)
  check(bindings["BUTTON5"] == "MACRO KK_M5Cleanse", "after learning Cleanse Mouse 5 must be KK_M5Cleanse, got " .. tostring(bindings["BUTTON5"]))
  check(ap() == HOLY46, "row id stays " .. HOLY46 .. ", got " .. tostring(ap()))
  check(#lines() <= 1, "at most one chat line, got [" .. linesText() .. "]")
end

cases["15"] = function()
  startWith(HOLY46)
  SlashCmdList.KEYKIT("auto off")
  check(KeyKitCharDB.autoApply == false, "/kk auto off must store autoApply = false, got " .. tostring(KeyKitCharDB.autoApply))
  closeKK()
  markNow()
  swapTo(2)
  advance(10)
  level = 50
  fire("PLAYER_LEVEL_UP", 50)
  advance(5)
  check(ap() == HOLY46 and saveCount == 0, "auto off: nothing may apply, got " .. tostring(ap()) .. ", saves " .. saveCount)
  expectLines({}, "15")
end

cases["16a"] = function()
  boot({ char = { direct = {}, barsPlaced = {}, appliedProfileId = "forever-paladin-holy-44" } })
  check(KeyKitCharDB.autoApply ~= true, "a plain profile must leave auto-apply off, got " .. tostring(KeyKitCharDB.autoApply))
  markNow()
  swapTo(2)
  advance(10)
  check(ap() == "forever-paladin-holy-44" and saveCount == 0, "auto-apply off by default: nothing applies, got " .. tostring(ap()))
end

cases["16b"] = function()
  boot({ char = { direct = {}, barsPlaced = {}, appliedProfileId = HOLY46 } })
  check(KeyKitCharDB.autoApply == true, "an Optimal profile must turn auto-apply on, got " .. tostring(KeyKitCharDB.autoApply))
  markNow()
  SlashCmdList.KEYKIT("auto")
  local text = linesText()
  check(text:find(" on", 1, true) and text:find("Holy Optimal 46", 1, true),
    "/kk auto must report on and Holy Optimal 46, got [" .. text .. "]")
end

cases["17"] = function()
  boot({ char = { direct = {}, barsPlaced = {}, appliedProfileId = HOLY46 } })
  check(_G.KeyKitFrame == nil, "setup: the /kk window was never built")
  markNow()
  swapTo(2)
  advance(10)
  check(_G.KeyKitFrame == nil, "auto-apply must not build the window")
  check(ap() == RET46, "auto-apply must work with no window, got " .. tostring(ap()))
  expectLines({ "KeyKit: Ret Optimal 46 applied." }, "17")
end

cases["18"] = function()
  unknown["Aquatic Form"] = true
  boot({ class = "DRUID", level = 16, traits = false })
  manualApply("forever-druid-feral-optimal-16")
  check(keyHolds("SHIFT-V") ~= "Aquatic Form", "setup: Shift-V waits for Aquatic Form, got " .. keyHolds("SHIFT-V"))
  unknown["Aquatic Form"] = nil
  fire("SPELLS_CHANGED")
  advance(1)
  check(keyHolds("SHIFT-V") == "Aquatic Form", "Shift-V must hold Aquatic Form after SPELLS_CHANGED, got " .. keyHolds("SHIFT-V"))
end

local PROT46 = "forever-paladin-protection-optimal-46"

-- 1.44 fix 1: no GetGroupCurrencyInfo at all; the nodes hold Protection
-- points (one node only by activeRank).
cases["19"] = function()
  startWith(HOLY46)
  REAL_TRAITS.GetGroupCurrencyInfo = nil
  nodes[2] = {
    { groupIDs = { 1002 }, ranksPurchased = 20, isVisible = true },
    { groupIDs = { 1002 }, ranksPurchased = 0, activeRank = 11, isVisible = true },
  }
  swapTo(2)
  advance(10)
  check(ap() == PROT46, "appliedProfileId must be " .. PROT46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Protection Optimal 46 applied." }, "19")
end

-- 1.44 fix 1: GetGroupCurrencyInfo answers {} or with keys KeyKit does not
-- read; the nodes decide.
cases["20a"] = function()
  startWith(HOLY46)
  REAL_TRAITS.GetGroupCurrencyInfo = function() return {} end
  swapTo(2)
  advance(10)
  check(ap() == RET46, "currency {}: appliedProfileId must be " .. RET46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Ret Optimal 46 applied." }, "20a")
end

cases["20b"] = function()
  startWith(RET46)
  REAL_TRAITS.GetGroupCurrencyInfo = function(_, ids)
    local out = {}
    for _, id in ipairs(ids) do out[#out + 1] = { id = id, total = 31 } end
    return out
  end
  fire("PLAYER_TALENT_UPDATE")
  advance(10)
  check(ap() == HOLY46, "unknown currency keys: appliedProfileId must be " .. HOLY46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy Optimal 46 applied." }, "20b")
end

-- 1.44 fix 1: a hidden node does not count, and a node listed twice in
-- Protection counts once. Counted wrong, Retribution (31 hidden) or
-- Protection (7 twice = 14) would beat Holy's 12.
cases["21"] = function()
  startWith(RET46)
  REAL_TRAITS.GetGroupCurrencyInfo = nil
  nodes[2] = {
    { groupIDs = { 1001 }, ranksPurchased = 12, isVisible = true },
    { groupIDs = { 1002, 1002 }, ranksPurchased = 7, isVisible = true },
    { groupIDs = { 1003 }, ranksPurchased = 31, isVisible = false },
  }
  swapTo(2)
  advance(10)
  check(ap() == HOLY46, "appliedProfileId must be " .. HOLY46 .. ", got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy Optimal 46 applied." }, "21")
end

-- 1.44 fix 2: "|r" in chat is a color reset ("on|offeset"); fix 1's
-- diagnostics name the reason.
cases["22"] = function()
  local function status(label, want)
    markNow()
    SlashCmdList.KEYKIT("auto")
    local body = rawBody(#chat)
    check(body:find("on / off / reset", 1, true), label .. ": /kk auto must list on / off / reset, got [" .. body .. "]")
    check(not body:find("|r", 1, true), label .. ": /kk auto text must not contain |r, got [" .. body .. "]")
    if want then check(body:find(want, 1, true), label .. ": /kk auto must say " .. want .. ", got [" .. body .. "]") end
  end
  boot({ char = { direct = {}, barsPlaced = {}, appliedProfileId = HOLY46 } })
  status("pick")
  points[1] = {}
  status("no points", "nothing to apply (no talent points)")
  points[1] = { Holy = 10, Retribution = 10 }
  status("tie", "nothing to apply (tie)")
  points[1] = { Holy = 31 }
  displayOverride = { [1001] = "Alpha", [1002] = "Beta", [1003] = "Gamma" }
  status("unmapped", 'nothing to apply (no profile for "Alpha")')
  displayOverride = nil
  setTraits(false)
  status("no C_Traits", "nothing to apply (no trait data)")
end

-- 1.44 fix 3: a /reload fires SPELLS_CHANGED with nothing learned; the row
-- must not re-apply (Clear bars would wipe a hand-placed spell). Learning
-- Cleanse still re-applies, once.
cases["23"] = function()
  startWith(HOLY46)
  local slot
  for s = 1, 180 do
    local a = actions[s]
    if a and a.kind == "macro" and GetMacroInfo(a.id) == "KK_pad" then slot = s break end
  end
  check(slot ~= nil, "setup: the row leaves a KK_pad button on one of its bars")
  if not slot then return end
  local hand = { kind = "spell", id = sid("Blessing of Kings") }
  actions[slot] = hand
  markNow()
  reload()
  check(actions[slot] == hand, "reload must keep the hand-placed spell on slot " .. slot)
  check(saveCount == 0, "reload must not apply, SaveBindings calls " .. saveCount)
  check(ap() == HOLY46, "appliedProfileId must stay " .. HOLY46 .. ", got " .. tostring(ap()))
  expectLines({}, "23 reload")
  check(bindings["BUTTON5"] == "MACRO KK_M5Purify", "setup: Mouse 5 is KK_M5Purify, got " .. tostring(bindings["BUTTON5"]))
  markNow()
  cleanseKnown = true
  fire("LEARNED_SPELL_IN_TAB", 4987)
  fire("SPELLS_CHANGED")
  advance(5)
  check(bindings["BUTTON5"] == "MACRO KK_M5Cleanse", "learning Cleanse must re-apply: Mouse 5 KK_M5Cleanse, got " .. tostring(bindings["BUTTON5"]))
  check(saveCount >= 1, "learning Cleanse must apply, SaveBindings calls " .. saveCount)
  markNow()
  fire("SPELLS_CHANGED")
  advance(5)
  check(saveCount == 0, "the signature must be updated: a second SPELLS_CHANGED applies nothing, SaveBindings calls " .. saveCount)
  expectLines({}, "23 after Cleanse")
end

-- 1.44 fix 1: a manual Apply while talents pick nothing (a tie) stores the
-- group's family.
cases["24"] = function()
  boot({ points = { [1] = { Holy = 10, Retribution = 10 }, [2] = {} },
    char = { direct = {}, barsPlaced = {}, autoApply = true } })
  manualApply(RET46)
  local got = KeyKitCharDB.autoFamily and KeyKitCharDB.autoFamily[1]
  check(got == "Retribution Optimal", "manual Apply in a tie must store autoFamily[1] = Retribution Optimal, got " .. tostring(got))
end

---------------------------------------------------------------- 1.45
-- Class token -> plain Z macro, and the Mouse 5 mouseover dispel at 60 by
-- tab (Arcane Optimal, from 1.33, has none).
local Z_MACRO = {
  WARRIOR = "KK_ZWAR", PRIEST = "KK_ZPRIEST", MAGE = "KK_ZMAGE", WARLOCK = "KK_ZLOCK",
  HUNTER = "KK_ZHUNTER", ROGUE = "KK_ZROGUE", SHAMAN = "KK_ZSHAMAN",
}
local M5_MACRO = {
  PRIEST = "KK_DISPELMO", Fire = "KK_DECURSEMO", Frost = "KK_DECURSEMO", SHAMAN = "KK_CUREPOISONMO",
}
local function autoOn(cls, pts)
  startWith(nil, { class = cls, level = 60, points = pts,
    char = { direct = {}, barsPlaced = {}, autoApply = true } })
end
-- CASE "25|<CLASS>|<tab>": one class and tab per fresh Lua state.
local c25, t25 = CASE:match("^25|([A-Z]+)|(.+)$")
if c25 then
  cases[CASE] = function()
    local zMacro, m5 = Z_MACRO[c25], M5_MACRO[t25] or M5_MACRO[c25]
    autoOn(c25, { [1] = { [t25] = 31 }, [2] = {} })
    fire("CHARACTER_POINTS_CHANGED")
    advance(10)
    local row = rowFor(t25 .. " Optimal")
    local label = c25 .. " " .. t25
    check(row ~= nil, label .. ": no " .. t25 .. " Optimal row at 60")
    if row then
      check(ap() == row.id, label .. " tab must auto-apply " .. row.id .. ", got " .. tostring(ap()))
      expectLines({ "KeyKit: " .. t25 .. " Optimal " .. row.minLevel .. " applied." }, "25 " .. label)
    end
    check(keyHolds("Z") == "macro:" .. zMacro, label .. ": Z must hold " .. zMacro .. ", got " .. keyHolds("Z"))
    local idx = GetMacroIndexByName(zMacro)
    check(idx > 0 and macros[idx].perChar, label .. ": " .. zMacro .. " must be a per-character macro")
    if m5 then
      check(keyHolds("BUTTON5") == "macro:" .. m5, label .. ": Mouse 5 must hold " .. m5 .. ", got " .. keyHolds("BUTTON5"))
    end
  end
end

cases["26"] = function()
  autoOn("WARRIOR", { [1] = { Arms = 31 }, [2] = {} })
  local plain = rowFor("Arms")
  manualApply(plain.id)
  KeyKitCharDB.autoApply, KeyKitCharDB.autoFamily = nil, nil
  markNow()
  points[1] = { Fury = 31 }
  fire("CHARACTER_POINTS_CHANGED")
  advance(10)
  check(ap() == plain.id, "a plain profile with auto-apply unset must stay, got " .. tostring(ap()))
  check(saveCount == 0, "no bindings may be saved, saved " .. saveCount .. " times")
  expectLines({}, "26")
end

cases["27"] = function()
  autoOn("PRIEST", { [1] = { Holy = 31 }, [2] = { Shadow = 31 } })
  fire("CHARACTER_POINTS_CHANGED")
  advance(10)
  local holy, shadow = rowFor("Holy Optimal"), rowFor("Shadow Optimal")
  check(ap() == holy.id, "setup: Holy Optimal at 60, got " .. tostring(ap()))
  markNow()
  swapTo(2)
  advance(10)
  check(ap() == shadow.id, "swap to group 2 must apply Shadow Optimal, got " .. tostring(ap()))
  expectLines({ "KeyKit: Shadow Optimal " .. shadow.minLevel .. " applied." }, "27 to Shadow")
  check(keyHolds("Q") == "Mind Flay", "Shadow Optimal Q must be Mind Flay, got " .. keyHolds("Q"))
  markNow()
  swapTo(1)
  advance(10)
  check(ap() == holy.id, "swap back must apply Holy Optimal, got " .. tostring(ap()))
  expectLines({ "KeyKit: Holy Optimal " .. holy.minLevel .. " applied." }, "27 to Holy")
  check(keyHolds("Q") == "Renew", "Holy Optimal Q must be Renew, got " .. keyHolds("Q"))
end

---------------------------------------------------------------- 1.46
cases["28"] = function()
  startWith(HOLY46)
  check(keyHolds("Z") == "empty" or keyHolds("Z") == "macro:KK_pad",
        "setup: Holy Optimal 46 leaves plain Z empty, got " .. keyHolds("Z"))
  points[2] = { Protection = 31 }
  swapTo(2)
  advance(10)
  check(ap() == "forever-paladin-protection-optimal-46",
        "auto-apply Protection Optimal 46, got " .. tostring(ap()))
  check(keyHolds("Z") == "macro:KK_ZPAL", "Protection Optimal 46 must put KK_ZPAL on plain Z, got " .. keyHolds("Z"))
  local idx = GetMacroIndexByName("KK_ZPAL")
  local m = idx and macros[idx]
  check(m and m.perChar, "KK_ZPAL must be a per-character macro")
  check(m and m.body:find("/dismount [mounted]", 1, true) ~= nil, "KK_ZPAL must be the mount body, got " .. tostring(m and m.body))
end

local run = cases[CASE]
if not run then fail("unknown case " .. tostring(CASE)) os.exit(2) end
local ok, err = pcall(run)
if not ok then fail("error: " .. tostring(err)) end
if failures > 0 then os.exit(1) end
'''


def main() -> int:
    lua = lua51()
    if not lua:
        print("FAIL: need lua5.1, luajit, or lua 5.1 on PATH for the box test", file=sys.stderr)
        return 1
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(HARNESS)
        path = fh.name
    passed = 0
    for label, subs in CASES:
        ok = True
        errs = []
        for sub in subs:
            proc = subprocess.run([lua, path, str(KEYKIT), sub], capture_output=True, text=True)
            if proc.returncode != 0:
                ok = False
                errs.append((proc.stderr or proc.stdout or "").strip())
        if ok:
            passed += 1
            print(f"case {label}: PASS")
        else:
            print(f"case {label}: FAIL")
            for e in errs:
                for line in e.splitlines():
                    print(f"    {line}")
    total = len(CASES)
    print(f"test-keykit-auto-apply: {passed}/{total} passed, {total - passed} failed")
    Path(path).unlink(missing_ok=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
