#!/usr/bin/env python3
"""NextUp fix 2, bug 2: an equipped item whose ForeverDB row is missing stats gets them from the worn-gear stats in the NextUp snapshot.

Case modelled on Ash's 3:40 PM save (synthetic ids and names): the Waist slot wears "Cloth Test Rope" (990004).
The ForeverDB row for it has a stripped tooltip (+10 Intellect and the "damage and healing ... up to 7" line only:
no armor, no health per 5). The bags hold "Bag Test Belt" (plate, 10.765 for Ret). The item cache has no file for
990004. The NextUp snapshot's worn-gear stats have the full stats (+10 Intellect, +28 Armor, +5 Health Per 5 Sec.,
+7 Spell Power).

Checks:
  (b1) the stats used for the worn rope include ARMOR 28 and HEALTH_REGENERATION 5;
  (b2) the Waist baseline. Under the unchanged Zygor Ret weights the rope scores 7.686 with its full stats (cloth
       x0.9) and Bag Test Belt scores 10.765, so the baseline is Bag Test Belt. This test records that; it does
       not assert that the rope is the baseline.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix2" / "waist"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(tmp: Path) -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(FIX / "GearSnap.lua"), "--nextup-sv", str(FIX / "NextUp.lua"),
            "--character", "Testy", "--weights", str(ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"),
            "--forever-data", str(FIX / "forever-data"), "--prices", str(FIX / "tsm_AppData.lua"),
            "--items-cache", str(FIX / "items-cache"), "--item-csv", str(FIX / "Item.csv"),
            "--now", str(NOW), "--top", "8"]
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r.stdout


def baseline_back() -> tuple:
    """Read the baseline GearSnap file that next-up writes in its temp dir (present since fix 1)."""
    import next_up_gear as G
    import next_up_baseline as B
    import next_up_parse as P
    ah = G._ah()
    snap = P.parse_nextup_snapshot(P.read_lua_file(FIX / "NextUp.lua")["NextUpDB"])
    kw = {"gear_rows": snap["gear"]} if "gear_rows" in G.baseline_snapshot.__code__.co_varnames else {}
    with tempfile.TemporaryDirectory() as tmp:
        res = G.baseline_snapshot(
            ah, gearsnap=FIX / "GearSnap.lua", character="Testy", bags=snap["bags"], set_name="Retribution",
            weights=ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json", forever_data=FIX / "forever-data",
            items_cache=FIX / "items-cache", item_csv=FIX / "Item.csv", out_dir=Path(tmp), **kw)
        bpath, cache = res[0], (res[3] if len(res) > 3 else FIX / "items-cache")
        db = ah.LuaReader(Path(bpath).read_text(encoding="utf-8")).parse_file()["GearSnapDB"]
        link = db["Testy - Fakerealm"]["slots"][15]
        lp = B.link_parts(ah, link)
        items = B.ItemSources(ah, G._sources(), cache, FIX, FIX / "Item.csv")
        rec, _how = items.rec(lp[0], lp[1])
        w = ah.read_weights([ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"])[0]
        score = round(ah.score(rec["stats"], w), 3) if rec and rec.get("stats") else None
    return (lp[0], lp[2], tuple(lp[1]), score)


def p3_block(out: str) -> str:
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if "[P3]" in line:
            return "\n".join(lines[i:i + 3])
    return ""


def baseline_slot(slot: int) -> tuple:
    import next_up_gear as G
    import next_up_baseline as B
    import next_up_parse as P
    ah = G._ah()
    snap = P.parse_nextup_snapshot(P.read_lua_file(FIX / "NextUp.lua")["NextUpDB"])
    kw = {"gear_rows": snap["gear"]} if "gear_rows" in G.baseline_snapshot.__code__.co_varnames else {}
    with tempfile.TemporaryDirectory() as tmp:
        res = G.baseline_snapshot(
            ah, gearsnap=FIX / "GearSnap.lua", character="Testy", bags=snap["bags"], set_name="Retribution",
            weights=ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json", forever_data=FIX / "forever-data",
            items_cache=FIX / "items-cache", item_csv=FIX / "Item.csv", out_dir=Path(tmp), **kw)
        bpath, cache = res[0], (res[3] if len(res) > 3 else FIX / "items-cache")
        db = ah.LuaReader(Path(bpath).read_text(encoding="utf-8")).parse_file()["GearSnapDB"]
        items = B.ItemSources(ah, G._sources(), cache, FIX / "forever-data", FIX / "Item.csv")
        w = ah.read_weights([ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"])[0]
        out = []
        for s_ in (slot,):
            lp = B.link_parts(ah, db["Testy - Fakerealm"]["slots"][s_])
            rec, how = items.rec(lp[0], lp[1])
            out.append((lp[0], lp[2], tuple(lp[1]), (rec or {}).get("stats"), how))
        rope, how = items.rec(990004, ())
    return out[0], ((rope or {}).get("stats"), how)


def main() -> None:
    base, rope = baseline_slot(6)
    print(f"Waist baseline: {base}")
    print(f"Cloth Test Rope stats used: {rope}")
    stats = rope[0] or {}
    if stats.get("ARMOR") != 28 or stats.get("HEALTH_REGENERATION") != 5:
        fail(f"(b1) Cloth Test Rope should carry ARMOR 28 and HEALTH_REGENERATION 5 from the NextUp snapshot worn-gear "
             f"stats, got {stats}")
    print("test-next-up-fix2-waist: ok")


if __name__ == "__main__":
    main()
