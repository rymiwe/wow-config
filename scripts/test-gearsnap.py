#!/usr/bin/env python3
"""GearSnap: toc matches KeyKit's, only the save events, no UI/network/item moves, the snapshot shape, and the
read-only uiLayout frame geometry (1.5)."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDONS = ROOT / "_forever_" / "Interface" / "AddOns"
TOC = ADDONS / "GearSnap" / "GearSnap.toc"
LUA = ADDONS / "GearSnap" / "GearSnap.lua"
KK_TOC = ADDONS / "KeyKit" / "KeyKit.toc"

FORBIDDEN = [
    "SendAddonMessage", "C_ChatInfo", "SendChatMessage", "PickupInventoryItem", "PickupContainerItem",
    "UseContainerItem", "EquipItemByName", "AutoEquipCursorItem", "PickupItem", "PlaceAction",
    "BuyMerchantItem", "PlaceAuctionBid", "StartAuction", "SetBinding", "RunMacro", "CastSpell",
    "SecureActionButtonTemplate", "InCombatLockdown", "CreateFont",
    "CreateTexture", "CreateFontString", "SetPoint", "Show(", "ChatFrame", "loadstring", "require",
    # uiLayout only measures frames; it never moves, resizes, rescales, shows or hides one.
    "ClearAllPoints", "SetAllPoints", "SetSize", "SetWidth", "SetHeight", "SetScale", "Hide(", "SetAlpha",
    "StartMoving", "SetUserPlaced", "SetParent",
]

LUA_HARNESS = r"""
local events = {}
local handler
local now = 1796691897
function CreateFrame()
  local f = {}
  function f:RegisterEvent(e) events[#events + 1] = e end
  function f:SetScript(kind, fn) assert(kind == "OnEvent", "only OnEvent is set"); handler = fn end
  return f
end
local worn = { [1] = "|cff1eff00|Hitem:100:::::::::::::|h[Placeholder Helm]|h|r",
               [16] = "|cff1eff00|Hitem:200:::::::::40:1486:::1:9999|h[Placeholder Blade]|h|r" }
function GetInventoryItemLink(unit, slot) assert(unit == "player"); return worn[slot] end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function GetRealmName() return "Placeholder" end
function time() return now end
C_QuestLog = {
  GetAllCompletedQuestIDs = function() return { 96078, 100, 96078, 50 } end,
}
dofile(LUA_PATH)
table.sort(events)
print("events=" .. table.concat(events, ","))
handler(nil, "PLAYER_ENTERING_WORLD")
local rec = GearSnapDB["Tester - Placeholder"]
assert(rec, "record missing")
print(string.format("level=%s class=%s race=%s faction=%s time=%s",
  rec.level, rec.class, tostring(rec.race), tostring(rec.faction), rec.time))
local cq = {}
for i, id in ipairs(rec.completedQuests) do cq[i] = tostring(id) end
print("completedQuests=" .. table.concat(cq, ","))
for slot = 1, 19 do
  assert(rec.slots[slot] ~= nil, "slot " .. slot .. " is nil, must be a link or false")
end
print("slot1=" .. tostring(rec.slots[1]))
print("slot2=" .. tostring(rec.slots[2]))
print("slot16=" .. tostring(rec.slots[16]))
worn[1] = nil
now = now + 5
handler(nil, "PLAYER_EQUIPMENT_CHANGED")
rec = GearSnapDB["Tester - Placeholder"]
print("after_change slot1=" .. tostring(rec.slots[1]) .. " time=" .. rec.time)
print("records=" .. (function() local n = 0 for _ in pairs(GearSnapDB) do n = n + 1 end return n end)())
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def interface_line(path: Path) -> str:
    m = re.search(r"^## Interface: .*$", path.read_text(encoding="utf-8"), re.M)
    if not m:
        fail(f"{path} has no Interface line")
    return m.group(0)


def assert_toc() -> None:
    if interface_line(TOC) != interface_line(KK_TOC):
        fail(f"GearSnap Interface line {interface_line(TOC)!r} != KeyKit's {interface_line(KK_TOC)!r}")
    toc = TOC.read_text(encoding="utf-8")
    if not re.search(r"^## SavedVariables: GearSnapDB\s*$", toc, re.M):
        fail("GearSnap.toc must declare '## SavedVariables: GearSnapDB'")
    if re.search(r"^## (SavedVariablesPerCharacter|Dependencies|RequiredDeps|OptionalDeps):", toc, re.M):
        fail("GearSnap.toc must not declare per-character variables or dependencies")
    files = [ln.strip() for ln in toc.splitlines() if ln.strip() and not ln.startswith("##")]
    if files != ["GearSnap.lua"]:
        fail(f"GearSnap.toc must load only GearSnap.lua, got {files}")


def assert_source() -> None:
    src = LUA.read_text(encoding="utf-8")
    for token in FORBIDDEN:
        if token in src:
            fail(f"GearSnap.lua must not use {token}")
    events = sorted(re.findall(r'RegisterEvent\("([A-Z_]+)"\)', src))
    want = [
        "EQUIPMENT_SETS_CHANGED",
        "PLAYER_ENTERING_WORLD",
        "PLAYER_EQUIPMENT_CHANGED",
        "PLAYER_LOGOUT",
    ]
    if events != want:
        fail(f"GearSnap must register exactly {want}, got {events}")


def assert_behavior() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the behavior check")
        return
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "harness.lua"
        harness.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + LUA_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"lua harness failed:\n{out.stdout}\n{out.stderr}")
    lines = out.stdout.splitlines()
    want = [
        "events=EQUIPMENT_SETS_CHANGED,PLAYER_ENTERING_WORLD,PLAYER_EQUIPMENT_CHANGED,PLAYER_LOGOUT",
        "level=40 class=PALADIN race=Scourge faction=Horde time=1796691897",
        "completedQuests=50,100,96078",
        "slot1=|cff1eff00|Hitem:100:::::::::::::|h[Placeholder Helm]|h|r",
        "slot2=false",
        "slot16=|cff1eff00|Hitem:200:::::::::40:1486:::1:9999|h[Placeholder Blade]|h|r",
        "after_change slot1=false time=1796691902",
        "records=1",
    ]
    if lines != want:
        fail("lua harness output differs:\n" + "\n".join(lines))


REALM_HARNESS = r"""
function CreateFrame()
  local f = {}
  function f:RegisterEvent() end
  function f:SetScript(kind, fn) handler = fn end
  return f
end
function GetInventoryItemLink() return nil end
function UnitName() return PLAYER_NAME end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function time() return 1796691897 end
function GetRealmName() return REALM end
if NORMALIZED == "__missing__" then
  GetNormalizedRealmName = nil
else
  function GetNormalizedRealmName() return NORMALIZED end
end
dofile(LUA_PATH)
handler(nil, "PLAYER_ENTERING_WORLD")
local keys = {}
for k in pairs(GearSnapDB) do keys[#keys + 1] = k end
table.sort(keys)
print("keys=[" .. table.concat(keys, ",") .. "]")
"""


def realm_case(lua: str, realm: str, normalized: str, player: str = "Wesso") -> list[str]:
    def lit(v: str) -> str:
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'

    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "realm.lua"
        harness.write_text(
            f'LUA_PATH = {lit(LUA.as_posix())}\nREALM = {lit(realm)}\n'
            f'NORMALIZED = {lit(normalized)}\nPLAYER_NAME = {lit(player)}\n' + REALM_HARNESS,
            encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"realm harness failed:\n{out.stdout}\n{out.stderr}")
    return out.stdout.splitlines()


def assert_realm_fallback() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the realm check")
        return
    # (GetRealmName, GetNormalizedRealmName, expected keys) ; "__missing__" = the function does not exist
    cases = [
        ("Placeholder", "", "keys=[Wesso - Placeholder]"),   # normal realm: unchanged
        ("", "Back", "keys=[Wesso - Back]"),                  # Forever: GetRealmName() is ""
        ("", "", "keys=[Wesso - Forever]"),                   # both empty: constant
        ("", "__missing__", "keys=[Wesso - Forever]"),        # no GetNormalizedRealmName at all
    ]
    for realm, normalized, want in cases:
        got = realm_case(lua, realm, normalized)
        if got != [want]:
            fail(f"realm={realm!r} normalized={normalized!r}: got {got}, want {[want]}")
    got = realm_case(lua, "", "", player="")
    if got != ["keys=[]"]:
        fail(f"empty player name must save nothing, got {got}")


FALLBACK_QUEST_HARNESS = r"""
function CreateFrame()
  local f = {}
  function f:RegisterEvent() end
  function f:SetScript(kind, fn) handler = fn end
  return f
end
function GetInventoryItemLink() return nil end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function time() return 1796691897 end
function GetRealmName() return "Placeholder" end
C_QuestLog = nil
function GetQuestsCompleted() return { [96078] = true, [12] = true, [12] = true } end
dofile(LUA_PATH)
handler(nil, "PLAYER_ENTERING_WORLD")
local rec = GearSnapDB["Tester - Placeholder"]
local cq = {}
for i, id in ipairs(rec.completedQuests) do cq[i] = tostring(id) end
print("fallback_completedQuests=" .. table.concat(cq, ","))
"""


def assert_quest_fallback() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the quest fallback check")
        return
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "quests.lua"
        harness.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + FALLBACK_QUEST_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"quest fallback harness failed:\n{out.stdout}\n{out.stderr}")
    if out.stdout.splitlines() != ["fallback_completedQuests=12,96078"]:
        fail(f"quest fallback output differs:\n{out.stdout}")


def assert_toc_version() -> None:
    toc = TOC.read_text(encoding="utf-8")
    if not re.search(r"^## Version: 1\.5\s*$", toc, re.M):
        fail("GearSnap.toc Version must be 1.5 after the uiLayout snapshot")


SETS_HARNESS = r"""
local events = {}
local handler
function CreateFrame()
  local f = {}
  function f:RegisterEvent(e) events[#events + 1] = e end
  function f:SetScript(kind, fn) assert(kind == "OnEvent"); handler = fn end
  return f
end
function GetInventoryItemLink() return nil end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function GetRealmName() return "Placeholder" end
function time() return 1796691897 end
C_QuestLog = { GetAllCompletedQuestIDs = function() return {} end }
C_EquipmentSet = {
  GetEquipmentSetIDs = function() return { 7, 9 } end,
  GetEquipmentSetInfo = function(id)
    if id == 7 then return "Holy", 0, 7, true, 1, 1, 0, 0, 0 end
    if id == 9 then return "Tank", 0, 9, false, 1, 0, 1, 0, 0 end
  end,
  GetItemIDs = function(id)
    if id == 7 then
      return { [1] = 111, [2] = 0, [3] = 1, [16] = 222 }
    end
    if id == 9 then
      return { [1] = 333, [16] = 0 }
    end
  end,
}
dofile(LUA_PATH)
table.sort(events)
print("events=" .. table.concat(events, ","))
handler(nil, "PLAYER_ENTERING_WORLD")
local rec = GearSnapDB["Tester - Placeholder"]
assert(rec.sets, "sets missing")
local holy = rec.sets["Holy"]
assert(holy, "Holy set missing")
print("holy1=" .. tostring(holy[1]))
print("holy2=" .. tostring(holy[2]))
print("holy3=" .. tostring(holy[3]))
print("holy16=" .. tostring(holy[16]))
print("tank1=" .. tostring(rec.sets["Tank"][1]))
print("tank16=" .. tostring(rec.sets["Tank"][16]))
handler(nil, "EQUIPMENT_SETS_CHANGED")
print("sets_ok=1")
"""


NO_SETS_API_HARNESS = r"""
local handler
function CreateFrame()
  local f = {}
  function f:RegisterEvent() end
  function f:SetScript(kind, fn) handler = fn end
  return f
end
function GetInventoryItemLink() return "|cff1eff00|Hitem:100:::::::::::::|h[Helm]|h|r" end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function GetRealmName() return "Placeholder" end
function time() return 1796691897 end
C_QuestLog = { GetAllCompletedQuestIDs = function() return {} end }
C_EquipmentSet = nil
dofile(LUA_PATH)
handler(nil, "PLAYER_ENTERING_WORLD")
local rec = GearSnapDB["Tester - Placeholder"]
assert(rec.slots[1], "equipped slots still saved")
print("no_api_sets=" .. tostring(rec.sets == nil or next(rec.sets) == nil))
print("no_api_ok=1")
"""


def assert_equipment_sets() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the equipment-set check")
        return
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "sets.lua"
        harness.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + SETS_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"equipment-set harness failed:\n{out.stdout}\n{out.stderr}")
    lines = out.stdout.splitlines()
    want = [
        "events=EQUIPMENT_SETS_CHANGED,PLAYER_ENTERING_WORLD,PLAYER_EQUIPMENT_CHANGED,PLAYER_LOGOUT",
        "holy1=111",
        "holy2=false",
        "holy3=false",
        "holy16=222",
        "tank1=333",
        "tank16=false",
        "sets_ok=1",
    ]
    if lines != want:
        fail("equipment-set harness output differs:\n" + "\n".join(lines))


def assert_missing_equipment_set_api() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the missing C_EquipmentSet check")
        return
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "nosets.lua"
        harness.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + NO_SETS_API_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"missing C_EquipmentSet harness failed:\n{out.stdout}\n{out.stderr}")
    if out.stdout.splitlines() != ["no_api_sets=true", "no_api_ok=1"]:
        fail(f"missing C_EquipmentSet output differs:\n{out.stdout}")


LOGOUT_HARNESS = r"""
function CreateFrame()
  local f = {}
  function f:RegisterEvent() end
  function f:SetScript(kind, fn) handler = fn end
  return f
end
local loaded = true
local worn = { [1] = "|cff1eff00|Hitem:7719:::::::::::::|h[Placeholder Helm]|h|r",
               [16] = "|cff1eff00|Hitem:287005:::::::::::::|h[Placeholder Blade]|h|r" }
function GetInventoryItemLink(unit, slot) if not loaded then return nil end return worn[slot] end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 43 end
function GetRealmName() return "" end
local now = 1797030849
function time() return now end
C_QuestLog = { GetAllCompletedQuestIDs = function() if not loaded then return {} end return { 2, 8, 96078 } end }
C_EquipmentSet = {
  GetEquipmentSetIDs = function() return { 1, 2 } end,
  GetEquipmentSetInfo = function(id) return ({ "Holy", "Retribution" })[id] end,
  GetItemIDs = function(id) if not loaded then return {} end return { [1] = 7719, [16] = 287005 } end,
}
dofile(LUA_PATH)
local key = "Tester - Forever"
local function summary(tag)
  local rec = GearSnapDB[key]
  local wornN, setN = 0, 0
  for slot = 1, 19 do if rec.slots[slot] then wornN = wornN + 1 end end
  for _, set in pairs(rec.sets or {}) do for slot = 1, 19 do if set[slot] then setN = setN + 1 end end end
  print(string.format("%s worn=%d sets=%d completed=%d time=%d",
    tag, wornN, setN, #rec.completedQuests, rec.time))
end
handler(nil, "PLAYER_ENTERING_WORLD")
summary("login")
-- Real logout: the character is already unloaded, so gear, sets and completed quests read empty.
loaded = false
now = 1797033586
handler(nil, "PLAYER_LOGOUT")
summary("logout_unloaded")
-- Back in the world with nothing readable and no earlier data for another character: still saved.
GearSnapDB = {}
handler(nil, "PLAYER_ENTERING_WORLD")
summary("fresh_empty")
-- A real change to an empty set of gear is still recorded once data is readable again.
loaded = true
for k in pairs(worn) do worn[k] = nil end
C_EquipmentSet.GetItemIDs = function() return {} end
handler(nil, "PLAYER_EQUIPMENT_CHANGED")
summary("unequipped_all_but_quests")
"""


def assert_logout_keeps_last_good() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the logout check")
        return
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "logout.lua"
        harness.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + LOGOUT_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"logout harness failed:\n{out.stdout}\n{out.stderr}")
    want = [
        "login worn=2 sets=4 completed=3 time=1797030849",
        "logout_unloaded worn=2 sets=4 completed=3 time=1797030849",
        "fresh_empty worn=0 sets=0 completed=0 time=1797033586",
        "unequipped_all_but_quests worn=0 sets=0 completed=3 time=1797033586",
    ]
    if out.stdout.splitlines() != want:
        fail("logout harness output differs:\n" + out.stdout)


UI_LAYOUT_HARNESS = r"""
-- Every frame method GearSnap may call. Anything else (SetPoint, Hide, ...) is recorded as a violation.
local READ_METHODS = { GetRect = true, GetEffectiveScale = true, IsVisible = true, IsShown = true,
                       GetPoint = true, GetName = true }
local violations = {}
local readable = true
local function make_frame(name, o)
  local f = { parent = o.parent }
  local m = {}
  function m.GetRect()
    if o.broken then error("GetRect failed") end
    if not readable or not o.rect then return nil end
    return o.rect[1], o.rect[2], o.rect[3], o.rect[4]
  end
  function m.GetEffectiveScale() return o.scale or UI_SCALE end
  function m.IsVisible() return o.visible and true or false end
  function m.IsShown() return o.visible and true or false end
  function m.GetPoint() if o.point then return unpack(o.point) end end
  function m.GetName() return name end
  setmetatable(f, { __index = function(_, k)
    if READ_METHODS[k] then return m[k] end
    if type(k) == "string" and k:match("^[A-Z]") then
      violations[#violations + 1] = name .. ":" .. k
      return function() error("forbidden " .. k) end
    end
  end })
  return f
end

local handler, timer_delay, timer_fn
local printed = {}
function CreateFrame()
  local f = {}
  function f:RegisterEvent() end
  function f:SetScript(kind, fn) handler = fn end
  return f
end
function GetInventoryItemLink() return "|cff1eff00|Hitem:100:::::::::::::|h[Helm]|h|r" end
function UnitName() return "Tester" end
function UnitClass() return "Paladin", "PALADIN" end
function UnitRace() return "Undead", "Scourge" end
function UnitFactionGroup() return "Horde" end
function UnitLevel() return 40 end
function GetRealmName() return "" end
local now = 1797030849
function time() return now end
C_QuestLog = { GetAllCompletedQuestIDs = function() return { 1 } end }
C_Timer = { After = function(delay, fn) timer_delay, timer_fn = delay, fn end }
SlashCmdList = {}
function print(msg) printed[#printed + 1] = msg end
unpack = unpack or table.unpack
UIParent = make_frame("UIParent", { rect = { 0, 0, 1, 1 } })
function GetScreenWidth() return SCREEN_W end
function GetScreenHeight() return SCREEN_H end
if PHYS then
  function GetPhysicalScreenSize() return PHYS_W, PHYS_H end
else
  GetPhysicalScreenSize = nil
end
-- K = 2 frame: its own scale is twice UIParent's, so its GetRect is half size in UIParent units.
local K2 = UI_SCALE * 2
local bar7 = make_frame("ElvUI_Bar7", { visible = true })
local shiftBar = make_frame("ElvUI_StanceBar", { visible = true })
local petBar = make_frame("ElvUI_BarPet", { visible = false })
ShiftAB = make_frame("ShiftAB", { rect = { 195, 4, 120, 30 }, visible = false })
ElvAB_7 = make_frame("ElvAB_7", { rect = { 154, 4, 160, 40 }, visible = false, parent = bar7 })
PetAB = make_frame("PetAB", { rect = { 195, 4, 100, 30 }, visible = true })
Broken = make_frame("Broken", { broken = true })
DetailsBaseFrame1 = make_frame("DetailsBaseFrame1", { rect = { 33.33, 50, 100, 60.04 }, scale = K2, visible = true,
  point = { "BOTTOMRIGHT", UIParent, "BOTTOMRIGHT", -12.25, 40 } })
MinimapCluster = make_frame("MinimapCluster", { visible = true })  -- no rect yet: skipped
if WITH_ELVUI then
  ElvUI = { {
    CreatedMovers = {
      ShiftAB = { parent = shiftBar },
      ElvAB_7 = {},                -- parent read from the mover itself
      PetAB = { parent = petBar },
      Broken = { parent = bar7 },  -- GetRect errors: skipped
      Missing = { parent = bar7 }, -- no global frame: skipped
    },
    db = { movers = { ShiftAB = "BOTTOM,ElvUIParent,BOTTOM,255,4", ElvAB_7 = "BOTTOM,ElvUIParent,BOTTOM,234,4" },
           general = { UIScale = UI_SCALE } },
  } }
end

dofile(LUA_PATH)
local key = "Tester - Forever"
local function dump(tag)
  local ui = GearSnapDB[key].uiLayout
  if not ui then print_out(tag .. " uiLayout=nil") return end
  print_out(string.format("%s time=%d uiScale=%g screen=%gx%g phys=%sx%s elvUIScale=%s", tag, ui.time, ui.uiScale,
    ui.screenWidth, ui.screenHeight, tostring(ui.physWidth), tostring(ui.physHeight), tostring(ui.elvUIScale)))
  local names = {}
  for n in pairs(ui.frames) do names[#names + 1] = n end
  table.sort(names)
  for _, n in ipairs(names) do
    local f = ui.frames[n]
    print_out(string.format("  %s %g,%g,%g,%g shown=%s mover=%s anchor=%s", n, f.left, f.bottom, f.width, f.height,
      tostring(f.shown), tostring(f.moverShown), tostring(f.anchor)))
  end
end

handler(nil, "PLAYER_ENTERING_WORLD")
print_out("timer_delay=" .. tostring(timer_delay))
dump("before_timer")
timer_fn()
dump("after_timer")
now = now + 5
handler(nil, "PLAYER_EQUIPMENT_CHANGED")
print_out("kept_after_gear_change=" .. tostring(GearSnapDB[key].uiLayout.time == 1797030849))
SlashCmdList.GEARSNAPUIAUDIT("")
print_out("slash=" .. tostring(SLASH_GEARSNAPUIAUDIT1) .. " print=" .. tostring(printed[#printed]))
print_out("slash_time=" .. GearSnapDB[key].uiLayout.time)
readable = false
now = now + 5
handler(nil, "PLAYER_LOGOUT")
print_out("logout_unreadable_time=" .. GearSnapDB[key].uiLayout.time)
readable = true
handler(nil, "PLAYER_LOGOUT")
print_out("logout_readable_time=" .. GearSnapDB[key].uiLayout.time)
print_out("violations=" .. table.concat(violations, ","))
"""


def ui_layout_case(lua: str, ui_scale: float, screen: tuple, phys: tuple | None, elvui: bool) -> list[str]:
    prelude = (
        f'LUA_PATH = "{LUA.as_posix()}"\nUI_SCALE = {ui_scale}\nSCREEN_W = {screen[0]}\nSCREEN_H = {screen[1]}\n'
        f'PHYS = {"true" if phys else "false"}\nPHYS_W = {phys[0] if phys else 0}\nPHYS_H = {phys[1] if phys else 0}\n'
        f'WITH_ELVUI = {"true" if elvui else "false"}\nlocal real_print = print\nfunction print_out(s) real_print(s) end\n'
    )
    with tempfile.TemporaryDirectory() as td:
        harness = Path(td) / "layout.lua"
        harness.write_text(prelude + UI_LAYOUT_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(harness)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"uiLayout harness failed:\n{out.stdout}\n{out.stderr}")
    return out.stdout.splitlines()


def assert_ui_layout() -> None:
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        print("test-gearsnap: lua not found, skipping the uiLayout check")
        return
    # Same frames at UI scale 0.4 (4K) and 0.71 (1080p): GetRect values are already in UIParent units for
    # frames at UIParent scale, and the K=2 Details frame doubles at both scales.
    for scale, screen, phys in ((0.4, (9600, 5400), (3840, 2160)), (0.71, (2704.2, 1521.1), (1920, 1080))):
        got = ui_layout_case(lua, scale, screen, phys, elvui=True)
        want = [
            "timer_delay=1",
            "before_timer uiLayout=nil",
            f"after_timer time=1797030849 uiScale={scale:g} screen={screen[0]:g}x{screen[1]:g} "
            f"phys={phys[0]}x{phys[1]} elvUIScale={scale:g}",
            "  DetailsBaseFrame1 66.7,100,200,120.1 shown=true mover=false anchor=BOTTOMRIGHT,UIParent,BOTTOMRIGHT,-12.2,40",
            "  ElvAB_7 154,4,160,40 shown=true mover=false anchor=BOTTOM,ElvUIParent,BOTTOM,234,4",
            "  PetAB 195,4,100,30 shown=false mover=true anchor=nil",
            "  ShiftAB 195,4,120,30 shown=true mover=false anchor=BOTTOM,ElvUIParent,BOTTOM,255,4",
            "kept_after_gear_change=true",
            "slash=/uiaudit print=GearSnap: captured 4 frames, 1 visible overlaps",
            "slash_time=1797030854",
            "logout_unreadable_time=1797030854",
            "logout_readable_time=1797030859",
            "violations=",
        ]
        if got != want:
            fail(f"uiLayout harness at {scale} differs:\n" + "\n".join(got))
    # No ElvUI and no GetPhysicalScreenSize: standalone frames only, optional fields omitted, nothing errors.
    got = ui_layout_case(lua, 0.71, (2704.2, 1521.1), None, elvui=False)
    want_head = [
        "timer_delay=1",
        "before_timer uiLayout=nil",
        "after_timer time=1797030849 uiScale=0.71 screen=2704.2x1521.1 phys=nilxnil elvUIScale=nil",
        "  DetailsBaseFrame1 66.7,100,200,120.1 shown=true mover=false anchor=BOTTOMRIGHT,UIParent,BOTTOMRIGHT,-12.2,40",
        "kept_after_gear_change=true",
        "slash=/uiaudit print=GearSnap: captured 1 frames, 0 visible overlaps",
    ]
    if got[:len(want_head)] != want_head or got[-1] != "violations=":
        fail("uiLayout harness without ElvUI differs:\n" + "\n".join(got))


def main() -> None:
    assert_toc()
    assert_toc_version()
    assert_source()
    assert_behavior()
    assert_realm_fallback()
    assert_quest_fallback()
    assert_equipment_sets()
    assert_missing_equipment_set_api()
    assert_logout_keeps_last_good()
    assert_ui_layout()
    print("test-gearsnap: ok")

if __name__ == "__main__":
    main()

