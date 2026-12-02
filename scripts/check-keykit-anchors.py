#!/usr/bin/env python3
"""Lint KeyKit bar/stance/pet anchors and tracked ElvUI movers.

Fails if:
  - A BAR_SETUP / STANCE_AT / PET_AT string is not POINT,ElvUIParent,POINT,x,y
    with POINT in the allowed edge set (no CENTER,CENTER).
  - A tracked Forever ElvUI.lua mover for KeyKit bars, stance, pet, minimap,
    or chat uses a non-edge point or a parent that is not ElvUIParent /
    UIParent / a stable ElvUI holder.

Unit-frame movers (ElvUF_*) are ignored.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "KeyKit.lua"
ELVUI_SV = ROOT / "_forever_" / "WTF" / "Account" / "RYMIWE" / "SavedVariables" / "ElvUI.lua"

POINTS = frozenset({
    "BOTTOM", "BOTTOMLEFT", "BOTTOMRIGHT",
    "TOP", "TOPLEFT", "TOPRIGHT",
    "LEFT", "RIGHT",
})
# CENTER alone as a point is rejected (spec: no CENTER,CENTER).
PARENTS_OK = frozenset({
    "ElvUIParent", "UIParent",
    "LeftChatPanel", "RightChatPanel",
    "ElvUI_MinimapHolder", "Minimap", "MinimapCluster",
})

MOVER_KEYS = frozenset({
    "ElvAB_1", "ElvAB_2", "ElvAB_3", "ElvAB_4", "ElvAB_5",
    "ElvAB_6", "ElvAB_7", "ElvAB_8", "ElvAB_9", "ElvAB_10",
    "ShiftAB", "PetAB",
    "MinimapMover", "LeftChatMover", "RightChatMover", "MicrobarMover",
})

ANCHOR_RE = re.compile(
    r'^(BOTTOM|BOTTOMLEFT|BOTTOMRIGHT|TOP|TOPLEFT|TOPRIGHT|LEFT|RIGHT),'
    r'ElvUIParent,'
    r'(BOTTOM|BOTTOMLEFT|BOTTOMRIGHT|TOP|TOPLEFT|TOPRIGHT|LEFT|RIGHT),'
    r'-?\d+(?:\.\d+)?,'
    r'-?\d+(?:\.\d+)?$'
)
MOVER_LINE = re.compile(
    r'\["([^"]+)"\]\s*=\s*"([^"]+)"'
)
BAR_FULL = re.compile(
    r'\b(full4|full|compact)\s*=\s*"([^"]+)"'
)
STANCE_AT = re.compile(
    r'STANCE_AT\s*=\s*\{\s*full\s*=\s*"([^"]+)"\s*,\s*compact\s*=\s*"([^"]+)"\s*,\s*full4\s*=\s*"([^"]+)"'
)
PET_AT = re.compile(r'PET_AT\s*=\s*"([^"]+)"')


def check_anchor(label: str, value: str, errors: list[str]) -> None:
    if not ANCHOR_RE.match(value):
        errors.append(f"{label}: bad anchor {value!r} (want POINT,ElvUIParent,POINT,x,y with edge POINT)")


def check_keykit(errors: list[str]) -> None:
    text = KEYKIT.read_text(encoding="utf-8")
    for m in BAR_FULL.finditer(text):
        check_anchor(f"KeyKit BAR_SETUP {m.group(1)}", m.group(2), errors)
    sm = STANCE_AT.search(text)
    if not sm:
        errors.append("KeyKit: STANCE_AT full/compact/full4 not found")
    else:
        check_anchor("KeyKit STANCE_AT.full", sm.group(1), errors)
        check_anchor("KeyKit STANCE_AT.compact", sm.group(2), errors)
        check_anchor("KeyKit STANCE_AT.full4", sm.group(3), errors)
    pm = PET_AT.search(text)
    if not pm:
        errors.append("KeyKit: PET_AT not found")
    else:
        check_anchor("KeyKit PET_AT", pm.group(1), errors)


def check_elvui_sv(errors: list[str]) -> None:
    if not ELVUI_SV.exists():
        errors.append(f"missing {ELVUI_SV.relative_to(ROOT)}")
        return
    text = ELVUI_SV.read_text(encoding="utf-8")
    for m in MOVER_LINE.finditer(text):
        name, value = m.group(1), m.group(2)
        if name.startswith("ElvUF_"):
            continue
        if name not in MOVER_KEYS:
            continue
        parts = value.split(",")
        if len(parts) != 5:
            errors.append(f"ElvUI.lua {name}: expected 5 comma fields, got {value!r}")
            continue
        p1, parent, p2, _x, _y = parts
        if p1 not in POINTS or p2 not in POINTS:
            errors.append(f"ElvUI.lua {name}: non-edge point in {value!r}")
        if parent not in PARENTS_OK:
            errors.append(f"ElvUI.lua {name}: parent {parent!r} not allowed in {value!r}")


def fit_note() -> str:
    # Optional arithmetic at max UIScale 0.75 on 1920-wide.
    # UI width = 1920 / 0.75 = 2560. Left chat reserved ~435; right minimap ~210.
    # 3 blocks (no Ctrl, 1.26 24 px horizontal gutters): 741 wide, ±370.5; stance at 510 reaches 510+115.5 = 625.5.
    # 4 blocks (Ctrl): 933 wide, ±466.5; stance at 351 sits inside it (unchanged).
    return (
        "fit @ UIScale 0.75 / 1920: UI width 2560; left-chat ~435, right-minimap ~210. "
        "3 blocks (centers -255/0/255, ±370.5, stance right edge 625.5): "
        "370.5+625.5+435+210 = 1641 < 2560 OK; "
        "4 blocks (centers ±117/±351, ±466.5, stance at 351 inside): "
        "466.5+466.5+435+210 = 1578 < 2560 OK"
    )


def main() -> int:
    errors: list[str] = []
    check_keykit(errors)
    check_elvui_sv(errors)
    print(fit_note())
    if errors:
        for e in errors:
            print(f"ERROR {e}", file=sys.stderr)
        return 1
    print("check-keykit-anchors: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
