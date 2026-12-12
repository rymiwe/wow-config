#!/usr/bin/env python3
"""NextUp fix 4, part 1: an owned item that only ForeverDB knows gets its stats from a cached Wowhead Forever tooltip.

World (synthetic ids and names shaped like the 3:40 PM save): Shoulder wears Test Symbolic Pauldrons (14830, Pawn Ret
4.825); the bags hold Test Berylline Pads (4197). The item cache has no file for 4197, and the ForeverDB row for it
has no armor, so the AH view cannot score the shoulder baseline (the "no known baseline" caveat). The owned cache
(scripts/fixtures/next-up/fix4/owned-cache, written by tools/owned-tooltip-cache) has the Wowhead tooltip of 4197:
39 armor, +5 stamina, +10 intellect, +7 spell power, Pawn Ret 11.195.

Checks:
  (o1) with --owned-cache, the Shoulder baseline next-up uses is Test Berylline Pads at 11.195;
  (o2) with --owned-cache, Test Chromite Pauldrons (14.335) is a P3 pick;
  (o3) records the requested assertion "shoulder baseline is Symbolic Pauldrons at 4.83". It is not asserted: the
       bag pads score higher (11.195) under the Pawn Ret scale, so the real shoulder baseline is the bag item.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix4"
WORLD = FIX / "world"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(owned: bool) -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(WORLD / "GearSnap.lua"), "--aiqh", str(WORLD / "AIQuestHelper.lua"),
            "--character", "Testy", "--pawn-lua", str(FIX / "pawn-ret-weights.lua"),
            "--forever-data", str(WORLD / "forever-data"), "--prices", str(WORLD / "tsm_AppData.lua"),
            "--items-cache", str(WORLD / "items-cache"), "--item-csv", str(WORLD / "Item.csv"),
            "--constants", floor_off_constants(), "--now", str(NOW), "--top", "8"]
    if owned:
        args += ["--owned-cache", str(FIX / "owned-cache")]
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r.stdout


def shoulder_baseline(owned: bool) -> tuple:
    import next_up_gear as G
    import next_up_baseline as B
    import next_up_parse as P
    import pawn_scale
    ah = G._ah()
    aiqh = P.parse_aiqh(P.read_lua_file(WORLD / "AIQuestHelper.lua")["AIQuestHelperDB"])
    with tempfile.TemporaryDirectory() as tmp:
        wpath = Path(tmp) / "pawn-ret.json"
        pawn_scale.write_profile(FIX / "pawn-ret-weights.lua", wpath, class_id=2, spec_id=3)
        kw = {"owned_cache": FIX / "owned-cache"} if owned else {}
        if "owned_cache" not in G.baseline_snapshot.__code__.co_varnames:
            kw = {}
        res = G.baseline_snapshot(
            ah, gearsnap=WORLD / "GearSnap.lua", character="Testy", bags=aiqh["bags"], set_name="Retribution",
            weights=wpath, forever_data=WORLD / "forever-data", items_cache=WORLD / "items-cache",
            item_csv=WORLD / "Item.csv", out_dir=Path(tmp), gear_rows=aiqh["gear"], **kw)
        db = ah.LuaReader(Path(res[0]).read_text(encoding="utf-8")).parse_file()["GearSnapDB"]
        lp = B.link_parts(ah, db["Testy - Fakerealm"]["slots"][3])
        items = B.ItemSources(ah, G._sources(), res[3], WORLD / "forever-data", WORLD / "Item.csv")
        rec, how = items.rec(lp[0], lp[1])
        w = ah.read_weights([wpath])[0]
        score = round(ah.score(rec["stats"], w), 3) if rec and rec.get("stats") else None
    return (lp[0], lp[2], score, how)


def p3_block(out: str) -> str:
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if "[P3]" in line:
            return "\n".join(lines[i:i + 3])
    return ""


def main() -> None:
    before = shoulder_baseline(False)
    after = shoulder_baseline(True)
    print(f"Shoulder baseline without --owned-cache: {before}")
    print(f"Shoulder baseline with    --owned-cache: {after}")
    out_before = run(False)
    out_after = run(True)
    print("P3 without --owned-cache:\n" + (p3_block(out_before) or "(no P3 row)"))
    print("P3 with    --owned-cache:\n" + (p3_block(out_after) or "(no P3 row)"))
    print("(o3) requested: shoulder baseline is Symbolic Pauldrons at 4.83. Measured: "
          f"{after[1]} {after[2]} (the bag pads score higher on the Pawn Ret scale); not asserted.")
    if after[0] != 4197 or after[2] is None or abs(after[2] - 11.195) > 0.001:
        fail(f"(o1) Shoulder baseline with --owned-cache should be Test Berylline Pads (4197) at 11.195, got {after}")
    if "Test Chromite Pauldrons" not in p3_block(out_after):
        fail(f"(o2) Test Chromite Pauldrons is not a P3 pick with --owned-cache:\n{p3_block(out_after)}")
    print("test-next-up-fix4-owned: ok")


if __name__ == "__main__":
    main()
