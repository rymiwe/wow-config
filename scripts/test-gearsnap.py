#!/usr/bin/env python3
"""GearSnap: toc matches KeyKit's, only the three save events, no UI/network/item moves, and the snapshot shape."""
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
    "SecureActionButtonTemplate", "InCombatLockdown", "C_Timer", "SlashCmdList", "CreateFont",
    "CreateTexture", "CreateFontString", "SetPoint", "Show(", "ChatFrame", "print(", "loadstring", "require",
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
    if not re.search(r"^## Version: 1\.4\s*$", toc, re.M):
        fail("GearSnap.toc Version must be 1.4 after the logout empty-read guard")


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
    print("test-gearsnap: ok")

if __name__ == "__main__":
    main()

