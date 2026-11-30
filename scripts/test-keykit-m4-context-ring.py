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

The harness runs Rings.lua and PingGuard.lua under a mocked WoW/OPie API and
models the OPie 8.10.2 binding rules this relies on (Kindred BindingLink_Move
priority stacking, OR_SyncRingBinding soft-binding priority -2600 plus 1000 per
"!", ORL_OpenRing/ORL_UpdateInteractionBindings latch, ORL_OnClick release
routing). The model is not OPie itself; in-game checks stay in the proof.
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
PING = KEYKIT_DIR / "PingGuard.lua"
RINGS = KEYKIT_DIR / "Rings.lua"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

PING_DRIVER = "[mod:ctrl] ctrl; [mod:shift] shift; [mod:alt] alt; [mod:meta] meta; none"
UNIT_HOTKEY = "[@mouseover,exists,harm][@mouseover,exists,help] !BUTTON4"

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
local menu, pings, self4 = rings.PaladinUnitMenu, rings.PaladinUnitPings, rings.PaladinSelfBuffs
check(menu ~= nil and pings ~= nil and self4 ~= nil, "PaladinUnitMenu, PaladinUnitPings and PaladinSelfBuffs must be registered")
check(rings.PaladinTargetRing and rings.PaladinTargetRing.hotkey == "CTRL-BUTTON3", "Ctrl-M3 ring must stay on CTRL-BUTTON3")
check(rings.PaladinBlessings and rings.PaladinBlessings.hotkey == "BUTTON5", "M5 ring must stay on BUTTON5")
for name, d in pairs(rings) do
  if type(d.hotkey) == "string" then
    check(not d.hotkey:match("^%s*!*%s*BUTTON3%s*$") and not d.hotkey:match("%]%s*!*%s*BUTTON3"), name .. " must not claim bare BUTTON3")
  end
end
if menu and pings and self4 then
  check(menu.hotkey == UNIT_HOTKEY, "PaladinUnitMenu hotkey must be " .. UNIT_HOTKEY .. ", got " .. tostring(menu.hotkey))
  check(self4.hotkey == "BUTTON4", "PaladinSelfBuffs must stay plain BUTTON4")
  check(pings.hotkey == nil, "PaladinUnitPings must have no hotkey")
  check(menu.limit == "PALADIN" and pings.limit == "PALADIN", "unit menu rings must be limit=PALADIN")
  check(menu.onOpen == 1 and menu[1] and menu[1].id == "/focus [@mouseover]", "on-open slice must be /focus [@mouseover]")
  local seals, bls, jump = 0, 0, 0
  for i = 2, #menu do
    local s, id = menu[i], menu[i].id or ""
    check(not (id:find("/cast") and id:find("/ping")), "slice " .. i .. " fuses /cast and /ping")
    if s[1] == "ring" then
      jump = jump + 1
      check(s[2] == "PaladinUnitPings" and s.rotationMode == "jump" and s.show == nil, "Pings must be an always-shown jump slice")
    elseif id:match("^/cast %[@focus,help,nodead%]%[@player%] {{spell:%d+}}$") then
      bls = bls + 1
      check(s.show == "[@mouseover,help]", "blessing slice " .. i .. " must show on [@mouseover,help]")
    elseif id:match("^/cast {{spell:[%d/]+}}$") then
      seals = seals + 1
      check(s.show == "[@mouseover,harm]", "seal slice " .. i .. " must show on [@mouseover,harm]")
    else fail("unexpected slice " .. i .. ": " .. id) end
  end
  check(seals == 7 and bls == 6 and jump == 1, ("expected 7 seals/6 blessings/1 Pings, got %d/%d/%d"):format(seals, bls, jump))
  check(#pings == 4, "PaladinUnitPings must have 4 slices")
  local want = { ["/ping [@focus] 1"] = 1, ["/ping [@focus] 2"] = 1, ["/ping [@focus] 3"] = 1, ["/ping [@focus] 4"] = 1 }
  for i = 1, #pings do check(want[pings[i].id or ""], "ping slice " .. i .. " must be /ping [@focus] N") ; want[pings[i].id or ""] = nil end
end

-- M4 driver states.
local links = softLinks("PALADIN")
for _, c in ipairs({ { "harm", "PaladinUnitMenu" }, { "help", "PaladinUnitMenu" }, { "neutral", "PaladinSelfBuffs" }, { nil, "PaladinSelfBuffs" } }) do
  local got = resolveKey(links, "BUTTON4", world("", c[1]))
  check(got == c[2], "BUTTON4 with mouseover=" .. tostring(c[1]) .. " -> " .. tostring(got) .. ", expected " .. c[2])
end
-- Registration order must not matter (unit menu outranks by priority, not by recency).
local rev = {}
for i = #links, 1, -1 do rev[#rev + 1] = links[i] end
check(resolveKey(rev, "BUTTON4", world("", "harm")) == "PaladinUnitMenu", "unit menu must win BUTTON4 by priority regardless of order")
check(resolveKey(links, "BUTTON3", world("", "harm")) == nil, "no OPie ring may own bare BUTTON3")

-- Latch: press over a unit, mid-hold the mouseover is gone (focus change / overlay), release.
for _, kind in ipairs({ "harm", "help" }) do
  local opened, aip, released, after = pressHoldRelease(links, "BUTTON4", world("", kind), world("", nil))
  check(opened == "PaladinUnitMenu", kind .. ": press must open the unit menu, got " .. tostring(opened))
  check(aip == "BUTTON4", kind .. ": OPie must capture AIP_Binding BUTTON4 (real binding), got " .. tostring(aip))
  check(after == "PaladinSelfBuffs", kind .. ": mid-hold re-evaluation should hand Kindred's BUTTON4 to the self ring (sanity)")
  check(released == "use", kind .. ": release must reach the open unit menu as its trigger, got " .. released)
end
local opened, _, released = pressHoldRelease(links, "BUTTON4", world("", nil), world("", "harm"))
check(opened == "PaladinSelfBuffs" and released == "use", "no-unit M4 opens the self ring and its release still works (" .. tostring(opened) .. "/" .. released .. ")")

---------------------------------------------------------------- session: in combat at load
session("PALADIN", true)
check(#blocked == 0, "login events in combat must not attempt secure attribute writes: " .. table.concat(blocked, ","))

---------------------------------------------------------------- session: other class
session("MAGE")
guard = guardOf()
local mlinks = softLinks("MAGE")
check(resolveKey(mlinks, "BUTTON4", world("", "harm")) == nil and resolveKey(mlinks, "BUTTON4", world("", nil)) == nil,
  "non-paladin BUTTON4 must have no KeyKit OPie ring (profile spell bind stays)")
check(b3(guard, "", "harm") == "PING" and b3(guard, "shift", nil) == "KeyKitPingBlock", "MAGE BUTTON3 must match 1.14")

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


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 19):
        fail('KeyKit.toc must have "## Version: 1.19" or later')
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


def main() -> int:
    errors = []
    for step in (assert_source, assert_harness, assert_toc_and_check):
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
