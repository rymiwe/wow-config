#!/usr/bin/env python3
"""Fail-first: Apply deny list must not block profile-owned Mouse 4/5 binds.

Mirrors KeyKit.lua BIND_ALWAYS_DENY vs BIND_TEMPLATE_DENY + SoftSetBinding/SetOne.
Also greps the live KeyKit.lua source for the same split.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "KeyKit.lua"

# Mirrors KeyKit.lua
BIND_ALWAYS_DENY = {"BUTTON3"}
BIND_TEMPLATE_DENY = {"BUTTON3", "BUTTON4", "BUTTON5", "SHIFT-BUTTON3", "CTRL-BUTTON3", "CTRL-SPACE"}


def soft_set_binding(key: str) -> bool:
    """Template/bar unbind path: denied for M3/M4/M5/Shift-M3."""
    return key not in BIND_TEMPLATE_DENY


def set_one(key: str) -> bool:
    """Profile bind path: only BUTTON3 is denied; YAML Mouse 4/5 apply."""
    return key not in BIND_ALWAYS_DENY


def assert_source() -> None:
    src = KEYKIT.read_text(encoding="utf-8")
    required = [
        ("BIND_ALWAYS_DENY", "always-deny table"),
        ("BIND_TEMPLATE_DENY", "template-deny table"),
        ("BUTTON3 = true", "BUTTON3 denied"),
        ("SoftSetBinding", "template path helper"),
        ("function SetOne", "profile bind helper"),
    ]
    for needle, label in required:
        if needle not in src:
            raise AssertionError(f"KeyKit.lua missing {label!r} ({needle!r})")
    # SetOne must check ALWAYS deny, not the full template set.
    set_one_fn = re.search(
        r"local function SetOne\(key, kind, value\)\n(.*?)\nend",
        src,
        re.S,
    )
    if not set_one_fn:
        raise AssertionError("could not find SetOne in KeyKit.lua")
    body = set_one_fn.group(1)
    if "BIND_TEMPLATE_DENY" in body:
        raise AssertionError("SetOne must not use BIND_TEMPLATE_DENY (blocks Mage M4/M5)")
    if "BIND_ALWAYS_DENY" not in body:
        raise AssertionError("SetOne must use BIND_ALWAYS_DENY")
    soft = re.search(
        r"local function SoftSetBinding\(key, cmd\)\n(.*?)\nend",
        src,
        re.S,
    )
    if not soft or "BIND_TEMPLATE_DENY" not in soft.group(1):
        raise AssertionError("SoftSetBinding must use BIND_TEMPLATE_DENY")
    # CTRL-BUTTON3 and CTRL-SPACE are template-deny only (never always-deny).
    tmpl = re.search(
        r"local BIND_TEMPLATE_DENY = \{([^}]*)\}",
        src,
        re.S,
    )
    if not tmpl or '["CTRL-BUTTON3"] = true' not in tmpl.group(1):
        raise AssertionError(
            "BIND_TEMPLATE_DENY must contain [\"CTRL-BUTTON3\"] = true"
        )
    if '["CTRL-SPACE"] = true' not in tmpl.group(1):
        raise AssertionError(
            "BIND_TEMPLATE_DENY must contain [\"CTRL-SPACE\"] = true"
        )
    always = re.search(
        r"local BIND_ALWAYS_DENY = \{([^}]*)\}",
        src,
        re.S,
    )
    if not always:
        raise AssertionError("could not find BIND_ALWAYS_DENY in KeyKit.lua")
    if "CTRL-BUTTON3" in always.group(1):
        raise AssertionError(
            "BIND_ALWAYS_DENY must not contain CTRL-BUTTON3"
        )
    if "CTRL-SPACE" in always.group(1):
        raise AssertionError(
            "BIND_ALWAYS_DENY must not contain CTRL-SPACE"
        )


def undo_clear(key: str) -> bool:
    """Undo empty-snapshot clear: only BUTTON3 denied (not template deny)."""
    return key not in BIND_ALWAYS_DENY


def main() -> int:
    assert_source()
    # Profile-owned mouse binds must apply (Druid BUTTON5, Mage BUTTON4, etc.).
    for key in ("BUTTON4", "BUTTON5", "SHIFT-BUTTON3", "CTRL-BUTTON3", "CTRL-SPACE"):
        if not set_one(key):
            raise AssertionError(f"SetOne wrongly denies profile key {key}")
        if soft_set_binding(key):
            raise AssertionError(f"SoftSetBinding must deny template path for {key}")
        if not undo_clear(key):
            raise AssertionError(f"Undo must clear profile-owned {key} from snapshot")
    if set_one("BUTTON3"):
        raise AssertionError("SetOne must always deny BUTTON3")
    if soft_set_binding("BUTTON3"):
        raise AssertionError("SoftSetBinding must deny BUTTON3")
    if undo_clear("BUTTON3"):
        raise AssertionError("Undo must not clear BUTTON3")
    # Ordinary keys unchanged.
    if not set_one("1") or not soft_set_binding("1"):
        raise AssertionError("key 1 must remain bindable on both paths")
    # Undo clear path in source must not use SoftSetBinding (template deny).
    src = KEYKIT.read_text(encoding="utf-8")
    undo_fn = re.search(r"local function Undo\(\)\n(.*?)\nend", src, re.S)
    if not undo_fn:
        raise AssertionError("could not find Undo in KeyKit.lua")
    body = undo_fn.group(1)
    if "SoftSetBinding(key)" in body:
        raise AssertionError("Undo clear must not SoftSetBinding (blocks M4/M5 restore)")
    if "BIND_ALWAYS_DENY" not in body:
        raise AssertionError("Undo clear must gate on BIND_ALWAYS_DENY only")
    print("test-keykit-mouse-deny: ok")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
