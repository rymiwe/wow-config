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
function UnitLevel() return 40 end
function GetRealmName() return "Placeholder" end
function time() return now end
dofile(LUA_PATH)
table.sort(events)
print("events=" .. table.concat(events, ","))
handler(nil, "PLAYER_ENTERING_WORLD")
local rec = GearSnapDB["Tester - Placeholder"]
assert(rec, "record missing")
print(string.format("level=%s class=%s time=%s", rec.level, rec.class, rec.time))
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
    want = ["PLAYER_ENTERING_WORLD", "PLAYER_EQUIPMENT_CHANGED", "PLAYER_LOGOUT"]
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
        "events=PLAYER_ENTERING_WORLD,PLAYER_EQUIPMENT_CHANGED,PLAYER_LOGOUT",
        "level=40 class=PALADIN time=1796691897",
        "slot1=|cff1eff00|Hitem:100:::::::::::::|h[Placeholder Helm]|h|r",
        "slot2=false",
        "slot16=|cff1eff00|Hitem:200:::::::::40:1486:::1:9999|h[Placeholder Blade]|h|r",
        "after_change slot1=false time=1796691902",
        "records=1",
    ]
    if lines != want:
        fail("lua harness output differs:\n" + "\n".join(lines))


def main() -> None:
    assert_toc()
    assert_source()
    assert_behavior()
    print("test-gearsnap: ok")


if __name__ == "__main__":
    main()
