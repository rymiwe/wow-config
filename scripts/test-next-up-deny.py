#!/usr/bin/env python3
"""NextUp is advice-only: deny-list over every NextUp file (addon Lua and the Python tools).

One press, one cast: nothing here may click, cast, target, accept or complete a quest, touch the
auction house, move items, send chat, rebind keys, or reload the UI. The Python side may read saved
files and write one data file; it may not open a network connection, run a program, or write under WTF.
Expected to FAIL until the NextUp files exist, and to keep covering every new NextUp file after that.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "_forever_" / "Interface" / "AddOns" / "NextUp"

LUA_FORBIDDEN = [
    "Click", "RegisterForClicks", "CastSpell", "CastSpellByName", "CastSpellByID", "UseAction", "UseItemByName",
    "SecureActionButtonTemplate", "SecureHandlerBaseTemplate", "SecureHandlerStateTemplate", "SecureUnitButtonTemplate",
    "InsecureActionButtonTemplate", "SetAttribute", "RegisterStateDriver", "RunMacro", "RunMacroText", "SetBinding",
    "AcceptQuest", "CompleteQuest", "GetQuestReward", "AbandonQuest", "SelectGossipOption", "SelectGossipAvailableQuest",
    "SelectGossipActiveQuest", "SelectAvailableQuest", "SelectActiveQuest", "TargetUnit", "TargetByName", "AssistUnit",
    "FollowUnit", "InteractUnit", "AutoLootMobLoot", "UseContainerItem", "PickupContainerItem", "PickupInventoryItem",
    "PickupItem", "EquipItemByName", "AutoEquipCursorItem", "BuyMerchantItem", "SellContainerItem", "PlaceAuctionBid",
    "StartAuction", "PostAuction", "CancelAuction", "C_AuctionHouse", "SendChatMessage", "SendAddonMessage", "C_ChatInfo", "ReloadUI",
    "ConsoleExec", "loadstring", "setfenv", "getfenv", "require", "dofile", "loadfile", "io", "os",
]
# fix 8: a click may fill the auction house search box and start the search (AuctionHouseFrame.SearchBar, BrowseName,
# AuctionFrameBrowse_Search, Auctionator's search call) and nothing more: no identifier that bids, buys out, buys or posts.
LUA_PURCHASE_NAME = re.compile(r"[A-Za-z0-9_]*(?:Bid|Buyout|BuyOut|Buy[A-Z]|Purchase)[A-Za-z0-9_]*")
PY_FORBIDDEN_IMPORTS = [
    "socket", "ssl", "http", "urllib", "requests", "ftplib", "smtplib", "subprocess", "ctypes", "pyautogui", "pynput",
    "keyboard", "win32api", "win32gui", "multiprocessing", "asyncio", "sched", "threading", "signal",
]


def fail(msg: str) -> None:
    raise AssertionError(msg)


def lua_files() -> list[Path]:
    if not ADDON.is_dir():
        fail(f"{ADDON} does not exist: the NextUp addon is missing")
    files = sorted(p for p in ADDON.glob("*.lua") if p.name != "NextUpData.lua")
    if not any(p.name == "NextUp.lua" for p in files):
        fail("NextUp.lua is missing")
    return files


def python_files() -> list[Path]:
    files = [ROOT / "scripts" / "next-up-handoff.py", ROOT / "scripts" / "next-up-watch.py"]
    files += sorted((ROOT / "tools").glob("next_up*.py"))
    cli = ROOT / "tools" / "next-up"
    if cli.exists():
        files.append(cli)
    for p in files:
        if not p.is_file():
            fail(f"{p} is missing")
    return files


def strip_lua_comments(src: str) -> str:
    src = re.sub(r"--\[\[.*?\]\]", "", src, flags=re.S)
    return re.sub(r"--[^\n]*", "", src)


def strip_lua_strings(src: str) -> str:
    src = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', src)
    return re.sub(r"'(?:\\.|[^'\\\n])*'", "''", src)


def check_lua(path: Path) -> None:
    text = strip_lua_comments(path.read_text(encoding="utf-8"))
    code = strip_lua_strings(text)
    for token in LUA_FORBIDDEN:
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])", code):
            fail(f"{path.name} must not use {token}")
    for m in LUA_PURCHASE_NAME.finditer(code):
        fail(f"{path.name} uses {m.group(0)}: no bidding, buying out, buying or posting, only searching")
    for m in re.finditer(r"[A-Za-z0-9_]*(?:Click|Cast|Secure)[A-Za-z0-9_]*", text):
        fail(f"{path.name} uses {m.group(0)}: click, cast and secure names are never allowed, even in strings")


def check_python(path: Path) -> None:
    src = path.read_text(encoding="utf-8")
    for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z0-9_.]+)", src, re.M):
        root = m.group(1).split(".")[0]
        if root in PY_FORBIDDEN_IMPORTS:
            fail(f"{path.name} must not import {root}")
    for token in ("os.system", "os.popen", "os.exec", "os.spawn", "__import__", "eval(", "exec("):
        if token in src:
            fail(f"{path.name} must not use {token}")
    for m in re.finditer(r"""['"]([^'"\n]*(?:\\|/)WTF(?:\\|/)[^'"\n]*)['"]""", src):
        fail(f"{path.name} names a WTF path in a literal: {m.group(1)!r}")


def check_checker_catches_violations() -> None:
    """The checker itself must flag a click, a cast and a quest accept (no vacuous pass)."""
    for bad in ("btn:Click()", "CastSpellByName('x')", "AcceptQuest()", "C_AuctionHouse.PostItem()", "PostAuction()", "CancelAuction(1)",
                "AuctionHouseFrame.BuyoutFrame:Show()", "AuctionHouseFrame.BidFrame:Hide()",
                "AuctionHouseFrame.CommoditiesBuyFrame:Show()", "x:PurchaseItem()",
                "local f = CreateFrame('Button', nil, nil, 'SecureActionButtonTemplate')"):
        tmp = ROOT / "scripts" / ".next-up-deny-selfcheck.lua"
        tmp.write_text(bad + "\n", encoding="utf-8")
        try:
            try:
                check_lua(tmp)
            except AssertionError:
                continue
            fail(f"deny-list did not flag {bad!r}")
        finally:
            tmp.unlink()


def main() -> None:
    check_checker_catches_violations()
    lua = lua_files()
    py = python_files()
    for p in lua:
        check_lua(p)
    for p in py:
        check_python(p)
    print(f"test-next-up-deny: ok ({len(lua)} lua, {len(py)} python files)")


if __name__ == "__main__":
    main()
