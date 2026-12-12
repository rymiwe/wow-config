#!/usr/bin/env python3
"""NextUp fix 5, item 2: an empty save must not become advice.

At 4:26 PM Ash's GearSnap and AI Quest Helper saves held no character data (every slot false or "(empty)", money and
XP 0, no bags) and next-up answered "Run Uldaman +268.1" from an empty baseline. The game also keeps the previous
save of each file as <file>.bak. The chosen behavior:
  - an empty save is detected (GearSnap: no slot or set item; AI Quest Helper: nothing worn, no bags, money 0, XP 0);
  - the last non-empty save is used instead when there is one (--fallback-gearsnap / --fallback-aiqh, else the
    file's own .bak), with a note that names the file and the age of the save used;
  - otherwise next-up refuses (exit 2, no advice) and says why.

Synthetic world: fix 4 world = a good save; scripts/fixtures/next-up/fix5/empty = an empty save of the same character.
Checks: (e1) refuse without a fallback; (e2) fall back to the .bak and give the good save's advice, with a note;
(e3) explicit --fallback-* works with no .bak; (e4) an empty .bak is refused too; (e5) a good save prints no such
note; (e6) only the AI Quest Helper file empty: only that file falls back.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from next_up_floor_off import constants_path as floor_off_constants

ROOT = Path(__file__).resolve().parent.parent
FIXES = ROOT / "scripts" / "fixtures" / "next-up"
W = FIXES / "fix4" / "world"
E = FIXES / "fix5" / "empty"
CLI = ROOT / "tools" / "next-up"
NOW = 1796866838


def fail(msg: str) -> None:
    raise AssertionError(msg)


def run(gs: Path, aiqh: Path, *extra) -> subprocess.CompletedProcess:
    args = [sys.executable, str(CLI), "--gearsnap", str(gs), "--aiqh", str(aiqh), "--character", "Testy",
            "--pawn-lua", str(FIXES / "fix4" / "pawn-ret-weights.lua"), "--forever-data", str(W / "forever-data"),
            "--prices", str(W / "tsm_AppData.lua"), "--items-cache", str(W / "items-cache"),
            "--item-csv", str(W / "Item.csv"), "--constants", floor_off_constants(), "--now", str(NOW), "--top", "8",
            "--out", "json"]
    return subprocess.run(args + [str(x) for x in extra], capture_output=True, text=True, check=False)


def rows(p: subprocess.CompletedProcess) -> list:
    return [(r["cls"], r["title"], r["where"], r["why"]) for r in json.loads(p.stdout)["rows"]]


def main() -> None:
    problems: list[str] = []

    def check(ok: bool, msg: str) -> None:
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            problems.append(msg)

    good = run(W / "GearSnap.lua", W / "AIQuestHelper.lua")
    if good.returncode != 0 or not rows(good):
        fail(f"the good save must give advice:\n{good.stderr}\n{good.stdout}")
    good_json = json.loads(good.stdout)
    check(not any("empty" in n.lower() for n in good_json["notes"]), "(e5) a good save prints no empty-save note")

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        # (e1) empty save, nothing to fall back to
        d1 = tmp / "e1"
        d1.mkdir()
        shutil.copy(E / "GearSnap-empty.lua", d1 / "GearSnap.lua")
        shutil.copy(E / "AIQuestHelper-empty.lua", d1 / "AIQuestHelper.lua")
        p = run(d1 / "GearSnap.lua", d1 / "AIQuestHelper.lua")
        check(p.returncode == 2 and not p.stdout.strip() and "empty" in p.stderr.lower() and "not found" in p.stderr,
              f"(e1) empty save and no fallback: refused with exit 2 and a reason (rc {p.returncode}, stdout {p.stdout.strip()[:60]!r}, "
              f"stderr {p.stderr.strip()[:120]!r})")
        # (e2) .bak next to each file holds the good save
        d2 = tmp / "e2"
        d2.mkdir()
        shutil.copy(E / "GearSnap-empty.lua", d2 / "GearSnap.lua")
        shutil.copy(E / "AIQuestHelper-empty.lua", d2 / "AIQuestHelper.lua")
        shutil.copy(W / "GearSnap.lua", d2 / "GearSnap.lua.bak")
        shutil.copy(W / "AIQuestHelper.lua", d2 / "AIQuestHelper.lua.bak")
        p = run(d2 / "GearSnap.lua", d2 / "AIQuestHelper.lua")
        if p.returncode != 0:
            check(False, f"(e2) fallback to .bak failed (rc {p.returncode}): {p.stderr.strip()[:200]}")
        else:
            j = json.loads(p.stdout)
            check(rows(p) == rows(good), "(e2) advice from the .bak equals the advice from the good save")
            check(any("empty" in n.lower() and "GearSnap.lua.bak" in n for n in j["notes"])
                  and any("empty" in n.lower() and "AIQuestHelper.lua.bak" in n for n in j["notes"]),
                  f"(e2) notes name both empty files and the .bak used: {j['notes']}")
            check(j["freshness"]["aiqh"]["age_s"] == good_json["freshness"]["aiqh"]["age_s"],
                  "(e2) the AI Quest Helper age is the good save's, not the empty one's")
        # (e3) explicit fallback files, no .bak
        d3 = tmp / "e3"
        d3.mkdir()
        shutil.copy(E / "GearSnap-empty.lua", d3 / "GearSnap.lua")
        shutil.copy(E / "AIQuestHelper-empty.lua", d3 / "AIQuestHelper.lua")
        p = run(d3 / "GearSnap.lua", d3 / "AIQuestHelper.lua", "--fallback-gearsnap", W / "GearSnap.lua",
                "--fallback-aiqh", W / "AIQuestHelper.lua")
        check(p.returncode == 0 and rows(p) == rows(good), f"(e3) explicit --fallback-gearsnap/--fallback-aiqh give the good advice (rc {p.returncode})")
        # (e4) the .bak is empty too
        d4 = tmp / "e4"
        d4.mkdir()
        for n in ("GearSnap", "AIQuestHelper"):
            src = E / (n + "-empty.lua")
            shutil.copy(src, d4 / (n + ".lua"))
            shutil.copy(src, d4 / (n + ".lua.bak"))
        p = run(d4 / "GearSnap.lua", d4 / "AIQuestHelper.lua")
        check(p.returncode == 2 and not p.stdout.strip(), f"(e4) an empty .bak is not a fallback: refused (rc {p.returncode})")
        # (e6) only the AI Quest Helper file is empty
        d6 = tmp / "e6"
        d6.mkdir()
        shutil.copy(W / "GearSnap.lua", d6 / "GearSnap.lua")
        shutil.copy(E / "AIQuestHelper-empty.lua", d6 / "AIQuestHelper.lua")
        shutil.copy(W / "AIQuestHelper.lua", d6 / "AIQuestHelper.lua.bak")
        p = run(d6 / "GearSnap.lua", d6 / "AIQuestHelper.lua")
        if p.returncode != 0:
            check(False, f"(e6) only AI Quest Helper empty: failed (rc {p.returncode}): {p.stderr.strip()[:200]}")
        else:
            j = json.loads(p.stdout)
            check(any("AIQuestHelper.lua.bak" in n for n in j["notes"]) and not any("GearSnap" in n and "empty" in n.lower() for n in j["notes"]),
                  f"(e6) only the empty file falls back: {j['notes']}")
    if problems:
        fail("\n".join(problems))
    print("test-next-up-fix5-empty-save: ok")


if __name__ == "__main__":
    main()
