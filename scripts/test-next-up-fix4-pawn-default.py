#!/usr/bin/env python3
"""NextUp fix 4, part 2: Pawn's ClassicHawsJon.lua is used for Ret by default when it is found under the game folder.

--pawn-lua and --weights still override it. When it is not found, next-up falls back to the Zygor Ret weights and says so.

Checks:
  (p1) found: --game-dir points at a game folder with _forever_/Interface/AddOns/Pawn/ClassicHawsJon.lua (numbers-only
       fixture). With no --pawn-lua and no --weights, the note says the Pawn Ret scale was found and is the default, and
       the output equals the run that passes that file with --pawn-lua;
  (p2) not found: --game-dir points at an empty folder. The note says Pawn's file was not found and that it fell back to
       the Zygor Ret weights, and the output equals the run that passes zygor-ret.json with --weights;
  (p3) override: the found game folder plus --weights zygor-ret.json gives the Zygor output.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix4"
WORLD = FIX / "world"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(extra: list[str]) -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(WORLD / "GearSnap.lua"), "--aiqh", str(WORLD / "AIQuestHelper.lua"),
            "--character", "Testy", "--forever-data", str(WORLD / "forever-data"), "--prices", str(WORLD / "tsm_AppData.lua"),
            "--items-cache", str(WORLD / "items-cache"), "--item-csv", str(WORLD / "Item.csv"), "--now", str(NOW), "--top", "8"]
    r = subprocess.run(args + extra, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}) with {extra}:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def body(out: str) -> str:
    """Output without the 'Ret scale:' note, so runs can be compared on rows."""
    return "\n".join(l for l in out.splitlines() if "Ret scale:" not in l)


def scale_line(out: str) -> str:
    return next((l.strip() for l in out.splitlines() if "Ret scale:" in l), "(no Ret scale note)")


def main() -> None:
    found = ["--game-dir", str(FIX / "game")]
    with tempfile.TemporaryDirectory() as empty:
        missing = ["--game-dir", empty]
        pawn_explicit = run(["--pawn-lua", str(FIX / "pawn-ret-weights.lua")])
        zygor_explicit = run(["--weights", str(ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json")])
        auto_found = run(found)
        auto_missing = run(missing)
        override = run(found + ["--weights", str(ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json")])
    for label, out in (("(p1) found, no scale flag", auto_found), ("(p2) not found, no scale flag", auto_missing),
                       ("(p3) found + --weights zygor-ret", override), ("--pawn-lua explicit", pawn_explicit),
                       ("--weights zygor-ret explicit", zygor_explicit)):
        print(f"{label}: {scale_line(out)}")
    if "found, default" not in scale_line(auto_found) or "Pawn" not in scale_line(auto_found):
        fail(f"(p1) expected a note that the Pawn Ret scale was found and is the default, got: {scale_line(auto_found)}")
    if body(auto_found) != body(pawn_explicit):
        fail("(p1) default-found output differs from --pawn-lua output")
    if "not found" not in scale_line(auto_missing) or "Zygor Ret" not in scale_line(auto_missing):
        fail(f"(p2) expected a note that Pawn's file was not found and Zygor Ret weights are the fallback, got: "
             f"{scale_line(auto_missing)}")
    if body(auto_missing) != body(zygor_explicit):
        fail("(p2) default-not-found output differs from --weights zygor-ret output")
    if body(override) != body(zygor_explicit):
        fail("(p3) --weights did not override the found Pawn file")
    print("test-next-up-fix4-pawn-default: ok")


if __name__ == "__main__":
    main()
