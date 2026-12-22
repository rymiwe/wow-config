#!/usr/bin/env python3
"""check-ui-overlaps.py: uiLayout parsing, overlap rules, --propose dry-runs, and the 0.4 / 0.71 fixtures."""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check-ui-overlaps.py"
FIXTURES = ROOT / "scripts" / "fixtures" / "ui-layout"
FIX_04 = FIXTURES / "gearsnap-scale-0.4.lua"
FIX_071 = FIXTURES / "gearsnap-scale-0.71.lua"
SHIFT_ON_BAR7 = "ShiftAB=BOTTOM,ElvUIParent,BOTTOM,255,4"
SHIFT_CLEAR = "ShiftAB=BOTTOM,ElvUIParent,BOTTOM,0,60"

cu = SourceFileLoader("check_ui_overlaps", str(SCRIPT)).load_module()


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(*args: str) -> tuple[int, str]:
    buf = io.StringIO()
    code = cu.run(list(args), out=buf)
    return code, buf.getvalue()


def write_sv(text: str) -> Path:
    td = Path(tempfile.mkdtemp())
    p = td / "GearSnap.lua"
    p.write_text(text, encoding="utf-8")
    return p


SMALL_SV = """
GearSnapDB = {
  ["Old - Forever"] = {
    ["uiLayout"] = { ["time"] = 100, ["uiScale"] = 0.71, ["screenWidth"] = 2704.2, ["screenHeight"] = 1521.1,
      ["frames"] = { ["A"] = { ["left"] = 0, ["bottom"] = 0, ["width"] = 10, ["height"] = 10, ["shown"] = true } } },
  },
  ["Wesso - Forever"] = {
    ["level"] = 43,
    ["slots"] = { "link", false },
    ["uiLayout"] = {
      ["time"] = 200, ["uiScale"] = 0.4, ["screenWidth"] = 9600, ["screenHeight"] = 5400,
      ["physWidth"] = 3840, ["physHeight"] = 2160, ["elvUIScale"] = 0.4,
      ["frames"] = {
        ["Bar"] = { ["left"] = 100, ["bottom"] = 4, ["width"] = 200, ["height"] = 40,
                    ["shown"] = true, ["moverShown"] = false, ["anchor"] = "BOTTOM,ElvUIParent,BOTTOM,-4500,4" },
        ["Touch"] = { ["left"] = 299, ["bottom"] = 4, ["width"] = 50, ["height"] = 40, ["shown"] = true },
        ["Over"] = { ["left"] = 250, ["bottom"] = 20, ["width"] = 100, ["height"] = 40, ["shown"] = true },
        ["Ghost"] = { ["left"] = 120, ["bottom"] = 10, ["width"] = 40, ["height"] = 10, ["shown"] = false },
      },
    },
  },
  ["NoLayout - Forever"] = { ["level"] = 10 },
}
"""


def test_parse_uilayout() -> None:
    p = write_sv(SMALL_SV)
    lay = cu.load_layout(p, None)
    if lay.key != "Wesso - Forever":
        fail(f"default record must be the newest uiLayout, got {lay.key}")
    if (lay.ui_scale, lay.screen_width, lay.screen_height) != (0.4, 9600.0, 5400.0):
        fail(f"scale/screen wrong: {lay}")
    if sorted(lay.frames) != ["Bar", "Ghost", "Over", "Touch"]:
        fail(f"frames wrong: {sorted(lay.frames)}")
    bar = lay.frames["Bar"]
    if (bar.left, bar.bottom, bar.width, bar.height, bar.shown) != (100.0, 4.0, 200.0, 40.0, True):
        fail(f"Bar box wrong: {bar}")
    if bar.anchor != "BOTTOM,ElvUIParent,BOTTOM,-4500,4":
        fail(f"Bar anchor wrong: {bar.anchor}")
    if lay.frames["Ghost"].shown or lay.frames["Touch"].shown is not True:
        fail("shown flags wrong")
    if cu.load_layout(p, "Old").key != "Old - Forever":
        fail("--char by bare name must pick that record")
    if cu.load_layout(p, "Old - Forever").ui_scale != 0.71:
        fail("--char by full key must pick that record")
    for bad_char in ("NoLayout", "Nobody"):
        try:
            cu.load_layout(p, bad_char)
        except cu.InputError:
            continue
        fail(f"--char {bad_char} must be an input error")
    code, _ = run("--file", str(write_sv("GearSnapDB = { ['X - Y'] = { level = 1 } }")))
    if code != 2:
        fail(f"a file with no uiLayout must exit 2, got {code}")


def test_overlap_rules() -> None:
    lay = cu.load_layout(write_sv(SMALL_SV), None)
    frames = list(lay.frames.values())
    names = [(o.a.name, o.b.name) for o in cu.find_overlaps(frames, set())]
    # Touch shares exactly 1 unit with Bar's right edge: a border touch, not an overlap.
    if names != [("Over", "Touch"), ("Bar", "Over")]:
        fail(f"visible overlaps wrong: {names}")
    with_hidden = [(o.a.name, o.b.name) for o in cu.find_overlaps(frames, set(), include_hidden=True)]
    if ("Bar", "Ghost") not in with_hidden or len(with_hidden) != 3:
        fail(f"--include-hidden must add Bar/Ghost: {with_hidden}")
    if cu.find_overlaps(frames, {frozenset(("Bar", "Over")), frozenset(("Over", "Touch"))}):
        fail("allowlisted pairs must be ignored")
    over = next(o for o in cu.find_overlaps(frames, set()) if o.a.name == "Bar")
    if (over.width, over.height) != (50.0, 24.0):
        fail(f"Bar/Over overlap size wrong: {over.width}x{over.height}")
    # 50*24 / min(200*40, 100*40) = 1200 / 4000
    if abs(over.pct_of_smaller - 30.0) > 1e-9:
        fail(f"Bar/Over % of smaller wrong: {over.pct_of_smaller}")
    a = cu.Box("a", 0, 0, 10, 10)
    for b, want in [
        (cu.Box("b", 9, 0, 10, 10), False),     # 1.0 wide: touch
        (cu.Box("b", 8.9, 0, 10, 10), True),    # 1.1 wide: overlap
        (cu.Box("b", 0, 9, 10, 10), False),     # 1.0 tall: touch
        (cu.Box("b", 10, 0, 10, 10), False),    # edge to edge
        (cu.Box("b", 2, 2, 3, 3), True),        # contained
    ]:
        if (cu.overlap(a, b) is not None) != want:
            fail(f"overlap({a}, {b}) should be {want}")

    code, out = run("--file", str(write_sv(SMALL_SV)))
    if code != 0 or "2 overlapping pair(s) among visible frames:" not in out:
        fail(f"report without --strict must exit 0 and list 2 pairs:\n{out}")
    if "Bar      Over     50.0×24.0    30.0%" not in out:
        fail(f"table row missing:\n{out}")
    code, _ = run("--file", str(write_sv(SMALL_SV)), "--strict")
    if code != 1:
        fail(f"--strict with visible overlaps must exit 1, got {code}")
    code, out = run("--file", str(write_sv(SMALL_SV)), "--strict", "--allow", "Bar,Over", "--allow", "Over,Touch")
    if code != 0 or "No overlaps among visible frames." not in out:
        fail(f"--allow must clear the pairs:\n{out}")


def test_fixtures_clean_and_hidden() -> None:
    for fix in (FIX_04, FIX_071):
        code, out = run("--file", str(fix), "--strict")
        if code != 0 or "No overlaps among visible frames." not in out:
            fail(f"{fix.name} must be clean (mover/Blizzard pairs are allowlisted):\n{out}")
        code, out = run("--file", str(fix), "--include-hidden", "--strict")
        if code != 1 or "ElvAB_1  ElvAB_6  300.0×40.0   100.0%" not in out:
            fail(f"{fix.name} --include-hidden must report the hidden bar 6 under bar 1:\n{out}")


def test_propose() -> None:
    cases = [
        # fixture, screen width, ShiftAB left at 255,4 (= W/2 + 255 - 120/2), left at 0,60
        (FIX_04, 9600.0, 4995.0, 4740.0),
        (FIX_071, 2704.2, 1547.1, 1292.1),
    ]
    for fix, width, left_hit, left_clear in cases:
        lay = cu.load_layout(fix, None)
        if lay.screen_width != width:
            fail(f"{fix.name}: screen width {lay.screen_width} != {width}")
        code, out = run("--file", str(fix), "--strict", "--propose", SHIFT_ON_BAR7)
        if code != 1:
            fail(f"{fix.name}: ShiftAB at 255,4 must fail --strict, got {code}:\n{out}")
        if f"-> left {left_hit:.1f}, bottom 4.0, 120.0×30.0" not in out:
            fail(f"{fix.name}: ShiftAB placement wrong:\n{out}")
        if "  ShiftAB  ElvAB_7  119.0×30.0   99.2%" not in out:
            fail(f"{fix.name}: collision with ElvAB_7 not reported:\n{out}")
        code, out = run("--file", str(fix), "--strict", "--propose", SHIFT_CLEAR)
        if code != 0 or "  clean: no overlap with visible frames" not in out:
            fail(f"{fix.name}: ShiftAB at 0,60 must be clean:\n{out}")
        if f"-> left {left_clear:.1f}, bottom 60.0" not in out:
            fail(f"{fix.name}: clean placement wrong:\n{out}")

    # Bar 7 hidden (empty or disabled): only --include-hidden counts the anchor-mode collision.
    hidden7 = FIX_04.read_text(encoding="utf-8")
    start = hidden7.index('["ElvAB_7"]')
    shown_at = hidden7.index('["shown"] = true', start)
    hidden7 = hidden7[:shown_at] + '["shown"] = false' + hidden7[shown_at + len('["shown"] = true'):]
    p = write_sv(hidden7)
    code, out = run("--file", str(p), "--strict", "--propose", SHIFT_ON_BAR7)
    if code != 0 or "clean: no overlap with visible frames" not in out:
        fail(f"hidden bar 7 must not count without --include-hidden:\n{out}")
    if "note: also overlaps hidden ElvAB_7" not in out:
        fail(f"hidden overlap note missing:\n{out}")
    code, out = run("--file", str(p), "--strict", "--include-hidden", "--propose", SHIFT_ON_BAR7)
    if code != 1 or "  ShiftAB  ElvAB_7  119.0×30.0   99.2%" not in out:
        fail(f"--include-hidden must catch ShiftAB on hidden bar 7:\n{out}")

    # Anchors relative to another captured frame, and every point name.
    lay = cu.load_layout(FIX_04, None)
    b = cu.place(lay, "ShiftAB", "BOTTOMLEFT,ElvAB_7,TOPLEFT,0,2")
    bar7 = lay.frames["ElvAB_7"]
    if (b.left, b.bottom) != (bar7.left, bar7.top + 2):
        fail(f"relative-frame anchor wrong: {b}")
    b = cu.place(lay, "ShiftAB", "TOPRIGHT,UIParent,TOPRIGHT,-10,-10")
    if (b.left, b.bottom) != (9600 - 10 - 120, 5400 - 10 - 30):
        fail(f"TOPRIGHT anchor wrong: {b}")
    b = cu.place(lay, "ShiftAB", "CENTER,ElvUIParent,CENTER,0,0")
    if (b.left, b.bottom) != (4740.0, 2685.0):
        fail(f"CENTER anchor wrong: {b}")
    b = cu.place(lay, "ShiftAB", "LEFT,ElvUIParent,LEFT,5,0")
    if (b.left, b.bottom) != (5.0, 2685.0):
        fail(f"LEFT anchor wrong: {b}")
    for bad in ("Nope=BOTTOM,ElvUIParent,BOTTOM,0,0", "ShiftAB=BOTTOM,ElvUIParent,BOTTOM,0",
                "ShiftAB=BOTTOM,Nowhere,BOTTOM,0,0", "ShiftAB=MIDDLE,ElvUIParent,BOTTOM,0,0",
                "ShiftAB=BOTTOM,ElvUIParent,BOTTOM,x,0", "ShiftAB"):
        code, _ = run("--file", str(FIX_04), "--propose", bad)
        if code != 2:
            fail(f"--propose {bad!r} must exit 2, got {code}")


def test_cli_and_discovery() -> None:
    out = subprocess.run([sys.executable, str(SCRIPT), "--file", str(FIX_071), "--strict", "--propose", SHIFT_ON_BAR7],
                         capture_output=True, text=True, encoding="utf-8", check=False)
    if out.returncode != 1 or "ShiftAB  ElvAB_7" not in out.stdout:
        fail(f"CLI run wrong ({out.returncode}):\n{out.stdout}\n{out.stderr}")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        try:
            cu.discover(root)
        except cu.InputError:
            pass
        else:
            fail("discover with no files must be an input error")
        older = root / "_forever_/WTF/Account/A/SavedVariables/GearSnap.lua"
        newer = root / "_forever_/WTF/Account/B/SavedVariables/GearSnap.lua"
        for i, p in enumerate((older, newer)):
            p.parent.mkdir(parents=True)
            p.write_text(SMALL_SV, encoding="utf-8")
            os.utime(p, (1000 + i, 1000 + i))
        if cu.discover(root) != newer:
            fail("discover must pick the newest GearSnap.lua")


def main() -> None:
    test_parse_uilayout()
    test_overlap_rules()
    test_fixtures_clean_and_hidden()
    test_propose()
    test_cli_and_discovery()
    print("test-check-ui-overlaps: ok")


if __name__ == "__main__":
    main()
