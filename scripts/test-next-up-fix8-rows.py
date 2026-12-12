#!/usr/bin/env python3
"""NextUp fix 8, Python side: rows carry what the window needs to act on and to hide them, and a logged "done" is skipped.

Each ranked row gets `ui` = {key, act, done, lines, extra} (only the parts that apply); scripts/next-up-handoff.py writes them
into NextUpData.lua (schema 3) as key, act, done, lines, extra. `tools/next-up --nextup-sv NextUp.lua` reads NextUpDB.done (what the
window logged when a row was finished in game) and leaves those out, when they were logged after the save the advice is based on.

Checks:
  (r1) P0 repair: key only, no act. P1 turn-in: act quest with the quest ids and the label, done on those quests. P2 zone: act
       waypoint at the first breadcrumb turn-in in that zone (zone, x, y, label), done when you arrive in the zone;
  (r2) P3: one line per pick: key item:<id>, the pick's text, act auction with the item id and name, done on that item; `extra` is
       what the old why said after the picks, so why == the lines joined + extra;
  (r3) P4: a single dungeon row: act dungeon with its pending quest ids and the entrance zone; a list row: one line per dungeon;
  (r4) the data file carries them (schema 3, under 20 KB), equal to the JSON rows;
  (r5) --nextup-sv: an item logged after the save leaves the auction picks (the next best fills in), a quest logged after the save
       leaves the turn-in row and the dungeon's pending quest, a zone logged after the save leaves the zone row; the same keys
       logged before the save change nothing; a missing file prints a Note and skips nothing.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "scripts" / "fixtures" / "next-up"
CLI = ROOT / "tools" / "next-up"
HANDOFF = ROOT / "scripts" / "next-up-handoff.py"
AH = ROOT / "tools" / "ah-upgrades"
sys.path.insert(0, str(ROOT / "tools"))

import next_up_rank as rank  # noqa: E402

NOW = 1796859638 + 600
WORLD_A = ["--gearsnap", FIX / "GearSnap.lua", "--aiqh", FIX / "AIQuestHelper.lua", "--zygor-sv", FIX / "ZygorGuidesViewerForever.lua",
           "--zygor-guides", FIX / "synthetic-guides.lua", "--fdj", FIX / "ForeverDungeonJournal.lua", "--character", "Testy",
           "--constants", FIX / "constants-test.json", "--now", NOW]
W4 = FIX / "fix4" / "world"
WORLD_B = ["--gearsnap", W4 / "GearSnap.lua", "--aiqh", W4 / "AIQuestHelper.lua", "--character", "Testy",
           "--pawn-lua", FIX / "fix4" / "pawn-ret-weights.lua", "--forever-data", W4 / "forever-data",
           "--prices", W4 / "tsm_AppData.lua", "--items-cache", W4 / "items-cache", "--item-csv", W4 / "Item.csv",
           "--constants", floor_off_constants(), "--now", NOW, "--top", 8]
problems: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        problems.append(msg)


def fail(msg: str) -> None:
    raise AssertionError(msg)


def cli_json(args, extra=()) -> dict:
    r = subprocess.run([sys.executable, str(CLI)] + [str(a) for a in list(args) + list(extra)] + ["--out", "json"],
                       capture_output=True, text=True, check=False)
    if r.returncode != 0:
        fail(f"next-up failed: {r.stderr}")
    return json.loads(r.stdout)


def ui(row: dict) -> dict:
    return row.get("ui") or {}


def sv_file(td: Path, done: dict) -> Path:
    body = ",\n".join(f'    ["{k}"] = {{ ["t"] = {t}, ["reason"] = "test" }}' for k, t in done.items())
    p = td / "NextUp.lua"
    p.write_text("NextUpDB = {\n  [\"done\"] = {\n" + body + "\n  },\n}\n", encoding="utf-8")
    return p


def by_cls(res: dict, cls: str) -> list[dict]:
    return [r for r in res["rows"] if r["cls"] == cls]


def plain(v):
    """What the Lua reader returns (lists as {1: ..}) as plain lists and dicts, to compare with the JSON."""
    if isinstance(v, dict):
        if v and all(isinstance(k, (int, float)) for k in v):
            return [plain(v[k]) for k in sorted(v)]
        return {k: plain(x) for k, x in v.items()}
    return v


def lua_list(t) -> list:
    return [t[k] for k in sorted(t)] if isinstance(t, dict) else list(t or [])


def main() -> None:
    a = cli_json(WORLD_A)
    p0 = by_cls(a, "P0")
    check(bool(p0) and all(ui(r).get("key") and "act" not in ui(r) for r in p0),
          f"(r1) P0 rows have a key and no act: {[ui(r) for r in p0]}")
    p1 = by_cls(a, "P1")
    u1 = ui(p1[0]) if p1 else {}
    check(u1.get("key") == "turnin:Stonemarch" and (u1.get("act") or {}).get("kind") == "quest"
          and (u1.get("act") or {}).get("quests") == [2001] and (u1.get("act") or {}).get("label") == "Ore for the Smith"
          and u1.get("done") == {"quests": [2001]}, f"(r1) P1 turn-in ui: {u1}")
    p2 = by_cls(a, "P2")
    u2 = ui(p2[0]) if p2 else {}
    check(u2.get("key") == "zone:Stonemarch"
          and u2.get("act") == {"kind": "waypoint", "zone": "Stonemarch", "x": 22.4, "y": 71.6, "label": "Ore for the Smith"}
          and u2.get("done") == {"zones": ["Stonemarch"]}, f"(r1) P2 zone ui: {u2}")

    b = cli_json(WORLD_B)
    p3 = by_cls(b, "P3")
    ok = bool(p3)
    for r in p3:
        u = ui(r)
        lines = u.get("lines") or []
        picks = r["detail"]["picks"]
        good = (len(lines) == len(picks) and all(
            ln.get("key") == f"item:{pk.get('id')}" and ln.get("act") == {"kind": "auction", "item": pk.get("id"), "name": pk.get("name")}
            and ln.get("done") == {"item": pk.get("id")} and ln.get("text", "").startswith(pk.get("name")) for ln, pk in zip(lines, picks)))
        joined = "; ".join(ln.get("text", "") for ln in lines) + (". " + u["extra"] if u.get("extra") else "")
        ok = ok and good and joined == r["why"] and u.get("key", "").startswith("shop:")
        print("     ", u.get("key"), [ln.get("key") for ln in lines], "| extra:", u.get("extra"))
    check(ok, "(r2) each P3 pick is its own line (item key, auction act, done on the item); lines + extra rebuild the why")

    f6 = SourceFileLoader("f6", str(ROOT / "scripts" / "test-next-up-fix6-dungeons.py")).load_module()
    c = json.loads((FIX / "constants-test.json").read_text(encoding="utf-8"))
    single = [r for r in rank.rank_actions(f6.world(holy={"Quiet Mine": 30.0}), c, f6.NOW, top=12)["rows"] if r["cls"] == "P4"]
    us = ui(single[0]) if single else {}
    check(us.get("key") == "dungeon:Quiet Mine"
          and us.get("act") == {"kind": "dungeon", "quests": [], "zone": "Stonemarch", "label": "Quiet Mine"} and "done" not in us,
          f"(r3) single dungeon row: {us}")
    lst = [r for r in rank.rank_actions(f6.world(holy={"Quiet Mine": 30.0}, ret={"Hollow Keep": 28.0}), c, f6.NOW, top=12)["rows"]
           if r["cls"] == "P4"]
    ul = ui(lst[0]) if lst else {}
    lines = ul.get("lines") or []
    hk = next((ln for ln in lines if ln.get("key") == "dungeon:Hollow Keep"), {})
    qm = next((ln for ln in lines if ln.get("key") == "dungeon:Quiet Mine"), {})
    check(len(lines) == 4 and (hk.get("act") or {}).get("quests") == [2004] and hk.get("done") == {"quests": [2004]}
          and (hk.get("act") or {}).get("zone") == "Greenvale" and (qm.get("act") or {}).get("quests") == [] and "done" not in qm
          and lst and "; ".join(ln["text"] for ln in lines) + ". " + ul.get("extra", "") == lst[0]["why"],
          f"(r3) list row: one line per dungeon with its pending quests: {[(ln.get('key'), ln.get('act')) for ln in lines]}")

    h = SourceFileLoader("next_up_handoff_t", str(HANDOFF)).load_module()
    LuaReader = SourceFileLoader("ah", str(AH)).load_module().LuaReader
    for name, world, res in (("A", WORLD_A, a), ("B", WORLD_B, b)):
        with tempfile.TemporaryDirectory() as td:
            addon = Path(td) / "Interface" / "AddOns" / "NextUp"
            with redirect_stdout(io.StringIO()):
                rc = h.main(["write", "--addon-dir", str(addon), "--note", "t", "--"] + [str(x) for x in world])
            data = LuaReader((addon / "NextUpData.lua").read_text(encoding="utf-8")).parse_file()["NextUpData"] if rc == 0 else {}
            size = (addon / "NextUpData.lua").stat().st_size if rc == 0 else 0
        rows = lua_list(data.get("rows"))
        same = len(rows) == len(res["rows"]) and all(
            row.get("key") == ui(r).get("key") and plain(row.get("act") or None) == (ui(r).get("act") or None)
            and plain(row.get("done") or None) == (ui(r).get("done") or None)
            and [ln.get("key") for ln in lua_list(row.get("lines"))] == [ln["key"] for ln in ui(r).get("lines") or []]
            and (row.get("extra") or "") == (ui(r).get("extra") or "") for row, r in zip(rows, res["rows"]))
        check(rc == 0 and data.get("schema") == 3 and 0 < size < 20 * 1024 and same and rows,
              f"(r4) world {name}: NextUpData.lua schema {data.get('schema')}, {len(rows)} rows, {size} bytes, equals the JSON ui")

    try:
        skip_checks(a, b, f6, c)
    except AssertionError as e:
        check(False, f"(r5) --nextup-sv: {str(e).splitlines()[-1] if str(e) else e}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix8-rows: ok")


def skip_checks(a, b, f6, c) -> None:
    t_b = b["freshness"]["aiqh"]["time"]
    picks0 = [pk.get("id") for r in by_cls(b, "P3") for pk in r["detail"]["picks"]]
    first = picks0[0]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        after = cli_json(WORLD_B, ["--nextup-sv", sv_file(td, {f"item:{first}": t_b + 60})])
        ids = [pk.get("id") for r in by_cls(after, "P3") for pk in r["detail"]["picks"]]
        check(first not in ids and bool(ids) or (first not in ids and not by_cls(after, "P3")),
              f"(r5) an item logged after the save leaves the auction picks: before {picks0}, after {ids}")
        before = cli_json(WORLD_B, ["--nextup-sv", sv_file(td, {f"item:{first}": t_b - 60})])
        ids = [pk.get("id") for r in by_cls(before, "P3") for pk in r["detail"]["picks"]]
        check(ids == picks0, f"(r5) an item logged before the save changes nothing: {ids}")
        t_a = a["freshness"]["aiqh"]["time"]
        qa = cli_json(WORLD_A, ["--nextup-sv", sv_file(td, {"quest:2001": t_a + 60, "zone:Stonemarch": t_a + 60})])
        check(not by_cls(qa, "P1") and not [r for r in by_cls(qa, "P2") if ui(r).get("key") == "zone:Stonemarch"],
              f"(r5) a quest and a zone logged after the save leave their rows: {[(r['cls'], r['title']) for r in qa['rows']]}")
        old = cli_json(WORLD_A, ["--nextup-sv", sv_file(td, {"quest:2001": t_a - 60, "zone:Stonemarch": t_a - 60})])
        check([r["title"] for r in old["rows"]] == [r["title"] for r in a["rows"]],
              "(r5) the same keys logged before the save change nothing")
        gone = cli_json(WORLD_A, ["--nextup-sv", td / "nope" / "NextUp.lua"])
        check([r["title"] for r in gone["rows"]] == [r["title"] for r in a["rows"]] and any("not found" in n for n in gone["notes"]),
              f"(r5) a missing --nextup-sv file skips nothing and says so: {gone['notes']}")
        w = f6.world(ret={"Hollow Keep": 28.0})
        w["nextup_done"] = {"quest:2004": w["aiqh"]["time"] + 60}
        lst2 = [r for r in rank.rank_actions(w, c, f6.NOW, top=12)["rows"] if r["cls"] == "P4"]
        check(bool(lst2) and "1 quest in your log" not in lst2[0]["why"],
              f"(r5) a dungeon quest logged after the save is no longer pending: {lst2[0]['why'] if lst2 else None}")


if __name__ == "__main__":
    main()
