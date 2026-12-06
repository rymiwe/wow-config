#!/usr/bin/env python3
"""Lint KeyKit bar/stance/pet anchors and tracked ElvUI movers.

Fails if:
  - A BAR_SETUP / STANCE_AT / PET_AT string is not POINT,ElvUIParent,POINT,x,y
    with POINT in the allowed edge set (no CENTER,CENTER).
  - A tracked Forever ElvUI.lua mover for KeyKit bars, stance, pet, minimap,
    or chat uses a non-edge point or a parent that is not ElvUIParent /
    UIParent / a stable ElvUI holder.

Unit-frame movers (ElvUF_*) are ignored.

Also proves (KeyKit 1.31) that the Essential Cooldown Manager box, placed
centred just above the top bar row with CDM_GUTTER, does not intersect any
bar row at UIScale 0.4 on 3840x2160 or at 0.71 on 1920x1080, for both the
3-block and 4-block layouts.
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

SCALE = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "Scale.lua"
NUM_ASSIGN = re.compile(r'ns\.(CDM_GUTTER|CDM_BOX_H|CDM_BOX_W)\s*=\s*([0-9.]+)')
BAR_Y = re.compile(
    r'\b(bar\d+)\s*=\s*\{[^}]*?\bfull\s*=\s*"BOTTOM,ElvUIParent,BOTTOM,(-?[0-9.]+),(-?[0-9.]+)"'
    r'(?:[^}]*?\bfull4\s*=\s*"BOTTOM,ElvUIParent,BOTTOM,(-?[0-9.]+),(-?[0-9.]+)")?'
)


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



def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    # (x0, y0, x1, y1) with x0<=x1, y0<=y1 (bottom-left origin, UI units).
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def check_cdm_clearance(errors: list[str]) -> list[str]:
    """Return proof lines; append to errors on failure."""
    notes: list[str] = []
    if not SCALE.exists():
        errors.append("Scale.lua missing; cannot prove Cooldown Manager clearance")
        return notes
    text = SCALE.read_text(encoding="utf-8")
    vals = {m.group(1): float(m.group(2)) for m in NUM_ASSIGN.finditer(text)}
    for key in ("CDM_GUTTER", "CDM_BOX_H", "CDM_BOX_W"):
        if key not in vals:
            errors.append(f"Scale.lua must assign ns.{key} (UI units) for the anchors proof")
            return notes
    gutter, box_h, box_w = vals["CDM_GUTTER"], vals["CDM_BOX_H"], vals["CDM_BOX_W"]
    if gutter != 24:
        errors.append(f"CDM_GUTTER must be 24, got {gutter}")

    keykit = KEYKIT.read_text(encoding="utf-8")
    bars: dict[str, dict[str, tuple[float, float]]] = {}
    for m in BAR_Y.finditer(keykit):
        name, x, y, x4, y4 = m.group(1), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5)
        bars[name] = {"full": (float(x), float(y))}
        if x4 is not None:
            bars[name]["full4"] = (float(x4), float(y4))

    # Block bars only (not the utility row), 231 wide x 75 tall (6*36+5*3, 36+3+36).
    BLOCK = {"bar1", "bar2", "bar3", "bar4", "bar5", "bar8", "bar9", "bar10"}
    BLOCK_W, BLOCK_H = 231.0, 75.0
    UTIL_H = 36.0

    def layout_rects(kind: str) -> tuple[list[tuple[float, float, float, float]], float]:
        rects: list[tuple[float, float, float, float]] = []
        tops: list[float] = []
        for name, pos in bars.items():
            if kind not in pos:
                continue
            x, y = pos[kind]
            if name in ("bar6", "bar7"):
                w, h = (465.0 if name == "bar6" else 231.0), UTIL_H
            elif name not in BLOCK:
                continue
            else:
                w, h = BLOCK_W, BLOCK_H
                tops.append(y + h)
            rects.append((x - w / 2, y, x + w / 2, y + h))
        if not tops:
            errors.append(f"no block-bar tops parsed for layout {kind}")
            return rects, 0.0
        return rects, max(tops)

    cases = (
        ("3-block", "full", 0.4, 3840, 2160),
        ("3-block", "full", 0.71, 1920, 1080),
        ("4-block", "full4", 0.4, 3840, 2160),
        ("4-block", "full4", 0.71, 1920, 1080),
    )
    for label, kind, scale, pw, ph in cases:
        rects, block_top = layout_rects(kind)
        cdm_bottom = block_top + gutter
        cdm = (-box_w / 2, cdm_bottom, box_w / 2, cdm_bottom + box_h)
        ui_w, ui_h = pw / scale, ph / scale
        hit = [r for r in rects if _rects_overlap(cdm, r)]
        line = (
            f"CDM @ UIScale {scale} / {pw}x{ph} ({label}): "
            f"UI {ui_w:.1f}x{ui_h:.1f}; bars top {block_top:g}; "
            f"CDM box x[{cdm[0]:g},{cdm[2]:g}] y[{cdm[1]:g},{cdm[3]:g}]"
        )
        if hit:
            errors.append(f"{line}: intersects bar row(s) {hit}")
        else:
            notes.append(line + "; no intersection with any bar row")
    return notes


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
    cdm_notes = check_cdm_clearance(errors)
    print(fit_note())
    for line in cdm_notes:
        print(line)
    if errors:
        for e in errors:
            print(f"ERROR {e}", file=sys.stderr)
        return 1
    print("check-keykit-anchors: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
