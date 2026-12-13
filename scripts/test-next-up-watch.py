#!/usr/bin/env python3
"""NextUp watcher (scripts/next-up-watch.py): debounce, empty-save skip, cooldown, atomic write, paths.

Ryan (2026-12-12): "watch for that data file and regenerate the recommendations automatically", with a 10-minute
cooldown so a string of /reloads does not regenerate over and over. Synthetic data only; a fake clock, no sleeping.
Checks:
  (w1) debounce: a burst of writes (the game saves its files one after another) makes one run, after the files settle;
  (w2) cooldown: reloads at 0, 60 and 120 s run once at the start and once more when 600 s have passed, with the
       newest save; a lone later change after the cooldown runs at once; --cooldown is honoured;
  (w3) an empty logout save is skipped and does not start a cooldown; a good save waiting out the cooldown survives an
       empty save that arrives meanwhile;
  (w4) a failed write is retried after 30 s and does not stop the watcher; saves newer than the data file at start run once;
  (w5) the empty-save check on real files: good, a NextUp.lua with no snapshot, empty GearSnap, unreadable;
  (w6) paths: rank_args finds the files under a game folder, skips what is missing, puts extra arguments last;
  (w7) end to end on the fix 6 world: --once writes a valid NextUpData.lua (seq 1, rows, level), --dry-run writes nothing,
       a second run bumps seq, a refused run keeps the old file, and the write is a temp file in the same folder followed by
       os.replace (the old content is still there when the replace happens; no temp file is left behind);
  (w8) the watched pair is GearSnap.lua and NextUp.lua: with no AIQuestHelper.lua anywhere, a new NextUp.lua snapshot
       alone triggers one run on the real stat and check, a missing NextUp.lua is waited for, and rank_args passes
       --nextup-sv.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WATCH = SourceFileLoader("next_up_watch", str(ROOT / "scripts" / "next-up-watch.py")).load_module()
HANDOFF = SourceFileLoader("next_up_handoff", str(ROOT / "scripts" / "next-up-handoff.py")).load_module()
FIX = ROOT / "scripts" / "fixtures" / "next-up"
W6 = FIX / "fix6" / "world"
NOW = 1796859638 + 300


def fail(msg: str) -> None:
    raise AssertionError(msg)


problems: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        problems.append(msg)


class Rig:
    """A Watch with a fake disk signature, a fake empty check and a regen that records the clock and the save it saw."""

    def __init__(self, cooldown=600, settle=5, stale=False, good=True):
        self.sig, self.good, self.runs, self.logs, self.fail_next = 0, good, [], [], 0
        self.w = WATCH.Watch(stat=lambda: (self.sig,), check=lambda: (self.good, "" if self.good else "empty"),
                             regen=self.regen, log=self.logs.append, cooldown=cooldown, settle=settle, stale=stale)

    def regen(self, now):
        if self.fail_next:
            self.fail_next -= 1
            raise PermissionError("in use")
        self.runs.append((now, self.sig))

    def save(self, good=True):
        self.sig += 1
        self.good = good

    def run(self, t0, t1):
        for t in range(t0, t1 + 1):
            self.w.step(t)


def test_watch() -> None:
    r = Rig()
    r.run(0, 20)
    check(r.runs == [], f"(w1) nothing changed, nothing runs: {r.runs}")
    r.save(); r.run(21, 22); r.save(); r.run(23, 25); r.save(); r.run(26, 60)
    check(len(r.runs) == 1 and r.runs[0][0] == 31, f"(w1) three writes in a burst make one run, 5 s after the last: {r.runs}")

    r = Rig()
    r.run(0, 1)
    r.save(); r.run(2, 60)
    first = list(r.runs)
    r.save(); r.run(61, 120)
    r.save(); r.run(121, 599)
    during = list(r.runs)
    r.run(600, 700)
    check(first == [(7, 1)] and during == first, f"(w2) reload at 2 runs at 7; reloads at 61 and 121 wait: {first} then {during}")
    check(len(r.runs) == 2 and r.runs[1] == (607, 3), f"(w2) one more run when the cooldown ends (607 = 7 + 600), with the newest save (3): {r.runs}")
    check(sum("waiting" in m for m in r.logs) == 1, f"(w2) the wait is logged once, not every poll: {r.logs}")
    r.save(); r.run(701, 720)
    check(len(r.runs) == 2, f"(w2) a change inside the next cooldown still waits: {r.runs}")
    r.run(721, 1300)
    check(len(r.runs) == 3 and r.runs[2][0] == 1207, f"(w2) and runs at 1207: {r.runs[2:]}")
    r.save(); r.run(1301, 1330)
    check(len(r.runs) == 3, f"(w2) a change after the run waits out its own cooldown: {r.runs}")
    short = Rig(cooldown=30)
    short.save(); short.run(0, 20); short.save(); short.run(21, 80)
    check([t for t, _ in short.runs] == [5, 35], f"(w2) --cooldown 30 runs at 5 and 35: {short.runs}")

    r = Rig()
    r.save(good=False); r.run(0, 30)
    check(r.runs == [] and any("skipped" in m for m in r.logs), f"(w3) an empty logout save runs nothing and says so: {r.runs} {r.logs}")
    r.save(); r.run(31, 60)
    check(len(r.runs) == 1, f"(w3) the next good save runs at once, the skipped one started no cooldown: {r.runs}")
    r = Rig()
    r.save(); r.run(0, 20)
    r.save(); r.run(21, 40)
    r.save(good=False); r.run(41, 700)
    check(len(r.runs) == 2 and r.runs[1][0] == 605, f"(w3) a good save waiting out the cooldown survives an empty save: {r.runs}")

    r = Rig(); r.fail_next = 1
    r.save(); r.run(0, 100)
    check(len(r.runs) == 1 and r.runs[0][0] == 35 and any("retrying" in m for m in r.logs),
          f"(w4) a failed write at 5 is retried at 35 (30 s later): {r.runs} {r.logs}")
    r = Rig(stale=True)
    r.run(0, 20)
    check(len(r.runs) == 1 and r.runs[0][0] == 0, f"(w4) saves newer than the data file at start run once, at once: {r.runs}")
    r = Rig(stale=True, good=False)
    r.run(0, 20)
    check(r.runs == [], f"(w4) ... unless they are empty: {r.runs}")


def test_check() -> None:
    with tempfile.TemporaryDirectory() as td:
        sv = Path(td)
        chk = WATCH.make_check(sv)

        def put(gs: Path, nextup: Path) -> None:
            shutil.copy(gs, sv / "GearSnap.lua")
            shutil.copy(nextup, sv / "NextUp.lua")

        empty = FIX / "fix5" / "empty"
        put(W6 / "GearSnap.lua", W6 / "NextUp.lua")
        check(chk()[0], f"(w5) a good pair passes: {chk()}")
        put(W6 / "GearSnap.lua", empty / "NextUp-empty.lua")
        ok, why = chk()
        check(not ok and "NextUp" in why and "snapshot" in why, f"(w5) a NextUp.lua with no snapshot is skipped: {ok} {why}")
        put(empty / "GearSnap-empty.lua", W6 / "NextUp.lua")
        ok, why = chk()
        check(not ok and "GearSnap" in why, f"(w5) empty GearSnap is skipped: {ok} {why}")
        (sv / "GearSnap.lua").write_text("GearSnapDB = {", encoding="utf-8")
        ok, why = chk()
        check(not ok and "unreadable" in why, f"(w5) a half-written file is skipped, not a crash: {ok} {why}")


def make_game(td: Path) -> tuple[Path, Path, Path]:
    game = td / "game"
    sv = game / "_forever_" / "WTF" / "Account" / "ACC" / "SavedVariables"
    addons = game / "_forever_" / "Interface" / "AddOns"
    for d in (sv, addons / "NextUp", addons / "TradeSkillMaster_AppHelper", td / "cache"):
        d.mkdir(parents=True)
    shutil.copy(W6 / "GearSnap.lua", sv / "GearSnap.lua")
    shutil.copy(W6 / "NextUp.lua", sv / "NextUp.lua")
    shutil.copy(W6 / "tsm_AppData.lua", addons / "TradeSkillMaster_AppHelper" / "AppData.lua")
    shutil.copytree(W6 / "items-cache", td / "cache" / "items-cache")
    shutil.copy(W6 / "Item.csv", td / "cache" / "Item.csv")
    return game, sv, addons / "NextUp"


EXTRA = ["--forever-data", str(W6 / "forever-data"), "--character", "Testy", "--pawn-lua", str(FIX / "fix6" / "pawn-ret-weights.lua"),
         "--now", str(NOW)]


def run_main(argv: list) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = WATCH.main(argv)
    return rc, buf.getvalue()


def test_paths_and_end_to_end() -> None:
    with tempfile.TemporaryDirectory() as t:
        td = Path(t)
        game, sv, addon = make_game(td)
        acc = WATCH.find_account(game, None)
        args = WATCH.rank_args(game, acc, td / "cache", ["--top", "3"])
        flags = [a for a in args if a.startswith("--")]
        check(acc.name == "ACC" and "--prices" in flags and "--items-cache" in flags and "--item-csv" in flags,
              f"(w6) the account, prices, items cache and Item.csv are found: {flags}")
        check("--zygor-sv" not in flags and "--fdj" not in flags and "--req-cache" not in flags and "--owned-cache" not in flags,
              f"(w6) files that are not there are left out: {flags}")
        check(args[-2:] == ["--top", "3"] and args.index("--top") < len(args) - 2, f"(w6) extra arguments go last, so they win: {args[-4:]}")

        base = ["--game-dir", str(game), "--cache-dir", str(td / "cache"), "--log", str(td / "watch.log"), "--once"]
        data = addon / "NextUpData.lua"
        rc, out = run_main(base + ["--dry-run", "--"] + EXTRA)
        check(rc == 0 and "dry run" in out and not data.exists(), f"(w7) --dry-run says what it would write and writes nothing: {rc} {out.strip()!r}")
        rc, out = run_main(base + ["--"] + EXTRA)
        check(rc == 0 and data.exists() and "wrote seq=0" in out, f"(w7) --once writes the file: {out.strip()!r}")
        parsed = HANDOFF._lua_reader()(data.read_text(encoding="utf-8")).parse_file()["NextUpData"]
        check(parsed.get("status") == "ok" and parsed.get("level") == 42 and len(parsed.get("rows") or {}) >= 1 and parsed.get("seq") == 0,
              f"(w7) the file loads: status {parsed.get('status')}, level {parsed.get('level')}, seq {parsed.get('seq')}, rows {len(parsed.get('rows') or {})}")
        rc, out = run_main(base + ["--"] + EXTRA)
        seq2 = HANDOFF.current_seq(addon)
        check(seq2 == 1, f"(w7) a second run bumps seq: {seq2}")

        before = data.read_text(encoding="utf-8")
        seen = {}
        real_replace = os.replace

        def spy(src, dst, *a, **k):
            seen["src_in_same_dir"] = Path(src).parent == Path(dst).parent
            seen["old_still_there"] = Path(dst).read_text(encoding="utf-8") == before
            seen["new_complete"] = Path(src).read_text(encoding="utf-8").rstrip().endswith("}")
            return real_replace(src, dst, *a, **k)

        os.replace = spy
        try:
            run_main(base + ["--"] + EXTRA)
        finally:
            os.replace = real_replace
        check(seen == {"src_in_same_dir": True, "old_still_there": True, "new_complete": True},
              f"(w7) temp file in the same folder, complete, old file intact until os.replace: {seen}")
        check(sorted(p.name for p in addon.iterdir()) == ["NextUpData.lua"], f"(w7) no temp file left behind: {sorted(p.name for p in addon.iterdir())}")
        check((td / "watch.log").read_text(encoding="utf-8").count("wrote seq=") == 3, "(w7) the log has one line per run")

        keep = data.read_text(encoding="utf-8")
        (sv / "NextUp.lua").write_text("NextUpDB = {}\n", encoding="utf-8")
        rc, out = run_main(base + ["--"] + EXTRA)
        check(data.read_text(encoding="utf-8") == keep and "nothing to do" in out, f"(w7) an empty save under --once leaves the file alone: {out.strip()!r}")
        shutil.copy(W6 / "NextUp.lua", sv / "NextUp.lua")
        rc, out = run_main(base + ["--", "--gearsnap", str(td / "missing.lua")] + EXTRA)
        check(data.read_text(encoding="utf-8") == keep and "kept the old file" in out, f"(w7) a refused run keeps the old file: {out.strip()!r}")
        wtf = [p for p in td.rglob("*") if p.is_file() and "WTF" in p.parts and p.name not in ("GearSnap.lua", "NextUp.lua")]
        check(not wtf, f"(w7) nothing else was written under WTF: {wtf}")


def test_watched_pair() -> None:
    check(WATCH.WATCHED == ("GearSnap.lua", "NextUp.lua"), f"(w8) the watched files: {WATCH.WATCHED}")
    with tempfile.TemporaryDirectory() as t:
        acc = Path(t) / "ACC"
        sv = acc / "SavedVariables"
        sv.mkdir(parents=True)
        shutil.copy(W6 / "GearSnap.lua", sv / "GearSnap.lua")
        stat = WATCH.make_stat(sv)
        check(stat() is None, "(w8) no NextUp.lua yet: the watcher waits instead of judging half a pair")
        (sv / "NextUp.lua").write_text("NextUpDB = {}\n", encoding="utf-8")
        runs: list = []
        w = WATCH.Watch(stat=stat, check=WATCH.make_check(sv), regen=runs.append, log=lambda m: None, cooldown=600, settle=5)
        for now in range(0, 20):
            w.step(now)
        check(runs == [], f"(w8) an unchanged NextUp.lua runs nothing: {runs}")
        shutil.copy(W6 / "NextUp.lua", sv / "NextUp.lua")
        os.utime(sv / "NextUp.lua", ns=(10**18, 10**18))
        for now in range(20, 40):
            w.step(now)
        names = sorted(p.name for p in sv.iterdir())
        check(runs == [25] and names == ["GearSnap.lua", "NextUp.lua"],
              f"(w8) a new NextUp.lua snapshot alone runs once, 5 s later, with no AIQuestHelper.lua present: {runs} {names}")
        args = WATCH.rank_args(Path(t), acc, Path(t) / "cache", [])
        check(args[args.index("--nextup-sv") + 1].endswith("NextUp.lua") and not any("AIQuestHelper" in a or a == "--aiqh" for a in args),
              f"(w8) rank_args passes --nextup-sv and nothing from AI Quest Helper: {args[:4]}")


def main() -> None:
    test_watch()
    test_check()
    test_paths_and_end_to_end()
    test_watched_pair()
    if problems:
        fail("\n".join(problems))
    print("test-next-up-watch: ok")


if __name__ == "__main__":
    main()
