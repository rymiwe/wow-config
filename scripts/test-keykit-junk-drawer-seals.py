#!/usr/bin/env python3
"""Fail-first: KeyKit 1.22 junk drawer, no seals on Holy Optimal keys, rev7, Pings retired.

Ryan picked option A of the 2026-11-30 junk-drawer/seals audit:

1. Holy Optimal has no seal on any key: G (Seal of Righteousness) and Shift-Q
   (Seal of the Crusader) are empty. Every seal stays an M4 slice (self ring
   with an enemy targeted, unit menu over an enemy, Ctrl-M3 removed in 1.24), cast as
   {{spell:id}} so OPie hides a seal the character doesn't know.
2. Rev7: Holy Light on Shift-F, Divine Favor on Shift-R (at 41), Hammer of
   Wrath on 4 instead of 5 (at 44). Nothing else on the profile moves.
3. The junk drawer (SHIFT-BUTTON3, every class) is built in game: spells the
   character knows, on no key of the applied profile and in no action slot,
   and in no other KeyKit ring. Purify / Divine Protection stay out once
   Cleanse / Divine Shield is on a key. It is an OPie external ring, set only
   after login, rebuilt (throttled) on Apply, SPELLS_CHANGED and talent or bar
   changes, and never set in combat (it waits for PLAYER_REGEN_ENABLED).
4. The Pings sub-ring is retired: no PaladinUnitPings ring, no ring-jump or
   /ping slice anywhere; PingGuard.lua is byte-identical to 1.21.

The harness runs the real Profiles.lua and Rings.lua under a mocked WoW/OPie
API (spellbook, action slots, C_Timer queue, OPie's login lock). In-game
checks stay in the proof.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
PING = KEYKIT_DIR / "PingGuard.lua"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"
PROFILE_DIR = ROOT / "profiles" / "keybinds" / "forever"
PING_GUARD_SHA256 = "fac187a1cea846506f12a3e63ef8d311ff328d06b08fdab581eb50fade577678"  # 1.21

# Holy Optimal at 57-60 (rev6 minus the two seal keys, plus rev7 and 5 -> 4).
HOLY_OPTIMAL_60 = {
    ("", "`"): "Hammer of Justice", ("", "1"): "Hammer of the Righteous", ("", "3"): "Holy Shock",
    ("", "4"): "Hammer of Wrath", ("", "Q"): "Judgement", ("", "E"): "Holy Strike",
    ("", "R"): "Consecration", ("", "T"): "Exorcism", ("", "F"): "Flash of Light", ("", "C"): "Cleanse",
    ("shift", "5"): "Holy Wrath", ("shift", "E"): "Light's Vigil",
    ("shift", "F"): "Holy Light", ("shift", "G"): "Divine Shield", ("shift", "R"): "Divine Favor",
    ("shift", "T"): "Blessing of Protection", ("shift", "X"): "Blessing of Sacrifice",
    ("alt", "B"): "Divine Intervention", ("alt", "F"): "Blessing of Freedom", ("alt", "H"): "Hearthstone",
    ("alt", "R"): "Lay on Hands", ("alt", "T"): "Redemption", ("alt", "X"): "Righteous Fury",
    ("alt", "Z"): "Turn Undead",
}

HARNESS = r"""
local keykit_dir = arg[1]
local failures = 0
local function fail(msg) failures = failures + 1; io.stderr:write("FAIL: " .. msg .. "\n") end
local function check(cond, msg) if not cond then fail(msg) end end

-- Spell names by ID. Ring IDs are the ones Rings.lua uses; the rest are made up.
local NAMES = {
  [20154] = "Seal of Righteousness", [21082] = "Seal of the Crusader", [20164] = "Seal of Justice",
  [20165] = "Seal of Light", [20166] = "Seal of Wisdom", [20375] = "Seal of Command",
  [1311649] = "Seal of Fury", [1311656] = "Seal of Fury", [20163] = "Seal of Fury", [20419] = "Seal of Fury",
  [20421] = "Seal of Fury", [20422] = "Seal of Fury", [20423] = "Seal of Fury",
  [465] = "Devotion Aura", [7294] = "Retribution Aura", [19746] = "Concentration Aura",
  [19876] = "Shadow Resistance Aura", [19888] = "Frost Resistance Aura", [19891] = "Fire Resistance Aura",
  [25780] = "Righteous Fury", [19740] = "Blessing of Might", [19742] = "Blessing of Wisdom",
  [20217] = "Blessing of Kings", [25782] = "Greater Blessing of Might", [25894] = "Greater Blessing of Wisdom",
  [25898] = "Greater Blessing of Kings", [1328548] = "Oath of Light",
}
local IDS, nextId = {}, 900000
for id, name in pairs(NAMES) do if not IDS[name] or id < IDS[name] then IDS[name] = id end end
local function idOf(name)
  if not IDS[name] then nextId = nextId + 1; IDS[name], NAMES[nextId] = nextId, name end
  return IDS[name]
end

---------------------------------------------------------------- WoW mocks
local frames, book, passive, slots, combat, timers, playerClass, level = {}, {}, {}, {}, false, {}, "PALADIN", 32
function CreateFrame()
  local f = { _events = {}, _script = {} }
  function f:RegisterEvent(e) self._events[e] = true end
  function f:UnregisterEvent(e) self._events[e] = nil end
  function f:SetScript(s, fn) self._script[s] = fn end
  frames[#frames + 1] = f
  return f
end
local function fire(event, ...)
  for _, f in ipairs(frames) do
    if f._events[event] and f._script.OnEvent then f._script.OnEvent(f, event, ...) end
  end
end
InCombatLockdown = function() return combat end
UnitClass = function() return playerClass:sub(1, 1) .. playerClass:sub(2):lower(), playerClass end
UnitLevel = function() return level end
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
local function flush() local t = timers; timers = {}; for _, fn in ipairs(t) do fn() end end
C_SpellBook = {
  GetNumSpellBookSkillLines = function() return 1 end,
  GetSpellBookSkillLineInfo = function() return { itemIndexOffset = 0, numSpellBookItems = #book } end,
  GetSpellBookItemInfo = function(i)
    local name = book[i]
    return name and { name = name, spellID = idOf(name), isPassive = passive[name] or false, isOffSpec = false }
  end,
}
local function knows(name) for _, n in ipairs(book) do if n == name then return true end end end
C_Spell = {
  GetSpellName = function(id) return NAMES[id] end,
  GetSpellInfo = function(name) if knows(name) then return { spellID = idOf(name) } end end,
}
IsPlayerSpell = function(id) return NAMES[id] ~= nil and knows(NAMES[id]) end
GetActionInfo = function(slot) local s = slots[slot]; if s then return "spell", idOf(s) end end

---------------------------------------------------------------- OPie mock (8.10.2 rules)
local defaults, external, locked, early = {}, {}, false, 0
OPie = { CustomRings = {
  AddDefaultRing = function(_, name, desc)
    assert(not locked, "AddDefaultRing: locked; call before PLAYER_LOGIN")
    assert(defaults[name] == nil, "duplicate ring " .. name)
    defaults[name] = desc
  end,
  SetExternalRing = function(_, name, desc)
    -- Before OPie's PLAYER_LOGIN this would queue the ring as a default and
    -- lock every later update; KeyKit must never call it that early.
    if not locked then early = early + 1 end
    assert(locked, "SetExternalRing before PLAYER_LOGIN")
    local seen = {}
    for i = 1, #desc do
      local t = desc[i].sliceToken
      assert(type(t) == "string" and t:match("^[A-Za-z][A-Za-z0-9_=/]*$") and not seen[t], "bad or duplicate sliceToken")
      seen[t] = true
    end
    external[#external + 1] = { name = name, desc = desc }
  end,
} }

local function load(file, ns) assert(loadfile(keykit_dir .. "/" .. file))("KeyKit", ns) end
local ns

local function session(class, lvl, spells, applied)
  frames, timers, external, defaults, locked, combat, early = {}, {}, {}, {}, false, false, 0
  playerClass, level, book, passive, slots = class, lvl, {}, { ["Plate Mail"] = true }, {}
  for _, n in ipairs(spells) do book[#book + 1] = n end
  KeyKitCharDB = { appliedProfileId = applied }
  ns = {}
  load("Profiles.lua", ns)
  load("Rings.lua", ns)
  fire("ADDON_LOADED", "KeyKit")
  fire("SPELLS_CHANGED")            -- the client fires this while loading
  flush()
  check(#external == 0 and early == 0, class .. ": junk drawer must not be set before PLAYER_LOGIN")
  locked = true                     -- OPie's own PLAYER_LOGIN ran
  fire("PLAYER_LOGIN")
  flush()
end

local function drawer()
  local last = external[#external]
  if not last then return nil end
  local names = {}
  for i = 1, #last.desc do
    local id = tonumber((last.desc[i].id or ""):match("^/cast {{spell:(%d+)}}$"))
    if id then names[#names + 1] = NAMES[id] or ("?" .. id) end
  end
  return names, last
end
local function same(a, b)
  if #a ~= #b then return false end
  for i = 1, #a do if a[i] ~= b[i] then return false end end
  return true
end
local function show(t) return "{" .. table.concat(t or {}, ", ") .. "}" end
local function expectDrawer(label, want)
  local got, last = drawer()
  check(got ~= nil, label .. ": no junk drawer was set")
  if not got then return end
  check(same(got, want), label .. ": drawer " .. show(got) .. ", want " .. show(want))
  check(last.name == "KeyKitJunk", label .. ": drawer ring must be KeyKitJunk, got " .. tostring(last.name))
  check(last.desc.hotkey == "SHIFT-BUTTON3", label .. ": drawer hotkey must stay SHIFT-BUTTON3")
  check(last.desc.limit == playerClass, label .. ": drawer limit must be " .. playerClass)
  if #want == 0 then
    check(#last.desc == 1 and last.desc[1].id == "#label Junk\n/stopmacro", label .. ": empty drawer keeps its label slice")
  else
    check(#last.desc == #want, label .. ": drawer has extra slices")
  end
end

---------------------------------------------------------------- Wesso, Holy Optimal 30-33
local RING = {
  "Seal of Righteousness", "Seal of the Crusader", "Seal of Justice", "Seal of Light", "Seal of Wisdom",
  "Devotion Aura", "Retribution Aura", "Concentration Aura", "Shadow Resistance Aura", "Righteous Fury",
  "Blessing of Might", "Blessing of Wisdom", "Blessing of Kings",
}
local KEYS30 = {
  "Hammer of Justice", "Judgement", "Holy Strike", "Consecration", "Exorcism", "Flash of Light", "Purify",
  "Divine Protection", "Holy Light", "Blessing of Protection", "Lay on Hands", "Redemption",
  "Blessing of Freedom", "Turn Undead", "Divine Intervention", "Righteous Fury",
}
local function wessoBook(extra)
  local b = {}
  for _, n in ipairs(RING) do b[#b + 1] = n end
  for _, n in ipairs(KEYS30) do b[#b + 1] = n end
  for _, n in ipairs({ "Sense Undead", "Summon Warhorse", "Blessing of Salvation", "Plate Mail" }) do b[#b + 1] = n end
  for _, n in ipairs(extra or {}) do b[#b + 1] = n end
  return b
end
session("PALADIN", 32, wessoBook(), "forever-paladin-holy-optimal-30")
local first = external[#external]
external = {}
fire("SPELLS_CHANGED"); flush()   -- nothing changed: the ring is not set again
local login = #external
external[1] = first

-- Ring declarations (1, 4).
check(defaults.PaladinUnitPings == nil, "PaladinUnitPings is retired and must not be registered")
for name, d in pairs(defaults) do
  check(not name:match("^KeyKitJunk"), "junk drawer must not be an OPie default ring (" .. name .. ")")
  for i = 1, #d do
    local s, id = d[i], d[i].id or ""
    check(s[1] ~= "ring", name .. " slice " .. i .. " jumps to a ring (Pings retired)")
    check(not id:find("/ping"), name .. " slice " .. i .. " pings (Pings retired)")
  end
end
local function sealSet(ringName, show)
  local got = {}
  for i = 1, #(defaults[ringName] or {}) do
    local s = defaults[ringName][i]
    if s.show == show then
      local ids = (s.id or ""):match("^/cast {{spell:([%d/]+)}}$")
      check(ids ~= nil, ringName .. " seal slice " .. i .. " must be /cast {{spell:id}} (OPie hides an unknown spell)")
      local first = ids and tonumber(ids:match("^%d+"))
      if first then got[NAMES[first] or "?"] = true end
    end
  end
  return got
end
check(defaults.PaladinTargetRing == nil, "PaladinTargetRing (Ctrl-M3) must be removed")
for i = 1, #(defaults.PaladinSelfBuffs or {}) do
  check(defaults.PaladinSelfBuffs[i].show == nil, "PaladinSelfBuffs slice " .. i .. " must have no show condition")
end
local got = sealSet("PaladinSelfBuffs", nil)
for _, seal in ipairs({ "Seal of Righteousness", "Seal of the Crusader", "Seal of Light", "Seal of Wisdom",
                        "Seal of Justice", "Seal of Command" }) do
  check(got[seal], "PaladinSelfBuffs must offer " .. seal)
end
local unitSeals = sealSet("PaladinUnitMenu", "[@mouseover,harm]")
check(next(unitSeals) == nil, "PaladinUnitMenu must have no enemy seal slices")
check(defaults.PaladinSelfBuffs and defaults.PaladinSelfBuffs.hotkey == "BUTTON4", "M4 self ring stays on BUTTON4")
do
  local AURA_OR_RF = { [465] = true, [7294] = true, [19746] = true, [19876] = true,
    [19888] = true, [19891] = true, [25780] = true }
  for name, d in pairs(defaults) do
    for i = 1, #d do
      for ids in (d[i].id or ""):gmatch("{{spell:([%d/]+)}}") do
        for id in ids:gmatch("%d+") do
          check(not AURA_OR_RF[tonumber(id)], name .. " must not hold an aura or Righteous Fury")
        end
      end
    end
  end
end

-- Drawer (3): known, on no key, in no ring. Seals, auras and blessings stay out.
expectDrawer("wesso login", { "Sense Undead", "Summon Warhorse", "Blessing of Salvation" })
check(login == 0, "an unchanged rebuild must not re-set the ring, got " .. login)

-- Talent / spellbook change: Seal of Command (a ring spell) and a new mount.
book[#book + 1] = "Seal of Command"
book[#book + 1] = "Summon Charger"
external = {}
for _ = 1, 5 do fire("SPELLS_CHANGED") end
fire("CHARACTER_POINTS_CHANGED")
check(#timers == 1, "events must be throttled into one rebuild, got " .. #timers .. " timers")
check(#external == 0, "rebuild waits for the timer")
flush()
check(#external == 1, "one rebuild after the burst, got " .. #external)
expectDrawer("after learning", { "Sense Undead", "Summon Warhorse", "Blessing of Salvation", "Summon Charger" })

-- A spell put on an action bar by hand is on a bar.
slots[61] = "Sense Undead"
fire("ACTIONBAR_SLOT_CHANGED", 61); flush()
expectDrawer("on a bar", { "Summon Warhorse", "Blessing of Salvation", "Summon Charger" })

-- Combat: never set while locked down; set after PLAYER_REGEN_ENABLED.
slots[61] = nil
combat = true
external = {}
fire("ACTIONBAR_SLOT_CHANGED", 61); flush()
check(#external == 0, "junk drawer must not be set in combat")
combat = false
fire("PLAYER_REGEN_ENABLED"); flush()
expectDrawer("after combat", { "Sense Undead", "Summon Warhorse", "Blessing of Salvation", "Summon Charger" })

-- Apply (KeyKit.lua calls ns.RebuildJunk): a profile with Hammer of Wrath on a key.
check(type(ns.RebuildJunk) == "function", "Rings.lua must export ns.RebuildJunk for Apply")
book[#book + 1] = "Hammer of Wrath"
book[#book + 1] = "Cleanse"
book[#book + 1] = "Divine Shield"
KeyKitCharDB.appliedProfileId = "forever-paladin-holy-optimal-44"
ns.RebuildJunk(); flush()
-- 44 binds Cleanse and Divine Shield, so Purify and Divine Protection are superseded.
expectDrawer("after Apply 44", { "Sense Undead", "Summon Warhorse", "Blessing of Salvation", "Summon Charger" })
KeyKitCharDB.appliedProfileId = "forever-paladin-holy-optimal-30"
ns.RebuildJunk(); flush()
expectDrawer("back to 30", { "Sense Undead", "Summon Warhorse", "Blessing of Salvation", "Summon Charger",
  "Hammer of Wrath", "Cleanse", "Divine Shield" })

-- Every spell any Paladin ring holds stays out of the drawer.
local all = {}
for _, d in pairs(defaults) do
  for i = 1, #d do
    for ids in (d[i].id or ""):gmatch("{{spell:([%d/]+)}}") do
      for id in ids:gmatch("%d+") do
        local n = NAMES[tonumber(id)]
        check(n ~= nil, "ring spell id " .. id .. " is not in the test's name table")
        if n then all[n] = true end
      end
    end
  end
end
local ringBook = { "Sense Undead" }
for n in pairs(all) do ringBook[#ringBook + 1] = n end
session("PALADIN", 60, ringBook, "forever-paladin-holy-optimal-57")
expectDrawer("every ring spell known", { "Sense Undead" })

-- Default Paladin profile with Seal of Righteousness on a key and Command known:
-- Command takes the key, and Righteousness (on M4) stays out of the drawer.
session("PALADIN", 60, { "Seal of Righteousness", "Seal of Command", "Sense Undead" }, "forever-paladin-holy-57")
expectDrawer("talent swap", { "Sense Undead" })

-- A client without C_SpellBook: the generated profile.junk names that the
-- character knows, through the same filters.
local spellbookApi = C_SpellBook
C_SpellBook = nil
session("PALADIN", 32, { "Hammer of Wrath", "Seal of Righteousness", "Devotion Aura", "Sense Undead" },
  "forever-paladin-holy-optimal-30")
expectDrawer("no spellbook API", { "Hammer of Wrath" })
C_SpellBook = spellbookApi

-- Nothing left: the drawer keeps its label so SHIFT-BUTTON3 stays an OPie ring.
session("PALADIN", 1, {}, "forever-paladin-holy-optimal-01")
expectDrawer("empty", {})

---------------------------------------------------------------- another class, same key
session("MAGE", 20, { "Fireball", "Frost Nova", "Slow Fall", "Arcane Brilliance" }, "forever-mage-fire-20")
for name, d in pairs(defaults) do check(d.limit == "PALADIN", name .. " must be limit=PALADIN") end
expectDrawer("mage", { "Slow Fall", "Arcane Brilliance" })

-- In combat at login (/reload in a fight): waits for PLAYER_REGEN_ENABLED.
frames, timers, external, defaults, locked = {}, {}, {}, {}, false
playerClass, level, book, slots = "PRIEST", 10, { "Smite", "Fade" }, {}
KeyKitCharDB = {}
ns = {}
load("Profiles.lua", ns); load("Rings.lua", ns)
fire("ADDON_LOADED", "KeyKit")
locked, combat = true, true
fire("PLAYER_LOGIN"); flush()
check(#external == 0, "login in combat must not set the drawer")
combat = false
fire("PLAYER_REGEN_ENABLED"); flush()
check(#external == 1, "drawer set once combat ends, got " .. #external)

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
    fail("no Lua 5.1 interpreter (lua5.1 / luajit) on PATH")
    return ""


def assert_holy_optimal() -> None:
    files = sorted(PROFILE_DIR.glob("forever-paladin-holy-optimal-*.json"))
    if len(files) < 19:
        fail(f"expected the Holy Optimal level steps, found {len(files)}")
    errs = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        lvl = d["level"]
        m = {((b.get("mod") or ""), b["key"]): b["action"] for b in d["binds"]}
        name = f.name
        seals = sorted(f"{k}={v}" for k, v in m.items() if v.startswith("Seal of"))
        if seals:
            errs.append(f"{name}: seal on a key: {seals}")
        for key in (("", "G"), ("shift", "Q")):
            if key in m:
                errs.append(f"{name}: {key} must be empty, has {m[key]}")
        if m.get(("shift", "F")) != "Holy Light":
            errs.append(f"{name}: Shift-F must be Holy Light, has {m.get(('shift', 'F'))}")
        want_r = "Divine Favor" if lvl >= 41 else None
        if m.get(("shift", "R")) != want_r:
            errs.append(f"{name}: Shift-R must be {want_r}, has {m.get(('shift', 'R'))}")
        want_4 = "Hammer of Wrath" if lvl >= 44 else None
        if m.get(("", "4")) != want_4:
            errs.append(f"{name}: 4 must be {want_4}, has {m.get(('', '4'))}")
        if ("", "5") in m:
            errs.append(f"{name}: 5 must be empty, has {m[('', '5')]}")
        if ("shift", "2") in m:
            errs.append(f"{name}: Shift-2 must be empty (Oath of Light is on the ring), has {m[('shift', '2')]}")
        want_rf = "Righteous Fury" if lvl >= 10 else None
        if m.get(("alt", "X")) != want_rf:
            errs.append(f"{name}: Alt-X must be {want_rf}, has {m.get(('alt', 'X'))}")
        if lvl >= 57 and m != HOLY_OPTIMAL_60:
            extra = sorted(set(m.items()) ^ set(HOLY_OPTIMAL_60.items()))
            errs.append(f"{name}: at 57+ the keys must be exactly the 1.30 map (Shift-2 empty); differs on {extra}")
    if errs:
        fail("; ".join(errs))


def assert_source() -> None:
    keykit = KEYKIT.read_text(encoding="utf-8")
    # 1.42: the Apply button and auto-apply share ApplyProfile(p, opts).
    m = re.search(r"\nlocal function ApplyProfile\(p, opts\)\n(.*?)\nend\n", keykit, re.S)
    if not m:
        fail("KeyKit.lua ApplyProfile() not found")
    body = m.group(1)
    i_applied = body.find("char.appliedProfileId = p.id")
    i_rebuild = body.find("ns.RebuildJunk()")
    if i_rebuild < 0 or i_applied < 0 or i_rebuild < i_applied:
        fail("Apply must call ns.RebuildJunk() after it records appliedProfileId")
    digest = hashlib.sha256(PING.read_bytes()).hexdigest()
    if digest != PING_GUARD_SHA256:
        fail(f"PingGuard.lua changed (sha256 {digest}); 1.22 keeps it as in 1.21")
    rings = (KEYKIT_DIR / "Rings.lua").read_text(encoding="utf-8")
    block = re.search(r"local RING_SPELLS = \{.*?\n\}", rings, re.S)
    if not block or '"Oath of Light"' not in block.group(0):
        fail("RING_SPELLS paladin list must include Oath of Light (so it stays out of the junk drawer)")
    yaml = (ROOT / "profiles" / "source" / "forever-keymaps.yaml").read_text(encoding="utf-8")
    # Only the Holy Optimal paladin section may not assign Shift 2 to Oath of Light.
    # Other classes (e.g. Mage Cone of Cold) keep their own Shift 2.
    in_ho = False
    for line in yaml.splitlines():
        if re.match(r"^  \"Holy Optimal\":", line) or re.match(r'^  "Holy Optimal":', line):
            in_ho = True
        elif in_ho and (re.match(r'^  "[A-Z]', line) or re.match(r'^[a-z].*:', line)):
            in_ho = False
        if in_ho and re.search(r'Shift 2"?\s*:\s*"Oath of Light"', line):
            fail(f"forever-keymaps.yaml Holy Optimal must not put Oath of Light on Shift-2: {line.strip()}")


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 22):
        fail(f"KeyKit.toc version {ver.group(0).strip() if ver else None} < 1.22")
    if "scripts/test-keykit-junk-drawer-seals.py" not in CHECK_SH.read_text(encoding="utf-8"):
        fail("keykit-check.sh does not run test-keykit-junk-drawer-seals.py")


def assert_harness() -> None:
    lua = find_lua()
    with tempfile.TemporaryDirectory(prefix="kk-junk-") as tmp:
        harness = Path(tmp) / "harness.lua"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run([lua, str(harness), str(KEYKIT_DIR)], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        fail("Lua harness failed (see FAIL lines above)")


def main() -> int:
    errors = []
    for step in (assert_holy_optimal, assert_source, assert_harness, assert_toc_and_check):
        try:
            step()
        except AssertionError as e:
            errors.append(f"{step.__name__}: {e}")
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("test-keykit-junk-drawer-seals: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
