#!/usr/bin/env python3
"""NextUp fix 5, item 3: a healing-only bonus is not spell damage (Glowing Eye of Mordresh).

ForeverDB writes the item as "Equip: Increases damage and healing done by magical spells and effects by up to 20" plus
"Equip: Increases damage done by magical spells and effects by up to 7", and tools/ah-upgrades counted the first line
as 20 spell power. Wowhead Forever's tooltip says "healing done by up to 20 and damage done by up to 7 for all magical
spells and effects", and Ryan's Pawn Ret tooltip shows 8.3 (+6.0 over Kodobone Necklace, 2.3). ForeverDB's own
numbers (gear_stats_raw: 41 healing 20, 42 damage 7; 45 is real spell power) agree with Wowhead, only its text does not.

Synthetic items (ids and names invented; stat numbers copied from the real ones), Pawn Ret weights from the fix 3 fixture:
  (h1) Test Glowing Eye (ForeverDB: raw 41=20, 42=7, +8 Intellect) scores 8.3, with no SPELL_POWER;
  (h2) a healing-only row (raw 41=20, +5 Intellect) scores 3.0: healing counts for nothing, nothing becomes spell damage;
  (h3) a real spell-power row (raw 45=20, +5 Intellect) still scores 13.0 (SPELL_POWER 20 x 0.5 + Intellect 3.0);
  (h4) a cached Wowhead tooltip beats the ForeverDB row for the same item (healing 20, damage 9 gives 9.3);
  (h5) the difference to Test Kodobone Necklace (2.3) for the Glowing Eye is +6.0, not +12.5.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up" / "fix3"
sys.path.insert(0, str(ROOT / "tools"))

import ah_upgrades_sources as sources  # noqa: E402
import next_up_gear as G  # noqa: E402
import pawn_scale  # noqa: E402

COMBINED = "Equip: Increases damage and healing done by magical spells and effects by up to {n}."
DAMAGE = "Equip: Increases damage done by magical spells and effects by up to {n}."


def fail(msg: str) -> None:
    raise AssertionError(msg)


def fdb_row(name, raw, stats, lines):
    parts = [f"<span><!--stat{m}-->+{v} {lab}</span>" for m, lab, v in stats]
    body = "".join(parts) + "".join(lines)
    return {"ClassID": 4, "InventoryType": 2, "SubclassID": 0, "gear_stats_raw": raw, "name": name, "quality": 2,
            "stats_source": "foreverdb-gear", "tooltip": f'<table><tr><td><b class="q2">{name}</b>{body}</td></tr></table>'}


def main() -> None:
    ah = G._ah()
    w = pawn_scale.profile_from_lua(FIX / "pawn-ret-weights.lua", class_id=2, spec_id=3)
    INT = 5
    items = {
        "990101": fdb_row("Test Glowing Eye of Mordresh", {"41": 20, "42": 7, "5": 8}, [(INT, "Intellect", 8)],
                          [COMBINED.format(n=20), DAMAGE.format(n=7)]),
        "990102": fdb_row("Test Healing Scepter", {"41": 20, "5": 5}, [(INT, "Intellect", 5)], [COMBINED.format(n=20)]),
        "990103": fdb_row("Test Spellpower Pants", {"45": 20, "5": 5}, [(INT, "Intellect", 5)], [COMBINED.format(n=20)]),
        "990104": fdb_row("Test Glowing Eye (cached)", {"41": 20, "42": 7, "5": 8}, [(INT, "Intellect", 8)],
                          [COMBINED.format(n=20), DAMAGE.format(n=7)]),
        "990105": fdb_row("Test Kodobone Necklace", {"6": 4, "7": 7}, [(6, "Spirit", 4), (7, "Stamina", 7)], []),
    }
    wowhead = ('<table><tr><td><b class="q3">Test Glowing Eye (cached)</b><span><!--stat5-->+8 Intellect</span></td></tr></table>'
               '<table><tr><td><span class="q2">Equip: Increases healing done by up to <span><!--rtg41-->20</span> and damage '
               'done by up to <span><!--rtg42-->9</span> for all magical spells and effects.</span></td></tr></table>')
    with tempfile.TemporaryDirectory() as t:
        fd = Path(t) / "forever-data"
        fd.mkdir()
        (fd / "items-gear.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        cache = Path(t) / "items-cache"
        cache.mkdir()
        (cache / "990104.json").write_text(json.dumps({"name": "Test Glowing Eye (cached)", "quality": 3,
                                                       "tooltip": wowhead}), encoding="utf-8")
        store = sources.ForeverItemStore(fd, ah.ItemCache(cache), ah.parse_tooltip)

        def rec(i):
            r, how = store.get(i)
            return r["stats"], round(ah.score(r["stats"], w), 3), how

        problems = []

        def check(ok, msg):
            print(("ok   " if ok else "FAIL ") + msg)
            if not ok:
                problems.append(msg)

        s1, v1, _ = rec(990101)
        check(abs(v1 - 8.3) < 0.05 and "SPELL_POWER" not in s1, f"(h1) Glowing Eye from ForeverDB scores 8.3 with no spell power: {v1} {s1}")
        s2, v2, _ = rec(990102)
        check(abs(v2 - 3.0) < 0.05 and "SPELL_POWER" not in s2 and "SPELL_DAMAGE_DONE" not in s2,
              f"(h2) healing-only row scores 3.0 and gives no spell damage: {v2} {s2}")
        s3, v3, _ = rec(990103)
        check(abs(v3 - 13.0) < 0.05, f"(h3) a real spell-power row still scores 13.0: {v3} {s3}")
        s4, v4, how4 = rec(990104)
        check(abs(v4 - 9.3) < 0.05 and how4 != "foreverdb-gear", f"(h4) the cached Wowhead tooltip wins over the ForeverDB row (9.3): {v4} via {how4} {s4}")
        _, kodo, _ = rec(990105)
        check(abs((v1 - kodo) - 6.0) < 0.05, f"(h5) Glowing Eye over Kodobone Necklace: +{v1 - kodo:.1f} (Kodobone {kodo}), wanted +6.0")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix5-healing: ok")


if __name__ == "__main__":
    main()
