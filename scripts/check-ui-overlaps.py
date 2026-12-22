#!/usr/bin/env python3
"""Find overlapping UI frames in a GearSnap uiLayout snapshot, and dry-run proposed ElvUI mover anchors.

GearSnap 1.5 writes GearSnapDB["Name - Realm"].uiLayout with each frame's box in UIParent units. This reads it
offline, lists visible frame pairs that overlap, and places proposed mover anchors on the same grid so a new
coordinate can be checked before anyone tries it in game.

  check-ui-overlaps.py [--file GearSnap.lua] [--char KEY] [--include-hidden] [--strict]
                       [--propose NAME=POINT,PARENT,RELPOINT,X,Y ...] [--allow A,B ...]

Without --file it reads the newest _forever_/WTF/Account/*/SavedVariables/GearSnap.lua in this repo.
Exit codes: 0 ok, 1 overlaps found with --strict, 2 bad input.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import next_up_parse  # noqa: E402

SV_GLOB = "_forever_/WTF/Account/*/SavedVariables/GearSnap.lua"
TOLERANCE = 1.0  # overlaps no wider or taller than this are border touches, not collisions

# Pairs that cover the same thing on purpose: an ElvUI mover and the Blizzard frame it holds.
DEFAULT_ALLOW = (
    ("MinimapCluster", "MinimapMover"),
    ("BuffFrame", "BuffsMover"),
    ("DebuffFrame", "DebuffsMover"),
)

SCREEN_PARENTS = {"ElvUIParent", "UIParent"}
POINT_X = {"LEFT": 0.0, "CENTER": 0.5, "RIGHT": 1.0}
POINT_Y = {"BOTTOM": 0.0, "CENTER": 0.5, "TOP": 1.0}


class InputError(Exception):
    pass


@dataclass(frozen=True)
class Box:
    name: str
    left: float
    bottom: float
    width: float
    height: float
    shown: bool = True
    anchor: str | None = None

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def top(self) -> float:
        return self.bottom + self.height

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass(frozen=True)
class Overlap:
    a: Box
    b: Box
    width: float
    height: float

    @property
    def pct_of_smaller(self) -> float:
        smaller = min(self.a.area, self.b.area)
        return 100.0 * self.width * self.height / smaller if smaller > 0 else 0.0


@dataclass(frozen=True)
class Layout:
    key: str
    ui_scale: float
    screen_width: float
    screen_height: float
    frames: dict[str, Box]


# ---------------------------------------------------------------- reading

def discover(root: Path = ROOT) -> Path:
    found = sorted(root.glob(SV_GLOB), key=lambda p: p.stat().st_mtime)
    if not found:
        raise InputError(f"no GearSnap SavedVariables under {SV_GLOB}; pass --file")
    return found[-1]


def _num(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{what} is {v!r}, want a number")
    return float(v)


def parse_layout(db: dict, char: str | None) -> Layout:
    root = db.get("GearSnapDB") if isinstance(db, dict) else None
    if not isinstance(root, dict):
        raise InputError("file has no GearSnapDB table")
    keys = [k for k, v in root.items() if isinstance(v, dict) and isinstance(v.get("uiLayout"), dict)]
    if char:
        keys = [k for k in keys if k == char or k.split(" - ")[0] == char]
        if len(keys) != 1:
            raise InputError(f"--char {char!r} matches {len(keys)} records with a uiLayout")
    if not keys:
        raise InputError("no GearSnapDB record has a uiLayout (GearSnap 1.5+ writes it on login, logout or /uiaudit)")
    key = max(keys, key=lambda k: root[k]["uiLayout"].get("time") or 0)
    ui = root[key]["uiLayout"]
    frames = {}
    for name, f in (ui.get("frames") or {}).items():
        if not isinstance(f, dict):
            continue
        frames[name] = Box(
            name=name,
            left=_num(f.get("left"), f"{name}.left"),
            bottom=_num(f.get("bottom"), f"{name}.bottom"),
            width=_num(f.get("width"), f"{name}.width"),
            height=_num(f.get("height"), f"{name}.height"),
            shown=f.get("shown") is True,
            anchor=f.get("anchor") if isinstance(f.get("anchor"), str) else None,
        )
    return Layout(
        key=key,
        ui_scale=_num(ui.get("uiScale"), "uiScale"),
        screen_width=_num(ui.get("screenWidth"), "screenWidth"),
        screen_height=_num(ui.get("screenHeight"), "screenHeight"),
        frames=frames,
    )


def load_layout(path: Path, char: str | None) -> Layout:
    try:
        db = next_up_parse.read_lua_file(path)
    except next_up_parse.ParseError as e:
        raise InputError(str(e)) from e
    return parse_layout(db, char)


# ---------------------------------------------------------------- geometry

def overlap(a: Box, b: Box, tolerance: float = TOLERANCE) -> Overlap | None:
    w = min(a.right, b.right) - max(a.left, b.left)
    h = min(a.top, b.top) - max(a.bottom, b.bottom)
    if w > tolerance and h > tolerance:
        return Overlap(a, b, w, h)
    return None


def _allowed(a: str, b: str, allow: set[frozenset]) -> bool:
    return frozenset((a, b)) in allow


def find_overlaps(frames: list[Box], allow: set[frozenset], include_hidden: bool = False) -> list[Overlap]:
    pool = sorted((f for f in frames if include_hidden or f.shown), key=lambda f: f.name)
    out = []
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if _allowed(a.name, b.name, allow):
                continue
            o = overlap(a, b)
            if o:
                out.append(o)
    return sorted(out, key=lambda o: (-o.pct_of_smaller, o.a.name, o.b.name))


def _split_point(point: str) -> tuple[float, float]:
    p = point.upper()
    if p == "CENTER":
        return 0.5, 0.5
    for v in ("BOTTOM", "TOP"):
        if p.startswith(v):
            rest = p[len(v):] or "CENTER"
            if rest in POINT_X:
                return POINT_X[rest], POINT_Y[v]
    if p in POINT_X:
        return POINT_X[p], 0.5
    raise InputError(f"unknown anchor point {point!r}")


def place(layout: Layout, name: str, anchor: str) -> Box:
    """Where an ElvUI mover anchor string (POINT,PARENT,RELPOINT,X,Y) puts the named frame, at its recorded size."""
    if name not in layout.frames:
        raise InputError(f"--propose {name}: no frame named {name!r} in the snapshot (need its width and height)")
    parts = [p.strip() for p in anchor.split(",")]
    if len(parts) != 5:
        raise InputError(f"--propose {name}: anchor {anchor!r} is not POINT,PARENT,RELPOINT,X,Y")
    point, parent, rel_point, xs, ys = parts
    try:
        x, y = float(xs), float(ys)
    except ValueError as e:
        raise InputError(f"--propose {name}: offsets in {anchor!r} are not numbers") from e
    if parent in SCREEN_PARENTS:
        rel = Box(parent, 0.0, 0.0, layout.screen_width, layout.screen_height)
    elif parent in layout.frames:
        rel = layout.frames[parent]
    else:
        raise InputError(f"--propose {name}: parent {parent!r} is neither ElvUIParent/UIParent nor a captured frame")
    px, py = _split_point(point)
    rx, ry = _split_point(rel_point)
    frame = layout.frames[name]
    left = rel.left + rx * rel.width + x - px * frame.width
    bottom = rel.bottom + ry * rel.height + y - py * frame.height
    return replace(frame, left=round(left, 1), bottom=round(bottom, 1), shown=True, anchor=anchor)


def parse_propose(spec: str) -> tuple[str, str]:
    name, sep, anchor = spec.partition("=")
    if not sep or not name.strip() or not anchor.strip():
        raise InputError(f"--propose {spec!r} is not NAME=POINT,PARENT,RELPOINT,X,Y")
    return name.strip(), anchor.strip()


def parse_allow(spec: str) -> frozenset:
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 2 or not all(parts):
        raise InputError(f"--allow {spec!r} is not FRAME_A,FRAME_B")
    return frozenset(parts)


# ---------------------------------------------------------------- output

def _fmt(v: float) -> str:
    return f"{v:.1f}"


def overlap_table(overlaps: list[Overlap]) -> list[str]:
    rows = [(o.a.name, o.b.name, f"{_fmt(o.width)}×{_fmt(o.height)}", f"{o.pct_of_smaller:.1f}%") for o in overlaps]
    head = ("Frame A", "Frame B", "Overlap W×H", "% of smaller")
    widths = [max(len(r[i]) for r in [head, *rows]) for i in range(4)]
    line = "  ".join("{:<%d}" % w for w in widths)
    lines = [line.format(*head), line.format(*("-" * w for w in widths))] + [line.format(*r) for r in rows]
    return [ln.rstrip() for ln in lines]


def run(argv: list[str] | None = None, out=sys.stdout) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", type=Path, help="GearSnap.lua SavedVariables file (default: newest in this repo)")
    ap.add_argument("--char", help='record key "Name - Realm" or just Name (default: newest uiLayout)')
    ap.add_argument("--include-hidden", action="store_true",
                    help="also check frames hidden in normal play (anchor-mode overlaps)")
    ap.add_argument("--propose", action="append", default=[], metavar="NAME=POINT,PARENT,RELPOINT,X,Y",
                    help="dry-run a mover anchor against the snapshot; repeatable")
    ap.add_argument("--allow", action="append", default=[], metavar="FRAME_A,FRAME_B",
                    help="ignore overlaps between these two frames; repeatable, added to the built-in pairs")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any overlap or proposal collision is found")
    args = ap.parse_args(argv)

    def say(s: str = "") -> None:
        print(s, file=out)

    try:
        path = args.file or discover()
        layout = load_layout(path, args.char)
        allow = {frozenset(p) for p in DEFAULT_ALLOW} | {parse_allow(s) for s in args.allow}
        proposals = [parse_propose(s) for s in args.propose]
        placed = {name: place(layout, name, anchor) for name, anchor in proposals}
    except InputError as e:
        print(f"check-ui-overlaps: {e}", file=sys.stderr)
        return 2

    frames = {**layout.frames, **placed}
    scope = "visible and hidden frames" if args.include_hidden else "visible frames"
    shown_path = path.relative_to(ROOT) if path.is_absolute() and path.is_relative_to(ROOT) else path
    say(f'{shown_path}: "{layout.key}" UI scale {layout.ui_scale:.4g}, '
        f"screen {_fmt(layout.screen_width)}×{_fmt(layout.screen_height)}, {len(layout.frames)} frames")

    collisions = 0
    for name, box in placed.items():
        others = [f for n, f in frames.items() if n != name]
        hits = [o for f in others if (args.include_hidden or f.shown) and not _allowed(name, f.name, allow)
                for o in [overlap(box, f)] if o]
        hidden = [f.name for f in others if not f.shown and not args.include_hidden and overlap(box, f)]
        say(f"Proposal {name}={box.anchor} -> left {_fmt(box.left)}, bottom {_fmt(box.bottom)}, "
            f"{_fmt(box.width)}×{_fmt(box.height)}")
        if hits:
            collisions += len(hits)
            for row in overlap_table(sorted(hits, key=lambda o: -o.pct_of_smaller)):
                say("  " + row)
        else:
            say(f"  clean: no overlap with {scope}")
        if hidden:
            say(f"  note: also overlaps hidden {', '.join(sorted(hidden))} (rerun with --include-hidden to count it)")

    overlaps = find_overlaps(list(frames.values()), allow, args.include_hidden)
    if overlaps:
        say(f"{len(overlaps)} overlapping pair(s) among {scope}:")
        for row in overlap_table(overlaps):
            say(row)
    else:
        say(f"No overlaps among {scope}.")

    if args.strict and (overlaps or collisions):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
