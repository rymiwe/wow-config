#!/usr/bin/env python3
"""KeyKit 1.29: Paladin Mouse 5 is a Purify/Cleanse mouseover macro, not an OPie ring."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
TOC = KEYKIT / "KeyKit.toc"
RINGS = KEYKIT / "Rings.lua"
KK_LUA = KEYKIT / "KeyKit.lua"
GEN = ROOT / "scripts" / "gen-keykit-profiles.py"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"
YAML = ROOT / "profiles" / "source" / "forever-keymaps.yaml"
PROFILES = KEYKIT / "Profiles.lua"

PURIFY_BODY = "/cast [@mouseover,help,nodead][@player] Purify"
CLEANSE_BODY = "/cast [@mouseover,help,nodead][@player] Cleanse"


def fail(msg: str) -> None:
    raise AssertionError(msg)


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 29):
        fail('KeyKit.toc must have "## Version: 1.29" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-m5-purify.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-m5-purify.py")


def assert_rings() -> None:
    rings = RINGS.read_text(encoding="utf-8")
    if re.search(r'AddDefaultRing\(\s*"PaladinBlessings"', rings):
        fail("Rings.lua must not register PaladinBlessings (removed from BUTTON5 in 1.29)")
    if 'hotkey = "BUTTON5"' in rings:
        fail("Rings.lua must not claim BUTTON5 as an OPie hotkey")
    if re.search(r'KK_RINGS = \{[^}]*"PaladinBlessings"', rings):
        fail("KK_RINGS must not list PaladinBlessings")
    # Unchanged rings still present.
    for name, hk in (
        ("PaladinSelfBuffs", 'hotkey = "BUTTON4"'),
        ("PaladinUnitMenu", "BUTTON4"),
        ("PaladinSelfBuffsCtrl", 'hotkey = "CTRL-SPACE"'),
        ("PaladinUnitMenuCtrl", "CTRL-SPACE"),
    ):
        if f'AddDefaultRing("{name}"' not in rings:
            fail(f"Rings.lua must keep {name}")
        if hk not in rings:
            fail(f"{name} hotkey must still mention {hk}")


def assert_keykit_macro() -> None:
    src = KK_LUA.read_text(encoding="utf-8")
    if PURIFY_BODY not in src:
        fail(f"KeyKit.lua must contain the Purify macro body {PURIFY_BODY!r}")
    if CLEANSE_BODY not in src:
        fail(f"KeyKit.lua must contain the Cleanse macro body {CLEANSE_BODY!r}")
    if "KK_M5Purify" not in src or "KK_M5Cleanse" not in src:
        fail("KeyKit.lua must create KK_M5Purify and KK_M5Cleanse macros")
    if not re.search(r'SetOne\(\s*"BUTTON5"\s*,\s*"macro"', src):
        fail('KeyKit.lua must SetOne("BUTTON5", "macro", ...) for Paladins')
    # 1.38: Mouse 5 follows whether this character knows Cleanse (4987),
    # not whether the selected profile lists Cleanse on a later level row.
    if "IsSpellKnown(CLEANSE_SPELL_ID)" not in src and "IsSpellKnown(4987)" not in src:
        fail("PaladinM5Spell must check IsSpellKnown(4987)")
    if "IsPlayerSpell(CLEANSE_SPELL_ID)" not in src and "IsPlayerSpell(4987)" not in src:
        fail("PaladinM5Spell must check IsPlayerSpell(4987)")
    if re.search(r'b\.value == "Cleanse"|b\.label == "Cleanse"', src):
        fail("Paladin M5 must not choose Cleanse from a profile bind")
    # Login itself never binds Mouse 5. Since 1.42 auto-apply can, but only
    # through ApplyProfile from its own event dispatcher, after the login delay.
    login = re.search(
        r'if event == "PLAYER_LOGIN" then\n(.*?)\n\s*end',
        src,
        re.S,
    )
    if login and re.search(r"BindPaladinM5|KK_M5Purify|BUTTON5", login.group(1)):
        fail("PLAYER_LOGIN must not bind BUTTON5 (Apply/Undo only)")
    tmpl = re.search(r"local BIND_TEMPLATE_DENY = \{([^}]*)\}", src, re.S)
    if not tmpl or "BUTTON5" not in tmpl.group(1):
        fail("BIND_TEMPLATE_DENY must keep BUTTON5")
    # ApplyProfile (the Apply button and auto-apply) must invoke the Paladin M5
    # bind (SaveKey so Undo can restore).
    apply = re.search(r"local function ApplyProfile\(p, opts\)(.*?)\nend\n", src, re.S)
    if not apply or "BindPaladinM5" not in apply.group(1):
        fail("ApplyProfile() must call BindPaladinM5 for the Paladin M5 macro")


def assert_preview_and_yaml() -> None:
    gen = GEN.read_text(encoding="utf-8")
    if 'action": "Blessings (OPie)"' in gen or "Blessings (OPie)" in gen:
        fail("gen-keykit-profiles.py must not inject Blessings (OPie) on Mouse 5")
    if "Purify (mouseover)" not in gen or "Cleanse (mouseover)" not in gen:
        fail("look_only_binds must inject Purify (mouseover) / Cleanse (mouseover) on Paladin M5")
    yaml = YAML.read_text(encoding="utf-8")
    # Paladin YAML must still have no Mouse 5 / BUTTON5 key (no YAML change).
    in_paladin = False
    for line in yaml.splitlines():
        if re.match(r"^[a-z].*:", line):
            in_paladin = line.startswith("paladin:")
        if in_paladin and re.search(r'Mouse 5|BUTTON5|MOUSE5', line, re.I):
            fail(f"forever-keymaps.yaml must not gain a Paladin Mouse 5 bind: {line.strip()}")
    profiles = PROFILES.read_text(encoding="utf-8")
    if 'label = "Blessings (OPie)"' in profiles:
        fail('Profiles.lua must not still label Paladin BUTTON5 as "Blessings (OPie)"')
    if 'label = "Purify (mouseover)"' not in profiles:
        fail('Profiles.lua must preview Paladin BUTTON5 as "Purify (mouseover)" on pre-Cleanse steps')
    if 'label = "Cleanse (mouseover)"' not in profiles:
        fail('Profiles.lua must preview Paladin BUTTON5 as "Cleanse (mouseover)" once Cleanse is on a key')
    # Parentheses keep the preview look-only (Apply must not SetBindingSpell).
    for label in ("Purify (mouseover)", "Cleanse (mouseover)"):
        # A kind= spell/macro on the same table as this look-only label would be wrong.
        if re.search(
            r'key = "BUTTON5"[^}]*label = "%s"[^}]*kind =' % re.escape(label),
            profiles,
        ):
            fail(f"Paladin BUTTON5 {label!r} must stay look-only (no kind=); the macro is bound in Apply")



HARNESS = r"""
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
  function f:Enable() end
  function f:Disable() end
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
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
local function FlushTimers()
  local t = timers
  timers = {}
  for _, fn in ipairs(t) do fn() end
end
function InCombatLockdown() return false end
function UnitClass() return "Paladin", "PALADIN" end
function UnitName() return "Wesso" end
function GetRealmName() return "Back" end
function UnitLevel() return 40 end
SlashCmdList = {}
MAX_ACCOUNT_MACROS, MAX_CHARACTER_MACROS = 120, 18

local bindings = {}
function GetCurrentBindingSet() return 2 end
function GetBindingAction(k) return bindings[k] or "" end
function GetBindingKey() return end
local bindMacroFail = false
function SetBinding(k, cmd) bindings[k] = cmd or "" return true end
function SetBindingSpell(k, v) bindings[k] = "SPELL " .. v return true end
function SetBindingItem() return true end
function SetBindingClick() return true end
function SetBindingMacro(k, v)
  if bindMacroFail then return false end
  bindings[k] = "MACRO " .. v
  return true
end
local saveFail = false
function SaveBindings()
  if saveFail then return false end
  return true
end

local actions, cursor = {}, nil
function GetActionInfo(s) local a = actions[s] if a then return a.kind, a.id end end
function ClearCursor() cursor = nil end
function GetCursorInfo() return cursor and cursor.kind end
local function swap(s) actions[s], cursor = cursor, actions[s] end
PickupAction = swap
PlaceAction = swap

local macros = {}
function GetMacroIndexByName(n) for i, m in pairs(macros) do if m.name == n then return i end end return 0 end
function GetMacroInfo(i) local m = macros[i] return m and m.name, m and m.icon, m and m.body end
function GetNumMacros()
  local acc = 0
  for _, m in pairs(macros) do if not m.perChar then acc = acc + 1 end end
  return acc, 0
end
function CreateMacro(n, icon, body, perChar)
  local i = 1 while macros[i] do i = i + 1 end
  macros[i] = { name = n, icon = icon, body = body or "", perChar = perChar and true or false }
  return i
end
function EditMacro() end
function PickupMacro(i) cursor = { kind = "macro", id = i } end

-- Level 40 Wesso: Purify 1152 known, Cleanse 4987 unknown.
local knownIds = { [1152] = true }
function IsSpellKnown(id) return knownIds[id] == true end
function IsPlayerSpell(id) return knownIds[id] == true end
C_Spell = {
  GetSpellInfo = function() return nil end,
  PickupSpell = function() end,
}
C_Item = { PickupItem = function() end }
C_SpellBook = nil
OPie = { CustomRings = { AddDefaultRing = function() end, SetExternalRing = function() return true end } }

local movers = {}
local E = {
  db = { actionbar = { barPet = {}, stanceBar = {} }, movers = movers },
  P = { actionbar = { bar1 = { paging = {} } } },
  CreatedMovers = {},
}
for i = 1, 15 do
  E.db.actionbar["bar" .. i] = { enabled = true, paging = {}, buttons = 12 }
  E.CreatedMovers["ElvAB_" .. i] = true
end
function E:SetMoverPoints() end
local AB = { handledBars = {} }
function AB:UpdateButtonSettings() end
function AB:PositionAndSizeBarPet() end
function E:GetModule() return AB end
ElvUI = { E }

KeyKitDB = { placeholders = false, clearBars = false }
KeyKitCharDB = { direct = {}, barsPlaced = {} }

local ns = {}
for _, f in ipairs({ "Core.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "Rings.lua", "KeyKit.lua" }) do
  local chunk, err = loadfile(dir .. "/" .. f)
  if not chunk then fail(f .. " failed to load: " .. tostring(err)) else chunk("KeyKit", ns) end
end

local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end
fire("ADDON_LOADED", "KeyKit")
fire("PLAYER_LOGIN")
FlushTimers()

local function openKK()
  local f = _G.KeyKitFrame
  if not f or not f._shown then
    SlashCmdList.KEYKIT("")
    f = _G.KeyKitFrame
  end
  if f and f._scripts.OnShow then f._scripts.OnShow(f) end
  return f
end

local function findProfile(id)
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.id == id then return p end
  end
end

local function applyId(id)
  local f = openKK()
  check(f and f._shown, "/kk did not open the frame")
  local want = findProfile(id)
  check(want ~= nil, "missing profile " .. id)
  local picked
  for _, fr in ipairs(frames) do
    if rawget(fr, "profile") and fr.profile.id == id and fr._scripts.OnClick then
      picked = fr
    end
  end
  if not picked then fail("no list button for " .. id) return end
  picked._scripts.OnClick(picked)
  if f.apply and f.apply._scripts.OnClick then f.apply._scripts.OnClick(f.apply) end
  FlushTimers()
end

-- Profile level 42 lists Cleanse on C, but Cleanse is not known.
local p42 = findProfile("forever-paladin-holy-optimal-42")
check(p42 ~= nil, "forever-paladin-holy-optimal-42 missing")
local profileHasCleanse = false
if p42 then
  for _, b in ipairs(p42.binds or {}) do
    if b.value == "Cleanse" or b.label == "Cleanse" then profileHasCleanse = true end
  end
end
check(profileHasCleanse, "level-42 Holy Optimal profile must list Cleanse (the old trigger)")

check(GetMacroIndexByName("KK_M5Purify") == 0, "KK_M5Purify should start missing")
check(GetMacroIndexByName("KK_M5Cleanse") == 0, "KK_M5Cleanse should start missing")

applyId("forever-paladin-holy-optimal-42")

check(GetMacroIndexByName("KK_M5Purify") > 0, "Apply must recreate missing KK_M5Purify")
check(GetMacroIndexByName("KK_M5Cleanse") > 0, "Apply must recreate missing KK_M5Cleanse")
check(bindings["BUTTON5"] == "MACRO KK_M5Purify",
  "level 40, Cleanse unknown: BUTTON5 must be MACRO KK_M5Purify, got " .. tostring(bindings["BUTTON5"]))

-- Known Cleanse still selects the Cleanse macro.
knownIds[4987] = true
bindings["BUTTON5"] = nil
applyId("forever-paladin-holy-optimal-42")
check(bindings["BUTTON5"] == "MACRO KK_M5Cleanse",
  "Cleanse known: BUTTON5 must be MACRO KK_M5Cleanse, got " .. tostring(bindings["BUTTON5"]))

-- Binding failure is reported in chat.
knownIds[4987] = nil
bindMacroFail = true
chat = {}
applyId("forever-paladin-holy-optimal-42")
local sawBindFail = false
for _, m in ipairs(chat) do
  if tostring(m):find("could not bind Mouse 5", 1, true) then sawBindFail = true end
end
check(sawBindFail, "failed SetBindingMacro must print in chat")

bindMacroFail = false
saveFail = true
chat = {}
applyId("forever-paladin-holy-optimal-42")
local sawSaveFail = false
for _, m in ipairs(chat) do
  if tostring(m):find("SaveBindings failed", 1, true) then sawSaveFail = true end
end
check(sawSaveFail, "failed SaveBindings must print in chat")

if failures > 0 then
  io.stderr:write("m5 runtime: " .. failures .. " failure(s)\n")
  os.exit(1)
end
io.stdout:write("m5 runtime: ok\n")
"""


def assert_runtime() -> None:
    import subprocess
    import tempfile
    exe = None
    for name in ("lua5.1", "luajit", "lua"):
        try:
            out = subprocess.run([name, "-v"], capture_output=True, text=True)
        except FileNotFoundError:
            continue
        text = (out.stdout or "") + (out.stderr or "")
        if "Lua 5.1" in text or "LuaJIT" in text:
            exe = name
            break
    if not exe:
        fail("need lua5.1 to run the Paladin M5 runtime harness")
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(HARNESS)
        path = fh.name
    proc = subprocess.run(
        [exe, path, str(KEYKIT)],
        capture_output=True,
        text=True,
    )
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.returncode != 0:
        if proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)
        fail("Paladin M5 runtime harness failed")


def main() -> int:
    errors = 0
    for step in (assert_toc_and_check, assert_rings, assert_keykit_macro, assert_preview_and_yaml, assert_runtime):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-m5-purify: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-m5-purify: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
