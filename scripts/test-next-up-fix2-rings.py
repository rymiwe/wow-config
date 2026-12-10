#!/usr/bin/env python3
"""NextUp fix 2, bug 3: the ring baseline uses the two best distinct owned rings with complete stats.

Case modelled on Ash's 3:40 PM save (synthetic ids and names): Finger 1 wears "Worn Test Ring" (990007, like
Dragonclaw: +7 Stamina, +5 health per 5), Finger 2 wears "Second Test Ring" (990009, like Purified: +12 Intellect,
+5 spell power), and the bags hold "Bag Test Ring" (990008, like Blush Ember: +4 Strength, +5 Agility, +8 Spirit).
The ForeverDB row for 990007 leaves out the health per 5 (3.5 for Ret instead of 8.5). The item cache has no file
for 990007. The AI Quest Helper equipped-gear text has "+5 Health Per 5 Sec., +7 Stamina".

Checks:
  (c1) the ring baseline is Worn Test Ring + Bag Test Ring (8.5 and 7.6), not Bag Test Ring + Second Test Ring;
  (c2) the two ring slots hold two different items (no ring counted twice).
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix2" / "rings"
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def ring_baseline() -> list[tuple]:
    import next_up_gear as G
    import next_up_baseline as B
    import next_up_parse as P
    ah = G._ah()
    aiqh = P.parse_aiqh(P.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    kw = {"gear_rows": aiqh["gear"]} if "gear_rows" in G.baseline_snapshot.__code__.co_varnames else {}
    with tempfile.TemporaryDirectory() as tmp:
        res = G.baseline_snapshot(
            ah, gearsnap=FIX / "GearSnap.lua", character="Testy", bags=aiqh["bags"], set_name="Retribution",
            weights=ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json", forever_data=FIX / "forever-data",
            items_cache=FIX / "items-cache", item_csv=FIX / "Item.csv", out_dir=Path(tmp), **kw)
        bpath, cache = res[0], (res[3] if len(res) > 3 else FIX / "items-cache")
        db = ah.LuaReader(Path(bpath).read_text(encoding="utf-8")).parse_file()["GearSnapDB"]
        items = B.ItemSources(ah, G._sources(), cache, FIX / "forever-data", FIX / "Item.csv")
        w = ah.read_weights([ROOT / "tools" / "ah-upgrades-weights" / "zygor-ret.json"])[0]
        out = []
        for s_ in (11, 12):
            v = db["Testy - Fakerealm"]["slots"][s_]
            lp = B.link_parts(ah, v) if v not in (False, None) else None
            if not lp:
                out.append((None, "empty", (), None))
                continue
            rec, _how = items.rec(lp[0], lp[1])
            score = round(ah.score(rec["stats"], w), 3) if rec and rec.get("stats") else None
            out.append((lp[0], lp[2], tuple(lp[1]), score))
    return out


def main() -> None:
    rings = ring_baseline()
    print(f"Ring baseline: {rings}")
    ids = [r[0] for r in rings]
    if len(set(ids)) != 2 or None in ids:
        fail(f"(c2) the two ring slots must hold two different rings, got {rings}")
    if set(ids) != {990007, 990008}:
        fail(f"(c1) ring baseline should be Worn Test Ring (990007, 8.5) + Bag Test Ring (990008, 7.6), got {rings}")
    print("test-next-up-fix2-rings: ok")


if __name__ == "__main__":
    main()
