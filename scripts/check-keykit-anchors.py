#!/usr/bin/env python3
"""Lint KeyKit bar/stance/pet anchors and tracked ElvUI movers.

Fails if:
  - A BAR_SETUP / STANCE_AT / PET_AT string is not POINT,ElvUIParent,POINT,x,y
    with POINT in the allowed edge set (no CENTER,CENTER).
  - A tracked Forever ElvUI.lua mover for KeyKit bars, stance, pet, minimap,
    or chat uses a non-edge point or a parent that is not ElvUIParent /
    UIParent / a stable ElvUI holder.

Unit-frame movers (ElvUF_*) are ignored by the edge/parent lint (they may
use UIParent, which is already allowed).

Also proves Cooldown Manager clearance:
  - KeyKit 1.31: the Essential box, centred just above the top bar row with
    CDM_GUTTER, does not intersect any bar row at UIScale 0.4 on 3840x2160
    or at 0.71 on 1920x1080, for both the 3-block and 4-block layouts.
  - KeyKit 1.32: that same 1.31 bar-only placement intersects the ElvUI
    unit-frame movers modeled from the repo ElvUI profile (player, target,
    focus, their castbars, and the detached classbar / Player Bar). The
    1.32 placement (centred above the highest of those live tops + 24 px,
    Utility stacked on Essential) and the buff-bar viewer (just right of
    the Target frame) must not intersect any modeled bar or unit-frame
    mover at those same scales and layouts.
  - KeyKit 1.36: the Edit Mode saved-position fallback overlaps bars at
    1080p unless placement holds; the 1.36 stack (icon sizes 50/30/40,
    bleed 8, BuffIcon always on Utility, classbar counted) must stay at
    least 8 units clear of every bar, Player, Target, classbar, castbar
    and Focus (10 Essential icons) at 0.4/4K and 0.71/0.7111 1080p, for
    the 2-, 3- and 4-block layouts. The 480x48 box remains a smoke test.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "KeyKit.lua"
ELVUI_SV = ROOT / "_forever_" / "WTF" / "Account" / "RYMIWE" / "SavedVariables" / "ElvUI.lua"
SCALE = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit" / "Scale.lua"

POINTS = frozenset({
    "BOTTOM", "BOTTOMLEFT", "BOTTOMRIGHT",
    "TOP", "TOPLEFT", "TOPRIGHT",
    "LEFT", "RIGHT",
})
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

# Movers the 1.32 CDM proof must read from the repo ElvUI profile. Missing
# any of these is a hard stop (do not invent coordinates).
UF_MOVER_NAMES = (
    "ElvUF_PlayerMover",
    "ElvUF_TargetMover",
    "ElvUF_FocusMover",
    "ElvUF_PlayerCastbarMover",
    "ElvUF_TargetCastbarMover",
    "ElvUF_FocusCastbarMover",
    "ClassBarMover",
)

# ElvUI Defaults/Profile.lua (tukui-org) when the saved profile omits a key.
# UF_ClassBar.height = 10; UF_InfoPanel.height = 20. Cited, not invented.
ELVUI_DEFAULT_CLASSBAR_HEIGHT = 10.0
ELVUI_DEFAULT_INFOPANEL_HEIGHT = 20.0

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
NUM_ASSIGN = re.compile(r'ns\.(CDM_GUTTER|CDM_BOX_H|CDM_BOX_W|BUFFBAR_BOX_H|BUFFBAR_BOX_W)\s*=\s*([0-9.]+)')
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


def _table_after(src: str, key: str) -> str | None:
    m = re.search(r'\["' + re.escape(key) + r'"\]\s*=\s*\{', src)
    if not m:
        return None
    i = src.find("{", m.start())
    depth = 0
    for j, ch in enumerate(src[i:], i):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[i + 1:j]
    return None


def _top_level(block: str) -> dict[str, float | bool]:
    out: dict[str, float | bool] = {}
    depth = 0
    i = 0
    n = len(block)
    while i < n:
        ch = block[i]
        if ch == "{":
            depth += 1
            i += 1
            continue
        if ch == "}":
            depth -= 1
            i += 1
            continue
        if depth == 0:
            m = re.match(r'\["(\w+)"\]\s*=\s*([0-9.]+)', block[i:])
            if m:
                out[m.group(1)] = float(m.group(2))
                i += m.end()
                continue
            m = re.match(r'\["(\w+)"\]\s*=\s*(true|false)', block[i:])
            if m:
                out[m.group(1)] = m.group(2) == "true"
                i += m.end()
                continue
        i += 1
    return out


def _parse_anchor(value: str) -> tuple[str, str, str, float, float] | None:
    parts = value.split(",")
    if len(parts) != 5:
        return None
    p1, parent, p2, x, y = parts
    try:
        return p1, parent, p2, float(x), float(y)
    except ValueError:
        return None


def _mover_rect(anchor: tuple[str, str, str, float, float], width: float, height: float, ui_w: float) -> tuple[float, float, float, float]:
    p1, _parent, p2, x, y = anchor
    # BOTTOM, parent, BOTTOM, x, y: x is centre, y is bottom edge (ElvUI mover convention).
    if p1 == "BOTTOM" and p2 == "BOTTOM":
        return (x - width / 2, y, x + width / 2, y + height)
    # BOTTOMRIGHT, parent, BOTTOMRIGHT, x, y: frame bottom-right is parent right + x, y.
    if p1 == "BOTTOMRIGHT" and p2 == "BOTTOMRIGHT":
        right = ui_w + x
        return (right - width, y, right, y + height)
    raise ValueError(f"unsupported mover anchor {p1},{p2}")


def load_unitframe_model(errors: list[str]) -> tuple[dict[str, tuple[str, str, str, float, float]], dict[str, tuple[float, float]], list[str]] | None:
    """Return (movers, sizes[name]=(w,h), notes) from the repo ElvUI profile, or None."""
    notes: list[str] = []
    if not ELVUI_SV.exists():
        errors.append(f"repo ElvUI profile missing: {ELVUI_SV.relative_to(ROOT)}; cannot model unit-frame movers")
        return None
    text = ELVUI_SV.read_text(encoding="utf-8")
    movers: dict[str, tuple[str, str, str, float, float]] = {}
    found = {m.group(1): m.group(2) for m in MOVER_LINE.finditer(text)}
    missing = [n for n in UF_MOVER_NAMES if n not in found]
    if missing:
        errors.append(
            "repo ElvUI profile is missing unit-frame mover(s) "
            + ", ".join(missing)
            + "; stopping rather than inventing coordinates"
        )
        return None
    for name in UF_MOVER_NAMES:
        parsed = _parse_anchor(found[name])
        if not parsed:
            errors.append(f"repo ElvUI profile mover {name} has an unparseable anchor {found[name]!r}")
            return None
        if parsed[0] not in ("BOTTOM", "BOTTOMRIGHT") or parsed[2] not in ("BOTTOM", "BOTTOMRIGHT"):
            errors.append(f"repo ElvUI profile mover {name} uses unsupported anchor {found[name]!r}")
            return None
        movers[name] = parsed
        notes.append(f"profile mover {name} = {found[name]}")

    uf = _table_after(text, "unitframe")
    units = _table_after(uf or "", "units")
    if not units:
        errors.append("repo ElvUI profile has no profiles.Default unitframe.units; cannot read frame sizes")
        return None

    sizes: dict[str, tuple[float, float]] = {}

    def unit_wh(unit: str) -> tuple[float, float] | None:
        block = _table_after(units, unit)
        if not block:
            return None
        top = _top_level(block)
        w, h = top.get("width"), top.get("height")
        if not isinstance(w, (int, float)) or not isinstance(h, (int, float)):
            return None
        ip = _table_after(block, "infoPanel")
        extra = 0.0
        if ip:
            ip_top = _top_level(ip)
            if ip_top.get("enable") is True:
                ih = ip_top.get("height")
                if isinstance(ih, (int, float)):
                    extra = float(ih)
                    notes.append(f"profile {unit} infoPanel.height = {extra:g} (saved)")
                else:
                    extra = ELVUI_DEFAULT_INFOPANEL_HEIGHT
                    notes.append(
                        f"profile {unit} infoPanel.enable = true but height is not saved; "
                        f"using ElvUI default UF_InfoPanel.height = {extra:g}"
                    )
        # ElvUI Player.lua: UNIT_HEIGHT = height + infoPanel.height when enabled.
        return float(w), float(h) + extra

    def cast_wh(unit: str) -> tuple[float, float] | None:
        block = _table_after(units, unit)
        if not block:
            return None
        cb = _table_after(block, "castbar")
        if not cb:
            return None
        top = _top_level(cb)
        w, h = top.get("width"), top.get("height")
        if not isinstance(w, (int, float)) or not isinstance(h, (int, float)):
            return None
        return float(w), float(h)

    for unit, mover in (("player", "ElvUF_PlayerMover"), ("target", "ElvUF_TargetMover"), ("focus", "ElvUF_FocusMover")):
        wh = unit_wh(unit)
        if not wh:
            errors.append(f"repo ElvUI profile unitframe.units.{unit} is missing width/height; stopping")
            return None
        sizes[mover] = wh
        notes.append(f"profile {unit} frame size {wh[0]:g}x{wh[1]:g} (height includes info panel if enabled)")

    for unit, mover in (
        ("player", "ElvUF_PlayerCastbarMover"),
        ("target", "ElvUF_TargetCastbarMover"),
        ("focus", "ElvUF_FocusCastbarMover"),
    ):
        wh = cast_wh(unit)
        if not wh:
            errors.append(f"repo ElvUI profile unitframe.units.{unit}.castbar is missing width/height; stopping")
            return None
        sizes[mover] = wh
        notes.append(f"profile {unit} castbar size {wh[0]:g}x{wh[1]:g}")

    player = _table_after(units, "player")
    classbar = _table_after(player or "", "classbar")
    if not classbar:
        errors.append("repo ElvUI profile has no player.classbar; stopping rather than inventing the classbar")
        return None
    cb_top = _top_level(classbar)
    if cb_top.get("detachFromFrame") is not True:
        errors.append("repo ElvUI profile player.classbar.detachFromFrame is not true; classbar may not use ClassBarMover")
        return None
    width = cb_top.get("detachedWidth")
    if not isinstance(width, (int, float)):
        errors.append("repo ElvUI profile player.classbar.detachedWidth is missing; stopping")
        return None
    height = cb_top.get("height")
    if isinstance(height, (int, float)):
        notes.append(f"profile classbar.height = {height:g} (saved)")
    else:
        height = ELVUI_DEFAULT_CLASSBAR_HEIGHT
        notes.append(
            f"profile player.classbar has no height; using ElvUI default UF_ClassBar.height = {height:g}"
        )
    sizes["ClassBarMover"] = (float(width), float(height))
    notes.append(f"profile ClassBarMover size {width:g}x{height:g}")
    return movers, sizes, notes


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

    model = load_unitframe_model(errors)
    if not model:
        return notes
    movers, sizes, model_notes = model
    notes.extend(model_notes)

    # 1.32 Scale.lua must read live unit-frame tops (fallback remains the bar anchor).
    places_above_uf = (
        "ElvUF_Player" in text
        and "ElvUF_Target" in text
        and ("ClassBarMover" in text or "ClassBar" in text)
        and "BuffBarCooldownViewer" in text
    )

    cases = (
        ("3-block", "full", 0.4, 3840, 2160),
        ("3-block", "full", 0.71, 1920, 1080),
        ("4-block", "full4", 0.4, 3840, 2160),
        ("4-block", "full4", 0.71, 1920, 1080),
    )
    for label, kind, scale, pw, ph in cases:
        bar_rects, block_top = layout_rects(kind)
        ui_w, ui_h = pw / scale, ph / scale
        uf_rects: list[tuple[str, tuple[float, float, float, float]]] = []
        uf_tops: list[float] = []
        # Frames that set the CDM stack height: player, target, their castbars, classbar.
        # Focus is modeled for the buff-bar proof, not for the centred CDM y.
        cdm_anchor_movers = (
            "ElvUF_PlayerMover",
            "ElvUF_TargetMover",
            "ElvUF_PlayerCastbarMover",
            "ElvUF_TargetCastbarMover",
            "ClassBarMover",
        )
        for name, anchor in movers.items():
            w, h = sizes[name]
            try:
                rect = _mover_rect(anchor, w, h, ui_w)
            except ValueError as exc:
                errors.append(str(exc))
                return notes
            uf_rects.append((name, rect))
            if name in cdm_anchor_movers:
                uf_tops.append(rect[3])
            notes.append(
                f"UF {name} @ {scale}/{pw}x{ph}: x[{rect[0]:g},{rect[2]:g}] y[{rect[1]:g},{rect[3]:g}]"
            )

        if not uf_tops:
            errors.append("no unit-frame tops to anchor the CDM stack")
            return notes
        uf_top = max(uf_tops)
        y131 = block_top + gutter
        y132 = uf_top + gutter
        # Essential box; Utility stacks directly above (same width).
        def stack(bottom: float) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]]:
            essential = (-box_w / 2, bottom, box_w / 2, bottom + box_h)
            utility = (-box_w / 2, bottom + box_h, box_w / 2, bottom + 2 * box_h)
            return essential, utility

        ess131, util131 = stack(y131)
        obstacles = bar_rects + [r for _, r in uf_rects]
        hit131 = []
        for tag, box in (("Essential", ess131), ("Utility", util131)):
            for r in obstacles:
                if _rects_overlap(box, r):
                    # name the obstacle if it is a UF
                    name = next((n for n, ur in uf_rects if ur == r), "bar-row")
                    hit131.append(f"{tag} vs {name}")
        notes.append(
            f"1.31 bar-only CDM @ UIScale {scale} / {pw}x{ph} ({label}): "
            f"UI {ui_w:.1f}x{ui_h:.1f}; bars top {block_top:g}; "
            f"Essential y[{ess131[1]:g},{ess131[3]:g}] Utility y[{util131[1]:g},{util131[3]:g}]"
            + (f"; INTERSECTS {hit131}" if hit131 else "; no intersection (unexpected)")
        )
        if not places_above_uf:
            # Fail-first: 1.31's placement must be shown to hit the unit frames.
            if not hit131:
                errors.append(
                    f"1.31 bar-only CDM @ {scale}/{pw}x{ph} ({label}) did not intersect unit-frame movers; "
                    f"the fail-first proof needs that overlap"
                )
            else:
                errors.append(
                    f"1.31 bar-only CDM @ {scale}/{pw}x{ph} ({label}) intersects unit-frame movers: {hit131}"
                )
            continue

        ess, util = stack(y132)
        hit = []
        for tag, box in (("Essential", ess), ("Utility", util)):
            for r in obstacles:
                if _rects_overlap(box, r):
                    name = next((n for n, ur in uf_rects if ur == r), "bar-row")
                    hit.append(f"{tag} vs {name}")
        line = (
            f"1.32 CDM @ UIScale {scale} / {pw}x{ph} ({label}): "
            f"UI {ui_w:.1f}x{ui_h:.1f}; UF tops max {uf_top:g}; "
            f"Essential y[{ess[1]:g},{ess[3]:g}] Utility y[{util[1]:g},{util[3]:g}]"
        )
        if hit:
            errors.append(f"{line}: intersects {hit}")
        else:
            notes.append(line + "; no intersection with any bar row or unit-frame mover")

        # Buff-bar: just right of the Target frame, 24 px gutter. Conservative box from Scale.lua.
        bb_w = vals.get("BUFFBAR_BOX_W")
        bb_h = vals.get("BUFFBAR_BOX_H")
        if bb_w is None or bb_h is None:
            errors.append("Scale.lua must assign ns.BUFFBAR_BOX_W and ns.BUFFBAR_BOX_H for the buff-bar proof")
            return notes
        target = next(r for n, r in uf_rects if n == "ElvUF_TargetMover")
        # Left edge just right of target right + gutter; bottoms aligned with the target frame.
        bb = (target[2] + gutter, target[1], target[2] + gutter + bb_w, target[1] + bb_h)
        bb_hit = []
        for r in obstacles:
            if _rects_overlap(bb, r):
                name = next((n for n, ur in uf_rects if ur == r), "bar-row")
                bb_hit.append(name)
        # Also must not sit on the CDM stack.
        if _rects_overlap(bb, ess) or _rects_overlap(bb, util):
            bb_hit.append("CDM-stack")
        bline = (
            f"1.32 BuffBar @ UIScale {scale} / {pw}x{ph} ({label}): "
            f"x[{bb[0]:g},{bb[2]:g}] y[{bb[1]:g},{bb[3]:g}] (right of Target + {gutter:g})"
        )
        if bb_hit:
            errors.append(f"{bline}: intersects {bb_hit}")
        else:
            notes.append(bline + "; no intersection with any bar row, unit-frame mover, or CDM stack")

    if not places_above_uf:
        errors.append(
            "Scale.lua still places the Cooldown Manager from the bar-row top only; "
            "1.32 must read ElvUF_Player, ElvUF_Target, their castbars, and ClassBarMover, "
            "and must move BuffBarCooldownViewer"
        )
    return notes


def fit_note() -> str:
    return (
        "fit @ UIScale 0.75 / 1920: UI width 2560; left-chat ~435, right-minimap ~210. "
        "3 blocks (centers -255/0/255, ±370.5, stance right edge 625.5): "
        "370.5+625.5+435+210 = 1641 < 2560 OK; "
        "4 blocks (centers ±117/±351, ±466.5, stance at 351 inside): "
        "466.5+466.5+435+210 = 1578 < 2560 OK"
    )



# --- KeyKit 1.36: saved-position fallback + new stack (copy of the model maths,
# not an import of the handoff script). Coordinates are ElvUIParent units,
# x from screen centre, y up from the bottom. UIParent size is 768/scale
# (WoW's 768-pixel UI), not physical/scale.

SAVED_CDM = {
    "EssentialCooldownViewer": (0.0, -445.1),
    "UtilityCooldownViewer": (0.0, -548.2),
    "BuffIconCooldownViewer": (0.0, -501.5),
    "BuffBarCooldownViewer": (470.7, -106.8),
}
CDM_PAD = -2.0  # setting 2 + Blizzard's -4
ICON_H = {"EssentialCooldownViewer": 50.0, "UtilityCooldownViewer": 30.0,
          "BuffIconCooldownViewer": 40.0, "BuffBarCooldownViewer": 30.0}
ART_BLEED_V = 8.0
ART_BLEED_H = 9.0


def _ui_parent(pw: float, ph: float, scale: float) -> tuple[float, float]:
    h = 768.0 / scale
    w = h * (pw / ph)
    return w, h


def _gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Min clearance between two rects (0 if they overlap or touch)."""
    if _rects_overlap(a, b):
        return 0.0
    dx = max(0.0, max(a[0] - b[2], b[0] - a[2]))
    dy = max(0.0, max(a[1] - b[3], b[1] - a[3]))
    if dx == 0.0:
        return dy
    if dy == 0.0:
        return dx
    return min(dx, dy)


def _row_width(n: int, icon: float) -> float:
    if n <= 0:
        return icon
    return n * icon + (n - 1) * CDM_PAD


def _saved_rect(name: str, ui_h: float, n: int) -> tuple[float, float, float, float]:
    ox, oy = SAVED_CDM[name]
    cy = ui_h / 2.0 + oy
    if name == "BuffBarCooldownViewer":
        w, h = 220.0, 30.0
        return (ox - w / 2, cy - h / 2, ox + w / 2, cy + h / 2)
    icon = ICON_H[name]
    w, h = _row_width(n, icon), icon
    return (-w / 2, cy - h / 2, w / 2, cy + h / 2)


def _scale_has_136(text: str) -> bool:
    return (
        "CDM_BLEED" in text
        and "ApplySystemAnchor" in text
        and "PLAYER_SPECIALIZATION_CHANGED" in text
        and "Blizzard_CooldownViewer" in text
    )


def _art(r: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (r[0] - ART_BLEED_H, r[1] - ART_BLEED_V, r[2] + ART_BLEED_H, r[3] + ART_BLEED_V)


def _layout_236_rects(keykit: str, kind: str) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Bar + stance rects for 2-block (Druid), 3-block, or 4-block."""
    bars: dict[str, dict[str, tuple[float, float]]] = {}
    for m in BAR_Y.finditer(keykit):
        name, x, y, x4, y4 = m.group(1), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5)
        bars[name] = {"full": (float(x), float(y))}
        if x4 is not None:
            bars[name]["full4"] = (float(x4), float(y4))
    compact_re = re.compile(
        r'\b(bar\d+)\s*=\s*\{[^}]*?\bcompact\s*=\s*"BOTTOM,ElvUIParent,BOTTOM,(-?[0-9.]+),(-?[0-9.]+)"',
        re.S,
    )
    for m in compact_re.finditer(keykit):
        bars.setdefault(m.group(1), {})["compact"] = (float(m.group(2)), float(m.group(3)))
    sm = STANCE_AT.search(keykit)
    stance = {}
    if sm:
        stance = {
            "full": _parse_anchor(sm.group(1)),
            "compact": _parse_anchor(sm.group(2)),
            "full4": _parse_anchor(sm.group(3)),
        }

    BLOCK = {"bar1", "bar2", "bar3", "bar4", "bar5", "bar8", "bar9", "bar10"}
    BLOCK_W, BLOCK_H = 231.0, 75.0
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    if kind == "2-block":
        for name, w, h, posk in (
            ("bar1", BLOCK_W, BLOCK_H, "full4"),
            ("bar3", BLOCK_W, BLOCK_H, "full4"),
            ("bar4", BLOCK_W, BLOCK_H, "full4"),
            ("bar5", BLOCK_W, BLOCK_H, "full4"),
            ("bar2", 153.0, 114.0, "compact"),
            ("bar6", 465.0, 36.0, "full"),
            ("bar14", 231.0, 36.0, "full"),
        ):
            if name not in bars or posk not in bars[name]:
                continue
            x, y = bars[name][posk]
            out.append((name, (x - w / 2, y, x + w / 2, y + h)))
        if stance.get("compact"):
            _p, _par, _rp, sx, sy = stance["compact"]
            out.append(("ShiftAB", (sx - 96.0, sy, sx + 96.0, sy + 36.0)))
        return out

    posk = "full" if kind == "3-block" else "full4"
    for name, pos in bars.items():
        if posk not in pos:
            continue
        x, y = pos[posk]
        if name in ("bar6", "bar7", "bar14"):
            w, h = (465.0 if name == "bar6" else 231.0), 36.0
        elif name not in BLOCK:
            continue
        else:
            w, h = BLOCK_W, BLOCK_H
        out.append((name, (x - w / 2, y, x + w / 2, y + h)))
    sk = "full" if kind == "3-block" else "full4"
    if stance.get(sk):
        _p, _par, _rp, sx, sy = stance[sk]
        out.append(("ShiftAB", (sx - 96.0, sy, sx + 96.0, sy + 36.0)))
    return out


def _proposed_136(top: float, bleed: float, n_ess: int = 10, n_util: int = 12, n_buff: int = 8):
    ess_w = _row_width(n_ess, 50.0)
    ut_w = _row_width(n_util, 30.0)
    bi_w = _row_width(n_buff, 40.0)
    e0 = top + 24.0
    e = (-ess_w / 2, e0, ess_w / 2, e0 + 50.0)
    u0 = e[3] + bleed
    u = (-ut_w / 2, u0, ut_w / 2, u0 + 30.0)
    b0 = u[3] + bleed
    b = (-bi_w / 2, b0, bi_w / 2, b0 + 40.0)
    return {"Essential": e, "Utility": u, "BuffIcon": b}


def check_cdm_136(errors: list[str]) -> list[str]:
    notes: list[str] = []
    if not SCALE.exists():
        errors.append("Scale.lua missing; cannot prove 1.36 CDM placement")
        return notes
    text = SCALE.read_text(encoding="utf-8")
    keykit = KEYKIT.read_text(encoding="utf-8")
    has136 = _scale_has_136(text)
    bleed_m = re.search(r"ns\.CDM_BLEED\s*=\s*([0-9.]+)", text)
    bleed = float(bleed_m.group(1)) if bleed_m else 8.0
    if has136 and bleed != 8.0:
        errors.append(f"CDM_BLEED must be 8, got {bleed}")

    model = load_unitframe_model(errors)
    if not model:
        return notes
    movers, sizes, _ = model

    saved_cases = (
        (0.71, 1920, 1080),
        (0.7111, 1920, 1080),
        (0.4, 3840, 2160),
    )
    bars2 = _layout_236_rects(keykit, "2-block")
    if len(bars2) < 6:
        errors.append(
            f"2-block layout parsed too few bars ({len(bars2)}); "
            "cannot model saved-position overlaps"
        )
        return notes

    for scale, pw, ph in saved_cases:
        ui_w, ui_h = _ui_parent(pw, ph, scale)
        focus_anchor = movers["ElvUF_FocusMover"]
        _, _, _, focus_x, focus_y = focus_anchor
        fw, fh = sizes["ElvUF_FocusMover"]
        focus_right = ui_w / 2.0 + focus_x
        focus_rect = (focus_right - fw, focus_y, focus_right, focus_y + fh)
        obstacles = list(bars2)
        obstacles.append(("ElvUF_Focus", focus_rect))
        for name, anchor in movers.items():
            w, h = sizes[name]
            if name in ("ElvUF_FocusMover", "ElvUF_FocusCastbarMover"):
                continue
            try:
                rect = _mover_rect(anchor, w, h, ui_w)
            except ValueError as exc:
                errors.append(str(exc))
                return notes
            obstacles.append((name, rect))

        counts = {
            "EssentialCooldownViewer": 2,
            "UtilityCooldownViewer": 1,
            "BuffIconCooldownViewer": 2,
            "BuffBarCooldownViewer": 1,
        }
        expected_1080 = {
            "EssentialCooldownViewer": {"bar3", "bar5"},
            "BuffIconCooldownViewer": {"bar3", "bar5", "bar6"},
        }
        hits_by: dict[str, set[str]] = {}
        for name, n in counts.items():
            r = _saved_rect(name, ui_h, n)
            hits = {tag for tag, o in obstacles if _rects_overlap(r, o)}
            hits_by[name] = hits
            notes.append(
                f"1.36 saved fallback {name} @ {scale}/{pw}x{ph}: "
                f"x[{r[0]:g},{r[2]:g}] y[{r[1]:g},{r[3]:g}]"
                + (f"; overlaps {sorted(hits)}" if hits else "; clear")
            )
        if scale in (0.71, 0.7111):
            ess_ok = expected_1080["EssentialCooldownViewer"] <= hits_by["EssentialCooldownViewer"]
            buf_ok = expected_1080["BuffIconCooldownViewer"] <= hits_by["BuffIconCooldownViewer"]
            if not ess_ok or not buf_ok:
                errors.append(
                    f"saved-position model @ {scale}/{pw}x{ph} did not find the documented overlaps "
                    f"(Essential vs bar3/bar5, BuffIcon vs bar3/bar5/bar6); "
                    f"got Essential {sorted(hits_by['EssentialCooldownViewer'])} "
                    f"BuffIcon {sorted(hits_by['BuffIconCooldownViewer'])}"
                )
            elif not has136:
                errors.append(
                    f"1.36 placement is not in Scale.lua; at {scale}/{pw}x{ph} the Edit Mode "
                    f"saved positions overlap Essential vs {sorted(hits_by['EssentialCooldownViewer'])} "
                    f"and BuffIcon vs {sorted(hits_by['BuffIconCooldownViewer'])}"
                )

    if not has136:
        errors.append(
            "Scale.lua is missing the 1.36 CDM placement (CDM_BLEED, ApplySystemAnchor hook, "
            "PLAYER_SPECIALIZATION_CHANGED, Blizzard_CooldownViewer late load, BuffIcon always stacked)"
        )
        return notes

    uf_cases = (
        ("2-block", 0.4, 3840, 2160),
        ("2-block", 0.71, 1920, 1080),
        ("2-block", 0.7111, 1920, 1080),
        ("3-block", 0.4, 3840, 2160),
        ("3-block", 0.71, 1920, 1080),
        ("3-block", 0.7111, 1920, 1080),
        ("4-block", 0.4, 3840, 2160),
        ("4-block", 0.71, 1920, 1080),
        ("4-block", 0.7111, 1920, 1080),
    )
    for kind, scale, pw, ph in uf_cases:
        ui_w, ui_h = _ui_parent(pw, ph, scale)
        bar_rects = _layout_236_rects(keykit, kind)
        obstacles: list[tuple[str, tuple[float, float, float, float]]] = list(bar_rects)
        uf_tops: list[float] = []
        for name, anchor in movers.items():
            w, h = sizes[name]
            if name in ("ElvUF_FocusMover", "ElvUF_FocusCastbarMover"):
                _, _, _, focus_x, focus_y = anchor
                right = ui_w / 2.0 + focus_x
                rect = (right - w, focus_y, right, focus_y + h)
            else:
                try:
                    rect = _mover_rect(anchor, w, h, ui_w)
                except ValueError as exc:
                    errors.append(str(exc))
                    return notes
            obstacles.append((name, rect))
            if name in (
                "ElvUF_PlayerMover", "ElvUF_TargetMover",
                "ElvUF_PlayerCastbarMover", "ElvUF_TargetCastbarMover",
                "ClassBarMover",
            ):
                uf_tops.append(rect[3])
        if not uf_tops:
            errors.append("no unit-frame tops for the 1.36 stack")
            return notes
        top = max(uf_tops)
        stack = _proposed_136(top, bleed)
        hit = []
        for tag, box in stack.items():
            art = _art(box)
            for name, o in obstacles:
                if _rects_overlap(art, o):
                    hit.append(f"{tag}-art vs {name}")
                elif _gap(box, o) < 8.0 and _rects_overlap(
                    (box[0] - 8, box[1] - 8, box[2] + 8, box[3] + 8), o
                ):
                    hit.append(f"{tag} <8px from {name} (gap {_gap(box, o):g})")
        line = (
            f"1.36 CDM stack @ UIScale {scale} / {pw}x{ph} ({kind}): "
            f"T={top:g}; Essential y[{stack['Essential'][1]:g},{stack['Essential'][3]:g}] "
            f"Utility y[{stack['Utility'][1]:g},{stack['Utility'][3]:g}] "
            f"BuffIcon y[{stack['BuffIcon'][1]:g},{stack['BuffIcon'][3]:g}]"
        )
        if hit:
            errors.append(f"{line}: too close or overlaps: {hit}")
        else:
            notes.append(
                line + "; >=8 units clear of every bar, Player, Target, classbar, castbar, Focus"
            )
    return notes


def main() -> int:
    errors: list[str] = []
    check_keykit(errors)
    check_elvui_sv(errors)
    cdm_notes = check_cdm_clearance(errors)
    cdm_notes.extend(check_cdm_136(errors))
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
