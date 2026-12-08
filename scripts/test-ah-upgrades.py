#!/usr/bin/env python3
"""tools/ah-upgrades on a small synthetic world: ranking, slot rules, baselines, ties, suffixes, determinism.

All items are placeholders (ids 91xxxx/92xxxx). `--dump-world DIR` writes the synthetic inputs and exits.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "ah-upgrades"
SNAPSHOT = 1796691897

# (id, class, subclass, inventory type, name, stats html pieces, required level, extra html, price copper, listings)
# class 4 = armor (subclass 1 cloth), class 2 = weapon (7 = 1H sword, 8 = 2H sword, 15 = dagger)
ITEMS = [
    # equipped (GearSnap) placeholders
    (910001, 4, 1, 1, "Placeholder Hood", {"int": 5}, 10, "", 0, 0),
    (910003, 4, 0, 11, "Placeholder Band A", {"int": 10}, 10, "", 0, 0),
    (910004, 4, 0, 11, "Placeholder Band B", {"int": 4}, 10, "", 0, 0),
    (910005, 2, 7, 13, "Placeholder Blade", {"int": 3, "dps": 10.0}, 10, "", 0, 0),
    (910006, 4, 1, 7, "Placeholder Leggings", {"int": 1}, 10, "<!--rs-->Random enchantment", 0, 0),
    # candidates
    (920001, 4, 1, 1, "Candidate Hood A", {"int": 8}, 20, "", 20000, 3),
    (920002, 4, 1, 1, "Candidate Hood B", {"int": 8}, 20, "", 10000, 4),
    (920003, 4, 1, 1, "Candidate Hood C", {"int": 8}, 20, "", 10000, 5),
    (920004, 4, 0, 11, "Candidate Band", {"int": 6}, 20, "", 5000, 6),
    (920005, 2, 8, 17, "Candidate Greatblade", {"int": 20, "dps": 40.0}, 20, "", 50000, 2),
    (920006, 4, 1, 7, "Candidate Leggings of Placeholder", {"int": 9}, 20, "<!--rs-->Random enchantment", 10000, 7),
    (920007, 4, 1, 1, "Weaker Hood", {"int": 3}, 20, "", 1000, 8),
    (920008, 4, 0, 12, "Placeholder Charm", {"int": 50}, 20, "", 1000, 1),  # trinket
    (920009, 4, 1, 1, "Other Class Hood", {"int": 30}, 20, "<br>Classes: Rogue", 1000, 1),
    (920010, 4, 1, 1, "High Level Hood", {"int": 30}, 50, "", 1000, 1),
    (920011, 4, 1, 1, "Free Hood", {"int": 30}, 20, "", 0, 1),
    (920012, 4, 0, 4, "Placeholder Shirt", {"int": 30}, 20, "", 1000, 1),
    (920013, 2, 15, 13, "Placeholder Dagger", {"int": 30}, 20, "", 1000, 1),
    (920014, 4, 1, 1, "Uncached Hood", {"int": 30}, 20, "", 1000, 1),
]
SUFFIX_VARIANT = (910006, 12748, {"int": 6, "sta": 4})
ZYGOR = {"profile": "zygor-holy", "source": "synthetic", "confidence": "measured", "white_weight": 0.0005,
         "stats": {"INTELLECT": 1, "SPELL_HEALING_DONE": 0.5, "STAMINA": 0.5}}
ALT = {"profile": "alt-heal", "source": "synthetic", "confidence": "guess", "white_weight": 0,
       "stats": {"INTELLECT": 1.0, "CRIT_SPELL": 0.5}}
SLOT_SCORES = {1: 5.5, 2: 0, 3: 0, 5: 0, 6: 0, 7: 8.5, 8: 0, 9: 0, 10: 0, 11: 10, 12: 4.5, 15: 0, 16: 3, 17: 0.5}


def b32(n: int) -> str:
    digits, out = "0123456789ABCDEFGHIJKLMNOPQRSTUV", ""
    while True:
        n, r = divmod(n, 32)
        out = digits[r] + out
        if n == 0:
            return out


def tooltip(name, stats, req, extra, rs_marker=""):
    parts = [f'<b class="q2">{name}</b>']
    if "int" in stats:
        parts.append(f"<span><!--stat5-->+{stats['int']} Intellect</span>")
    if "sta" in stats:
        parts.append(f"<span><!--stat7-->+{stats['sta']} Stamina</span>")
    if "dps" in stats:
        parts.append(f"<!--dps-->({stats['dps']} damage per second)")
    parts.append(f"Requires Level <!--rlvl-->{req}<br>{extra}")
    return {"name": name, "quality": 2, "tooltip": "<table><tr><td>" + "".join(parts) + "</td></tr></table>"}


def lua_value(v, indent=0):
    pad = "\t" * indent
    if isinstance(v, dict):
        rows = []
        for k in sorted(v, key=lambda x: (isinstance(x, str), x)):
            key = f"[{k}]" if isinstance(k, int) else f'["{k}"]'
            rows.append(f"{pad}\t{key} = {lua_value(v[k], indent + 1)},")
        return "{\n" + "\n".join(rows) + f"\n{pad}}}"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(v)


def link(item_id, bonus=None):
    tail = f":::1:{bonus}" if bonus else ":::"
    return f"|cff1eff00|Hitem:{item_id}::::::::40:1486{tail}|h[Placeholder]|h|r"


def make_world(d: Path, with_variant=True) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    cache = d / "cache"
    cache.mkdir(exist_ok=True)
    rows, csv_rows = [], ["ID,ClassID,SubclassID,InventoryType"]
    for iid, cls, sub, inv, name, stats, req, extra, price, n in ITEMS:
        csv_rows.append(f"{iid},{cls},{sub},{inv}")
        if iid != 920014:
            (cache / f"{iid}.json").write_text(json.dumps(tooltip(name, stats, req, extra)), encoding="utf-8")
        if price:
            rows.append(f"{{{iid},{b32(price)},{b32(n)},{b32(price)}}}")
        elif iid == 920011:
            rows.append(f"{{{iid},0,1,0}}")
    rows.append('{"i:999999::i1",ZZ,1,ZZ}')
    if with_variant:
        iid, bonus, stats = SUFFIX_VARIANT
        (cache / f"{iid}_b{bonus}.json").write_text(
            json.dumps(tooltip("Placeholder Leggings of Test", stats, 10, "")), encoding="utf-8")
    (d / "Item.csv").write_text("\n".join(csv_rows) + "\n", encoding="utf-8")
    (d / "AppData.lua").write_text(
        'select(2, ...).LoadData("APP_INFO","Global",[[return {version="1"}]])\n'
        'select(2, ...).LoadData("AUCTIONDB_NON_COMMODITY_DATA","Normal-Horde",[[return {downloadTime='
        f'{SNAPSHOT},fields={{"itemString","minBuyout","numAuctions","marketValueRecent"}},data={{{",".join(rows)}}}}}]])\n',
        encoding="utf-8")
    (d / "equipped_slot_map.json").write_text(json.dumps({
        "character": "Tester", "level": 40, "class": "PALADIN", "source": "synthetic",
        "slots": {str(s): {"slot": str(s), "item": None, "zygor_holy_score": v} for s, v in SLOT_SCORES.items()},
    }), encoding="utf-8")
    (d / "weights").mkdir(exist_ok=True)
    for w in (ZYGOR, ALT):
        (d / "weights" / f"{w['profile']}.json").write_text(json.dumps(w), encoding="utf-8")
    slots = {s: False for s in range(1, 20)}
    slots.update({1: link(910001), 11: link(910003), 12: link(910004), 16: link(910005),
                  7: link(910006, SUFFIX_VARIANT[1])})
    db = {"Tester - Alpha": {"level": 40, "class": "PALADIN", "time": SNAPSHOT - 600, "slots": slots},
          "Other - Alpha": {"level": 12, "class": "MAGE", "time": SNAPSHOT - 900, "slots": {1: False}}}
    (d / "GearSnap.lua").write_text("GearSnapDB = " + lua_value(db) + "\n", encoding="utf-8")
    dup = dict(db)
    dup["Tester - Beta"] = db["Tester - Alpha"]
    (d / "GearSnapDup.lua").write_text("GearSnapDB = " + lua_value(dup) + "\n", encoding="utf-8")
    return {"dir": d}


def run(d: Path, *extra, check=True):
    cmd = [sys.executable, str(TOOL), "--prices", str(d / "AppData.lua"), "--items-cache", str(d / "cache"),
           "--item-csv", str(d / "Item.csv"), "--equipped", str(d / "equipped_slot_map.json"),
           "--weights", str(d / "weights" / "zygor-holy.json"), "--weights", str(d / "weights" / "alt-heal.json"),
           "--now", str(SNAPSHOT + 3600), *extra]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if check and out.returncode != 0:
        raise AssertionError(f"tool failed ({out.returncode}): {out.stderr}")
    return out


def section(text: str, profile: str) -> str:
    """The `ranked-<profile>.md` part of the printed output."""
    return text.split(f"===== ranked-{profile}.md", 1)[1].split("\n=====", 1)[0]


def rows_of(text: str, profile: str):
    """[(name, gain, gpg)] in table order for one profile section."""
    out = []
    for ln in section(text, profile).splitlines():
        cells = [c.strip() for c in ln.strip("|").split("|")]
        m = re.match(r"\[(.+?)\]", cells[1]) if len(cells) > 8 and cells[0].isdigit() else None
        if m:
            out.append((m.group(1), cells[4], cells[6]))
    return out


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--dump-world":
        make_world(Path(sys.argv[2]))
        print(f"wrote synthetic world to {sys.argv[2]}")
        return
    src = TOOL.read_text(encoding="utf-8")
    for bad in ("socket", "urllib", "http.client", "requests", "subprocess", "os.system", "ftplib"):
        check(bad not in src, f"tools/ah-upgrades must not use {bad}")
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        make_world(d)
        # 1. GearSnap baseline, exact items, both profiles known.
        g = run(d, "--gearsnap", str(d / "GearSnap.lua")).stdout
        check("GearSnap 'Tester - Alpha'" in g, "header must name the GearSnap record")
        want_z = [("Candidate Band", "+2.00", "4.0"), ("Candidate Greatblade", "+17.02", "3.403"),
                  ("Candidate Hood B", "+3.00", "3.0"), ("Candidate Hood C", "+3.00", "3.0"),
                  ("Candidate Hood A", "+3.00", "1.5")]
        got_z = rows_of(g, "zygor-holy")
        check(got_z == want_z, f"zygor GearSnap rows\n got {got_z}\nwant {want_z}")
        want_a = [("Candidate Band", "+2.00", "4.0"), ("Candidate Greatblade", "+17.00", "3.4"),
                  ("Candidate Hood B", "+3.00", "3.0"), ("Candidate Hood C", "+3.00", "3.0"),
                  ("Candidate Hood A", "+3.00", "1.5")]
        got_a = rows_of(g, "alt-heal")
        check(got_a == want_a, f"alt GearSnap rows\n got {got_a}\nwant {want_a}")
        check("Candidate Leggings" not in section(g, "zygor-holy"),
              "unknown-suffix item must be held out by default")
        check("1 with an unknown suffix held out" in g, "held-out suffix count missing")
        # 2. --include-unknown-suffix ranks it last, marked.
        gi = run(d, "--gearsnap", str(d / "GearSnap.lua"), "--include-unknown-suffix").stdout
        row = [r for r in rows_of(gi, "zygor-holy") if r[0].startswith("Candidate Leggings")]
        check(row == [("Candidate Leggings of Placeholder", "+1.00", "1.0")], f"suffix row: {row}")
        check("suffix unknown (base stats)" in gi, "suffix status text missing")
        # 3. Fallback without GearSnap: zygor-holy uses slot scores, other profile is unknown.
        f = run(d).stdout
        want_f = [("Candidate Greatblade", "+16.52", "3.304"), ("Candidate Band", "+1.50", "3.0"),
                  ("Candidate Hood B", "+2.50", "2.5"), ("Candidate Hood C", "+2.50", "2.5"),
                  ("Candidate Hood A", "+2.50", "1.25")]
        got_f = rows_of(f, "zygor-holy")
        check(got_f == want_f, f"fallback rows\n got {got_f}\nwant {want_f}")
        check("baseline unknown" in section(f, "alt-heal"), "alt-heal must print baseline unknown")
        check(rows_of(f, "alt-heal") == [], "alt-heal must print no gains without a baseline")
        # 4. Skips are counted, nothing silently dropped.
        for key in ("trinket_or_other 1", "class 1", "level 1", "no_price 1", "not_gear_slot 1",
                    "not_class_gear 1", "no_stats_cached 1", "non_plain_item_string 1"):
            check(key in g, f"skip counter {key!r} missing from header:\n{g.splitlines()[3]}")
        # 5. Suffix variant missing from cache: baseline falls back to base stats and says so.
        d2 = Path(td) / "novariant"
        make_world(d2, with_variant=False)
        nv = run(d2, "--gearsnap", str(d2 / "GearSnap.lua")).stdout
        check("not cached, baseline uses base stats" in nv, "missing suffix variant must be reported")
        # 6. Staleness, determinism, character selection errors.
        stale = run(d, "--now", str(SNAPSHOT + 25 * 3600)).stdout
        check("STALE (snapshot 2026-12-07 5:04 PM PT)" in stale, "stale marker missing")
        check("STALE" not in f, "fresh snapshot must not be marked stale")
        a = run(d, "--gearsnap", str(d / "GearSnap.lua")).stdout
        b = run(d, "--gearsnap", str(d / "GearSnap.lua")).stdout
        check(a == b == g, "two runs must be byte-identical")
        dup = run(d, "--gearsnap", str(d / "GearSnapDup.lua"), check=False)
        check(dup.returncode == 2 and "several records" in dup.stderr, f"ambiguous character: {dup.stderr!r}")
        okdup = run(d, "--gearsnap", str(d / "GearSnapDup.lua"), "--character", "Tester - Beta")
        check("GearSnap 'Tester - Beta'" in okdup.stdout, "explicit --character must pick the record")
        wrong = run(d, "--gearsnap", str(d / "GearSnap.lua"), "--character", "Other - Alpha", check=False)
        check(wrong.returncode == 2 and "not PALADIN" in wrong.stderr, f"wrong class must stop: {wrong.stderr!r}")
    print("test-ah-upgrades: ok")


if __name__ == "__main__":
    main()
