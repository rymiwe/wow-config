#!/usr/bin/env python3
"""NextUp fix 6, rule 2: auction picks per spec (Ret and Holy), each against its own baseline.

Ryan: "for the auction upgrades, i think we should have picks for each spec". Each spec uses its own scale (Ret: Pawn
Forever HawsJon, Holy: the Holy weights as they are) and its own baseline: the best item the player owns for that spec
in each slot across the worn gear, the bags and that spec's saved set. Each list shows price and gain per pick and its
own total; an item that is in both lists is said once and counted once in the combined spend.

Synthetic world (scripts/fixtures/next-up/fix6/world, invented items): worn Plain Mantle and Plain Cloak; the bags hold
Warrior Mantle (the Ret set's shoulder) and Healer Mantle (the Holy set's shoulder). On the auction house: War Cloak
(Ret), Heal Cloak (Holy), Shared Amulet (both, no neck worn), AH Mantle (an upgrade for Holy only: Healer Mantle is the Holy
baseline; against Warrior Mantle it is no Ret upgrade, and against the Ret baseline it would look like +14 for Holy).
Checks:
  (s1) two shop rows, "Ret auction picks" and "Holy auction picks";
  (s2) Ret picks: War Cloak and Shared Amulet only; Holy picks: Heal Cloak, Shared Amulet, AH Mantle;
  (s3) the Holy gain for AH Mantle is measured against the Healer Mantle (+2.09), not the Ret baseline;
  (s4) each row has its own total, the shared Amulet is said once ("also in the Ret list"), and the combined spend counts it
       once (Ret 9000 + Holy 28000 = 37000 naive, 33000 combined).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix6"
W = FIX / "world"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 300


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run() -> dict:
    args = [sys.executable, str(CLI), "--gearsnap", str(W / "GearSnap.lua"), "--aiqh", str(W / "AIQuestHelper.lua"),
            "--character", "Testy", "--pawn-lua", str(FIX / "pawn-ret-weights.lua"), "--forever-data", str(W / "forever-data"),
            "--prices", str(W / "tsm_AppData.lua"), "--items-cache", str(W / "items-cache"), "--item-csv", str(W / "Item.csv"),
            "--constants", floor_off_constants(), "--now", str(NOW), "--top", "10", "--out", "json"]
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}): {r.stderr}")
    return json.loads(r.stdout)


def main() -> None:
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    res = run()
    shops = [r for r in res["rows"] if r["kind"] == "shop"]
    for r in shops:
        print("     ", r["title"], "|", r["why"])
    by = {r["title"].split(" auction picks")[0]: r for r in shops if " auction picks" in r["title"]}
    check(sorted(by) == ["Holy", "Ret"] and len(shops) == 2, f"(s1) one shop row per spec: {[r['title'] for r in shops]}")
    names = {k: sorted(p["name"] for p in r["detail"]["picks"]) for k, r in by.items()}
    check(names.get("Ret") == ["Test AH Shared Amulet", "Test AH War Cloak"], f"(s2) Ret picks: {names.get('Ret')}")
    check(names.get("Holy") == ["Test AH Heal Cloak", "Test AH Mantle", "Test AH Shared Amulet"], f"(s2) Holy picks: {names.get('Holy')}")
    mantle = [p for p in (by.get("Holy") or {"detail": {"picks": []}})["detail"]["picks"] if p["name"] == "Test AH Mantle"]
    check(bool(mantle) and abs(mantle[0]["gain"] - 2.09) < 0.02 and mantle[0]["replaces"] == "Test Healer Mantle",
          f"(s3) Holy gain for AH Mantle is against the Healer Mantle: {mantle}")
    ret, holy = by.get("Ret"), by.get("Holy")
    check(bool(ret and holy) and ret["detail"]["total_c"] == 9000 and holy["detail"]["total_c"] == 28000,
          f"(s4) per-spec totals 9000 and 28000: {ret and ret['detail'].get('total_c')}, {holy and holy['detail'].get('total_c')}")
    check(bool(holy) and holy["why"].count("also in the Ret list") == 1 and "also in the Ret list" not in ret["why"]
          and "Test AH Shared Amulet" in holy["why"],
          f"(s4) the shared amulet is noted once, in the second list: {holy and holy['why']}")
    check(bool(holy) and holy["detail"].get("combined_c") == 33000, f"(s4) combined spend counts the amulet once (33000): {holy and holy['detail'].get('combined_c')}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix6-spec-picks: ok")


if __name__ == "__main__":
    main()
