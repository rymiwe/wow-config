#!/usr/bin/env python3
"""NextUp fix 3, part 1: the Ret scale is Pawn's Forever HawsJon Retribution scale, read from Pawn's Lua file.

Expected values are the ones Ryan's in-game Pawn tooltips show (Ash's report pawn-ret-check.md).
Items are synthetic tooltips (stat lines only) for the real item ids; the weights come from a numbers-only fixture
shaped like Pawn's ClassicHawsJon.lua (scripts/fixtures/next-up/fix3/pawn-ret-weights.lua).

Tolerance: Pawn shows a score rounded to the digits Ryan's tooltip shows, so a computed score passes when it is within
half a unit of the last shown digit (0.005 for two decimals, 0.05 for one decimal) of the shown value.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix3"
sys.path.insert(0, str(ROOT / "tools"))

import pawn_scale  # noqa: E402  (does not exist before fix 3: the first failure)
import next_up_gear as G  # noqa: E402


def fail(msg: str) -> None:
    raise AssertionError(msg)


def tip(armor=None, stats=(), extra=(), dps=None) -> str:
    parts = []
    if armor:
        parts.append(f"<span><!--amr-->{armor} Armor</span>")
    if dps:
        parts.append(f"<span><!--dps-->({dps:.2f} damage per second)</span>")
    for marker, label, v in stats:
        parts.append(f"<span><!--stat{marker}-->+{v} {label}</span>")
    parts.extend(extra)
    return "<table><tr><td>" + "<br>".join(parts) + "</td></tr></table>"


STR, AGI, STA, INT, SPI = 4, 3, 7, 5, 6
CASES = [
    # (id/bonus, name, shown value, tooltip)
    ("273039", "Blightleaf Rope", "14.64", tip(28, [(INT, "Intellect", 10)],
        ["Restores +5 health per 5 sec.",
         "Equip: Increases damage and healing done by magical spells and effects by up to 7."])),
    ("13145", "Enormous Ogre Belt", "14.57", tip(164, [(STR, "Strength", 12), (STA, "Stamina", 5), (SPI, "Spirit", 5)])),
    ("287005", "Sword of Dismemberment", "223.8", tip(dps=37.30)),
    ("13058", "Khoo's Point", "239.3", tip(dps=38.80, stats=[(STA, "Stamina", 20), (SPI, "Spirit", 10)])),
    ("7436_b12751", "Twilight Cape of the Bandit", "6.27", tip(23, [(AGI, "Agility", 3), (STA, "Stamina", 6)],
                                                              ["Equip: +7 Attack Power."])),
    ("2316", "Dark Leather Cloak", "3.29", tip(18, [(STR, "Strength", 2), (AGI, "Agility", 3)])),
]


def tolerance(shown: str) -> float:
    decimals = len(shown.split(".")[1]) if "." in shown else 0
    return 0.5 * 10 ** -decimals + 1e-9


def main() -> None:
    ah = G._ah()
    w = pawn_scale.profile_from_lua(FIX / "pawn-ret-weights.lua", class_id=2, spec_id=3)
    bad = []
    for key, name, shown, html in CASES:
        got = ah.score(ah.parse_tooltip(html)["stats"], w)
        tol = tolerance(shown)
        ok = abs(got - float(shown)) <= tol
        print(f"{'ok  ' if ok else 'FAIL'} {name:<28} pawn-ret {got:9.4f}   Ryan's tooltip {shown:>6}   tolerance {tol:.3f}")
        if not ok:
            bad.append(f"{name}: computed {got:.4f}, tooltip {shown}, tolerance {tol:.3f}")
    if bad:
        fail("scores differ from Ryan's Pawn tooltips:\n  " + "\n  ".join(bad))
    print("test-next-up-fix3-pawn: ok")


if __name__ == "__main__":
    main()
