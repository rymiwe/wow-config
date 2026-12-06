#!/usr/bin/env python3
"""Fail-first: KeyKit 1.19 unit context ring on M4 (Paladin); M3 back to pure ping.

1.18 put a mouseover "unit" state on the ping guard that override-bound bare
BUTTON3 to OPie's ring proxy. In game the ping wheel still opened (overrides do
not stop TOGGLEPINGLISTENER) and the ring stuck open on release. 1.19:

- PingGuard.lua is back to the 1.14 modifier-only driver: no unit state, no
  OPie proxy, nothing binds bare BUTTON3 without a modifier held.
- PaladinUnitMenu gets a real OPie soft binding, conditional on the mouseover:
  "[@mouseover,exists,harm][@mouseover,exists,help] !BUTTON4". The "!" puts it
  one priority step above the M4 self ring (PaladinSelfBuffs, plain BUTTON4),
  so a hovered help/harm unit gets the unit menu and anything else gets the
  self ring. Because OPie itself owns the binding, the ring opens with
  AIP_Binding = "BUTTON4", and OPie latches the trigger with a priority
  override on its own bind proxy until the ring closes (OPieCore.lua
  ORL_UpdateInteractionBindings: bindProxy:SetBindingClick(true, AIP_Binding,
  AIP_Handler, AIP_VirtualKey)). That latch outranks Kindred's non-priority
  binding, so a mid-hold re-evaluation (on-open /focus -> PLAYER_FOCUS_CHANGED,
  cursor on the ring overlay) cannot steal the release.
- 1.22 retired the Pings sub-ring: the unit menu holds only the on-open focus
  slice, the seven seals and the six blessings, and PaladinUnitPings is gone.

The harness runs Rings.lua and PingGuard.lua under a mocked WoW/OPie API and
models the OPie 8.10.2 binding rules this relies on (Kindred BindingLink_Move
priority stacking, OR_SyncRingBinding soft-binding priority -2600 plus 1000 per
"!", ORL_OpenRing/ORL_UpdateInteractionBindings latch, ORL_OnClick release
routing). The model is not OPie itself; in-game checks stay in the proof.

1.23 (Ryan: "put the ring at the cursor", "doesn't work when my mouse is over
a unit frame"): every KeyKit ring asks OPie to open at the cursor
(OPie:SetRingOpensAtMousePreference, per ring, after login, pcall), and every
ElvUI unit frame gets SetPassThroughButtons("Button4", "Button5") through a
hook on UF:HandleRegisterClicks (out of combat; queued to
PLAYER_REGEN_ENABLED in combat; Clique frames skipped; nothing moved). A second
harness (PASS_HARNESS) runs Rings.lua against a mocked ElvUI UF and an OPie
stub that, like OPie's SetOption, errors for a ring that does not exist yet.

1.24 (Ryan: M4 over nothing or an enemy is seals in and out of combat; M4 over
a friend is blessings; auras stay on Blizzard's aura bar; leave auras and
Righteous Fury out of every ring including the junk drawer; remove Ctrl-M3):
PaladinSelfBuffs is seals only, named "Seals", no [harm]/[noharm] or combat
show conditions, still plain BUTTON4. PaladinUnitMenu claims BUTTON4 only
over a helpful mouseover ("[@mouseover,exists,help] !BUTTON4"); enemy seal
slices are gone, so an enemy or empty cursor opens the seal ring. No
PaladinTargetRing and no CTRL-SPACE soft binding. Auras and Righteous
Fury appear in no KeyKit ring.

1.27 (Ryan, no M4/M5 mouse: try bare Ctrl, with Ctrl-M3 as the fallback):
OPie 8.10's /opie bind capture rejects LCTRL/RCTRL/ALT/SHIFT as unbindable
(ConfigHost.lua unbindableKeys). AddDefaultRing's single hotkey is one
SecureCmdOptionParse value, so two keys cannot share one default ring.
Fallback: two PALADIN-only default rings that copy the 1.24 context
behavior onto CTRL-SPACE (PingGuard 1.14 already covers modifier+M3).
Mouse 4, Mouse 5, Shift-M3, and plain M3 stay as they are. No
PaladinTargetRing (the 1.13 combined ring stays gone).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
PING = KEYKIT_DIR / "PingGuard.lua"
RINGS = KEYKIT_DIR / "Rings.lua"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

PING_DRIVER = "[mod:ctrl] ctrl; [mod:shift] shift; [mod:alt] alt; [mod:meta] meta; none"
UNIT_HOTKEY = "[@mouseover,exists,help] !BUTTON4"
PING_SHA256 = "fac187a1cea846506f12a3e63ef8d311ff328d06b08fdab581eb50fade577678"

HARNESS = r"""
local keykit_dir, PING_DRIVER, UNIT_HOTKEY = arg[1], arg[2], arg[3]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(cond, msg) if not cond then fail(msg) end end

---------------------------------------------------------------- conditional evaluator
local function evalGroup(group, world)
  local unit, ok = nil, true
  for cond in group:gmatch("[^,]+") do
    cond = cond:gsub("^%s+", ""):gsub("%s+$", "")
    if cond:sub(1, 1) == "@" then unit = cond:sub(2)
    elseif cond:match("^mod:") then ok = ok and world.mods[cond:sub(5)] == true
    elseif cond == "exists" or cond == "harm" or cond == "help" or cond == "noharm" or cond == "nohelp" then
      local kind = world.units[unit or "target"]
      if cond == "exists" then ok = ok and kind ~= nil
      elseif cond == "harm" then ok = ok and kind == "harm"
      elseif cond == "help" then ok = ok and kind == "help"
      elseif cond == "noharm" then ok = ok and kind ~= "harm"
      else ok = ok and kind ~= "help" end
    else error("evaluator: unknown condition " .. cond) end
  end
  return ok
end
local function evalOptions(str, world)
  for clause in (str .. ";"):gmatch("([^;]*);") do
    clause = clause:gsub("^%s+", "")
    local groups, rest = {}, clause
    while rest:sub(1, 1) == "[" do
      local g, r = rest:match("^%[([^%]]*)%](.*)$")
      groups[#groups + 1] = g
      rest = r
    end
    local value = rest:gsub("^%s+", ""):gsub("%s+$", "")
    local hit = #groups == 0
    for _, g in ipairs(groups) do if evalGroup(g, world) then hit = true end end
    if hit then return value end
  end
  return nil
end
local function world(mods, mouseover, target)
  local m = {}
  for k in (mods or ""):gmatch("%a+") do m[k] = true end
  return { mods = m, units = { mouseover = mouseover, target = target } }
end

---------------------------------------------------------------- WoW mocks
local combat, frames, drivers, blocked = false, {}, {}, {}
CreateFrame = function(ftype, name, parent, template)
  local f = { _type = ftype, _name = name, _template = template or "", _attr = {}, _events = {}, _script = {} }
  function f:Hide() end
  function f:RegisterForClicks(...) self._clicks = { ... } end
  function f:SetAttribute(k, v)
    if combat and self._template:find("Secure") then blocked[#blocked + 1] = k; return end
    self._attr[k] = v
  end
  function f:GetAttribute(k) return self._attr[k] end
  function f:RegisterEvent(e) self._events[e] = true end
  function f:UnregisterEvent(e) self._events[e] = nil end
  function f:UnregisterAllEvents() self._events = {} end
  function f:SetScript(s, fn) self._script[s] = fn end
  frames[#frames + 1] = f
  if name then _G[name] = f end
  return f
end
UIParent = {}
RegisterStateDriver = function(frame, state, driver) drivers[#drivers + 1] = { frame = frame, state = state, driver = driver } end
InCombatLockdown = function() return combat end
local playerClass = "PALADIN"
UnitClass = function() return playerClass:sub(1, 1) .. playerClass:sub(2):lower(), playerClass end
UnitLevel = function() return 60 end
C_Timer = { After = function(_, fn) fn() end }
local function fire(event, ...)
  for _, f in ipairs(frames) do
    if f._events[event] and f._script.OnEvent then f._script.OnEvent(f, event, ...) end
  end
end
local rings, order = {}, {}
OPie = { CustomRings = { AddDefaultRing = function(_, name, desc)
  assert(rings[name] == nil, "duplicate ring " .. name)
  rings[name], order[#order + 1] = desc, name
end } }

local function load(file, ns) assert(loadfile(keykit_dir .. "/" .. file))("KeyKit", ns) end

local function session(class, inCombat)
  frames, drivers, blocked, rings, order = {}, {}, {}, {}, {}
  _G.KeyKitPingGuard, _G.KeyKitPingBlock = nil, nil
  playerClass, combat = class, false
  local ns = { PROFILES = {} }
  load("Rings.lua", ns)
  fire("ADDON_LOADED", "KeyKit")
  load("PingGuard.lua", ns)
  -- Login events; optionally with combat lockdown already active (e.g. /reload in a fight).
  combat = inCombat or false
  for _, e in ipairs({ "PLAYER_LOGIN", "PLAYER_ENTERING_WORLD", "UPDATE_BINDINGS", "PLAYER_REGEN_DISABLED" }) do fire(e) end
  combat = false
  fire("PLAYER_REGEN_ENABLED")
end

---------------------------------------------------------------- ping guard snippet (BUTTON3)
local function guardOf() for _, f in ipairs(frames) do if f._name == "KeyKitPingGuard" then return f end end end
local function runState(guard, bindings, newstate)
  local fn = assert(loadstring("local self, stateid, newstate = ...\n" .. guard:GetAttribute("_onstate-mod")))
  setfenv(fn, {})
  local h = {}
  function h:GetAttribute(k) return guard._attr[k] end
  function h:SetBindingClick(pri, key, target, button)
    check(pri == true and key == "BUTTON3", "ping guard may only priority-bind BUTTON3")
    bindings[key] = { target = target, button = button }
  end
  function h:ClearBindings() for k in pairs(bindings) do bindings[k] = nil end end
  local ok, err = pcall(fn, h, "mod", newstate)
  check(ok, "snippet error for state " .. tostring(newstate) .. ": " .. tostring(err))
end
local function b3(guard, mods, mouseover)
  local bs = {}
  runState(guard, bs, evalOptions(drivers[1].driver, world(mods, mouseover)))
  return bs.BUTTON3 and bs.BUTTON3.target or "PING"
end

---------------------------------------------------------------- OPie binding model (8.10.2)
-- OR_SyncRingBinding: soft hotkey without [..] becomes "[] KEY"; soft priority -2600.
-- Kindred BindingLink_Move: value "!*KEY" adds 1000 per "!"; per key, the highest
-- priority link owns the (non-priority, since < 0) override; ties go to the newer link;
-- the owner gets notify binding-r<id> = KEY, displaced links get nil.
local function softLinks(class)
  local links = {}
  for _, name in ipairs(order) do
    local d = rings[name]
    if type(d.hotkey) == "string" and (d.limit == nil or d.limit == class) then
      local opts = d.hotkey
      if not opts:match("%[.*%]") then opts = "[] " .. opts end
      links[#links + 1] = { ring = name, options = opts }
    end
  end
  return links
end
local function resolveKey(links, key, w)
  local best, bestPri
  for _, l in ipairs(links) do
    local v = evalOptions(l.options, w)
    if v and v ~= "" then
      local bang, k = v:match("^%s*(!*)%s*(%S+)$")
      if k == key then
        local pri = -2600 + #bang * 1000
        if not best or pri >= bestPri then best, bestPri = l.ring, pri end
      end
    end
  end
  return best, bestPri
end
-- Press key with world w0, then the world changes to w1 mid-hold, then release.
-- Returns: opened ring, the AIP_Binding OPie captured, and what the release did.
local function pressHoldRelease(links, key, w0, w1)
  local ring = resolveKey(links, key, w0)
  if not ring then return nil, nil, "no-ring" end
  local aipBinding = key            -- ring.bind = notify value of the owning link
  local vkey = "r" .. ring
  -- ORL_UpdateInteractionBindings: priority latch only when AIP_Binding (and "use" primary action).
  local latch = aipBinding and { target = ring, vkey = vkey } or nil
  -- ORL_UpdateInteractionBindings2: nested-open button (default BUTTON3) is skipped
  -- only when it equals the trigger key; it lands on OPie's bind proxy as "mwin".
  local nested = {}
  local OPEN_NESTED = "BUTTON3"
  local interactKey = (aipBinding or ""):match("[^-]*.$") or ""
  if OPEN_NESTED ~= interactKey then nested[OPEN_NESTED] = "mwin" end
  -- Mid-hold re-evaluation (PLAYER_FOCUS_CHANGED after the on-open /focus).
  local after = resolveKey(links, key, w1)
  -- Release routing for `key`: OPie's priority latch, then its nested binding, then Kindred.
  local upTarget, upButton
  if latch then upTarget, upButton = latch.target, latch.vkey
  elseif nested[key] then upTarget, upButton = "OPieCore", nested[key]
  elseif after then upTarget, upButton = after, "r" .. after
  else upTarget, upButton = "saved", nil end
  -- ORL_OnClick: release is the trigger only if it reaches the opened ring's virtual key.
  local released = (upTarget == ring and upButton == vkey) and "use" or ("lost:" .. tostring(upTarget) .. ":" .. tostring(upButton))
  return ring, aipBinding, released, after
end

---------------------------------------------------------------- session: paladin
session("PALADIN")
local guard = guardOf()
check(guard ~= nil, "KeyKitPingGuard frame missing")
check(#drivers == 1, "expected exactly one RegisterStateDriver (ping guard), got " .. #drivers)
local drv = drivers[1] and drivers[1].driver or ""
check(drv == PING_DRIVER, "ping guard driver must be the 1.14 modifier-only driver, got: " .. drv)
check(not drv:find("mouseover"), "ping guard driver must not have a mouseover/unit state")

-- BUTTON3: no KeyKit override without a modifier, wherever the cursor is.
for _, mo in ipairs({ "harm", "help", "neutral", false }) do
  local m = mo or nil
  check(b3(guard, "", m) == "PING", "plain BUTTON3 over " .. tostring(mo) .. " must have no KeyKit override, got " .. b3(guard, "", m))
end
for _, c in ipairs({ { "ctrl", "harm" }, { "shift", nil }, { "alt", "help" }, { "meta", nil } }) do
  check(b3(guard, c[1], c[2]) == "KeyKitPingBlock", c[1] .. "+BUTTON3 must keep the 1.14 block")
end
check(guard._attr["kk-unit-proxy"] == nil and guard._attr["kk-unit-vkey"] == nil, "no unit proxy attributes may be stored")
check(#blocked == 0, "no secure attribute writes may happen in combat: " .. table.concat(blocked, ","))

-- Ring declarations.
local menu, self4 = rings.PaladinUnitMenu, rings.PaladinSelfBuffs
check(menu ~= nil and self4 ~= nil, "PaladinUnitMenu and PaladinSelfBuffs must be registered")
check(rings.PaladinUnitPings == nil, "PaladinUnitPings is retired (1.22) and must not be registered")
check(rings.PaladinTargetRing == nil, "PaladinTargetRing (the 1.13 combined ring) must stay removed")
for name, d in pairs(rings) do
  if (name == "PaladinSelfBuffs" or name == "PaladinUnitMenu") and type(d.hotkey) == "string" then
    check(not d.hotkey:find("CTRL-BUTTON3", 1, true) and not d.hotkey:find("CTRL-SPACE", 1, true),
      name .. " must not bind CTRL-BUTTON3 or CTRL-SPACE (Mouse 4/5 stay as they are)")
  end
end
check(rings.PaladinBlessings == nil, "PaladinBlessings must be removed from BUTTON5 (1.29)")
for name, d in pairs(rings) do
  if type(d.hotkey) == "string" then
    check(not d.hotkey:match("^%s*!*%s*BUTTON3%s*$") and not d.hotkey:match("%]%s*!*%s*BUTTON3"), name .. " must not claim bare BUTTON3")
  end
end
if menu and self4 then
  check(menu.hotkey == UNIT_HOTKEY, "PaladinUnitMenu hotkey must be " .. UNIT_HOTKEY .. ", got " .. tostring(menu.hotkey))
  check(self4.hotkey == "BUTTON4", "PaladinSelfBuffs must stay plain BUTTON4")
  local menuC, selfC = rings.PaladinUnitMenuCtrl, rings.PaladinSelfBuffsCtrl
  check(menuC ~= nil and selfC ~= nil, "PaladinUnitMenuCtrl and PaladinSelfBuffsCtrl must be registered")
  if menuC and selfC then
    check(selfC.hotkey == "CTRL-SPACE", "PaladinSelfBuffsCtrl hotkey must be CTRL-SPACE, got " .. tostring(selfC.hotkey))
    check(menuC.hotkey == "[@mouseover,exists,help] !CTRL-SPACE",
      "PaladinUnitMenuCtrl hotkey must be [@mouseover,exists,help] !CTRL-SPACE, got " .. tostring(menuC.hotkey))
    check(menuC.limit == "PALADIN" and selfC.limit == "PALADIN", "Ctrl-Space rings must be PALADIN-only")
    check(selfC.name == "Seals", "PaladinSelfBuffsCtrl must be named Seals, got " .. tostring(selfC.name))
    local oathC = 0
    for i = 2, #menuC do
      local s, id = menuC[i], menuC[i].id or ""
      if id:match("^/cast %[@focus,help,nodead%]%[@player%] {{spell:1328548}}$") then
        oathC = oathC + 1
        check(s.show == "[@mouseover,help]", "Ctrl Oath slice must show on [@mouseover,help]")
        check(s.sliceToken == "KKUnitOathCtrl", "Ctrl Oath sliceToken must be KKUnitOathCtrl")
      end
    end
    check(oathC == 1, "PaladinUnitMenuCtrl must hold Oath of Light ({{spell:1328548}}), got " .. oathC)
    check((menuC.v or 0) >= 3, "PaladinUnitMenuCtrl v must be bumped to 3+ so OPie adds the Oath slice, got " .. tostring(menuC.v))
  end
  check(menu.limit == "PALADIN", "unit menu ring must be limit=PALADIN")
  check(menu.onOpen == 1 and menu[1] and menu[1].id == "/focus [@mouseover]", "on-open slice must be /focus [@mouseover]")
  local seals, bls, oath, jump = 0, 0, 0, 0
  for i = 2, #menu do
    local s, id = menu[i], menu[i].id or ""
    check(not (id:find("/cast") and id:find("/ping")), "slice " .. i .. " fuses /cast and /ping")
    if s[1] == "ring" then
      jump = jump + 1
    elseif id:match("^/cast %[@focus,help,nodead%]%[@player%] {{spell:1328548}}$") then
      oath = oath + 1
      check(s.show == "[@mouseover,help]", "Oath of Light slice " .. i .. " must show on [@mouseover,help]")
      check(s.sliceToken == "KKUnitOath", "Oath of Light sliceToken must be KKUnitOath")
    elseif id:match("^/cast %[@focus,help,nodead%]%[@player%] {{spell:%d+}}$") then
      bls = bls + 1
      check(s.show == "[@mouseover,help]", "blessing slice " .. i .. " must show on [@mouseover,help]")
    elseif id:match("^/cast {{spell:[%d/]+}}$") then
      seals = seals + 1
      fail("unit menu must not have an enemy seal slice " .. i .. ": " .. id)
    else fail("unexpected slice " .. i .. ": " .. id) end
  end
  check(seals == 0 and bls == 6 and oath == 1 and jump == 0,
    ("expected 0 seals/6 blessings/1 oath/no ring slice, got %d/%d/%d/%d"):format(seals, bls, oath, jump))
  check((menu.v or 0) >= 5, "PaladinUnitMenu v must be bumped to 5+ so OPie adds the Oath slice, got " .. tostring(menu.v))
  -- Self ring: seals only, no show conditions, no auras or Righteous Fury.
  check(self4.name == "Seals", "PaladinSelfBuffs must be named Seals, got " .. tostring(self4.name))
  local AURA_OR_RF = { [465] = true, [7294] = true, [19746] = true, [19876] = true,
    [19888] = true, [19891] = true, [25780] = true }
  local selfSeals, selfShow, selfAura = 0, 0, 0
  for i = 1, #self4 do
    local s, id = self4[i], self4[i].id or ""
    if s.show then selfShow = selfShow + 1 end
    for ids in id:gmatch("{{spell:([%d/]+)}}") do
      for n in ids:gmatch("%d+") do
        if AURA_OR_RF[tonumber(n)] then selfAura = selfAura + 1 end
      end
    end
    if id:match("^/cast {{spell:[%d/]+}}$") then selfSeals = selfSeals + 1 end
  end
  check(selfShow == 0, "PaladinSelfBuffs slices must have no show conditions, got " .. selfShow)
  check(selfAura == 0, "PaladinSelfBuffs must not hold an aura or Righteous Fury")
  check(selfSeals == 7, "PaladinSelfBuffs must hold exactly 7 seals, got " .. selfSeals)
  for name, d in pairs(rings) do
    for i = 1, #d do
      local id = d[i].id or ""
      for ids in id:gmatch("{{spell:([%d/]+)}}") do
        for n in ids:gmatch("%d+") do
          check(not AURA_OR_RF[tonumber(n)], name .. " slice " .. i .. " must not be an aura or Righteous Fury")
        end
      end
    end
  end
end

-- M4 driver states.
local links = softLinks("PALADIN")
check(resolveKey(links, "BUTTON5", world("", "help")) == nil and resolveKey(links, "BUTTON5", world("", nil)) == nil,
  "no KeyKit OPie ring may own BUTTON5 after 1.29")
for _, c in ipairs({ { "harm", "PaladinSelfBuffs" }, { "help", "PaladinUnitMenu" }, { "neutral", "PaladinSelfBuffs" }, { nil, "PaladinSelfBuffs" } }) do
  local got = resolveKey(links, "BUTTON4", world("", c[1]))
  check(got == c[2], "BUTTON4 with mouseover=" .. tostring(c[1]) .. " -> " .. tostring(got) .. ", expected " .. c[2])
end
-- Registration order must not matter (unit menu outranks by priority, not by recency).
local rev = {}
for i = #links, 1, -1 do rev[#rev + 1] = links[i] end
check(resolveKey(rev, "BUTTON4", world("", "help")) == "PaladinUnitMenu", "unit menu must win BUTTON4 by priority regardless of order")
check(resolveKey(rev, "BUTTON4", world("", "harm")) == "PaladinSelfBuffs", "enemy mouseover must open the self ring, not the unit menu")
check(resolveKey(links, "BUTTON3", world("", "harm")) == nil, "no OPie ring may own bare BUTTON3")

-- Latch: press over a friend, mid-hold the mouseover is gone (focus change / overlay), release.
do
  local opened, aip, released, after = pressHoldRelease(links, "BUTTON4", world("", "help"), world("", nil))
  check(opened == "PaladinUnitMenu", "help: press must open the unit menu, got " .. tostring(opened))
  check(aip == "BUTTON4", "help: OPie must capture AIP_Binding BUTTON4 (real binding), got " .. tostring(aip))
  check(after == "PaladinSelfBuffs", "help: mid-hold re-evaluation should hand Kindred's BUTTON4 to the self ring (sanity)")
  check(released == "use", "help: release must reach the open unit menu as its trigger, got " .. released)
end
-- Enemy (or anything that is not a friend) opens the seal ring, same latch.
do
  local opened, aip, released, after = pressHoldRelease(links, "BUTTON4", world("", "harm"), world("", nil))
  check(opened == "PaladinSelfBuffs", "harm: press must open the self (seals) ring, got " .. tostring(opened))
  check(aip == "BUTTON4", "harm: OPie must capture AIP_Binding BUTTON4 (real binding), got " .. tostring(aip))
  check(released == "use", "harm: release must reach the open self ring as its trigger, got " .. released)
end
local opened, _, released = pressHoldRelease(links, "BUTTON4", world("", nil), world("", "harm"))
check(opened == "PaladinSelfBuffs" and released == "use", "no-unit M4 opens the self ring and its release still works (" .. tostring(opened) .. "/" .. released .. ")")

-- Same context on Ctrl-Space (1.28 switch from Ctrl-M3).
check(resolveKey(links, "CTRL-SPACE", world("", "help")) == "PaladinUnitMenuCtrl", "help mouseover must open the Ctrl unit menu")
check(resolveKey(links, "CTRL-SPACE", world("", "harm")) == "PaladinSelfBuffsCtrl", "enemy mouseover must open the Ctrl seal ring, not the unit menu")
check(resolveKey(links, "CTRL-SPACE", world("", nil)) == "PaladinSelfBuffsCtrl", "no mouseover must open the Ctrl seal ring")
check(resolveKey(links, "CTRL-SPACE", world("combat", nil)) == "PaladinSelfBuffsCtrl", "combat, no mouseover: Ctrl seal ring")
check(resolveKey(links, "CTRL-SPACE", world("combat", "harm")) == "PaladinSelfBuffsCtrl", "combat, enemy: Ctrl seal ring")
check(resolveKey(links, "CTRL-SPACE", world("combat", "help")) == "PaladinUnitMenuCtrl", "combat, friend: Ctrl unit menu")
check(resolveKey(rev, "CTRL-SPACE", world("", "help")) == "PaladinUnitMenuCtrl", "unit menu must win CTRL-SPACE by priority regardless of order")
check(resolveKey(rev, "CTRL-SPACE", world("", "harm")) == "PaladinSelfBuffsCtrl", "enemy mouseover must open the Ctrl self ring, not the unit menu")
do
  local opened, aip, released, after = pressHoldRelease(links, "CTRL-SPACE", world("", "help"), world("", nil))
  check(opened == "PaladinUnitMenuCtrl", "Ctrl-Space help: press must open the unit menu, got " .. tostring(opened))
  check(aip == "CTRL-SPACE", "Ctrl-Space help: OPie must capture AIP_Binding CTRL-SPACE, got " .. tostring(aip))
  check(after == "PaladinSelfBuffsCtrl", "Ctrl-Space help: mid-hold re-evaluation should hand Kindred's CTRL-SPACE to the self ring (sanity)")
  check(released == "use", "Ctrl-Space help: release must reach the open unit menu as its trigger, got " .. released)
end
do
  local opened, aip, released = pressHoldRelease(links, "CTRL-SPACE", world("", "harm"), world("", nil))
  check(opened == "PaladinSelfBuffsCtrl", "Ctrl-Space harm: press must open the self (seals) ring, got " .. tostring(opened))
  check(aip == "CTRL-SPACE", "Ctrl-Space harm: OPie must capture AIP_Binding CTRL-SPACE, got " .. tostring(aip))
  check(released == "use", "Ctrl-Space harm: release must reach the open self ring as its trigger, got " .. released)
end
local openedC, _, releasedC = pressHoldRelease(links, "CTRL-SPACE", world("", nil), world("", "harm"))
check(openedC == "PaladinSelfBuffsCtrl" and releasedC == "use", "no-unit Ctrl-Space opens the self ring and its release still works (" .. tostring(openedC) .. "/" .. releasedC .. ")")

-- Switch, not addition: nothing KeyKit owns CTRL-BUTTON3 any more.
check(resolveKey(links, "CTRL-BUTTON3", world("", "help")) == nil, "CTRL-BUTTON3 must have no KeyKit ring over a friend (1.28 switch)")
check(resolveKey(links, "CTRL-BUTTON3", world("", "harm")) == nil, "CTRL-BUTTON3 must have no KeyKit ring over an enemy (1.28 switch)")
check(resolveKey(links, "CTRL-BUTTON3", world("", nil)) == nil, "CTRL-BUTTON3 must have no KeyKit ring with no mouseover (1.28 switch)")
check(resolveKey(links, "CTRL-BUTTON3", world("combat", "help")) == nil, "CTRL-BUTTON3 must have no KeyKit ring in combat (1.28 switch)")
check(resolveKey(links, "SPACE", world("", nil)) == nil, "plain SPACE must not open a KeyKit ring (jump stays)")
check(resolveKey(links, "SHIFT-SPACE", world("", nil)) == nil, "SHIFT-SPACE must not open a KeyKit ring")
check(resolveKey(links, "ALT-SPACE", world("", nil)) == nil, "ALT-SPACE must not open a KeyKit ring")

---------------------------------------------------------------- session: in combat at load
session("PALADIN", true)
check(#blocked == 0, "login events in combat must not attempt secure attribute writes: " .. table.concat(blocked, ","))

---------------------------------------------------------------- session: other class
session("MAGE")
guard = guardOf()
local mlinks = softLinks("MAGE")
check(resolveKey(mlinks, "BUTTON4", world("", "harm")) == nil and resolveKey(mlinks, "BUTTON4", world("", nil)) == nil,
  "non-paladin BUTTON4 must have no KeyKit OPie ring (profile spell bind stays)")
check(resolveKey(mlinks, "CTRL-SPACE", world("", "help")) == nil and resolveKey(mlinks, "CTRL-SPACE", world("", nil)) == nil,
  "non-paladin CTRL-SPACE must have no KeyKit OPie ring (Ctrl bars stay with classes that use them)")
check(resolveKey(mlinks, "CTRL-BUTTON3", world("", "help")) == nil and resolveKey(mlinks, "CTRL-BUTTON3", world("", nil)) == nil,
  "non-paladin CTRL-BUTTON3 must still have no KeyKit OPie ring")
check(b3(guard, "", "harm") == "PING" and b3(guard, "shift", nil) == "KeyKitPingBlock", "MAGE BUTTON3 must match 1.14")

if failures > 0 then os.exit(1) end
print("harness: ok")
"""


PASS_HARNESS = r"""
local keykit_dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(cond, msg) if not cond then fail(msg) end end

local combat, frames, moved, combatCalls = false, {}, {}, {}
local function newFrame(name)
  local f = { _name = name, _events = {}, _script = {}, _attr = {} }
  function f:RegisterEvent(e) self._events[e] = true end
  function f:UnregisterEvent(e) self._events[e] = nil end
  function f:SetScript(s, fn) self._script[s] = fn end
  function f:Hide() end
  function f:SetAttribute(k, v) self._attr[k] = v end
  function f:GetAttribute(k) return self._attr[k] end
  return f
end
CreateFrame = function(_, name) local f = newFrame(name); frames[#frames + 1] = f; return f end
InCombatLockdown = function() return combat end
local playerClass = "PALADIN"
UnitClass = function() return playerClass, playerClass end
UnitLevel = function() return 60 end
C_Timer = { After = function(_, fn) fn() end }
local function fire(event, ...)
  for _, f in ipairs(frames) do
    if f._events[event] and f._script.OnEvent then f._script.OnEvent(f, event, ...) end
  end
end
local realHook = function(t, name, fn)
  if type(t) == "string" then t, name, fn = _G, t, name end
  local orig = assert(t[name], "hooksecurefunc: no " .. tostring(name))
  t[name] = function(...)
    local r = { orig(...) }
    fn(...)
    return unpack(r)
  end
end

-- ElvUI v16.01 UnitFrames click path (UnitFrames.lua 2254-2295), mocked.
local function unitFrame(name, opts)
  opts = opts or {}
  local f = newFrame(name)
  f.pass, f.passCalls, f.clicks = nil, 0, nil
  if not opts.noApi then
    function f:SetPassThroughButtons(...)
      if combat then combatCalls[#combatCalls + 1] = self._name; error("SetPassThroughButtons: #nocombat") end
      self.pass, self.passCalls = { ... }, self.passCalls + 1
    end
  end
  function f:RegisterForClicks(...) self.clicks = table.concat({ ... }, ",") end
  function f:SetPoint() moved[#moved + 1] = self._name end
  function f:ClearAllPoints() moved[#moved + 1] = self._name end
  f._clique = opts.clique
  return f
end
local function makeElvUI()
  local UF, clickFrames = {}, {}
  function UF:AllowRegisterClicks(frame) return not frame._clique end
  function UF:RegisterForClicks(frame) frame:RegisterForClicks("AnyUp") end
  function UF:UpdateRegisteredClicks() for frame in next, clickFrames do UF:HandleRegisterClicks(frame, true) end end
  function UF:HandleRegisterClicks(frame, skip)
    if UF:AllowRegisterClicks(frame) then UF:RegisterForClicks(frame, frame.db) end
    if not skip then clickFrames[frame] = true end
  end
  return UF
end

-- OPie 8.10.2: OR_Rings entries exist after OPie's PLAYER_LOGIN (defaults whose
-- limit matches) or once SetExternalRing ran; SetOption asserts the ring exists.
local defaults, OR_Rings, ringAtMouse, userAtMouse, globalWrites, prefCalls
local function makeOPie(withPref)
  defaults, OR_Rings, ringAtMouse, userAtMouse, globalWrites, prefCalls = {}, {}, {}, {}, 0, {}
  local api = { CustomRings = {
    AddDefaultRing = function(_, name, desc) defaults[name] = desc end,
    SetExternalRing = function(_, name, desc) assert(OR_Rings.__login, "SetExternalRing before login"); OR_Rings[name] = desc end,
  } }
  function api:SetOption() globalWrites = globalWrites + 1 end
  if withPref then
    function api:SetRingOpensAtMousePreference(name, pref)
      assert(type(name) == "string" and type(pref) == "boolean", "syntax")
      prefCalls[#prefCalls + 1] = name
      if combat then combatCalls[#combatCalls + 1] = "pref:" .. name end
      assert(OR_Rings[name], ("Ring %q is undefined."):format(name))
      if userAtMouse[name] == nil then ringAtMouse[name] = pref end
    end
  end
  return api
end
local function opieLogin()
  OR_Rings.__login = true
  for name, d in pairs(defaults) do
    if d.limit == nil or d.limit == playerClass then OR_Rings[name] = d end
  end
end

local function load(ns) assert(loadfile(keykit_dir .. "/Rings.lua"))("KeyKit", ns) end

-- opts: class, elvui ("before"|"after"|nil), pref (bool), loginCombat, noHook, user
local function session(opts)
  frames, moved, combatCalls, combat = {}, {}, {}, false
  playerClass = opts.class or "PALADIN"
  OPie = makeOPie(opts.pref ~= false)
  for k, v in pairs(opts.user or {}) do userAtMouse[k] = v end
  hooksecurefunc = (not opts.noHook) and realHook or nil
  local UF = opts.elvui and makeElvUI() or nil
  ElvUI = (opts.elvui == "before") and { { UnitFrames = UF } } or nil
  local ns = { PROFILES = {} }
  local ok, err = pcall(load, ns)
  check(ok, "Rings.lua load: " .. tostring(err))
  fire("ADDON_LOADED", "KeyKit")
  if opts.elvui == "after" then ElvUI = { { UnitFrames = UF } }; fire("ADDON_LOADED", "ElvUI") end
  -- PLAYER_LOGIN: ElvUI (AceAddon OnEnable) builds its frames, OPie unlocks, then KeyKit.
  combat = opts.loginCombat or false
  local uf = {}
  if UF then
    for _, n in ipairs({ "ElvUF_Player", "ElvUF_Target", "ElvUF_TargetTarget", "ElvUF_PartyGroup1UnitButton1" }) do
      uf[n] = unitFrame(n); UF:HandleRegisterClicks(uf[n])
    end
  end
  opieLogin()
  local lok, lerr = pcall(fire, "PLAYER_LOGIN")
  check(lok, "PLAYER_LOGIN: " .. tostring(lerr))
  return UF, uf
end
local function same(t, want) return t ~= nil and table.concat(t, ",") == want end
local KK = { "PaladinSelfBuffs", "PaladinUnitMenu", "PaladinSelfBuffsCtrl", "PaladinUnitMenuCtrl", "KeyKitJunk" }

---------------------------------------------------------------- paladin, ElvUI loaded first
local UF, uf = session({ class = "PALADIN", elvui = "before" })
for n, f in pairs(uf) do
  check(same(f.pass, "Button4,Button5"), n .. ": pass-through must be Button4,Button5, got " .. tostring(f.pass and table.concat(f.pass, ",")))
  check(f.passCalls == 1, n .. ": SetPassThroughButtons once (idempotent), got " .. f.passCalls)
  check(f.clicks == "AnyUp", n .. ": ElvUI's own click registration must stay, got " .. tostring(f.clicks))
end
for _, name in ipairs(KK) do
  check(ringAtMouse[name] == true, name .. " must open at the cursor (SetRingOpensAtMousePreference true)")
end
for name in pairs(ringAtMouse) do
  local mine = false
  for _, k in ipairs(KK) do if k == name then mine = true end end
  check(mine, "preference set on a non-KeyKit ring " .. name)
end
check(globalWrites == 0, "no global OPie SetOption, got " .. globalWrites)
-- later party frame, out of combat
local p2 = unitFrame("ElvUF_PartyGroup1UnitButton2"); UF:HandleRegisterClicks(p2)
check(same(p2.pass, "Button4,Button5"), "party frame made later must get pass-through")
-- ElvUI refresh walks every frame again: still one call each
UF:UpdateRegisteredClicks()
check(uf.ElvUF_Player.passCalls == 1 and p2.passCalls == 1, "a second ElvUI click refresh must not re-apply")
-- raid frame made in combat: queued, applied after combat
combat = true
local r1 = unitFrame("ElvUF_Raid1Group1UnitButton1"); UF:HandleRegisterClicks(r1)
fire("PLAYER_REGEN_DISABLED")
check(r1.pass == nil and #combatCalls == 0, "no SetPassThroughButtons in combat (" .. table.concat(combatCalls, ",") .. ")")
combat = false
fire("PLAYER_REGEN_ENABLED")
check(same(r1.pass, "Button4,Button5") and r1.passCalls == 1, "raid frame made in combat must get pass-through after combat")
-- Clique-owned frame and a client without the API
local cq = unitFrame("ElvUF_PartyGroup1UnitButton3", { clique = true }); UF:HandleRegisterClicks(cq)
check(cq.pass == nil, "a frame Clique owns must be left alone")
local old = unitFrame("ElvUF_PartyGroup1UnitButton4", { noApi = true })
check(pcall(UF.HandleRegisterClicks, UF, old), "no SetPassThroughButtons API must not error")
check(#moved == 0, "no unit frame may be moved: " .. table.concat(moved, ","))

---------------------------------------------------------------- Ryan's own /opie choice wins
session({ class = "PALADIN", elvui = "before", user = { PaladinUnitMenu = false } })
check(ringAtMouse.PaladinUnitMenu == nil, "a ring with its own RingAtMouse setting must keep it")

---------------------------------------------------------------- /reload in combat
UF, uf = session({ class = "PALADIN", elvui = "before", loginCombat = true })
check(#combatCalls == 0, "login in combat: no pass-through or preference calls (" .. table.concat(combatCalls, ",") .. ")")
check(uf.ElvUF_Player.pass == nil and ringAtMouse.PaladinSelfBuffs == nil, "login in combat must wait")
combat = false
fire("PLAYER_REGEN_ENABLED")
check(same(uf.ElvUF_Player.pass, "Button4,Button5") and same(uf.ElvUF_PartyGroup1UnitButton1.pass, "Button4,Button5"),
  "after combat every queued frame gets pass-through")
for _, name in ipairs(KK) do check(ringAtMouse[name] == true, "after combat " .. name .. " must open at the cursor") end

---------------------------------------------------------------- ElvUI loads after KeyKit
UF, uf = session({ class = "PALADIN", elvui = "after" })
check(same(uf.ElvUF_Target.pass, "Button4,Button5"), "ElvUI loading after KeyKit must still be hooked")

---------------------------------------------------------------- no ElvUI, old OPie, no hooksecurefunc
UF, uf = session({ class = "PALADIN", elvui = "before", pref = false, noHook = true })
check(#prefCalls == 0 and globalWrites == 0, "OPie without the method: nothing called")
check(uf.ElvUF_Player.pass == nil, "without hooksecurefunc nothing is hooked")
session({ class = "PALADIN", elvui = nil })
check(ringAtMouse.PaladinUnitMenu == true, "without ElvUI the rings still open at the cursor")

---------------------------------------------------------------- other class
UF, uf = session({ class = "MAGE", elvui = "before" })
check(ringAtMouse.KeyKitJunk == true, "MAGE junk drawer must open at the cursor")
check(ringAtMouse.PaladinUnitMenu == nil, "MAGE: no paladin ring exists, nothing set")
check(same(uf.ElvUF_Player.pass, "Button4,Button5"), "MAGE unit frames get pass-through too")

if failures > 0 then os.exit(1) end
print("pass harness: ok")
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def find_lua() -> str:
    for name in ("lua5.1", "luajit", "lua"):
        path = shutil.which(name)
        if path and subprocess.run([path, "-e", "assert(setfenv and loadstring)"], capture_output=True).returncode == 0:
            return path
    fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH; setfenv/loadstring needed")
    return ""


def assert_source() -> None:
    src = PING.read_text(encoding="utf-8")
    for word in ("ORL_RProxy", "mouseover", "kk-unit", "UNIT_MENU", "RegisterEvent", "ORLOpen"):
        if word in src:
            fail(f"PingGuard.lua must not contain {word!r} (1.18 unit state removed)")
    if PING_DRIVER not in src:
        fail("PingGuard.lua must keep the 1.14 modifier driver")
    rings = RINGS.read_text(encoding="utf-8")
    for word in ("ORLOpen", "OverrideRingBinding", "SetRingBinding", "SaveBindings", "SetOverrideBinding"):
        if word in rings:
            fail(f"Rings.lua must not contain {word!r}")
    keykit = KEYKIT.read_text(encoding="utf-8")
    if not re.search(r"local BIND_ALWAYS_DENY = \{[^}]*\bBUTTON3\s*=\s*true", keykit):
        fail("KeyKit.lua BIND_ALWAYS_DENY must keep BUTTON3")
    # 1.23: rings at the cursor, Mouse 4/5 through ElvUI unit frames.
    code = "\n".join(line.split("--", 1)[0] for line in rings.splitlines())
    if "SetRingOpensAtMousePreference" not in code:
        fail("Rings.lua must call OPie:SetRingOpensAtMousePreference per ring (1.23)")
    for name in ("PaladinSelfBuffs", "PaladinUnitMenu",
                 "PaladinSelfBuffsCtrl", "PaladinUnitMenuCtrl"):
        if not re.search(r"KK_RINGS = \{[^}]*\"" + name + r"\"", code):
            fail(f"KK_RINGS must list {name}")
    if re.search(r"KK_RINGS = \{[^}]*\"PaladinBlessings\"", code):
        fail("KK_RINGS must not list PaladinBlessings (removed from BUTTON5 in 1.29)")
    if re.search(r"KK_RINGS = \{[^}]*\"PaladinTargetRing\"", code):
        fail("KK_RINGS must not list PaladinTargetRing (the 1.13 combined ring stays gone)")
    if 'hotkey = "CTRL-SPACE"' not in rings:
        fail("PaladinSelfBuffsCtrl must bind CTRL-SPACE")
    if 'hotkey = "[@mouseover,exists,help] !CTRL-SPACE"' not in rings:
        fail("PaladinUnitMenuCtrl must bind [@mouseover,exists,help] !CTRL-SPACE")
    if 'hotkey = "CTRL-BUTTON3"' in rings or 'hotkey = "[@mouseover,exists,help] !CTRL-BUTTON3"' in rings:
        fail("no AddDefaultRing hotkey may still be CTRL-BUTTON3 (1.28 is a switch)")
    if 'hotkey = "BUTTON5"' in rings:
        fail("no AddDefaultRing hotkey may still be BUTTON5 (1.29 removes PaladinBlessings)")
    if "{{spell:1328548}}" not in rings:
        fail("Paladin unit menus must include Oath of Light as {{spell:1328548}}")
    if "KKUnitOath" not in rings or "KKUnitOathCtrl" not in rings:
        fail("Oath of Light slice tokens KKUnitOath and KKUnitOathCtrl must be present")
    if not re.search(r'RING_SPELLS = \{[^}]*"Oath of Light"', rings, re.S):
        fail('RING_SPELLS must list "Oath of Light"')
    if not re.search(r'SetPassThroughButtons, frame, "Button4", "Button5"\)', code):
        fail('Rings.lua must call SetPassThroughButtons("Button4", "Button5")')
    if re.search(r"SetPassThroughButtons[^\n]*(LeftButton|RightButton|MiddleButton)", code):
        fail("pass-through may only name Button4/Button5")
    if 'hooksecurefunc(UF, "HandleRegisterClicks"' not in code:
        fail("Rings.lua must hook ElvUI UF:HandleRegisterClicks")
    for word in ("RegisterForClicks(", "AnyUp", "AnyDown", ":SetOption(", "RingAtMouse\"", "SetPoint", "ClearAllPoints"):
        if word in code:
            fail(f"Rings.lua code must not contain {word!r} (1.23)")
    if "InCombatLockdown" not in code or "PLAYER_REGEN_ENABLED" not in code:
        fail("Rings.lua must defer to PLAYER_REGEN_ENABLED in combat")
    ping_sha = hashlib.sha256(PING.read_bytes()).hexdigest()
    if ping_sha != PING_SHA256:
        fail(f"PingGuard.lua changed (sha256 {ping_sha}); 1.23 keeps it as in 1.22")


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 30):
        fail('KeyKit.toc must have "## Version: 1.30" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-m4-context-ring.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-m4-context-ring.py")
    if "test-keykit-m3-context-ring" in sh:
        fail("keykit-check.sh must not reference the removed m3 test")


def assert_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-m4ring-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR), PING_DRIVER, UNIT_HOTKEY], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        fail("Lua harness failed (see FAIL lines above)")


def assert_pass_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-m4pass-") as tmp:
        harness = Path(tmp) / "pass.lua"
        harness.write_text(PASS_HARNESS, encoding="utf-8")
        proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR)], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        fail("Lua pass harness failed (see FAIL lines above)")


def main() -> int:
    errors = []
    for step in (assert_source, assert_harness, assert_pass_harness, assert_toc_and_check):
        try:
            step()
        except AssertionError as e:
            errors.append(f"{step.__name__}: {e}")
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("test-keykit-m4-context-ring: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
