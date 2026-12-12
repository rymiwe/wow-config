#!/usr/bin/env python3
"""NextUp P3: an AH pick needs a real upgrade before it gets a line (Ryan 2026-12-12).

A +1.85 pair of boots filled the third slot of a Ret list because the list padded itself to ah_top_picks. Now a pick needs
gain >= ah_min_gain Pawn points and, over a worn item that scores above zero, gain >= ah_min_gain_pct of that item's score.
An empty or zero-score slot has only the point floor. A list shows only the picks that clear it (no padding), and a spec with
none gets no row.

Checks:
  (f1) a gain under ah_min_gain is dropped, even when it is a large share of a weak worn item;
  (f2) a gain over ah_min_gain but under ah_min_gain_pct of the worn item's score is dropped; exactly the percent is kept;
  (f3) an empty or zero-score slot (or a pick with no baseline) needs only ah_min_gain;
  (f4) a spec whose picks all fall under the floor gets no AH row; the other spec's row stays; with both under, no P3 row;
  (f5) a list is not padded to ah_top_picks, the floor is applied before the one-per-slot rule, and no "small gains" caveat;
  (f6) the shipped constants carry both floors.
"""
from __future__ import annotations

import json
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
SHIPPED = ROOT / "tools" / "next-up-data" / "constants.json"

problems: list[str] = []
checked = 0


def check(ok: bool, msg: str) -> None:
    global checked
    checked += 1
    if not ok:
        problems.append(msg)


def pick(name, slot, gain, baseline, gpg, price_c=1000):
    p = {"name": name, "slot": slot, "gain": gain, "price_c": price_c, "gpg": gpg, "replaces": f"worn {slot}"}
    if baseline is not ...:
        p["baseline"] = baseline
    return p


def shop_rows(rank, b, c, ret_ah, holy_ah=None) -> dict:
    b["gear"]["ah"] = ret_ah
    b["gear"]["ah_unknown_baseline"] = 0
    b["gear"].pop("holy", None)
    if holy_ah is not None:
        b["gear"]["holy"] = {"profile": "h", "dungeons": [], "ah": holy_ah, "ah_unknown_baseline": 0}
    rows = rank.rank_actions(b, c, rt.NOW, top=12)["rows"]
    return {r["detail"]["spec"]: r for r in rows if r["kind"] == "shop"}


def names(row) -> list:
    return [p["name"] for p in row["detail"]["picks"]] if row else []


rt = SourceFileLoader("rank_test", str(ROOT / "scripts" / "test-next-up-rank.py")).load_module()


def main() -> None:
    parse = rt.load("next_up_parse", "next_up_parse.py")
    rank = rt.load("next_up_rank", "next_up_rank.py")
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    c["ah_min_gain"] = 5.0
    c["ah_min_gain_pct"] = 0.10

    # (f1) under the point floor
    shop = shop_rows(rank, rt.bundle(parse), c, [
        pick("Tiny Boots", "Feet", 1.85, 4.0, 90.0),
        pick("Almost Helm", "Head", 4.99, 10.0, 80.0),
        pick("Real Cloak", "Back", 6.0, 20.0, 10.0),
    ])
    check(names(shop.get("Ret")) == ["Real Cloak"], f"(f1) gains under 5 points are dropped: {names(shop.get('Ret'))}")

    # (f2) under the percent floor
    shop = shop_rows(rank, rt.bundle(parse), c, [
        pick("Slight Chest", "Chest", 9.0, 100.0, 90.0),
        pick("Even Legs", "Legs", 10.0, 100.0, 80.0),
        pick("Big Belt", "Waist", 30.0, 60.0, 10.0),
    ])
    check(names(shop.get("Ret")) == ["Even Legs", "Big Belt"],
          f"(f2) 9% over the worn item is dropped, 10% is kept: {names(shop.get('Ret'))}")

    # (f3) empty or zero-score slot: only the point floor
    shop = shop_rows(rank, rt.bundle(parse), c, [
        pick("Empty Neck Ok", "Neck", 5.0, 0.0, 90.0),
        pick("Empty Wrist Low", "Wrist", 4.9, 0.0, 85.0),
        pick("Negative Base Ok", "Hands", 5.5, -2.0, 80.0),
        pick("No Baseline Ok", "Shoulder", 7.0, ..., 70.0),
        pick("No Baseline Low", "Finger", 3.0, ..., 60.0),
    ])
    got = names(shop.get("Ret"))
    check(got == ["Empty Neck Ok", "Negative Base Ok", "No Baseline Ok"],
          f"(f3) a slot scoring 0 or less (or no baseline) needs gain >= 5 only: {got}")
    check(rank.ah_pick_clears_floor({"gain": 5.0, "baseline": 0.0}, c), "(f3) gain 5.0 over an empty slot clears")
    check(not rank.ah_pick_clears_floor({"gain": 4.99, "baseline": 0.0}, c), "(f3) gain 4.99 over an empty slot does not")

    # (f4) a spec with nothing over the floor has no row
    shop = shop_rows(rank, rt.bundle(parse), c,
                     [pick("Ret Crumb", "Feet", 1.85, 40.0, 90.0), pick("Ret Sliver", "Head", 6.0, 80.0, 50.0)],
                     [pick("Holy Robe", "Chest", 12.0, 40.0, 30.0)])
    check("Ret" not in shop, f"(f4) Ret row omitted when no Ret pick clears the floor: {names(shop.get('Ret'))}")
    check(names(shop.get("Holy")) == ["Holy Robe"], f"(f4) Holy row stays: {names(shop.get('Holy'))}")
    shop = shop_rows(rank, rt.bundle(parse), c, [pick("Ret Crumb", "Feet", 1.85, 40.0, 90.0)],
                     [pick("Holy Crumb", "Feet", 2.0, 40.0, 90.0)])
    check(shop == {}, f"(f4) no P3 row when neither spec has a pick over the floor: {sorted(shop)}")

    # (f5) no padding, floor before the one-per-slot rule, no small-gains caveat
    shop = shop_rows(rank, rt.bundle(parse), c, [
        pick("Cheap Boot Crumb", "Feet", 1.85, 30.0, 99.0),
        pick("Good Boots", "Feet", 8.0, 30.0, 20.0),
        pick("Ring Crumb", "Finger", 2.0, 30.0, 95.0),
        pick("Cape Crumb", "Back", 3.0, 30.0, 94.0),
    ])
    ret = shop.get("Ret")
    check(names(ret) == ["Good Boots"],
          f"(f5) one real pick is not padded to {c['ah_top_picks']}, and a sub-floor pick does not take its slot: {names(ret)}")
    check(bool(ret) and "small gains" not in ret["why"], f"(f5) no small-gains caveat: {ret and ret['why']}")
    check(bool(ret) and ret["title"].startswith("Ret auction picks: buy 1,"), f"(f5) title counts only real picks: {ret and ret['title']}")

    # (f6) shipped constants
    shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
    check(isinstance(shipped.get("ah_min_gain"), (int, float)) and isinstance(shipped.get("ah_min_gain_pct"), (int, float)),
          f"(f6) {SHIPPED.relative_to(ROOT)} has numeric ah_min_gain and ah_min_gain_pct")

    if problems:
        raise AssertionError(f"{len(problems)} check(s) failed:\n" + "\n".join(problems))
    print(f"test-next-up-ah-floor: ok ({checked} checks)")


if __name__ == "__main__":
    main()
