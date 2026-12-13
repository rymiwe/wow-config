#!/usr/bin/env python3
"""NextUp fix 5, item 1: next-up must run where symlinks are not allowed (Windows without the privilege).

Ash's run on Windows failed with "[WinError 1314] A required privilege is not held by the client" at --owned-cache,
because the temp items-cache that merges the owned tooltips was built from symlinks. The worn-gear stats
overlay (then from AI Quest Helper, since 2026-12-13 from the NextUp snapshot) built its temp cache the same way.

The test runs the real CLI in a child process in which os.symlink and Path.symlink_to raise that error, on the two
paths that build a temp items-cache:
  (s1) --owned-cache (fix 4 world: the owned tooltip of Test Berylline Pads is merged into the cache);
  (s2) the gear-text overlay (fix 2 suffix world: the Back slot's stats come from the NextUp snapshot's worn gear).
Each must exit 0 and print exactly what it prints when symlinks work.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXES = ROOT / "scripts" / "fixtures" / "next-up"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600

NO_SYMLINKS = r"""
import os, pathlib, runpy, sys
def deny(*a, **k):
    raise OSError(1314, "A required privilege is not held by the client", None, 1314)
os.symlink = deny
pathlib.Path.symlink_to = deny
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def fail(msg: str) -> None:
    raise AssertionError(msg)


def cases() -> dict:
    fix4 = FIXES / "fix4"
    fix2 = FIXES / "fix2" / "suffix"
    return {
        "s1 --owned-cache": [
            "--gearsnap", fix4 / "world" / "GearSnap.lua", "--nextup-sv", fix4 / "world" / "NextUp.lua",
            "--character", "Testy", "--pawn-lua", fix4 / "pawn-ret-weights.lua",
            "--forever-data", fix4 / "world" / "forever-data", "--prices", fix4 / "world" / "tsm_AppData.lua",
            "--items-cache", fix4 / "world" / "items-cache", "--item-csv", fix4 / "world" / "Item.csv",
            "--owned-cache", fix4 / "owned-cache", "--now", NOW, "--top", 8],
        "s2 gear-text overlay": [
            "--gearsnap", fix2 / "GearSnap.lua", "--nextup-sv", fix2 / "NextUp.lua", "--character", "Testy",
            "--weights", ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json",
            "--forever-data", fix2 / "forever-data", "--prices", fix2 / "tsm_AppData.lua",
            "--items-cache", fix2 / "items-cache", "--item-csv", fix2 / "Item.csv", "--now", NOW, "--top", 8],
    }


def run(args: list, symlinks: bool) -> subprocess.CompletedProcess:
    argv = [str(a) for a in args]
    cmd = [sys.executable, str(CLI)] + argv if symlinks else [sys.executable, "-c", NO_SYMLINKS, str(CLI)] + argv
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def main() -> None:
    problems = []
    for name, args in cases().items():
        normal = run(args, True)
        if normal.returncode != 0:
            fail(f"({name}) baseline run with symlinks failed ({normal.returncode}):\n{normal.stderr}")
        denied = run(args, False)
        print(f"{name}: with symlinks rc={normal.returncode}; symlinks denied rc={denied.returncode}")
        if denied.returncode != 0:
            problems.append(f"({name}) next-up fails when symlinks are denied (rc {denied.returncode}): "
                            f"{denied.stderr.strip()[-300:]}")
        elif denied.stdout != normal.stdout:
            problems.append(f"({name}) output differs when symlinks are denied:\n{denied.stdout}\n--- vs ---\n{normal.stdout}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix5-symlink: ok")


if __name__ == "__main__":
    main()
