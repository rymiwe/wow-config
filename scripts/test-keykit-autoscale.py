#!/usr/bin/env python3
"""Fail-first: KeyKit 1.31 UI scale from screen height + Cooldown Manager placement.

On login (and DISPLAY_SIZE_CHANGED / UI_SCALE_CHANGED) KeyKit sets ElvUI's
UIScale from the physical screen height, out of combat, and places
Blizzard's Essential (and Utility, if present) Cooldown Manager just
above the ElvUI unit frames and classbar (fallback: the bar rows) with a 24 px gutter. /kk scale off|on is the
off switch (on by default). Buff viewers, the player frame, and bar
coordinates are not moved.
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
SCALE = KEYKIT_DIR / "Scale.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"
YAML = ROOT / "profiles" / "source" / "forever-keymaps.yaml"

HARNESS = r"""
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

local pendingTimers = {}
C_Timer = { After = function(s, fn) pendingTimers[#pendingTimers + 1] = fn end }
local function flush()
  local t = pendingTimers
  pendingTimers = {}
  for i = 1, #t do t[i]() end
end

local combat = false
function InCombatLockdown() return combat end

local physicalW, physicalH = 1920, 1080
function GetPhysicalScreenSize() return physicalW, physicalH end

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
    _w = w or 0, _h = h or 0,
  }
  function f:GetName() return self._name end
  function f:IsShown() return self._shown end
  function f:Show() self._shown = true end
  function f:Hide() self._shown = false end
  function f:GetBottom() return self._bottom end
  function f:GetTop() return self._top end
  function f:GetHeight() return self._h end
  function f:GetWidth() return self._w end
  function f:IsProtected() return false end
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
    self._hooked = self._hooked or {}
    self._hooked[ev] = true
  end
  function f:RegisterEvent() end
  function f:UnregisterEvent() end
  _G[name] = f
  return f
end

_G = _G or {}
ElvUIParent = frame("ElvUIParent", true, 0, 5400, 9600, 5400)
UIParent = ElvUIParent
-- 3-block Paladin: upper y 139 h 75 -> top 214; lower y 52.
for _, n in ipairs({"ElvAB_1", "ElvAB_2", "ElvAB_4"}) do
  frame(n, true, 139, 214, 231, 75)
end
for _, n in ipairs({"ElvAB_3", "ElvAB_5", "ElvAB_8"}) do
  frame(n, true, 52, 127, 231, 75)
end
frame("ElvAB_9", false, 139, 214, 231, 75)
frame("ElvAB_10", false, 52, 127, 231, 75)
frame("ElvAB_6", true, 4, 40, 465, 36)
-- Repo ElvUI profile (Default) unit-frame geometry, UI units.
local function uf(name, left, bottom, w, h, point)
  local f = frame(name, true, bottom, bottom + h, w, h)
  f._left = left
  f._points = { point }
  return f
end
local playerUF = uf("ElvUF_Player", -252.5, 245, 231, 54, { "BOTTOM", "UIParent", "BOTTOM", -137, 245 })
local playerMv = uf("ElvUF_PlayerMover", -252.5, 245, 231, 54, { "BOTTOM", "UIParent", "BOTTOM", -137, 245 })
local targetUF = uf("ElvUF_Target", 21.5, 245, 231, 54, { "BOTTOM", "UIParent", "BOTTOM", 137, 245 })
local targetMv = uf("ElvUF_TargetMover", 21.5, 245, 231, 54, { "BOTTOM", "UIParent", "BOTTOM", 137, 245 })
local playerCB = uf("ElvUF_PlayerCastbarMover", -252.5, 230, 231, 8, { "BOTTOM", "UIParent", "BOTTOM", -137, 230 })
local targetCB = uf("ElvUF_TargetCastbarMover", 21.5, 226, 231, 8, { "BOTTOM", "UIParent", "BOTTOM", 137, 226 })
local focusUF = uf("ElvUF_FocusMover", 2002.23, 369, 130, 42, { "BOTTOMRIGHT", "ElvUIParent", "BOTTOMRIGHT", -572, 369 })
local focusCB = uf("ElvUF_FocusCastbarMover", 2002.23, 357, 130, 8, { "BOTTOMRIGHT", "ElvUIParent", "BOTTOMRIGHT", -572, 357 })
local classBar = uf("ClassBarMover", -253, 302, 506, 10, { "BOTTOM", "ElvUIParent", "BOTTOM", 0, 302 })
-- Hidden / not detached: present but not shown, so it must not set the CDM y.
local powerBar = uf("PlayerPowerBarMover", -100, 340, 200, 8, { "BOTTOM", "ElvUIParent", "BOTTOM", 0, 340 })
powerBar._shown = false

local essential = frame("EssentialCooldownViewer", true, 100, 148, 400, 48)
local utility = frame("UtilityCooldownViewer", true, 160, 208, 400, 48)
local buffIcon = frame("BuffIconCooldownViewer", true, 400, 448, 200, 48)
local buffBar = frame("BuffBarCooldownViewer", true, 500, 548, 220, 56)
buffIcon._points = { { "TOP", "UIParent", "TOP", 200, -80 } }
buffBar._points = { { "TOP", "UIParent", "TOP", 200, -20 } }

local edit = frame("EditModeManagerFrame", false)
EditModeManagerFrame = edit

local evScale, evPixel, setScaleCalls = 0, 0, 0
local function setScale(self, s)
  setScaleCalls = setScaleCalls + 1
  self._scale = s
end
ElvUIParent.SetScale = setScale
UIParent.SetScale = setScale

local E = {
  global = { general = { UIScale = 0.4, autoScale = true } },
}
function E:UIScale()
  evScale = evScale + 1
  if InCombatLockdown() then return end
  if UIParent.SetScale then UIParent:SetScale(self.global.general.UIScale) end
end
function E:PixelScaleChanged()
  evPixel = evPixel + 1
  self:UIScale()
end
ElvUI = { E }

CreateFrame = function(kind, name)
  return frame(name or kind, true)
end

local frames = {}
-- overwrite CreateFrame so the addon can register events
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

check(type(ns.TargetScale) == "function", "ns.TargetScale must exist")
check(type(ns.SCALE) == "table", "ns.SCALE table must exist")
check(ns.SCALE.high == 0.4 and ns.SCALE.mid == 0.71, "SCALE defaults must be 0.4 (4K) and 0.71 (1080p)")
check(ns.CDM_GUTTER == 24, "CDM gutter must be 24")

-- Scale math
local cases = {
  { 2160, 0.4 }, { 2000, 0.4 }, { 3840, 0.4 },
  { 1080, 0.71 }, { 1000, 0.71 }, { 1299, 0.71 },
  { 1300, 0.59 },  -- 768/1300=0.5907 -> 0.59 (not mid: mid is h < 1300)
  { 1999, 0.4 },   -- 768/1999=0.384 -> clamp 0.4
  { 1440, 0.53 },  -- 768/1440=0.5333 -> 0.53
  { 900, 0.85 },   -- 768/900=0.8533 -> 0.85
  { 768, 1.0 },
  { 720, 1.0 },    -- 768/720=1.066 -> clamp 1.0
}
for _, c in ipairs(cases) do
  local got = ns.TargetScale(c[1])
  check(got == c[2], "TargetScale(" .. c[1] .. ") want " .. tostring(c[2]) .. ", got " .. tostring(got))
end

-- Default on; login at 1080p should set 0.71, print once, disable autoScale.
KeyKitDB = {}
-- Fire ADDON_LOADED / PLAYER_LOGIN on watchers
local function fire(ev, ...)
  for _, f in ipairs(watchers) do
    if f._events and f._events[ev] and f._scripts and f._scripts.OnEvent then
      f._scripts.OnEvent(f, ev, ...)
    end
  end
end
fire("ADDON_LOADED", "KeyKit")
check(KeyKitDB.autoScale == true or KeyKitDB.autoScale == nil,
  "autoScale defaults on (true or unset-until-apply)")
fire("PLAYER_LOGIN")
flush()
check(E.global.general.UIScale == 0.71, "1080p login must set ElvUI UIScale to 0.71, got " .. tostring(E.global.general.UIScale))
check(E.global.general.autoScale == false, "must set ElvUI autoScale = false so ElvUI does not fight")
check(evScale > 0 or evPixel > 0, "must apply through ElvUI's UIScale or PixelScaleChanged")
local function joined()
  return table.concat(printed, "\n")
end
check(joined():find("1080p", 1, true) and joined():find("0.71", 1, true),
  "must print one line mentioning 1080p and 0.71, got " .. joined())
local nprint = #printed
-- Already correct: no more prints, no extra apply required
fire("UI_SCALE_CHANGED")
flush()
check(#printed == nprint, "must print nothing when the scale is already right, got " .. joined())

-- 4K
physicalW, physicalH = 3840, 2160
printed = {}
E.global.general.UIScale = 0.71
fire("DISPLAY_SIZE_CHANGED")
flush()
check(E.global.general.UIScale == 0.4, "4K must set UIScale 0.4, got " .. tostring(E.global.general.UIScale))
check(joined():find("4K", 1, true) and joined():find("0.4", 1, true),
  "must print a 4K / 0.4 line, got " .. joined())

-- Combat deferral
physicalW, physicalH = 1920, 1080
E.global.general.UIScale = 0.4
printed = {}
combat = true
fire("DISPLAY_SIZE_CHANGED")
flush()
check(E.global.general.UIScale == 0.4, "must not apply UIScale in combat")
check(#printed == 0, "must not print a change while still in combat")
combat = false
fire("PLAYER_REGEN_ENABLED")
flush()
check(E.global.general.UIScale == 0.71, "must apply the deferred scale after combat, got " .. tostring(E.global.general.UIScale))

-- Off switch
check(type(ns.HandleScaleSlash) == "function", "ns.HandleScaleSlash must exist for /kk scale")
ns.HandleScaleSlash("off")
check(KeyKitDB.autoScale == false, "/kk scale off must save autoScale false")
E.global.general.UIScale = 0.4
printed = {}
fire("DISPLAY_SIZE_CHANGED")
flush()
check(E.global.general.UIScale == 0.4, "scale off must leave ElvUI UIScale alone")
check(#printed == 0, "scale off must not print a scale change")
ns.HandleScaleSlash("on")
flush()
check(KeyKitDB.autoScale == true, "/kk scale on must save autoScale true")
check(E.global.general.UIScale == 0.71, "/kk scale on must apply the target scale, got " .. tostring(E.global.general.UIScale))

-- Cooldown Manager placement: above the highest unit-frame top (ClassBar 312) + 24 = 336.
-- Re-place after the last scale apply
if ns.PlaceCooldownManager then ns.PlaceCooldownManager() end
check(type(ns.PlaceCooldownManager) == "function", "ns.PlaceCooldownManager must exist")
local ep = essential._points[#essential._points]
check(ep and ep[1] == "BOTTOM" and ep[3] == "BOTTOM" and ep[4] == 0 and ep[5] == 336,
  "Essential must be BOTTOM, ElvUIParent, BOTTOM, 0, 336 (ClassBar top 312 + 24), got "
  .. tostring(ep and (ep[1] .. "," .. tostring(ep[2]) .. "," .. tostring(ep[3]) .. "," .. tostring(ep[4]) .. "," .. tostring(ep[5]))))
check(ep[2] == "ElvUIParent" or ep[2] == "UIParent",
  "Essential must be anchored to ElvUIParent/UIParent, not a pixel-only parent, got " .. tostring(ep and ep[2]))
local up = utility._points[#utility._points]
check(up and up[1] == "BOTTOM" and up[2] == "EssentialCooldownViewer" and up[3] == "TOP",
  "Utility must stack BOTTOM-to-TOP on Essential, got " .. tostring(up and (up[1] .. "," .. tostring(up[2]) .. "," .. tostring(up[3]))))
-- 1.36: BuffIcon always stacks on Utility; buff-bar stays just right of Target.
local ip = buffIcon._points[#buffIcon._points]
check(ip and ip[1] == "BOTTOM" and ip[2] == "UtilityCooldownViewer" and ip[3] == "TOP" and ip[5] == 8,
  "BuffIcon must be BOTTOM, Utility, TOP, 8, got " .. tostring(ip and table.concat({tostring(ip[1]), tostring(ip[2]), tostring(ip[3]), tostring(ip[4]), tostring(ip[5])}, ",")))
local bp = buffBar._points[#buffBar._points]
check(bp and not (bp[1] == "TOP" and bp[5] == -20), "BuffBarCooldownViewer must be moved off the Focus frame")
check(bp and ((bp[1] == "LEFT" and bp[2] == "ElvUF_Target" and bp[3] == "RIGHT" and bp[4] == 24)
           or (bp[1] == "LEFT" and bp[2] == "ElvUF_TargetMover" and bp[3] == "RIGHT" and bp[4] == 24)),
  "BuffBar must be LEFT, Target, RIGHT, 24 (just right of the Target frame), got "
  .. tostring(bp and (bp[1] .. "," .. tostring(bp[2]) .. "," .. tostring(bp[3]) .. "," .. tostring(bp[4]))))
local function unchanged(f, y, label)
  check(f._points[1] and f._points[1][5] == y, label .. " must not be moved, y now " .. tostring(f._points[1] and f._points[1][5]))
end
unchanged(playerMv, 245, "player frame mover")
unchanged(playerUF, 245, "ElvUF_Player")
unchanged(targetUF, 245, "ElvUF_Target")
unchanged(targetMv, 245, "target frame mover")
unchanged(playerCB, 230, "player castbar mover")
unchanged(targetCB, 226, "target castbar mover")
unchanged(focusUF, 369, "focus frame mover")
unchanged(focusCB, 357, "focus castbar mover")
unchanged(classBar, 302, "ClassBarMover")

-- Combat: do not SetPoint
combat = true
essential._points = {}
ns.PlaceCooldownManager()
check(#essential._points == 0, "must not SetPoint Cooldown Manager frames in combat")
combat = false
fire("PLAYER_REGEN_ENABLED")
flush()
check(#essential._points > 0, "must place Cooldown Manager after combat ends")

-- Re-apply when Edit Mode closes
essential._points = {}
if edit._scripts.OnHide then
  edit._scripts.OnHide(edit)
else
  -- addon should HookScript OnHide; if it listens for the event instead:
  fire("EDIT_MODE_LAYOUTS_UPDATED")
  flush()
end
check(#essential._points > 0, "must re-place Cooldown Manager when Edit Mode closes or layouts update")

-- Missing frames are skipped (no error)
_G.EssentialCooldownViewer = nil
_G.UtilityCooldownViewer = nil
ns.PlaceCooldownManager()  -- must not throw

if failures > 0 then os.exit(1) end
io.stdout:write("harness: ok\n")
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def find_lua() -> str:
    for name in ("lua5.1", "luajit", "lua"):
        path = shutil.which(name)
        if path and subprocess.run(
            [path, "-e", "assert(setfenv and loadstring)"], capture_output=True
        ).returncode == 0:
            return path
    fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
    return ""


def assert_source() -> None:
    if not SCALE.exists():
        fail("Scale.lua is missing (KeyKit 1.31 UI scale + Cooldown Manager placement)")
    src = SCALE.read_text(encoding="utf-8")
    if "GetPhysicalScreenSize" not in src:
        fail("Scale.lua must read GetPhysicalScreenSize()")
    if "InCombatLockdown" not in src or "PLAYER_REGEN_ENABLED" not in src:
        fail("Scale.lua must defer in combat to PLAYER_REGEN_ENABLED")
    if "EssentialCooldownViewer" not in src or "UtilityCooldownViewer" not in src:
        fail("Scale.lua must place EssentialCooldownViewer and UtilityCooldownViewer")
    if "BuffIconCooldownViewer" in src.split("Place")[0] and False:
        pass
    # Do not SetPoint the buff viewers or unit frames.
    if re.search(r'SetPoint[^\n]*Buff(Icon|Bar)CooldownViewer', src):
        fail("Scale.lua must not SetPoint the buff cooldown viewers")
    if re.search(r"SetPoint[^\n]*(ElvUF_|ClassBarMover|PlayerPowerBarMover)", src):
        fail("Scale.lua must not SetPoint any ElvUI unit frame, mover, classbar, or power bar")
    if "ElvUF_Player" not in src or "ElvUF_Target" not in src:
        fail("Scale.lua must read ElvUF_Player and ElvUF_Target tops when placing the CDM stack")
    if "BuffBarCooldownViewer" not in src:
        fail("Scale.lua must move BuffBarCooldownViewer off the Focus frame")
    if "EDIT_MODE_LAYOUTS_UPDATED" not in src and "EditModeManagerFrame" not in src:
        fail("Scale.lua must re-apply placement when Edit Mode closes")
    keykit = KEYKIT.read_text(encoding="utf-8")
    if not re.search(r'scale', keykit, re.I) or "HandleScaleSlash" not in keykit:
        fail("KeyKit.lua /kk must dispatch 'scale' to HandleScaleSlash")
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 32):
        fail('KeyKit.toc must have "## Version: 1.32" or later')
    if "Scale.lua" not in toc:
        fail("KeyKit.toc must load Scale.lua")
    check_sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-autoscale.py" not in check_sh:
        fail("keykit-check.sh does not run test-keykit-autoscale.py")
    if "Scale.lua" not in check_sh:
        fail("keykit-check.sh luacheck must include Scale.lua")
    # YAML is not part of this feature.
    yaml = YAML.read_text(encoding="utf-8")
    # Compare is done in the fix commit; here we only assert the test file
    # does not require a YAML edit. Nothing to change.


def assert_yaml_untouched_expectation() -> None:
    # Documented constraint: this feature does not edit forever-keymaps.yaml.
    # The test does not rewrite it; presence check only.
    if not YAML.exists():
        fail("forever-keymaps.yaml missing")


def assert_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-scale-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run(
            [lua, str(harness), str(KEYKIT_DIR)], capture_output=True, text=True
        )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr or proc.stdout or "")
        fail("Lua harness failed (see FAIL lines above)")
    if "harness: ok" not in (proc.stdout or ""):
        sys.stderr.write(proc.stdout or "")
        fail("Lua harness did not print harness: ok")


def main() -> int:
    errors = []
    for step in (assert_source, assert_yaml_untouched_expectation, assert_harness):
        try:
            step()
        except AssertionError as e:
            errors.append(f"{step.__name__}: {e}")
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("test-keykit-autoscale: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
