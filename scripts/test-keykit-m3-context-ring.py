#!/usr/bin/env python3
"""Fail-first: KeyKit 1.18 M3 mouseover context ring (Design C) for Paladin.

Plain BUTTON3 over a help or harm unit opens the Paladin "Unit menu" OPie ring;
anywhere else it stays Blizzard's ping. The ping guard's secure state driver
gains a "unit" state after the modifier states; in it, bare BUTTON3 is
priority-override-click-bound to OPie's own ring click proxy (ORL_RProxy<id>,
virtual button r<id>), and in "none" the override is cleared so the saved
TOGGLEPINGLISTENER bind takes over again. Modifier states still bind the no-op
KeyKitPingBlock (1.14 behavior), so Ctrl-M3 / Shift-M3 rings are unchanged.

This runs PingGuard.lua and Rings.lua under a mocked WoW API (needs a lua
interpreter): it evaluates the driver string for each modifier / mouseover
case, runs the _onstate-mod snippet in an empty environment (restricted-style:
no globals), checks that the proxy is only stored out of combat and only for
paladins, and checks the ring contents. It also checks the source and wiring.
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

DRIVER = (
    "[mod:ctrl] ctrl; [mod:shift] shift; [mod:alt] alt; [mod:meta] meta; "
    "[@mouseover,exists,harm][@mouseover,exists,help] unit; none"
)
UNIT_CLAUSE = "[@mouseover,exists,harm][@mouseover,exists,help]"

FORBIDDEN = (
    "C_Ping", "TogglePingListener", "SetCVar", "pingMode", "C_Timer", "SaveBindings",
    "SetOverrideBinding", "ClearOverrideBindings", "hooksecurefunc", "HookScript",
    "OnUpdate", "ORLOpen", "OverrideRingBinding", "SetRingBinding",
)

HARNESS = r"""
local keykit_dir = arg[1]
local failures = 0
local function fail(msg)
  failures = failures + 1
  io.stderr:write("FAIL: " .. msg .. "\n")
end
local function check(cond, msg) if not cond then fail(msg) end end

local DRIVER_EXPECT = arg[2]

---------------------------------------------------------------- driver evaluator
-- Subset of the macro conditional grammar used by the driver and slice shows.
local function evalGroup(group, world)
  local unit = nil
  local ok = true
  for cond in group:gmatch("[^,]+") do
    cond = cond:gsub("^%s+", ""):gsub("%s+$", "")
    if cond:sub(1, 1) == "@" then
      unit = cond:sub(2)
    elseif cond:match("^mod:") then
      ok = ok and world.mods[cond:sub(5)] == true
    elseif cond == "exists" or cond == "harm" or cond == "help" or cond == "noharm" or cond == "nohelp" then
      local u = unit or "target"
      local kind = world.units[u]
      if cond == "exists" then ok = ok and kind ~= nil
      elseif cond == "harm" then ok = ok and kind == "harm"
      elseif cond == "help" then ok = ok and kind == "help"
      elseif cond == "noharm" then ok = ok and kind ~= "harm"
      elseif cond == "nohelp" then ok = ok and kind ~= "help" end
    else
      error("evaluator: unknown condition " .. cond)
    end
  end
  return ok
end
local function evalDriver(str, world)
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
    for _, g in ipairs(groups) do
      if evalGroup(g, world) then hit = true end
    end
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
local combat = false
local frames = {}
local drivers = {}
local blocked = {}
local function newFrame(ftype, name, parent, template)
  local f = { _type = ftype, _name = name, _template = template or "", _attr = {}, _events = {}, _script = {} }
  function f:Hide() end
  function f:RegisterForClicks(...) self._clicks = { ... } end
  function f:SetAttribute(k, v)
    if combat and self._template:find("Secure") then
      blocked[#blocked + 1] = k
      return
    end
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
CreateFrame = newFrame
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

-- OPie mock: AddDefaultRing captures descriptions.
local rings, ringOrder = {}, {}
OPie = { CustomRings = { AddDefaultRing = function(_, name, desc)
  assert(rings[name] == nil, "duplicate ring " .. name)
  rings[name] = desc
  ringOrder[#ringOrder + 1] = name
end } }

local function opieProxy(id, label)
  local name = "ORL_RProxy" .. id
  _G[name] = { _name = name }
  _G["BINDING_NAME_CLICK " .. name .. ":r" .. id] = "OPie ring: " .. label
end
local function clearProxies()
  for k in pairs(_G) do
    if type(k) == "string" and (k:match("^ORL_RProxy%d+$") or k:match("^BINDING_NAME_CLICK ORL_RProxy")) then _G[k] = nil end
  end
end

local function load(file, ns)
  local chunk = assert(loadfile(keykit_dir .. "/" .. file))
  chunk("KeyKit", ns)
end

---------------------------------------------------------------- snippet runner
local function guardOf()
  for _, f in ipairs(frames) do if f._name == "KeyKitPingGuard" then return f end end
end
local function runState(guard, bindings, newstate)
  local body = guard:GetAttribute("_onstate-mod")
  local fn = assert(loadstring("local self, stateid, newstate = ...\n" .. body))
  setfenv(fn, {}) -- restricted-style: no globals reachable from the snippet
  local handle = {}
  function handle:GetAttribute(k) return guard._attr[k] end
  function handle:SetBindingClick(pri, key, target, button)
    check(pri == true, "SetBindingClick priority must be true")
    check(key == "BUTTON3", "snippet must only bind BUTTON3, got " .. tostring(key))
    bindings[key] = { target = target, button = button }
  end
  function handle:ClearBindings() for k in pairs(bindings) do bindings[k] = nil end end
  local ok, err = pcall(fn, handle, "mod", newstate)
  check(ok, "snippet error for state " .. tostring(newstate) .. ": " .. tostring(err))
end
local function b3(bindings)
  local b = bindings.BUTTON3
  if not b then return "PING" end
  return b.target .. (b.button and (":" .. b.button) or "")
end

---------------------------------------------------------------- session 1: paladin
local ns = { PROFILES = {} }
load("Rings.lua", ns)
fire("ADDON_LOADED", "KeyKit")
load("PingGuard.lua", ns)

local guard = guardOf()
check(guard ~= nil, "KeyKitPingGuard frame missing")
check(guard and guard._template:find("SecureHandlerStateTemplate"), "guard must use SecureHandlerStateTemplate")
check(#drivers == 1, "expected exactly one RegisterStateDriver call, got " .. #drivers)
local drv = drivers[1] and drivers[1].driver or ""
check(drv == DRIVER_EXPECT, "driver string mismatch: " .. drv)
check(drivers[1] and drivers[1].frame == guard and drivers[1].state == "mod", "driver must be on the guard, state 'mod'")

-- Ring contents.
local menuName = ns.UNIT_MENU_NAME
check(type(menuName) == "string" and menuName ~= "", "Rings.lua must set ns.UNIT_MENU_NAME")
local menu = rings.PaladinUnitMenu
check(menu ~= nil, "PaladinUnitMenu ring not registered")
local pings = rings.PaladinUnitPings
check(pings ~= nil, "PaladinUnitPings ring not registered")
check(rings.PaladinTargetRing and rings.PaladinTargetRing.hotkey == "CTRL-BUTTON3", "Ctrl-M3 PaladinTargetRing must stay on CTRL-BUTTON3")
check(rings.PaladinSelfBuffs and rings.PaladinSelfBuffs.hotkey == "BUTTON4", "M4 ring must stay on BUTTON4")
check(rings.PaladinBlessings and rings.PaladinBlessings.hotkey == "BUTTON5", "M5 ring must stay on BUTTON5")
if menu and pings then
  check(menu.name == menuName, "PaladinUnitMenu name must equal ns.UNIT_MENU_NAME")
  check(menu.hotkey == nil, "PaladinUnitMenu must not carry a soft hotkey (OPie strips BUTTON3; KeyKit driver binds it)")
  check(pings.hotkey == nil, "PaladinUnitPings must have no hotkey")
  check(menu.limit == "PALADIN" and pings.limit == "PALADIN", "unit menu rings must be limit=PALADIN")
  check(menu.onOpen == 1, "PaladinUnitMenu must have onOpen = 1 (focus snapshot)")
  check(menu[1] and menu[1].id == "/focus [@mouseover]", "first (on-open) slice must be /focus [@mouseover]")
  local seals, blessings, jump = 0, 0, 0
  for i = 2, #menu do
    local s = menu[i]
    local id = s.id or ""
    check(not (id:find("/cast") and id:find("/ping")), "slice " .. i .. " fuses /cast and /ping")
    if s[1] == "ring" then
      jump = jump + 1
      check(s[2] == "PaladinUnitPings" and s.rotationMode == "jump", "ping slice must be a jump slice into PaladinUnitPings")
      check(s.show == nil, "Pings jump slice must show in both views")
    elseif id:match("^/cast %[@focus,help,nodead%]%[@player%] {{spell:%d+}}$") then
      blessings = blessings + 1
      check(s.show == "[@mouseover,help]", "blessing slice " .. i .. " must show on [@mouseover,help]")
    elseif id:match("^/cast {{spell:[%d/]+}}$") then
      seals = seals + 1
      check(s.show == "[@mouseover,harm]", "seal slice " .. i .. " must show on [@mouseover,harm]")
    else
      fail("unexpected slice " .. i .. ": " .. tostring(id))
    end
  end
  check(seals == 7, "expected 7 seal slices, got " .. seals)
  check(blessings == 6, "expected 6 blessing slices, got " .. blessings)
  check(jump == 1, "expected 1 Pings jump slice, got " .. jump)
  for _, view in ipairs({ { "harm", 8 }, { "help", 7 } }) do
    local w = world("", view[1])
    local n = 0
    for i = 2, #menu do
      local s = menu[i]
      if s.show == nil or evalDriver(s.show .. " 1; 0", w) == "1" then n = n + 1 end
    end
    check(n == view[2], view[1] .. " view shows " .. n .. " slices, expected " .. view[2])
    check(n <= 8, view[1] .. " view over 8 slices")
  end
  local want = { ["/ping [@focus] 1"] = true, ["/ping [@focus] 2"] = true, ["/ping [@focus] 3"] = true, ["/ping [@focus] 4"] = true }
  check(#pings == 4, "PaladinUnitPings must have 4 slices (attack, warning, on my way, assist)")
  for i = 1, #pings do
    check(want[pings[i].id or ""], "ping slice " .. i .. " must be /ping [@focus] N only, got " .. tostring(pings[i].id))
    want[pings[i].id or ""] = nil
  end
end

-- Not wired yet (no OPie proxy exists): unit hover must stay ping.
local bindings = {}
runState(guard, bindings, evalDriver(drv, world("", "harm")))
check(b3(bindings) == "PING", "before the proxy is wired, hover must leave BUTTON3 on ping, got " .. b3(bindings))

-- Combat at login: nothing may be set on the secure header.
combat = true
opieProxy(3, "Seals, blessings or auras")
opieProxy(7, menuName or "?")
fire("PLAYER_LOGIN")
check(guard._attr["kk-unit-proxy"] == nil, "proxy attribute must not be set in combat")
check(#blocked == 0, "SetAttribute was attempted in combat: " .. table.concat(blocked, ","))
combat = false
fire("PLAYER_REGEN_ENABLED")
check(guard._attr["kk-unit-proxy"] == "ORL_RProxy7", "after combat, proxy must be ORL_RProxy7, got " .. tostring(guard._attr["kk-unit-proxy"]))
check(guard._attr["kk-unit-vkey"] == "r7", "virtual button must be r7, got " .. tostring(guard._attr["kk-unit-vkey"]))

-- State table: {mods, mouseover, expected BUTTON3}.
local cases = {
  { "", "harm", "ORL_RProxy7:r7" },
  { "", "help", "ORL_RProxy7:r7" },
  { "", "neutral", "PING" },
  { "", nil, "PING" },
  { "ctrl", nil, "KeyKitPingBlock" },
  { "ctrl", "harm", "KeyKitPingBlock" },
  { "ctrl", "help", "KeyKitPingBlock" },
  { "shift", "harm", "KeyKitPingBlock" },
  { "shift", nil, "KeyKitPingBlock" },
  { "alt", "help", "KeyKitPingBlock" },
  { "meta", "harm", "KeyKitPingBlock" },
  { "ctrl shift", "help", "KeyKitPingBlock" },
}
for _, c in ipairs(cases) do
  local st = evalDriver(drv, world(c[1], c[2]))
  local bs = {}
  runState(guard, bs, st)
  check(b3(bs) == c[3], ("mods=%q mouseover=%s -> state %s, BUTTON3=%s, expected %s"):format(c[1], tostring(c[2]), tostring(st), b3(bs), c[3]))
end
-- Transitions on one binding set: hover -> off -> modifier -> hover -> off.
local seq = { { "", "harm", "ORL_RProxy7:r7" }, { "", nil, "PING" }, { "ctrl", "harm", "KeyKitPingBlock" },
              { "", "help", "ORL_RProxy7:r7" }, { "", "neutral", "PING" } }
local live = {}
for i, c in ipairs(seq) do
  runState(guard, live, evalDriver(drv, world(c[1], c[2])))
  check(b3(live) == c[3], "transition step " .. i .. ": BUTTON3=" .. b3(live) .. ", expected " .. c[3])
end
-- Wiring unregisters once done (no further attribute writes after the proxy is stored).
local still = 0
for _, f in ipairs(frames) do
  if f._events.PLAYER_REGEN_ENABLED or f._events.UPDATE_BINDINGS or f._events.PLAYER_LOGIN then still = still + 1 end
end
check(still == 0, "wiring frame must unregister its events once the proxy is stored")

---------------------------------------------------------------- session 2: proxy appears late
frames, drivers, blocked, rings, ringOrder = {}, {}, {}, {}, {}
clearProxies()
_G.KeyKitPingGuard, _G.KeyKitPingBlock = nil, nil
ns = { PROFILES = {} }
load("Rings.lua", ns)
fire("ADDON_LOADED", "KeyKit")
load("PingGuard.lua", ns)
guard = guardOf()
fire("PLAYER_LOGIN")
check(guard._attr["kk-unit-proxy"] == nil, "no proxy yet: attribute must stay unset")
opieProxy(12, ns.UNIT_MENU_NAME or "?")
fire("UPDATE_BINDINGS")
check(guard._attr["kk-unit-proxy"] == "ORL_RProxy12", "late proxy must be wired on UPDATE_BINDINGS")

---------------------------------------------------------------- session 3: ambiguous label fails closed
frames, drivers, blocked, rings, ringOrder = {}, {}, {}, {}, {}
clearProxies()
ns = { PROFILES = {} }
load("Rings.lua", ns)
fire("ADDON_LOADED", "KeyKit")
load("PingGuard.lua", ns)
guard = guardOf()
opieProxy(4, ns.UNIT_MENU_NAME or "?")
opieProxy(9, ns.UNIT_MENU_NAME or "?")
fire("PLAYER_LOGIN")
check(guard._attr["kk-unit-proxy"] == nil, "two rings with the unit-menu label must fail closed (no bind)")
bindings = {}
runState(guard, bindings, evalDriver(drivers[1].driver, world("", "harm")))
check(b3(bindings) == "PING", "ambiguous: hover must stay ping")

---------------------------------------------------------------- session 4: other class keeps current M3
frames, drivers, blocked, rings, ringOrder = {}, {}, {}, {}, {}
clearProxies()
playerClass = "MAGE"
ns = { PROFILES = {} }
load("Rings.lua", ns)
fire("ADDON_LOADED", "KeyKit")
load("PingGuard.lua", ns)
guard = guardOf()
opieProxy(5, ns.UNIT_MENU_NAME or "?")
fire("PLAYER_LOGIN")
fire("PLAYER_ENTERING_WORLD")
check(guard._attr["kk-unit-proxy"] == nil, "non-paladin must never wire the unit menu")
for _, c in ipairs({ { "", "harm", "PING" }, { "", "help", "PING" }, { "", nil, "PING" },
                     { "shift", "harm", "KeyKitPingBlock" }, { "ctrl", nil, "KeyKitPingBlock" } }) do
  local bs = {}
  runState(guard, bs, evalDriver(drivers[1].driver, world(c[1], c[2])))
  check(b3(bs) == c[3], ("MAGE mods=%q mouseover=%s: BUTTON3=%s, expected %s"):format(c[1], tostring(c[2]), b3(bs), c[3]))
end

if failures > 0 then os.exit(1) end
print("harness: ok")
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def find_lua() -> str:
    for name in ("lua5.1", "luajit", "lua"):
        path = shutil.which(name)
        if path:
            probe = subprocess.run([path, "-e", "assert(setfenv and loadstring)"], capture_output=True)
            if probe.returncode == 0:
                return path
    fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH; setfenv/loadstring needed")
    return ""


def assert_source() -> None:
    if not PING.is_file():
        fail("PingGuard.lua missing")
    src = PING.read_text(encoding="utf-8")
    if DRIVER not in src:
        fail(f"PingGuard.lua must register the driver {DRIVER!r}")
    if UNIT_CLAUSE not in src or src.index("[mod:meta] meta") > src.index(UNIT_CLAUSE):
        fail("modifier states must come before the mouseover unit state")
    onstate = re.search(r'SetAttribute\s*\(\s*["\']_onstate-mod["\']\s*,\s*\[\[(.*?)\]\]\s*\)', src, re.S)
    if not onstate:
        fail('missing SetAttribute("_onstate-mod", [[...]])')
    snippet = onstate.group(1)
    calls = set(re.findall(r"self:(\w+)\(", snippet))
    if not calls <= {"ClearBindings", "SetBindingClick", "GetAttribute"}:
        fail(f"snippet may only use self:ClearBindings/SetBindingClick/GetAttribute, uses {sorted(calls)}")
    if 'self:SetBindingClick(true, "BUTTON3", "KeyKitPingBlock")' not in snippet:
        fail("modifier states must still bind KeyKitPingBlock")
    for word in FORBIDDEN:
        if word in src:
            fail(f"PingGuard.lua must not contain {word!r}")
    rings = RINGS.read_text(encoding="utf-8")
    for word in ("ORLOpen", "OverrideRingBinding", "SetRingBinding", "SaveBindings"):
        if word in rings:
            fail(f"Rings.lua must not contain {word!r}")
    if re.search(r'hotkey\s*=\s*["\'](\[[^"\']*\]\s*)?BUTTON3["\']', rings):
        fail("Rings.lua must not give any ring a bare BUTTON3 soft hotkey")
    keykit = KEYKIT.read_text(encoding="utf-8")
    if not re.search(r"local BIND_ALWAYS_DENY = \{[^}]*\bBUTTON3\s*=\s*true", keykit):
        fail("KeyKit.lua BIND_ALWAYS_DENY must keep BUTTON3 (saved ping bind untouched)")


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 18):
        fail('KeyKit.toc must have "## Version: 1.18" or later')
    order = [ln.strip() for ln in toc.splitlines() if ln.strip().endswith(".lua")]
    if "Rings.lua" not in order or "PingGuard.lua" not in order or order.index("Rings.lua") > order.index("PingGuard.lua"):
        fail("KeyKit.toc must load Rings.lua before PingGuard.lua")
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-m3-context-ring.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-m3-context-ring.py")


def assert_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-m3ring-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR), DRIVER], capture_output=True, text=True)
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
    print("test-keykit-m3-context-ring: ok")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
