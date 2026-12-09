"""NextUp gear numbers: ask tools/ah-upgrades for dungeon, quest and auction gains, as plain dicts.

Offline and read-only. The numbers are exactly what `tools/ah-upgrades` prints; this only reshapes them
for the ranker. Every input path is optional: with none of them the ranker simply reports what it did
not evaluate.
"""
from __future__ import annotations

import contextlib
import io
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _ah():
    return SourceFileLoader("ah_upgrades_tool", str(HERE / "ah-upgrades")).load_module()


def gear_inputs(*, gearsnap: Path, character: str, set_name: str, weights: Path, forever_data: Path, now: int,
                prices: Path | None = None, realm: str = "Normal-Horde", items_cache: Path | None = None,
                item_csv: Path | None = None) -> dict:
    ah = _ah()
    base = ["--character", character, "--forever-data", str(forever_data), "--gearsnap", str(gearsnap), "--set", set_name,
            "--weights", str(weights), "--now", str(now), "--top", "5"]
    if items_cache:
        base += ["--items-cache", str(items_cache)]
    if item_csv:
        base += ["--item-csv", str(item_csv)]
    notes: list[str] = []
    err = io.StringIO()
    cap: dict = {}
    with contextlib.redirect_stderr(err):
        ah.run_sources(ah.parse_args(["--rank", "combined"] + base), cap)
    profile = cap["ctx"]["weights"][0]["profile"]
    dungeons = []
    for r in cap["dungeons"]["rows"]:
        items = [{"name": it.get("name"), "slot": it.get("slot"), "gains": it.get("gains"), "drop_pct": it.get("drop_pct")}
                 for it in r.get("items") or []]
        dungeons.append({"name": r["name"], "level_min": r["level_min"], "level_max": r["level_max"],
                         "expected": r["expected"], "items": items})
    qgains = [(q.get("best_reward") or {}).get("gains", {}).get(profile, 0.0) for q in cap["quests"]["rows"]]
    out = {"profile": profile, "dungeons": dungeons, "best_quest_gain": max(qgains, default=0.0), "ah": None,
           "ah_unknown_baseline": 0, "price_time": None, "notes": notes}
    if prices and items_cache and item_csv:
        a2 = ah.parse_args(["--rank", "slot", "--prices", str(prices), "--realm", realm] + base)
        try:
            with contextlib.redirect_stderr(err):
                res = ah.run(a2)
        except ah.UserError as e:
            notes.append(f"AH picks skipped: {e}")
        else:
            ranked = res["ranked"][profile]
            out["ah"] = [{"name": r["name"], "slot": r["slot"], "gain": r["gain"], "price_c": r["price"], "gpg": r["gpg"],
                          "replaces": r["replaces"]} for r in ranked["shown"]]
            out["ah_unknown_baseline"] = ranked["unknown_baseline_items"]
            out["price_time"] = res["snapshot"]
    seen = set()
    for line in err.getvalue().splitlines():
        if line.strip() and line not in seen:
            seen.add(line)
            notes.append(line.strip())
    return out
