#!/usr/bin/env python3
"""NextUp fix 1: auction (P3) upgrades are scored against the best item the target spec can use.

Case from the 2:21 PM snapshot (made synthetic here, invented item ids and names, no guide text):
the character wears Holy gear, the Retribution equipment set is saved (GearSnap stores set items as plain
ids, so the set's random-suffix cape loses its suffix), and the bags hold "Test Cape of the Bandit" and a
better belt. Before the fix the Back pick was a cheap cloak scored against the suffix-less cape, and the
Waist pick was scored against the cloth belt in the set instead of the better belt in the bags.

Expected to FAIL before tools/next_up_baseline.py exists and PASS after.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "baseline"
CLI = ROOT / "tools" / "next-up"
NOW = 1796854865 + 180


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(extra: list[str]) -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(FIX / "GearSnap.lua"), "--aiqh", str(FIX / "AIQuestHelper.lua"),
            "--character", "Testy", "--weights", str(ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"),
            "--forever-data", str(FIX / "forever-data"), "--prices", str(FIX / "tsm_AppData.lua"),
            "--constants", floor_off_constants(), "--now", str(NOW), "--top", "8"] + extra
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r.stdout


def p3_block(out: str) -> str:
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if "[P3]" in line:
            return "\n".join(lines[i:i + 3])
    return ""


def test_full_caches() -> None:
    out = run(["--items-cache", str(FIX / "items-cache"), "--item-csv", str(FIX / "Item.csv")])
    p3 = p3_block(out)
    if not p3:
        fail(f"no P3 row at all:\n{out}")
    if "Cheap Test Cloak" in p3:
        fail("Back: Cheap Test Cloak is offered, but the bags hold Test Cape of the Bandit (suffix variant), "
             f"which is better for Ret:\n{p3}")
    if "Auction Test Belt" not in p3:
        fail(f"Waist: Auction Test Belt should still be offered:\n{p3}")
    if "over Bag Test Belt" not in p3:
        fail(f"Waist: the belt must be scored against the better belt in the bags (Bag Test Belt):\n{p3}")
    if "over Cloth Test Rope" in p3:
        fail(f"Waist: scored against the cloth belt in the set, not the best owned belt:\n{p3}")


def test_without_item_cache() -> None:
    """No tooltip cache: the suffix variant cannot be resolved, so the saved set item stays the baseline."""
    out = run([])
    if "baseline left as saved" in out and "slot 15" not in out:
        fail(f"unexpected baseline note:\n{out}")


def main() -> None:
    test_full_caches()
    test_without_item_cache()
    print("test-next-up-baseline: ok")


if __name__ == "__main__":
    main()
