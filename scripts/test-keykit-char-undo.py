#!/usr/bin/env python3
"""Stub-API test: Undo from character A stays disabled on character B.

Mirrors KeyKit.lua ADDON_LOADED migration + OnShow/Undo enable rules.
Also asserts the live KeyKit.lua source still encodes those rules.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "KeyKit.lua"


def migrate(account: dict, char: dict | None = None) -> tuple[dict, dict]:
    """ADDON_LOADED: drop account-wide undo/direct/barsPlaced; init per-char."""
    account = dict(account)
    account["undo"] = None
    account["direct"] = None
    account["barsPlaced"] = None
    account.pop("undo", None)
    account.pop("direct", None)
    account.pop("barsPlaced", None)
    char = dict(char or {})
    char.setdefault("direct", {})
    char.setdefault("barsPlaced", {})
    return account, char


def char_id(name: str, realm: str) -> str:
    return f"{name}-{realm}"


def apply_snapshot(char: dict, identity: str, profile: str = "test") -> dict:
    snap = {"profile": profile, "char": identity, "keys": {}, "slots": {}, "direct": dict(char.get("direct") or {})}
    char["undo"] = snap
    return snap


def undo_usable(char: dict, identity: str) -> bool:
    snap = char.get("undo")
    return snap is not None and snap.get("char") == identity


def undo(char: dict, identity: str) -> bool:
    """Return True if Undo ran; False if refused (mismatch or missing)."""
    if not undo_usable(char, identity):
        return False
    char["undo"] = None
    return True


def assert_source() -> None:
    src = KEYKIT.read_text(encoding="utf-8")
    checks = [
        (r"SavedVariablesPerCharacter", "toc mention is separate; source must use KeyKitCharDB"),
        (r"KeyKitCharDB", "per-character SavedVariables table"),
        (r"KeyKitDB\.undo\s*=\s*nil", "drop account undo without copying"),
        (r"KeyKitDB\.direct\s*=\s*nil", "drop account direct without copying"),
        (r"KeyKitDB\.barsPlaced\s*=\s*nil", "drop account barsPlaced without copying"),
        (r"snap\.char\s*=\s*CharId\(\)|char\s*=\s*CharId\(\)", "stamp Apply snapshot with character id"),
        (r"function UndoUsable|UndoUsable\(\)", "shared enable/disable gate"),
        (r"if not UndoUsable\(\)", "Undo refuses a character mismatch"),
    ]
    # KeyKitCharDB and drop/stamp checks against KeyKit.lua
    required = [
        ("KeyKitCharDB", "KeyKitCharDB"),
        ("KeyKitDB.undo = nil", "drop undo"),
        ("KeyKitDB.direct = nil", "drop direct"),
        ("KeyKitDB.barsPlaced = nil", "drop barsPlaced"),
        ("char = CharId()", "stamp snap.char"),
        ("UndoUsable", "UndoUsable"),
        ("if not UndoUsable()", "Undo refuses mismatch"),
    ]
    for needle, label in required:
        if needle not in src:
            raise AssertionError(f"KeyKit.lua missing {label!r} ({needle!r})")
    toc = (ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "KeyKit.toc").read_text(encoding="utf-8")
    if "SavedVariablesPerCharacter: KeyKitCharDB" not in toc:
        raise AssertionError("KeyKit.toc missing SavedVariablesPerCharacter: KeyKitCharDB")
    _ = checks  # documented intent; required list is the hard gate


def main() -> int:
    assert_source()

    # Legacy account DB still has undo from an unknown character.
    account = {
        "personal": [],
        "clearBars": True,
        "placeholders": True,
        "undo": {"profile": "old", "char": None, "keys": {"1": "ACTIONBUTTON1"}},
        "direct": {"ALT-H": True},
        "barsPlaced": {"bar1": "4full"},
    }
    account, char_a = migrate(account)
    assert "undo" not in account and "direct" not in account and "barsPlaced" not in account
    assert char_a.get("undo") is None, "migration must not copy account undo into KeyKitCharDB"

    id_a = char_id("Alice", "RealmOne")
    id_b = char_id("Bob", "RealmOne")
    apply_snapshot(char_a, id_a, profile="Balance druid, level 10-11")

    assert undo_usable(char_a, id_a), "same character must enable Undo"
    assert not undo_usable(char_a, id_b), "character B must leave Undo disabled for A's snapshot"

    # Per-character storage: B has its own empty table (WoW loads a different KeyKitCharDB).
    _, char_b = migrate({"personal": []}, {})
    # Even if B somehow saw A's snap object, mismatch still disables Undo.
    char_b["undo"] = dict(char_a["undo"])
    assert not undo_usable(char_b, id_b)
    assert undo(char_b, id_b) is False, "Undo must refuse a character mismatch"
    assert char_b["undo"] is not None, "refused Undo must leave the foreign snapshot alone"

    assert undo(char_a, id_a) is True
    assert char_a.get("undo") is None

    print("ok: migration drops account undo; snapshot from A leaves Undo disabled on B")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
