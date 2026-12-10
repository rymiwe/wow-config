#!/usr/bin/env python3
"""NextUp fix 2, bug 1: a random-suffix item keeps its suffix stats when the <id>_b<bonus>.json file is missing.

Case modelled on Ash's 3:40 PM save (synthetic ids and names): the Back slot wears "Test Cape of the Bandit"
(990001, bonus 12751), the item cache has only the base 990001.json (no suffix variant file), and the AI Quest
Helper equipped-gear text carries the full suffix stats (+23 Armor, +3 Agility, +6 Stamina, +7 Attack Power).

Checks:
  (a1) the Back baseline is Test Cape of the Bandit with its suffix bonus on the link;
  (a2) Cheap Test Cloak (4.01 for Ret) is not a P3 pick, because the suffix cape scores 7.905.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix2" / "suffix"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(tmp: Path) -> str:
    args = [sys.executable, str(CLI), "--gearsnap", str(FIX / "GearSnap.lua"), "--aiqh", str(FIX / "AIQuestHelper.lua"),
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
    aiqh = P.parse_aiqh(P.read_lua_file(FIX / "AIQuestHelper.lua")["AIQuestHelperDB"])
    kw = {"gear_rows": aiqh["gear"]} if "gear_rows" in G.baseline_snapshot.__code__.co_varnames else {}
    with tempfile.TemporaryDirectory() as tmp:
        res = G.baseline_snapshot(
            ah, gearsnap=FIX / "GearSnap.lua", character="Testy", bags=aiqh["bags"], set_name="Retribution",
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


def main() -> None:
    back = baseline_back()
    print(f"Back baseline: {back}")
    if back[0] != 990001 or back[1] != "Test Cape of the Bandit" or not back[2]:
        fail(f"(a1) Back baseline should be Test Cape of the Bandit with its suffix bonus, got {back}")
    if back[3] is None or abs(back[3] - 7.905) > 0.001:
        fail(f"(a1) Back baseline score should be 7.905 (suffix stats), got {back}")
    with tempfile.TemporaryDirectory() as tmp:
        out = run(Path(tmp))
    p3 = p3_block(out)
    print(p3 or "(no P3 row)")
    if "Cheap Test Cloak" in p3:
        fail(f"(a2) Cheap Test Cloak is a P3 pick although Test Cape of the Bandit (7.905) is worn:\n{p3}")
    print("test-next-up-fix2-suffix: ok")


if __name__ == "__main__":
    main()
