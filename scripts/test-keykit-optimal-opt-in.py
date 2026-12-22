#!/usr/bin/env python3
"""KeyKit 1.33: opt-in Optimal profiles for Druid, Mage and Warlock.

Asserts the additive-only generator rule, Forms.lua / Macros.lua seams,
per-character class-unique macros, form paging, bar-7-to-14 move, and
that Druid Shift-` / Shift-3 / Shift-C / Shift-V / Shift-B bind straight
to the spell (fail-first on KeyKit 1.32).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
TOC = KEYKIT / "KeyKit.toc"
KK_LUA = KEYKIT / "KeyKit.lua"
FORMS = KEYKIT / "Forms.lua"
MACROS = KEYKIT / "Macros.lua"
GEN = ROOT / "scripts" / "gen-keykit-profiles.py"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"
YAML = ROOT / "profiles" / "source" / "forever-keymaps.yaml"
PROFILE_DIR = ROOT / "profiles" / "keybinds"
FOREVER_DIR = PROFILE_DIR / "forever"
PROFILES = KEYKIT / "Profiles.lua"

OPT_IN = [
    ("druid", "Feral Optimal"),
    ("druid", "Balance Optimal"),
    ("druid", "Restoration Optimal"),
    ("mage", "Arcane Optimal"),
    ("warlock", "Affliction Optimal"),
]
# KeyKit 1.45: an Optimal family for every remaining class and spec.
NEW_145 = {
    ("warrior", "Arms Optimal"): 17,
    ("warrior", "Fury Optimal"): 18,
    ("warrior", "Protection Optimal"): 16,
    ("priest", "Discipline Optimal"): 14,
    ("priest", "Holy Optimal"): 13,
    ("priest", "Shadow Optimal"): 15,
    ("mage", "Fire Optimal"): 16,
    ("mage", "Frost Optimal"): 14,
    ("warlock", "Demonology Optimal"): 17,
    ("warlock", "Destruction Optimal"): 17,
    ("hunter", "Beast Mastery Optimal"): 15,
    ("hunter", "Marksmanship Optimal"): 15,
    ("hunter", "Survival Optimal"): 15,
    ("rogue", "Assassination Optimal"): 12,
    ("rogue", "Combat Optimal"): 13,
    ("rogue", "Subtlety Optimal"): 13,
    ("shaman", "Elemental Optimal"): 14,
    ("shaman", "Enhancement Optimal"): 15,
    ("shaman", "Restoration Optimal"): 14,
}
OPT_IN += list(NEW_145)
MACRO_NAMES = (
    "KK_ZDRUID", "KK_ZMAGE", "KK_ZLOCK", "KK_ZPAL", "KK_POLYMO", "KK_FEARMO", "KK_SPELLLOCK",
    "KK_CUREPOISONMO", "KK_ABOLISHPOISONMO",
    "KK_ZWAR", "KK_ZPRIEST", "KK_ZHUNTER", "KK_ZROGUE", "KK_ZSHAMAN",
    "KK_DECURSEMO", "KK_DISPELMO", "KK_CUREDISEASEMO", "KK_ABOLISHDISMO", "KK_PURGEMO",
)
PAGING = "[bonusbar:1,stealth] 8; [bonusbar:1] 7; [bonusbar:3] 9;"
DIRECT_SHIFT = ("SHIFT-`", "SHIFT-3", "SHIFT-C", "SHIFT-V", "SHIFT-B")
# Spells the box test binds on those keys (Shift-3 is allowed but unused in the YAML).
DIRECT_SPELLS = {
    "SHIFT-`": "Hibernate",
    "SHIFT-3": "Mark of the Wild",
    "SHIFT-C": "Cat Form",
    "SHIFT-V": "Aquatic Form",
    "SHIFT-B": "Dire Bear Form",
}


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
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 33):
        fail('KeyKit.toc must have "## Version: 1.33" or later')
    if "Forms.lua" not in toc:
        fail("KeyKit.toc must list Forms.lua")
    if "Macros.lua" not in toc:
        fail("KeyKit.toc must list Macros.lua")
    # Load order: Forms and Macros before KeyKit.lua.
    for name in ("Forms.lua", "Macros.lua"):
        if toc.find(name) > toc.find("KeyKit.lua"):
            fail(f"{name} must be listed before KeyKit.lua")
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-optimal-opt-in.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-optimal-opt-in.py")
    if "scripts/test-keykit-druid-direct-shift.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-druid-direct-shift.py")
    if "Forms.lua" not in sh or "Macros.lua" not in sh:
        fail("keykit-check.sh luacheck list must include Forms.lua and Macros.lua")


def assert_generator_rules() -> None:
    gen = GEN.read_text(encoding="utf-8")
    if "OPT_IN_SPECS" not in gen:
        fail("gen-keykit-profiles.py must define OPT_IN_SPECS")
    for cls, spec in OPT_IN:
        if spec not in gen:
            fail(f"OPT_IN_SPECS must include {cls}/{spec}")
    if "DIRECT_SHIFT" not in gen:
        fail("generator must define DIRECT_SHIFT for Druid form-row keys")
    if "MACRO_ACTIONS" not in gen:
        fail("generator must define MACRO_ACTIONS")
    yaml = YAML.read_text(encoding="utf-8")
    for _, spec in OPT_IN:
        if f'"{spec}"' not in yaml:
            fail(f"forever-keymaps.yaml must contain new spec {spec!r}")
    # Existing Paladin / Wesso YAML must not have been rewritten as part of this.
    if "Holy Optimal" not in yaml:
        fail("Holy Optimal must remain in forever-keymaps.yaml")


def assert_new_profiles_and_additive() -> None:
    expected_counts = {
        "forever-druid-feral-optimal": 21,
        "forever-druid-balance-optimal": 21,
        "forever-druid-restoration-optimal": 23,
        "forever-mage-arcane-optimal": 19,
        "forever-warlock-affliction-optimal": 17,
    }
    for (cls, spec), n in NEW_145.items():
        expected_counts[f"forever-{cls}-{spec.lower().replace(' ', '-')}"] = n
    all_json = list(FOREVER_DIR.glob("*.json"))
    # 462 existing + 101 opt-in Druid/Mage/Warlock + 17 Paladin Retribution Optimal
    # + 17 Paladin Protection Optimal + 283 KeyKit 1.45 Optimal = 880
    if len(all_json) != 880:
        fail(f"expected 880 forever profile JSONs (462 + 101 + 17 + 17 + 283), found {len(all_json)}")
    if sum(NEW_145.values()) != 283:
        fail(f"KeyKit 1.45 Optimal steps must total 283, got {sum(NEW_145.values())}")
    for prefix, n in expected_counts.items():
        found = sorted(FOREVER_DIR.glob(f"{prefix}-*.json"))
        if len(found) != n:
            fail(f"expected {n} {prefix}-*.json, found {len(found)}")
    # Five new specs replay to at_60 (the generator writes only if they do,
    # but assert the level-60 files carry the at_60 keys we care about).
    feral60 = FOREVER_DIR / "forever-druid-feral-optimal-60.json"
    if not feral60.exists():
        # last step may be 44 (Barkskin), id uses the step level not 60
        steps = sorted(FOREVER_DIR.glob("forever-druid-feral-optimal-*.json"))
        if not steps:
            fail("no Feral Optimal JSON files")
        feral60 = steps[-1]
    data = json.loads(feral60.read_text(encoding="utf-8"))
    forms = {(b.get("form"), b["key"], b.get("mod")): b["action"] for b in data["binds"]}
    if forms.get(("cat", "Q", None)) != "Claw":
        fail(f"Feral Optimal cat Q must be Claw, got {forms.get(('cat', 'Q', None))}")
    if forms.get(("bear", "Q", None)) != "Maul":
        fail(f"Feral Optimal bear Q must be Maul, got {forms.get(('bear', 'Q', None))}")
    if forms.get(("prowl", "Q", None)) != "Ravage":
        fail(f"Feral Optimal at 60 prowl Q must be Ravage, got {forms.get(('prowl', 'Q', None))}")
    if forms.get(("prowl", "`", None)) != "Pounce":
        fail(f"Feral Optimal at 60 prowl ` must be Pounce, got {forms.get(('prowl', '`', None))}")
    # Page 8 copies page 7: Cat 3 Shifting Power (41) has no YAML Prowl 3.
    if forms.get(("prowl", "3", None)) != "Shifting Power":
        fail("generator must copy Cat 3 Shifting Power onto the prowl page")
    # Non-form binds must not grow a form field.
    for b in data["binds"]:
        if not b.get("form") and "form" in b:
            fail(f"non-form bind must omit form, not serialize form=null: {b}")

    lua = PROFILES.read_text(encoding="utf-8")
    if "forms = true" not in lua or "smart = true" not in lua:
        fail("Profiles.lua must set forms = true / smart = true on the new opt-in profiles")
    # Holy Optimal (existing) must not gain forms/smart.
    holy = re.search(r'id = "forever-paladin-holy-optimal-01".*?^  \},', lua, re.M | re.S)
    if holy and ("forms = true" in holy.group(0) or "smart = true" in holy.group(0)):
        fail("existing Holy Optimal must not gain forms/smart flags")
    if 'form = "cat"' not in lua:
        fail('Profiles.lua must emit form = "cat" on form binds')
    if 'value = "KK_ZDRUID"' not in lua or 'label = "Smart Z"' not in lua:
        fail("Profiles.lua must emit kind=macro value=KK_ZDRUID for Smart Z")
    if 'value = "KK_POLYMO"' not in lua or 'value = "KK_FEARMO"' not in lua:
        fail("Profiles.lua must emit KK_POLYMO and KK_FEARMO macros")
    if 'value = "KK_SPELLLOCK"' not in lua:
        fail("Profiles.lua must emit KK_SPELLLOCK for Warlock Affliction Optimal")
    # 1.45: Z is the class's mount macro from 40 and mouseover dispels are macros.
    for name in ("KK_ZWAR", "KK_ZPRIEST", "KK_ZHUNTER", "KK_ZROGUE", "KK_ZSHAMAN",
                 "KK_DECURSEMO", "KK_DISPELMO", "KK_CUREDISEASEMO", "KK_ABOLISHDISMO", "KK_PURGEMO"):
        if f'value = "{name}"' not in lua:
            fail(f"Profiles.lua must emit kind=macro value={name}")
    for (cls, spec) in NEW_145:
        pid = f"forever-{cls}-{spec.lower().replace(' ', '-')}"
        steps = sorted(FOREVER_DIR.glob(f"{pid}-*.json"))
        last = json.loads(steps[-1].read_text(encoding="utf-8"))
        z = [b["action"] for b in last["binds"] if b["key"] == "Z" and b.get("mod") is None]
        if z != ["Mount"]:
            fail(f"{steps[-1].name}: plain Z must be Mount, got {z}")
        at40 = [f for f in steps if int(f.stem.rsplit("-", 1)[1]) >= 40][0]
        first = json.loads(at40.read_text(encoding="utf-8"))
        if not any(b["key"] == "Z" and b["action"] == "Mount" for b in first["binds"]):
            fail(f"{at40.name}: Mount must be on Z from level 40")
        block = re.search(r'id = "' + re.escape(steps[-1].stem) + r'".*?^  \},', lua, re.M | re.S)
        if not block or "smart = true" not in block.group(0) or "forms = true" in block.group(0):
            fail(f"{steps[-1].stem}: must be smart and formless in Profiles.lua")


def assert_lua_source() -> None:
    if not FORMS.exists():
        fail("Forms.lua is missing")
    if not MACROS.exists():
        fail("Macros.lua is missing")
    forms = FORMS.read_text(encoding="utf-8")
    for fn in ("WantsPaging", "Slot", "PagingFor"):
        if not re.search(r"ns\.Forms\." + fn, forms):
            fail(f"Forms.lua must define ns.Forms.{fn}")
    if PAGING not in forms and PAGING.replace("; ", ";") not in forms:
        # allow minor spacing, but the clauses and order are required
        if "[bonusbar:1,stealth] 8;" not in forms or "[bonusbar:1] 7;" not in forms or "[bonusbar:3] 9;" not in forms:
            fail(f"Forms.lua PagingFor must return {PAGING!r} (prowl clause first)")
        # still require stealth clause before bare bonusbar:1
        stealth = forms.find("[bonusbar:1,stealth]")
        cat = forms.find("[bonusbar:1]")
        # the second find may hit the stealth one; search after stealth
        cat = forms.find("[bonusbar:1]", stealth + 1) if stealth >= 0 else -1
        if not (stealth >= 0 and cat > stealth):
            fail("prowl clause [bonusbar:1,stealth] must come before [bonusbar:1]")
    if "72" not in forms or "84" not in forms or "96" not in forms:
        fail("Forms.Slot must use cat=72+n, prowl=84+n, bear=96+n")

    macros = MACROS.read_text(encoding="utf-8")
    if "ns.Macros.Ensure" not in macros:
        fail("Macros.lua must define ns.Macros.Ensure")
    if "CreateMacro" not in macros or not re.search(r"CreateMacro\([^)]+,\s*true\s*\)", macros):
        fail("Macros.Ensure must CreateMacro(..., true) for per-character macros")
    for name in MACRO_NAMES:
        if name not in macros:
            fail(f"Macros.lua must use class-unique name {name}")
    for old in ("KK_pad", "KK_M5Purify", "KK_M5Cleanse"):
        if old in macros:
            fail(f"Macros.lua must not touch existing account macro {old}")
    if "zsafe" not in macros:
        fail("Macros.lua must support /kk zsafe (conditional-free fallback bodies)")
    kk = KK_LUA.read_text(encoding="utf-8")
    if "ns.Forms.WantsPaging" not in kk:
        fail("SetupBars must skip StripFormPaging only through ns.Forms.WantsPaging")
    if "ns.Forms.Slot" not in kk:
        fail("Apply must place form binds through ns.Forms.Slot")
    if "ns.Macros.Ensure" not in kk:
        fail("Apply must call ns.Macros.Ensure")
    if re.search(r'CreateMacro\(\s*"KK_Z', kk):
        fail("new macros belong in Macros.lua, not KeyKit.lua")
    # Bar 7 -> 14 only for new Druid profiles.
    if "bar14" not in kk and "ElvAB_14" not in kk:
        fail("KeyKit.lua must move the Druid utility half from bar 7 to bar 14 on new profiles")


def assert_direct_shift_and_forms_harness() -> None:
    lua = lua51()
    if not lua:
        fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
    harness = HARNESS
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "harness.lua"
        path.write_text(harness, encoding="utf-8")
        proc = subprocess.run(
            [lua, str(path), str(KEYKIT)],
            capture_output=True, text=True,
        )
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0 or "harness: ok" not in (proc.stdout or ""):
        fail("direct-shift / forms harness failed:\n" + out)


HARNESS = r"""
local dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(c, msg) if not c then fail(msg) end end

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
C_Timer = { After = function(_, fn) fn() end }
function InCombatLockdown() return false end
function UnitClass() return "Druid", "DRUID" end
function UnitName() return "Shiftleft" end
function GetRealmName() return "Back" end
function UnitLevel() return 60 end
SlashCmdList = {}
MAX_ACCOUNT_MACROS, MAX_CHARACTER_MACROS = 120, 18

-- Start from the compact-template bindings the design calls out.
local bindings = {
  ["SHIFT-`"] = "ACTIONBUTTON1",
  ["SHIFT-3"] = "ACTIONBUTTON4",
  ["SHIFT-C"] = "MULTIACTIONBAR3BUTTON10",
  ["SHIFT-V"] = "MULTIACTIONBAR3BUTTON11",
  ["SHIFT-B"] = "OPENALLBAGS",
  ["`"] = "ACTIONBUTTON1",
  ["1"] = "ACTIONBUTTON2",
  ["2"] = "ACTIONBUTTON3",
  ["3"] = "ACTIONBUTTON4",
  ["4"] = "ACTIONBUTTON5",
  ["5"] = "ACTIONBUTTON6",
  ["Q"] = "ACTIONBUTTON8",
  ["E"] = "ACTIONBUTTON10",
  ["R"] = "ACTIONBUTTON11",
  ["T"] = "ACTIONBUTTON12",
  ["C"] = "MULTIACTIONBAR3BUTTON10",
  ["V"] = "MULTIACTIONBAR3BUTTON11",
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
function SetBindingSpell(k, v) bindings[k] = "SPELL " .. v return true end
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

local known, ids = {}, {}
C_Spell = {
  GetSpellInfo = function(n) if known[n] then return { spellID = known[n] } end end,
  PickupSpell = function(id) cursor = { kind = "spell", id = id } end,
}
function IsPlayerSpell() return true end
C_Item = { PickupItem = function(v) cursor = { kind = "item", id = v } end }
C_SpellBook = nil

-- ElvUI mock, including bars 13-15 (Forever).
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
for _, f in ipairs({ "Core.lua", "Scale.lua", "Profiles.lua", "Forms.lua", "Macros.lua", "KeyKit.lua" }) do
  local path = dir .. "/" .. f
  local chunk, err = loadfile(path)
  if chunk then chunk("KeyKit", ns)
  elseif f == "Forms.lua" or f == "Macros.lua" then
    fail(f .. " failed to load: " .. tostring(err))
  elseif f ~= "Scale.lua" then
    fail(f .. " failed to load: " .. tostring(err))
  end
end

-- Synthetic profile: the five form-class Shift keys, plus Cat/Bear Q so we
-- can lock form slots. Injected so this box test can fail on 1.32 (no Forms
-- path, and those Shift keys start bound to the plain button / bags).
local n = 2000
local function know(name) n = n + 1 known[name] = n ids[n] = name end
for _, sp in ipairs({
  "Hibernate", "Mark of the Wild", "Cat Form", "Aquatic Form", "Dire Bear Form",
  "Claw", "Maul", "Wrath",
}) do know(sp) end

local synth = {
  id = "test-druid-direct-shift",
  title = "Direct Shift test",
  class = "druid",
  levels = "1-60",
  minLevel = 1, maxLevel = 60,
  forms = true,
  smart = true,
  binds = {
    { key = "SHIFT-`", base = "`", layer = "shift", label = "Hibernate", role = "cc", kind = "spell", value = "Hibernate" },
    { key = "SHIFT-3", base = "3", layer = "shift", label = "Mark of the Wild", role = "buff", kind = "spell", value = "Mark of the Wild" },
    { key = "SHIFT-C", base = "C", layer = "shift", label = "Cat Form", role = "buff", kind = "spell", value = "Cat Form" },
    { key = "SHIFT-V", base = "V", layer = "shift", label = "Aquatic Form", role = "movement", kind = "spell", value = "Aquatic Form" },
    { key = "SHIFT-B", base = "B", layer = "shift", label = "Dire Bear Form", role = "buff", kind = "spell", value = "Dire Bear Form" },
    { key = "Q", base = "Q", layer = "none", label = "Wrath", role = "rotation", kind = "spell", value = "Wrath" },
    { key = "Q", base = "Q", layer = "none", label = "Claw", role = "rotation", kind = "spell", value = "Claw", form = "cat" },
    { key = "Q", base = "Q", layer = "none", label = "Maul", role = "rotation", kind = "spell", value = "Maul", form = "bear" },
  },
}
ns.PROFILES = ns.PROFILES or {}
ns.PROFILES[#ns.PROFILES + 1] = synth

-- Utility items sit on the cat page today (bar 7, slots 73-78).
actions[73] = { kind = "item", id = "Brown Horse Bridle" }
actions[74] = { kind = "item", id = "Hearthstone" }

local function fire(ev, ...)
  for _, fr in ipairs(frames) do
    if fr._events[ev] and fr._scripts.OnEvent then fr._scripts.OnEvent(fr, ev, ...) end
  end
end
fire("ADDON_LOADED", "KeyKit")
fire("PLAYER_LOGIN")

-- Early-return: Macros.Ensure on a Paladin applying another class's profile,
-- or on a profile without smart, must not create the new macros.
if ns.Macros and ns.Macros.Ensure then
  local savedClass = UnitClass
  function UnitClass() return "Paladin", "PALADIN" end
  ns.Macros.Ensure(synth, function() end)
  function UnitClass() return "Druid", "DRUID" end
  ns.Macros.Ensure({ class = "druid", binds = {} }, function() end)  -- no smart
  for _, c in ipairs(createLog) do
    check(c.name ~= "KK_ZDRUID" and c.name ~= "KK_ZMAGE" and c.name ~= "KK_ZLOCK"
          and c.name ~= "KK_ZPAL"
          and c.name ~= "KK_POLYMO" and c.name ~= "KK_FEARMO" and c.name ~= "KK_SPELLLOCK",
          "Macros.Ensure created " .. c.name .. " outside a matching class+smart profile")
  end
  UnitClass = savedClass
else
  fail("ns.Macros.Ensure is missing")
end

if not (ns.Forms and ns.Forms.WantsPaging and ns.Forms.Slot and ns.Forms.PagingFor) then
  fail("ns.Forms.WantsPaging/Slot/PagingFor missing")
else
  check(ns.Forms.WantsPaging(synth) == true, "WantsPaging must be true for Druid forms=true")
  check(ns.Forms.WantsPaging({ class = "druid" }) ~= true, "WantsPaging must be false without forms")
  check(ns.Forms.WantsPaging({ class = "mage", forms = true }) ~= true, "WantsPaging must be Druid-only")
  check(ns.Forms.Slot("cat", 8) == 80, "cat Q (button 8) must be slot 80, got " .. tostring(ns.Forms.Slot("cat", 8)))
  check(ns.Forms.Slot("bear", 8) == 104, "bear Q must be slot 104, got " .. tostring(ns.Forms.Slot("bear", 8)))
  check(ns.Forms.Slot("prowl", 8) == 92, "prowl Q must be slot 92, got " .. tostring(ns.Forms.Slot("prowl", 8)))
  local pg = ns.Forms.PagingFor("DRUID") or ns.Forms.PagingFor("druid") or ""
  check(pg:find("%[bonusbar:1,stealth%]%s*8") and pg:find("%[bonusbar:1%]%s*7") and pg:find("%[bonusbar:3%]%s*9"),
        "PagingFor must be [bonusbar:1,stealth] 8; [bonusbar:1] 7; [bonusbar:3] 9; got " .. pg)
  check(pg:find("%[bonusbar:1,stealth%]") < pg:find("%[bonusbar:1%]"),
        "prowl clause must come first: " .. pg)
end

SlashCmdList.KEYKIT("")
local f = _G.KeyKitFrame or KeyKitFrame
check(f and f._shown, "/kk did not open the frame")
local picked
for _, fr in ipairs(frames) do
  if rawget(fr, "profile") == synth and fr._scripts.OnClick then picked = fr end
end
-- If the list only shows class-matching generated profiles, click-apply via
-- selecting synth may fail. Fall back to calling Apply after setting selected
-- is not exported; try the list first, then a second path: reuse the slash
-- only works if the profile appears. We also try iterating buttons.
if not picked then
  for _, fr in ipairs(frames) do
    if rawget(fr, "profile") and fr.profile.id == "test-druid-direct-shift" and fr._scripts.OnClick then
      picked = fr
    end
  end
end
if picked then
  picked._scripts.OnClick(picked)
  if f.apply and f.apply._scripts.OnClick then f.apply._scripts.OnClick(f.apply) end
else
  fail("no list button for the synthetic Druid profile; cannot Apply")
end

local want = {
  ["SHIFT-`"] = "SPELL Hibernate",
  ["SHIFT-3"] = "SPELL Mark of the Wild",
  ["SHIFT-C"] = "SPELL Cat Form",
  ["SHIFT-V"] = "SPELL Aquatic Form",
  ["SHIFT-B"] = "SPELL Dire Bear Form",
}
for k, w in pairs(want) do
  local got = GetBindingAction(k) or ""
  check(got == w, k .. " must resolve to " .. w .. ", got " .. got)
end

-- Form pages: Claw on 80, Maul on 104, Wrath stays on page-1 slot 8.
local function slotSpell(s)
  local a = actions[s]
  if not a then return "empty" end
  if a.kind == "spell" then return ids[a.id] or tostring(a.id) end
  return a.kind
end
check(slotSpell(8) == "Wrath", "page-1 Q must be Wrath, got " .. slotSpell(8))
check(slotSpell(80) == "Claw", "cat Q must land on slot 80, got " .. slotSpell(80))
check(slotSpell(104) == "Maul", "bear Q must land on slot 104, got " .. slotSpell(104))

-- Paging string written on bar 1, prowl first.
local paging = E.db.actionbar.bar1.paging.DRUID or ""
check(paging:find("%[bonusbar:1,stealth%]%s*8") and paging:find("%[bonusbar:1%]%s*7"),
      "bar1.paging.DRUID must be the Design A string, got " .. paging)

-- Utility half moved off the cat page onto bar 14.
check(E.db.actionbar.bar7.enabled == false, "bar7 must be disabled on a forms Druid, enabled=" .. tostring(E.db.actionbar.bar7.enabled))
check(E.db.actionbar.bar14.enabled == true, "bar14 must be enabled on a forms Druid, enabled=" .. tostring(E.db.actionbar.bar14.enabled))
check(actions[157] and actions[157].id == "Brown Horse Bridle",
      "utility slot 73 must move to 157, got " .. tostring(actions[157] and actions[157].id))
check(actions[158] and actions[158].id == "Hearthstone",
      "utility slot 74 must move to 158, got " .. tostring(actions[158] and actions[158].id))
check(actions[73] == nil or (actions[73].kind == "spell"),
      "slot 73 must no longer hold the utility item")

-- Macros created for this Druid smart profile: KK_ZDRUID, per-character.
local sawZ
for _, c in ipairs(createLog) do
  if c.name == "KK_ZDRUID" then
    sawZ = c
    check(c.perChar == true, "KK_ZDRUID must be CreateMacro(..., true), perChar=" .. tostring(c.perChar))
  end
  if c.name == "KK_pad" or c.name == "KK_M5Purify" or c.name == "KK_M5Cleanse" then
    check(c.perChar ~= true, c.name .. " must stay account-wide")
  end
end
-- Smart Z is not on the synthetic profile binds, so Ensure may still create
-- class macros or may wait for a bind. Either is fine as long as any new
-- name is class-unique and per-character.
for _, c in ipairs(createLog) do
  local allowed = {
    KK_ZDRUID = true, KK_ZMAGE = true, KK_ZLOCK = true, KK_ZPAL = true,
    KK_POLYMO = true, KK_FEARMO = true, KK_SPELLLOCK = true,
    KK_CUREPOISONMO = true, KK_ABOLISHPOISONMO = true,
    KK_pad = true, KK_M5Purify = true, KK_M5Cleanse = true,
  }
  check(allowed[c.name], "unexpected macro name " .. tostring(c.name))
end

if failures > 0 then os.exit(1) end
io.stdout:write("harness: ok\n")
"""


def main() -> int:
    errors = 0
    for step in (
        assert_toc_and_check,
        assert_generator_rules,
        assert_lua_source,
        assert_new_profiles_and_additive,
        assert_direct_shift_and_forms_harness,
    ):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-optimal-opt-in: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-optimal-opt-in: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
