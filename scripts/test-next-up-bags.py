#!/usr/bin/env python3
"""NextUp fix 9: bag cleanup. The P5 row names what in your bags can go to a vendor, the auction house, the bank or a turn-in.

Everything is synthetic: invented items, quests and prices, written to temp folders (nothing real is committed). The same
rules run on Ryan's real 10:40 AM save by hand; this test pins the rules and the safety checks.

Checks:
  (b1) set protection: every item of every GearSnap saved set (Holy, Retribution, any name) and every worn item is never named, even
       with a high AH price and a vendor price; the Hearthstone, a class reagent and unset gear are never named either;
  (b2) quests: a Quest Item whose guide-linked quests are all done and none is active goes to toss (a "collect" line and a step-level
       "use" line both link); one linked to an active quest, one named by an active objective, and one linked to a quest that is not
       done and not active all stay; an active dungeon-quest item goes to the bank, but not while you stand in that dungeon;
  (b3) vendor or AH: Silk-like trade goods whose vendor price >= the TSM minimum buyout go to the vendor, a stack worth >= 8s whose AH
       price beats the vendor price by 25% goes to the AH (with the right totals), a lone overpriced listing is priced at the market
       value, a bound item with an AH price stays; grey junk, outdated potions and library books are named, current-tier potions
       and food are not; food beyond 20 goes to the AH;
  (b4) quiet: bags with nothing to do, or less than 3 slots and under 1g on the AH, give no row; no "bags" constants section, no
       tooltip folder, or an item with no tooltip file never names an item;
  (b5) end to end: tools/next-up writes the P5 row (lines, extra, key) without writing any file in the world, the row survives a small
       --top, the data file from scripts/next-up-handoff.py stays under 20 KB and loads in Lua with the lines intact;
  (b6) tools/owned-tooltip-cache --bag-items fetches only the missing bag items (a fake fetcher, no network).
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "tools" / "next-up"
HANDOFF = ROOT / "scripts" / "next-up-handoff.py"
FETCH = ROOT / "tools" / "owned-tooltip-cache"
CONSTANTS = ROOT / "tools" / "next-up-data" / "constants.json"
sys.path.insert(0, str(ROOT / "tools"))

import next_up_bags as bags  # noqa: E402
import next_up_rank as rank  # noqa: E402

NOW = 1796859638 + 600
SAVE_TIME = 1796859638  # 2026-12-09, epoch seconds
PROBLEMS: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        PROBLEMS.append(msg)


def fail(msg: str) -> None:
    raise AssertionError(msg)


# ---------------------------------------------------------------- the synthetic world

def tip(name, *lines, quality=1, sell=0):
    money = ""
    if sell:
        g, s, c = sell // 10000, sell // 100 % 100, sell % 100
        money = ('<div class="whtt-sellprice">Sell Price: ' + (f'<span class="moneygold">{g}</span> ' if g else "")
                 + (f'<span class="moneysilver">{s}</span> ' if s else "") + (f'<span class="moneycopper">{c}</span>' if c else "")
                 + "</div>")
    body = "".join(f"<br>{ln}" for ln in lines)
    return {"name": name, "quality": quality, "icon": "inv_test",
            "tooltip": f'<table><tr><td><b class="q{quality}">{name}</b>{body}</td></tr></table>{money}', "spells": []}


# id: (name, count, equipped, tooltip). Prices are in PRICES, quest links in GUIDE.
HOLY_SET, RET_SET, WORN = [9001, 9002, 9006], [9003], 9004
ITEMS = {
    9001: ("Test Holy Mask", 1, False, tip("Test Holy Mask", "Binds when equipped", "Head", "Cloth", "Requires Level 39", sell=53 * 100 + 50)),
    9002: ("Test Holy Robe", 1, False, tip("Test Holy Robe", "Binds when equipped", "Chest", "Cloth", sell=72 * 100)),
    9006: ("Test Set Charm", 1, False, tip("Test Set Charm", "Binds when equipped", "Use: Does a thing.", sell=5000)),  # in the Holy set, no slot line
    9003: ("Test Ret Gauntlets", 1, False, tip("Test Ret Gauntlets", "Binds when equipped", "Hands", "Mail", sell=3000)),
    9004: ("Test Worn Boots", 1, True, tip("Test Worn Boots", "Feet", "Leather", sell=2000)),
    9005: ("Test Spare Cloak", 1, False, tip("Test Spare Cloak", "Binds when equipped", "Back", sell=2400)),  # gear in no set
    6948: ("Hearthstone", 1, False, tip("Hearthstone", "Binds when picked up", "Use: Returns you to Hearthstone Location.")),
    21177: ("Test Kings Symbol", 30, False, tip("Test Kings Symbol", "Crafting Reagent", "Max Stack: 100", sell=100)),
    9010: ("Test Silk", 20, False, tip("Test Silk", "Crafting Reagent", "Max Stack: 20", sell=150)),
    9011: ("Test Pearl", 9, False, tip("Test Pearl", "Crafting Reagent", "Max Stack: 20", sell=50)),
    9012: ("Test Transponder", 1, False, tip("Test Transponder", "Quest Item", "Unique")),
    9013: ("Test Wick", 1, False, tip("Test Wick", "Quest Item", "Unique")),
    9014: ("Test Key", 1, False, tip("Test Key", "Quest Item", "Unique")),
    9015: ("Test Healing Potion", 1, False, tip("Test Healing Potion", "Requires Level 12", "Use: Restores 350 to 450 health.",
                                                "(2 Min Cooldown)", "Max Stack: 5", sell=75)),
    9016: ("Test Greater Healing Potion", 8, False, tip("Test Greater Healing Potion", "Requires Level 21",
                                                        "Use: Restores 569 to 731 health.", "(2 Min Cooldown)", "Max Stack: 5", sell=125)),
    9017: ("Test Juice", 39, False, tip("Test Juice", "Requires Level 35", "Use: Restores 2394 mana over 30 sec. Must remain seated "
                                        "while drinking.", "Max Stack: 20", sell=100)),
    9018: ("Test Grey Fang", 3, False, tip("Test Grey Fang", "Max Stack: 20", quality=0, sell=12)),
    9019: ("Test Amulet", 1, False, tip("Test Amulet", "Quest Item", "Unique")),
    9020: ("Test Book of Maps", 1, False, tip("Test Book of Maps", "Binds when picked up",
                                              "\"Notes. A fine addition to any library's collection.\"")),
    9023: ("Test Raptor Charm", 1, False, tip("Test Raptor Charm", "Binds when picked up", "Use: Increases your Agility by 12.", sell=533)),
    9024: ("Test Mystery", 1, False, None),  # no tooltip file
    9025: ("Test Pale Shard", 4, False, tip("Test Pale Shard", "Quest Item", "Max Stack: 20")),
    9026: ("Test Vial", 1, False, tip("Test Vial", "Quest Item", "Unique")),
    9027: ("Test Future Idol", 1, False, tip("Test Future Idol", "Quest Item", "Unique")),
    9028: ("Test Overpriced Dust", 5, False, tip("Test Overpriced Dust", "Crafting Reagent", "Max Stack: 20", sell=20)),
}
# item id: (min buyout, market value recent) in copper
PRICES = {9006: (80000, 80000), 9001: (50000, 50000), 9002: (60000, 60000), 9003: (40000, 40000), 9005: (90000, 90000), 21177: (5000, 5000),
          9010: (100, 100), 9011: (1498, 1500), 9017: (488, 480), 9023: (30000, 30000), 9028: (9000, 100), 9015: (400, 400)}
GUIDE = """RegisterGuide("Test Guides\\\\Testville (1-43)", {
step
collect Test Transponder##9012 |q 3001
step
collect Test Wick##9013 |q 3002
step
collect Test Key##9014 |q 3006
step
collect Test Amulet##9019 |q 3003
step
use Test Vial##9026
collect Test Filled Vial##9099 |q 3005/2
step
collect Test Future Idol##9027 |q 3001
collect Test Future Idol##9027 |q 3007
""" + "]])"
QUESTS = [  # zone, id, title, level, objectives ([x] done)
    ("Stonemarch", 3002, "Wick Trimming", 40, ["[ ] 0/1 Test Wick"]),
    ("Stonemarch", 3004, "Shard Hunt", 41, ["[ ] 4/10 Test Pale Shard"]),
    ("Maraudon", 3003, "Spirits of the Deep", 48, ["[ ] 0/1 Test Idol"]),
]
COMPLETED = [3001, 3005]


def lua_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def snapshot_text(items, quests, zone="Stonemarch") -> str:
    """A NextUp.lua whose NextUpDB.snapshot holds these bag items and quests."""
    def bag(i, n, c, eq):
        return f"{{\n[\"id\"] = {i},\n[\"name\"] = {lua_str(n)},\n[\"count\"] = {c},\n" + ("[\"equipped\"] = true,\n" if eq else "") + "},\n"

    def quest(z, qid, title, lvl, objs):
        rows = "".join(f"{{\n[\"text\"] = {lua_str(o[4:])},\n[\"done\"] = {'true' if o.startswith('[x]') else 'false'},\n}},\n" for o in objs)
        return (f"{{\n[\"id\"] = {qid},\n[\"title\"] = {lua_str(title)},\n[\"level\"] = {lvl},\n[\"zone\"] = {lua_str(z)},\n"
                f"[\"objectives\"] = {{\n{rows}}},\n}},\n")
    return ("NextUpDB = {\n[\"snapshot\"] = {\n"
            f"[\"time\"] = {SAVE_TIME},\n"
            "[\"player\"] = {\n[\"name\"] = \"Testy\",\n[\"level\"] = 42,\n[\"class\"] = \"PALADIN\",\n"
            f"[\"zone\"] = {lua_str(zone)},\n[\"money\"] = 500000,\n}},\n"
            "[\"bags\"] = {\n" + "".join(bag(i, n, c, eq) for i, (n, c, eq, _t) in items.items()) + "},\n"
            "[\"gear\"] = {\n{\n[\"slot\"] = 8,\n[\"id\"] = 9004,\n[\"name\"] = \"Test Worn Boots\",\n"
            "[\"stats\"] = \"+1 Stamina\",\n[\"dur\"] = 70,\n[\"durMax\"] = 70,\n},\n},\n"
            "[\"quests\"] = {\n" + "".join(quest(*q) for q in quests) + "},\n},\n}\n")


def gearsnap_text(sets: dict, completed) -> str:
    def arr(ids):
        return "{\n" + "".join(f"{i},\n" for i in ids) + "}"
    body = ",\n".join(f'["{n}"] = {arr(ids)}' for n, ids in sets.items())
    return ("GearSnapDB = {\n[\"Testy - Fakerealm\"] = {\n[\"sets\"] = {\n" + body + ",\n},\n[\"time\"] = 1796859638,\n[\"class\"] = \"PALADIN\",\n"
            "[\"level\"] = 42,\n[\"slots\"] = {\n\"|cff1eff00|Hitem:9004::::::::42:1:::::::|h[Test Worn Boots]|h|r\",\n},\n"
            f"[\"completedQuests\"] = {arr(completed)},\n}},\n}}\n")


def prices_text(prices: dict) -> str:
    def b32(n):
        digits, out = "0123456789abcdefghijklmnopqrstuv", ""
        while True:
            n, r = divmod(n, 32)
            out = digits[r] + out
            if not n:
                return out
    rows = ",".join(f"{{{i},{b32(mb)},1,{b32(mv)}}}" for i, (mb, mv) in prices.items())
    return ('select(2, ...).LoadData("AUCTIONDB_NON_COMMODITY_DATA","Normal-Horde",[[return {downloadTime=1796853208,'
            f'fields={{"itemString","minBuyout","numAuctions","marketValueRecent"}},data={{{rows}}}}}]])\n')


def world(td: Path, items=None, quests=None, prices=None, zone="Stonemarch", sets=None, guide=GUIDE) -> dict:
    items, quests = ITEMS if items is None else items, QUESTS if quests is None else quests
    td.mkdir(parents=True, exist_ok=True)
    tips = td / "bag-tooltips"
    tips.mkdir(exist_ok=True)
    for i, (_n, _c, _e, t) in items.items():
        if t is not None:
            (tips / f"{i}.json").write_text(json.dumps(t), encoding="utf-8")
    (td / "NextUp.lua").write_text(snapshot_text(items, quests, zone), encoding="utf-8")
    (td / "GearSnap.lua").write_text(gearsnap_text(sets or {"Holy": HOLY_SET, "Retribution": RET_SET}, COMPLETED), encoding="utf-8")
    (td / "AppData.lua").write_text(prices_text(PRICES if prices is None else prices), encoding="utf-8")
    (td / "guides.lua").write_text(guide, encoding="utf-8")
    return {"dir": td, "tips": tips, "args": ["--gearsnap", td / "GearSnap.lua", "--nextup-sv", td / "NextUp.lua", "--character", "Testy",
                                              "--zygor-guides", td / "guides.lua", "--bag-cache", tips, "--prices", td / "AppData.lua",
                                              "--constants", CONSTANTS, "--now", NOW, "--top", 8]}


def triage_inputs(w: dict, c: dict, with_prices=True) -> dict:
    parse = SourceFileLoader("next_up_parse", str(ROOT / "tools" / "next_up_parse.py")).load_module()
    snap = parse.parse_nextup_snapshot(parse.read_lua_file(w["dir"] / "NextUp.lua")["NextUpDB"])
    gs = parse.parse_gearsnap(parse.read_lua_file(w["dir"] / "GearSnap.lua")["GearSnapDB"], "Testy")
    recs = [{"item_id": i, "min_buyout_c": mb, "market_c": mv, "num_auctions": 1} for i, (mb, mv) in PRICES.items()]
    inputs = {"tooltips": bags.load_tooltips([b["id"] for b in snap["bags"]], [w["tips"]]),
              "prices": bags.price_map(recs) if with_prices else {},
              "links": bags.guide_item_links(Path(w["dir"] / "guides.lua").read_text(encoding="utf-8"))}
    return {"snapshot": snap, "gs": gs, "inputs": inputs}


def names(t: dict, bucket: str) -> set:
    return {e["name"] for e in t[bucket]}


def cli_json(args, extra=()) -> dict:
    r = subprocess.run([sys.executable, str(CLI)] + [str(a) for a in list(args) + list(extra)] + ["--out", "json"],
                       capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed: {r.stderr}")
    return json.loads(r.stdout)


def tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.stat().st_mtime_ns for p in sorted(folder.rglob("*")) if p.is_file()}


def main() -> None:
    c = json.loads(CONSTANTS.read_text(encoding="utf-8"))
    money = rank.money
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        w = world(td / "w")
        ti = triage_inputs(w, c)
        t = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        every = names(t, "vendor") | names(t, "ah") | names(t, "bank") | names(t, "turnin")
        print("     vendor:", sorted(names(t, "vendor")), "\n     ah:", sorted(names(t, "ah")), "\n     bank:", sorted(names(t, "bank")),
              "\n     turnin:", sorted(names(t, "turnin")), "\n     kept:", t["kept"], "unjudged:", t["unjudged"])

        # (b1) protection
        protected_names = {ITEMS[i][0] for i in HOLY_SET + RET_SET + [WORN, 6948, 21177, 9005, 9023]}
        check(not (every & protected_names), f"(b1) no set piece, worn item, Hearthstone, class reagent, unset gear or bound item is named: {every & protected_names}")
        check(t["kept"].get("saved set Holy") == 3 and t["kept"].get("saved set Retribution") == 1,
              f"(b1) the saved sets are what kept them: {t['kept']}")
        for sets in ({"Holy": HOLY_SET, "Retribution": RET_SET}, {"Fancy Name": HOLY_SET + RET_SET}):
            w2 = world(td / f"set-{len(sets)}", sets=sets)
            ti = triage_inputs(w2, c)
            t2 = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
            seen = names(t2, "vendor") | names(t2, "ah") | names(t2, "bank") | names(t2, "turnin")
            check(not (seen & {ITEMS[i][0] for i in HOLY_SET + RET_SET}), f"(b1) set pieces (even one with no slot line and a big AH price) stay with the set called {list(sets)}")
        w3 = world(td / "no-set", sets={"Other": [9999]})
        ti = triage_inputs(w3, c)
        t3 = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        check("Test Holy Mask" not in names(t3, "ah") | names(t3, "vendor") and "Test Spare Cloak" not in names(t3, "ah") | names(t3, "vendor"),
              "(b1) gear is left for the gear rows even when it is in no set")

        # (b2) quests
        check("Test Transponder" in names(t, "vendor") and "Test Vial" in names(t, "vendor"),
              "(b2) completed-quest leftovers go to toss: a collect line and a step-level use line both link")
        check({"Test Wick", "Test Key", "Test Pale Shard", "Test Future Idol"}.isdisjoint(every),
              "(b2) kept: an active quest's item, an item for a quest that is neither done nor active, an item named by an active objective, "
              "and an item linked to a done quest and a future one")
        check(names(t, "bank") == {"Test Amulet"} and "Maraudon" in t["bank"][0]["why"], f"(b2) an active dungeon quest item goes to the bank: {t['bank']}")
        inside = world(td / "inside", zone="Maraudon")
        ti = triage_inputs(inside, c)
        ti_t = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        check("Test Amulet" not in names(ti_t, "bank"), "(b2) standing in the dungeon, the quest item stays in the bags")
        entrance = world(td / "entrance", zone="Desolace")
        ti = triage_inputs(entrance, c)
        check("Test Amulet" not in names(bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money), "bank"),
              "(b2) standing at the dungeon's entrance zone, the quest item stays in the bags")

        # (b3) vendor, AH, grey, potions, food, books
        silk = next(e for e in t["vendor"] if e["name"] == "Test Silk")
        check(silk["count"] == 20 and silk["total_c"] == 3000 and silk["slots"] == 1 and silk["action"] == "vendor",
              f"(b3) vendor price 1s 50c beats AH 1s: Silk goes to the vendor, 20 for 30s in one slot: {silk}")
        ah = {e["name"]: e for e in t["ah"]}
        check(set(ah) == {"Test Pearl", "Test Juice"}, f"(b3) AH: pearls (14s 98c each) and the juice beyond 20: {sorted(ah)}")
        check(ah["Test Pearl"]["total_c"] == 1498 * 9 and ah["Test Juice"]["count"] == 19 and ah["Test Juice"]["total_c"] == 488 * 19,
              f"(b3) AH totals: {ah['Test Pearl']['total_c']} and {ah['Test Juice']['total_c']}")
        check([e["name"] for e in t["ah"]] == ["Test Pearl", "Test Juice"], "(b3) AH rows sort by total value")
        check("Test Overpriced Dust" not in every, "(b3) a lone overpriced listing is priced at the market value (100c x5 is under 8s): kept")
        check(t["ah_total_c"] == 1498 * 9 + 488 * 19, f"(b3) AH total {t['ah_total_c']}")
        check("Test Grey Fang" in names(t, "vendor") and "Test Healing Potion" in names(t, "vendor"),
              "(b3) grey junk and the outdated potion (req 12, a better one in the bags) are named")
        check("Test Greater Healing Potion" not in every and t["kept"].get("food, drink, potions", 0) >= 1,
              "(b3) the current-tier potion and the food stay")
        check(names(t, "turnin") == {"Test Book of Maps"}, "(b3) the library book is a turn-in")
        check("Test Mystery" in t["unjudged"] and any("no tooltip file" in n for n in t["notes"]),
              "(b3) an item with no tooltip file is left alone and a Note says so")

        # (b4) quiet
        quiet_items = {i: ITEMS[i] for i in (9003, 9004, 6948, 9013, 9016)}
        wq = world(td / "quiet", items=quiet_items)
        ti = triage_inputs(wq, c)
        tq = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        check(tq["slots"]["total"] == 0 and not tq["emit"], "(b4) nothing actionable: no row")
        few = {i: ITEMS[i] for i in (9003, 9004, 9018, 9015, 9016)}
        wf = world(td / "few", items=few)
        ti = triage_inputs(wf, c)
        tf = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        check(tf["slots"]["total"] == 2 and not tf["emit"], f"(b4) two slots and no AH gold is under the bar: {tf['slots']}")
        gold = {i: ITEMS[i] for i in (9003, 9004, 9011)}
        gold[9011] = ("Test Pearl", 9, False, ITEMS[9011][3])
        wg = world(td / "gold", items=gold, prices={9011: (12000, 12000)})
        ti = triage_inputs(wg, c)
        tg = bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], c, money)
        check(tg["slots"]["total"] == 1 and tg["ah_total_c"] >= 10000 and tg["emit"], "(b4) one slot but over 1g on the AH: the row appears")
        no_bags = {k: v for k, v in c.items() if k != "bags"}
        ti = triage_inputs(w, c)
        check(bags.triage(ti["snapshot"], ti["gs"], ti["inputs"], no_bags, money) is None, "(b4) constants without a bags section: cleanup is off")
        res_off = rank.rank_actions({"gearsnap": ti["gs"], "snapshot": ti["snapshot"], "zygor": None, "fdj": None, "guides": [], "gear": None,
                                     "nextup_done": {}, "bags": None}, c, NOW, top=8)
        check(not [r for r in res_off["rows"] if r["cls"] == "P5"], "(b4) no bag inputs: no P5 row")
        (td / "empty-folder").mkdir()
        no_cache = cli_json(w["args"], ["--bag-cache", td / "empty-folder", "--req-cache", td / "empty-folder"])
        check(not [r for r in no_cache["rows"] if r["cls"] == "P5"] and any("bag cleanup skipped" in n for n in no_cache["notes"]),
              "(b4) no tooltip folder: no row and a Note naming the fetch command")

        # (b5) end to end
        before = tree(td / "w")
        res = cli_json(w["args"])
        after = tree(td / "w")
        row = next((r for r in res["rows"] if r["cls"] == "P5"), None)
        check(row is not None and before == after, "(b5) the CLI wrote the P5 row and changed no file in the world")
        row = row or {"ui": {}, "title": "", "why": ""}
        u = row["ui"]
        print("     ", row["title"])
        for ln in u.get("lines") or []:
            print("      -", ln["text"])
        check(u.get("key") == "bags" and [ln["key"] for ln in u["lines"]] == ["bags:vendor", "bags:ah", "bags:bank", "bags:turnin"]
              and all(len(ln["text"]) <= 300 for ln in u["lines"]) and "act" not in u and "done" not in u and u.get("extra"),
              "(b5) one non-clickable line per bucket, each at most 300 characters, with the advice-only extra")
        check(row["why"] == "; ".join(ln["text"] for ln in u["lines"]), "(b5) why is the lines joined")
        small = cli_json(w["args"], ["--top", 2])
        check(len(small["rows"]) == 2 and small["rows"][-1]["cls"] == "P5", "(b5) a small --top keeps the P5 row and cuts the others")
        text = subprocess.run([sys.executable, str(CLI)] + [str(a) for a in w["args"]], capture_output=True, text=True, check=False).stdout
        check("[P5] Free about" in text, "(b5) the text output shows the P5 row")

        addon = td / "AddOns" / "NextUp"
        h = SourceFileLoader("next_up_handoff_t", str(HANDOFF)).load_module()
        with redirect_stdout(io.StringIO()):
            rc = h.main(["write", "--addon-dir", str(addon), "--note", "reload", "--"] + [str(a) for a in w["args"]])
        data = addon / "NextUpData.lua"
        check(rc == 0 and data.is_file() and data.stat().st_size < 20 * 1024, f"(b5) the data file was written under 20 KB ({data.stat().st_size if data.exists() else '-'} bytes)")
        lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
        if not lua:
            fail("lua not found; the data file cannot be checked")
        probe = ('dofile(arg[1]); local n, lines, longest = 0, 0, 0; for _, r in ipairs(NextUpData.rows) do if r.cls == "P5" then n = n + 1; '
                 'for _, l in ipairs(r.lines) do lines = lines + 1; if #l.text > longest then longest = #l.text end end; '
                 'print("extra=" .. tostring(r.extra ~= nil)) end end print("p5=" .. n); print("lines=" .. lines); print("longest=" .. longest); '
                 'print("status=" .. NextUpData.status)')
        (td / "probe.lua").write_text(probe, encoding="utf-8")
        r = subprocess.run([lua, str(td / "probe.lua"), str(data)], capture_output=True, text=True, check=False)
        got = dict(x.split("=", 1) for x in r.stdout.split() if "=" in x)
        check(r.returncode == 0 and got.get("p5") == "1" and got.get("lines") == "4" and got.get("status") == "ok" and got.get("extra") == "true"
              and int(got.get("longest", "999")) <= 320, f"(b5) NextUpData.lua loads in Lua with the P5 row and its 4 lines: {got} {r.stderr.strip()}")

        # (b6) the fetcher
        fetch = SourceFileLoader("owned_tooltip_cache_t", str(FETCH)).load_module()
        asked: list = []

        def fake(iid, bonus):
            asked.append(iid)
            return json.dumps(tip(f"Fetched {iid}", "Max Stack: 5")).encode()
        out = td / "fetched"
        have = td / "other-cache"
        have.mkdir()
        (have / "9010.json").write_text("{}", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            rc = fetch.fetch_bag_items(w["dir"] / "NextUp.lua", out, [have], False, fetcher=fake)
        have_ids = {int(p.stem) for p in w["tips"].glob("*.json")}
        want = sorted(i for i in ITEMS if i not in {9010} and True)
        check(rc == 0 and sorted(asked) == want and sorted(int(p.stem) for p in out.glob("*.json")) == want,
              f"(b6) every bag item with no file in --out or the other folders is fetched once ({len(asked)} of {len(ITEMS)}; {len(have_ids)} tooltips were in the bag folder)")
        asked.clear()
        with redirect_stdout(io.StringIO()):
            rc2 = fetch.fetch_bag_items(w["dir"] / "NextUp.lua", out, [have], False, fetcher=fake)
        check(rc2 == 0 and not asked, "(b6) a second run fetches nothing")

    if PROBLEMS:
        fail("%d check(s) failed:\n" % len(PROBLEMS) + "\n".join(PROBLEMS))
    print("test-next-up-bags: ok")


if __name__ == "__main__":
    main()
