#!/usr/bin/env python3
"""KeyKit 1.36: Cooldown Manager placement must stick, and BuffIcon is placed.

Fail-first on KeyKit 1.35 (a710be4):
  * Essential sits 24 px above the classbar top even when ClassBarMover is hidden
    (bottom = 336), Utility stacks 8 px above Essential, BuffIcon 8 px above Utility.
  * After each viewer:ApplySystemAnchor(), KeyKit re-applies those anchors.
  * PLAYER_SPECIALIZATION_CHANGED re-places.
  * Viewers that appear on ADDON_LOADED Blizzard_CooldownViewer are hooked and placed.
  * In combat nothing moves; PLAYER_REGEN_ENABLED flushes.
  * While Edit Mode is open, no re-place; OnHide re-places.
  * /kk cdm prints 4 lines, each with a point string and a rect.
Never moves ElvUI bars, movers, unit frames, or the player frame.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
SCALE = KEYKIT_DIR / "Scale.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"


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


def assert_source() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 36):
        fail('KeyKit.toc must have "## Version: 1.36" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "test-keykit-cdm-sticky.py" not in sh:
        fail("scripts/keykit-check.sh must run test-keykit-cdm-sticky.py")
    src = SCALE.read_text(encoding="utf-8")
    if "ApplySystemAnchor" not in src:
        fail("Scale.lua must hook viewer ApplySystemAnchor so placement sticks")
    if "PLAYER_SPECIALIZATION_CHANGED" not in src:
        fail("Scale.lua must listen for PLAYER_SPECIALIZATION_CHANGED")
    if "Blizzard_CooldownViewer" not in src:
        fail("Scale.lua must hook ADDON_LOADED for Blizzard_CooldownViewer")
    if "CDM_BLEED" not in src:
        fail("Scale.lua must define ns.CDM_BLEED (Utility/BuffIcon gap)")
    if "HandleCDMSlash" not in src and "cdm" not in src.lower():
        fail("Scale.lua must implement /kk cdm (ns.HandleCDMSlash or equivalent)")
    kk = KEYKIT.read_text(encoding="utf-8")
    if not re.search(r'cmd\s*==\s*"cdm"', kk):
        fail('KeyKit.lua /kk must dispatch "cdm"')
    # Never SetPoint ElvUI frames (CDM viewers are allowed via SetAnchor).
    if re.search(r"SetPoint[^\n]*(ElvUF_|ClassBarMover|PlayerPowerBarMover|ElvAB_)", src):
        fail("Scale.lua must not SetPoint any ElvUI bar, mover, unit frame, or classbar")


HARNESS = r"""
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local pendingTimers = {}
C_Timer = { After = function(_, fn) pendingTimers[#pendingTimers + 1] = fn end }
local function flush()
  local t = pendingTimers
  pendingTimers = {}
  for i = 1, #t do t[i]() end
  -- Hooks may queue another After(0) during a flush.
  if #pendingTimers > 0 then
    local t2 = pendingTimers
    pendingTimers = {}
    for i = 1, #t2 do t2[i]() end
  end
end

local combat = false
function InCombatLockdown() return combat end
function GetTime() return 100 end
function hooksecurefunc(obj, name, hook)
  if type(obj) == "string" then
    hook, name, obj = name, obj, _G
  end
  local orig = obj[name]
  obj[name] = function(...)
    if orig then orig(...) end
    hook(...)
  end
end

local printed = {}
function print(...)
  local n = select("#", ...)
  local p = {}
  for i = 1, n do p[i] = tostring(select(i, ...)) end
  printed[#printed + 1] = table.concat(p, " ")
end

local function frame(name, shown, bottom, top, w, h)
  local f = {
    _name = name, _shown = shown ~= false, _points = {}, _scripts = {},
    _bottom = bottom or 0, _top = top or (bottom or 0) + (h or 0),
    _w = w or 0, _h = h or 0, _left = 0,
  }
  function f:GetName() return self._name end
  function f:IsShown() return self._shown end
  function f:Show() self._shown = true end
  function f:Hide() self._shown = false end
  function f:GetBottom() return self._bottom end
  function f:GetTop() return self._top end
  function f:GetHeight() return self._h end
  function f:GetWidth() return self._w end
  function f:GetEffectiveScale() return 1 end
  function f:GetLeft() return self._left or 0 end
  function f:GetRight() return (self._left or 0) + (self._w or 0) end
  function f:ClearAllPoints() self._points = {} end
  function f:SetPoint(point, rel, relPoint, x, y)
    if type(rel) == "number" then
      x, y = rel, relPoint
      rel, relPoint = nil, nil
    end
    local relName = rel
    if type(rel) == "table" then relName = rel._name or rel end
    self._points[#self._points + 1] = { point, relName, relPoint, x, y }
  end
  function f:GetPoint(i)
    local p = self._points[i or 1]
    if not p then return end
    return p[1], p[2], p[3], p[4], p[5]
  end
  function f:SetScript(ev, fn) self._scripts[ev] = fn end
  function f:HookScript(ev, fn)
    local prev = self._scripts[ev]
    self._scripts[ev] = function(...)
      if prev then prev(...) end
      fn(...)
    end
  end
  function f:RegisterEvent() end
  function f:UnregisterEvent() end
  if name then _G[name] = f end
  return f
end

_G = _G or {}
ElvUIParent = frame("ElvUIParent", true, 0, 1081.7, 1923, 1081.7)
UIParent = ElvUIParent

local function uf(name, left, bottom, w, h, shown)
  local f = frame(name, shown ~= false, bottom, bottom + h, w, h)
  f._left = left
  return f
end
uf("ElvUF_Player", -252.5, 245, 231, 54)
uf("ElvUF_PlayerMover", -252.5, 245, 231, 54)
uf("ElvUF_Target", 21.5, 245, 231, 54)
uf("ElvUF_TargetMover", 21.5, 245, 231, 54)
uf("ElvUF_PlayerCastbarMover", -252.5, 230, 231, 8)
uf("ElvUF_TargetCastbarMover", 21.5, 226, 231, 8)
-- Hidden mover: 1.35 skips it, so Essential would land at 299+24=323.
-- 1.36 must still count it when the classbar is enabled: T=312, bottom=336.
local classBar = uf("ClassBarMover", -253, 302, 506, 10, false)
classBar._shown = false
local powerBar = uf("PlayerPowerBarMover", -100, 340, 200, 8, false)
powerBar._shown = false

local edit = frame("EditModeManagerFrame", false)
edit._shown = false
EditModeManagerFrame = edit

local E = {
  global = { general = { UIScale = 0.71, autoScale = false } },
  db = { unitframe = { units = { player = { classbar = { enable = true } } } } },
}
function E:UIScale() end
ElvUI = { E }

local watchers = {}
function CreateFrame(kind, name)
  local f = frame(name or ("anon" .. #watchers), true)
  function f:RegisterEvent(ev)
    self._events = self._events or {}
    self._events[ev] = true
  end
  watchers[#watchers + 1] = f
  return f
end

local ns = {}
local loader, err = loadfile(dir .. "/Scale.lua")
if not loader then fail("Scale.lua failed to load: " .. tostring(err)) os.exit(1) end
loader("KeyKit", ns)

local function fire(ev, ...)
  for _, f in ipairs(watchers) do
    if f._events and f._events[ev] and f._scripts and f._scripts.OnEvent then
      f._scripts.OnEvent(f, ev, ...)
    end
  end
end

local SAVED = {
  EssentialCooldownViewer = { 0, -445.1 },
  UtilityCooldownViewer = { 0, -548.2 },
  BuffIconCooldownViewer = { 0, -501.5 },
  BuffBarCooldownViewer = { 470.7, -106.8 },
}

local function makeViewer(name, w, h)
  local f = frame(name, true, 0, h, w, h)
  function f:ApplySystemAnchor()
    local s = SAVED[self._name]
    self:ClearAllPoints()
    self:SetPoint("CENTER", UIParent, "CENTER", s[1], s[2])
  end
  return f
end

-- Viewers do not exist at login (Blizzard_CooldownViewer not loaded yet).
KeyKitDB = {}
fire("ADDON_LOADED", "KeyKit")
fire("PLAYER_LOGIN")
fire("PLAYER_ENTERING_WORLD")
flush()
check(_G.EssentialCooldownViewer == nil, "precondition: no Essential viewer at login")

local essential = makeViewer("EssentialCooldownViewer", 50, 50)
local utility = makeViewer("UtilityCooldownViewer", 30, 30)
local buffIcon = makeViewer("BuffIconCooldownViewer", 40, 40)
local buffBar = makeViewer("BuffBarCooldownViewer", 220, 30)
-- Start at the saved Edit Mode positions (what Blizzard applies first).
essential:ApplySystemAnchor()
utility:ApplySystemAnchor()
buffIcon:ApplySystemAnchor()
buffBar:ApplySystemAnchor()

fire("ADDON_LOADED", "Blizzard_CooldownViewer")
flush()

local function last(f) return f._points[#f._points] end
local function pt(p)
  if not p then return "nil" end
  return tostring(p[1]) .. " " .. tostring(p[2]) .. " " .. tostring(p[3]) .. " " .. tostring(p[4]) .. " " .. tostring(p[5])
end

local ep = last(essential)
check(ep and ep[1] == "BOTTOM" and (ep[2] == "ElvUIParent" or ep[2] == "UIParent")
      and ep[3] == "BOTTOM" and ep[4] == 0 and ep[5] == 336,
      "Essential must be BOTTOM ElvUIParent BOTTOM 0 336 (hidden ClassBar top 312 + 24), got " .. pt(ep))
local up = last(utility)
check(up and up[1] == "BOTTOM" and up[2] == "EssentialCooldownViewer" and up[3] == "TOP"
      and (up[4] == 0 or up[4] == nil) and up[5] == 8,
      "Utility must be BOTTOM Essential TOP 0 8, got " .. pt(up))
local ip = last(buffIcon)
check(ip and ip[1] == "BOTTOM" and ip[2] == "UtilityCooldownViewer" and ip[3] == "TOP"
      and (ip[4] == 0 or ip[4] == nil) and ip[5] == 8,
      "BuffIcon must be BOTTOM Utility TOP 0 8, got " .. pt(ip))

-- ApplySystemAnchor simulates spec change / UpdateSystems; placement must return.
essential:ApplySystemAnchor()
utility:ApplySystemAnchor()
buffIcon:ApplySystemAnchor()
buffBar:ApplySystemAnchor()
-- Immediately after Blizzard's call, before the debounce, points may be CENTER.
flush()
ep, up, ip = last(essential), last(utility), last(buffIcon)
check(ep and ep[1] == "BOTTOM" and ep[5] == 336,
      "after ApplySystemAnchor, Essential must be back at BOTTOM 0 336, got " .. pt(ep))
check(up and up[1] == "BOTTOM" and up[2] == "EssentialCooldownViewer" and up[5] == 8,
      "after ApplySystemAnchor, Utility must be back at BOTTOM Essential TOP 0 8, got " .. pt(up))
check(ip and ip[1] == "BOTTOM" and ip[2] == "UtilityCooldownViewer" and ip[5] == 8,
      "after ApplySystemAnchor, BuffIcon must be back at BOTTOM Utility TOP 0 8, got " .. pt(ip))

-- PLAYER_SPECIALIZATION_CHANGED after a reset.
essential:ApplySystemAnchor()
utility:ApplySystemAnchor()
buffIcon:ApplySystemAnchor()
-- Do not flush yet: fire the event (1.36 queues a re-place).
fire("PLAYER_SPECIALIZATION_CHANGED")
flush()
ep = last(essential)
check(ep and ep[1] == "BOTTOM" and ep[5] == 336,
      "after PLAYER_SPECIALIZATION_CHANGED, Essential must be BOTTOM 0 336, got " .. pt(ep))

-- Combat: nothing moves; flush on PLAYER_REGEN_ENABLED.
combat = true
essential:ClearAllPoints()
utility:ClearAllPoints()
buffIcon:ClearAllPoints()
if ns.PlaceCooldownManager then ns.PlaceCooldownManager() end
flush()
check(#essential._points == 0, "must not SetPoint CDM frames in combat")
combat = false
fire("PLAYER_REGEN_ENABLED")
flush()
ep = last(essential)
check(ep and ep[1] == "BOTTOM" and ep[5] == 336,
      "must place CDM after PLAYER_REGEN_ENABLED, got " .. pt(ep))

-- Edit Mode open: no re-place; OnHide re-places.
edit._shown = true
essential:ApplySystemAnchor()
flush()
ep = last(essential)
check(ep and ep[1] == "CENTER",
      "while Edit Mode is open, ApplySystemAnchor must not be overwritten, got " .. pt(ep))
edit._shown = false
if edit._scripts.OnHide then
  edit._scripts.OnHide(edit)
else
  fail("EditModeManagerFrame OnHide hook is missing")
end
flush()
ep = last(essential)
check(ep and ep[1] == "BOTTOM" and ep[5] == 336,
      "Edit Mode OnHide must re-place Essential at BOTTOM 0 336, got " .. pt(ep))

-- ElvUI frames must not have been moved.
check(classBar._points[1] == nil, "ClassBarMover must not be SetPoint'd")
check(_G.ElvUF_Player._points[1] == nil, "ElvUF_Player must not be SetPoint'd")
check(_G.ElvUF_Target._points[1] == nil, "ElvUF_Target must not be SetPoint'd")

-- /kk cdm: 4 lines, each with a point string and a rect.
printed = {}
if ns.HandleCDMSlash then
  ns.HandleCDMSlash("")
else
  fail("ns.HandleCDMSlash is missing (/kk cdm)")
end
local cdmLines = {}
for _, line in ipairs(printed) do
  if line:find("EssentialCooldownViewer", 1, true)
     or line:find("UtilityCooldownViewer", 1, true)
     or line:find("BuffIconCooldownViewer", 1, true)
     or line:find("BuffBarCooldownViewer", 1, true) then
    cdmLines[#cdmLines + 1] = line
  end
end
check(#cdmLines == 4, "/kk cdm must print 4 viewer lines, got " .. tostring(#cdmLines) .. " from: " .. table.concat(printed, " | "))
for _, line in ipairs(cdmLines) do
  local hasPoint = line:find("BOTTOM", 1, true) or line:find("CENTER", 1, true)
     or line:find("LEFT", 1, true) or line:find("RIGHT", 1, true) or line:find("TOP", 1, true)
  local hasRect = line:find("rect", 1, true) or line:find("x[", 1, true) or line:find("y[", 1, true)
     or line:find("%[", 1, true)
  check(hasPoint, "/kk cdm line must contain a point string: " .. line)
  check(hasRect, "/kk cdm line must contain a rect: " .. line)
end

if failures > 0 then os.exit(1) end
io.stdout:write("harness: ok\n")
"""


def assert_harness() -> None:
    lua = lua51()
    if not lua:
        fail("need lua5.1, luajit, or lua 5.1 on PATH for the box test")
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(HARNESS)
        path = fh.name
    proc = subprocess.run([lua, path, str(KEYKIT_DIR)], capture_output=True, text=True)
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    if proc.returncode != 0:
        fail("cdm-sticky harness failed")


def main() -> int:
    errors = 0
    for step in (assert_source, assert_harness):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-cdm-sticky: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-cdm-sticky: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
