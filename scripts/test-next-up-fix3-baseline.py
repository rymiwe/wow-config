#!/usr/bin/env python3
"""NextUp fix 3, part 2: with the Pawn Ret scale, the waist baseline is Blightleaf Rope and the AH does not offer
Enormous Ogre Belt or Dark Leather Cloak.

World (real item ids, synthetic stat-line tooltips; scores computed by the Pawn Ret scale):
  worn   Waist Blightleaf Rope 14.64           bags  Symbolic Belt 10.045
  worn   Back  Twilight Cape of the Bandit 6.265 (bonus 12751)   bags  Long Silken Cloak 6.12
  on the AH: Enormous Ogre Belt 14.57, Dark Leather Cloak 3.29
Checks:
  (g1) the Waist baseline next-up hands to ah-upgrades is Blightleaf Rope (273039);
  (g2) the P3 row names neither Enormous Ogre Belt nor Dark Leather Cloak.
The scale is read with --pawn-lua from a numbers-only fixture shaped like ClassicHawsJon.lua.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix3"
WORLD = FIX / "world"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run() -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(WORLD / "GearSnap.lua"), "--aiqh", str(WORLD / "AIQuestHelper.lua"),
            "--character", "Testy", "--pawn-lua", str(FIX / "pawn-ret-weights.lua"),
            "--forever-data", str(WORLD / "forever-data"), "--prices", str(WORLD / "tsm_AppData.lua"),
            "--items-cache", str(WORLD / "items-cache"), "--item-csv", str(WORLD / "Item.csv"),
            "--now", str(NOW), "--top", "8"]
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r.stdout


def waist_baseline() -> tuple:
    import next_up_gear as G
    import next_up_baseline as B
    import next_up_parse as P
    import pawn_scale
    ah = G._ah()
    aiqh = P.parse_aiqh(P.read_lua_file(WORLD / "AIQuestHelper.lua")["AIQuestHelperDB"])
    with tempfile.TemporaryDirectory() as tmp:
        wpath = Path(tmp) / "pawn-ret.json"
        pawn_scale.write_profile(FIX / "pawn-ret-weights.lua", wpath, class_id=2, spec_id=3)
        res = G.baseline_snapshot(
            ah, gearsnap=WORLD / "GearSnap.lua", character="Testy", bags=aiqh["bags"], set_name="Retribution",
            weights=wpath, forever_data=WORLD / "forever-data", items_cache=WORLD / "items-cache",
            item_csv=WORLD / "Item.csv", out_dir=Path(tmp), gear_rows=aiqh["gear"])
        db = ah.LuaReader(Path(res[0]).read_text(encoding="utf-8")).parse_file()["GearSnapDB"]
        lp = B.link_parts(ah, db["Testy - Fakerealm"]["slots"][6])
        items = B.ItemSources(ah, G._sources(), res[3], WORLD / "forever-data", WORLD / "Item.csv")
        rec, _how = items.rec(lp[0], lp[1])
        w = ah.read_weights([wpath])[0]
        score = round(ah.score(rec["stats"], w), 3) if rec and rec.get("stats") else None
    return (lp[0], lp[2], score)


def p3_block(out: str) -> str:
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if "[P3]" in line:
            return "\n".join(lines[i:i + 3])
    return ""


def main() -> None:
    waist = waist_baseline()
    print(f"Waist baseline: {waist}")
    if waist[0] != 273039:
        fail(f"(g1) Waist baseline should be Blightleaf Rope (273039, 14.64), got {waist}")
    out = run()
    p3 = p3_block(out)
    print(p3 or "(no P3 row)")
    for name in ("Enormous Ogre Belt", "Dark Leather Cloak"):
        if name in p3:
            fail(f"(g2) {name} is a P3 pick:\n{p3}")
    print("test-next-up-fix3-baseline: ok")


if __name__ == "__main__":
    main()
