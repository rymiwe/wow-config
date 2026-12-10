#!/usr/bin/env python3
"""NextUp fix 7b: the required-level rule for dungeon drops always runs; no flag needed (Ryan 2026-12-10).

fix 7 made "only drops with required level <= you + 1 count" depend on --req-cache, which had no default, so without the
flag the rule silently did nothing. Now the cache folder is found the way the other optional inputs are: the flag, else the
NEXTUP_REQ_CACHE environment variable, else a per-user default (~/.cache/next-up/req-tooltips, the same on the box and on
BLD). A missing or empty cache prints a "Note:" line and skips the rule; a cache that lacks some drops says how many.

Fixture: scripts/fixtures/next-up/fix7b/world (player L42, one dungeon "Test Hollow" 38-48 whose only drop, item 8144, is a
Ret upgrade worth about +4.6 per run). Tooltip files are written to temp folders; a file saying "Requires Level 50" means the
drop is above 42 + 1, so the dungeon gets no gear credit and no row.
Checks:
  (r1) default: no flag, no env, the file in <HOME>/.cache/next-up/req-tooltips: same output as passing --req-cache, no row;
  (r2) env: NEXTUP_REQ_CACHE points at the folder, nothing in HOME: same, no row;
  (r3) flag beats env: env folder says level 50, --req-cache folder says level 41: the dungeon row is there;
  (r4) missing: no flag, no env, nothing in HOME: a line starting "Note:" says the required-level rule was skipped and where it
       looked; the run still succeeds and the dungeon row is there (unchanged rule: nothing known, nothing dropped);
  (r5) empty folder: same note as r4;
  (r6) partial: the folder has files, but none for item 8144: a Note says 1 of 1 dungeon drops has no required level;
  (r7) complete cache: no required-level Note at all.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORLD = ROOT / "scripts" / "fixtures" / "next-up" / "fix7b" / "world"
CLI = ROOT / "tools" / "next-up"
NOW = 1796859638 + 600
TOOLTIP = ('{"name": "Test Chromite Pauldrons", "quality": 2, "icon": "inv_test", "tooltip": "<table><tr><td>Shoulder</td></tr>'
           '</table><table><tr><td>Requires Level <!--rlvl-->%d<br></td></tr></table>", "spells": []}')


def fail(msg: str) -> None:
    raise AssertionError(msg)


PROBLEMS: list[str] = []


def bad(msg: str) -> None:
    PROBLEMS.append(msg)


def cache(folder: Path, level: int | None, item: int = 8144) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    if level is not None:
        (folder / f"{item}.json").write_text(TOOLTIP % level, encoding="utf-8")
    return folder


def run(home: Path, extra: list[str] | None = None, env_cache: Path | None = None) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ("NEXTUP_REQ_CACHE", "XDG_CACHE_HOME", "LOCALAPPDATA")}
    env["HOME"] = env["USERPROFILE"] = str(home)
    if env_cache:
        env["NEXTUP_REQ_CACHE"] = str(env_cache)
    args = [sys.executable, str(CLI), "--gearsnap", str(WORLD / "GearSnap.lua"), "--aiqh", str(WORLD / "AIQuestHelper.lua"),
            "--character", "Testy", "--forever-data", str(WORLD / "forever-data"), "--prices", str(WORLD / "tsm_AppData.lua"),
            "--items-cache", str(WORLD / "items-cache"), "--item-csv", str(WORLD / "Item.csv"), "--now", str(NOW), "--top", "8",
            "--game-dir", str(home)] + (extra or [])
    r = subprocess.run(args, capture_output=True, text=True, check=False, env=env)
    if r.returncode != 0:
        fail(f"next-up failed ({r.returncode}) with {extra}:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def has_row(out: str) -> bool:
    return any("[P4]" in l and "Test Hollow" in l for l in out.splitlines())


def req_notes(out: str) -> list[str]:
    return [l.strip() for l in out.splitlines() if l.startswith("Note:") and "required level" in l.lower()]


def default_dir(home: Path) -> Path:
    return home / ".cache" / "next-up" / "req-tooltips"


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        # r1: default location
        h1 = t / "h1"
        cache(default_dir(h1), 50)
        out1 = run(h1)
        explicit = run(t / "h1x", ["--req-cache", str(default_dir(h1))])
        print("(r1)", "row" if has_row(out1) else "no row", "| notes:", req_notes(out1))
        if has_row(out1) or out1 != explicit:
            bad("(r1) with the file in the default folder and no flag, expected the same output as --req-cache (no Test Hollow row)")
        # r2: environment variable
        h2 = t / "h2"
        h2.mkdir()
        envdir = cache(t / "envcache", 50)
        out2 = run(h2, env_cache=envdir)
        print("(r2)", "row" if has_row(out2) else "no row", "| notes:", req_notes(out2))
        if has_row(out2) or out2 != explicit:
            bad("(r2) NEXTUP_REQ_CACHE should be used like --req-cache")
        # r3: flag beats env
        out3 = run(h2, ["--req-cache", str(cache(t / "flagcache", 41))], env_cache=envdir)
        print("(r3)", "row" if has_row(out3) else "no row")
        if not has_row(out3):
            bad("(r3) --req-cache (level 41) should win over NEXTUP_REQ_CACHE (level 50)")
        # r4: missing cache
        h4 = t / "h4"
        h4.mkdir()
        out4 = run(h4)
        n4 = req_notes(out4)
        print("(r4)", "row" if has_row(out4) else "no row", "| notes:", n4)
        if len(n4) != 1 or "skipped" not in n4[0] or "NEXTUP_REQ_CACHE" not in n4[0] or ".cache" not in n4[0]:
            bad(f"(r4) expected one Note saying the required-level rule was skipped, with where it looked and how to give a "
                 f"folder, got {n4}")
        if not has_row(out4):
            bad("(r4) with no cache the dungeon row should still be there")
        # r5: empty folder
        h5 = t / "h5"
        cache(default_dir(h5), None)
        n5 = req_notes(run(h5))
        print("(r5) notes:", n5)
        if len(n5) != 1 or "skipped" not in n5[0]:
            bad(f"(r5) an empty cache folder should give the skipped Note, got {n5}")
        # r6: partial
        h6 = t / "h6"
        cache(default_dir(h6), 50, item=999)
        n6 = req_notes(run(h6))
        print("(r6) notes:", n6)
        if len(n6) != 1 or "1 of 1" not in n6[0]:
            bad(f"(r6) expected a Note that 1 of 1 dungeon drops has no required level in the cache, got {n6}")
        # r7: complete
        n7 = req_notes(out1)
        if n7:
            bad(f"(r7) a complete cache should print no required-level Note, got {n7}")
    if PROBLEMS:
        fail("%d check(s) failed:\n" % len(PROBLEMS) + "\n".join(PROBLEMS))
    print("test-next-up-fix7b-req-default: ok")


if __name__ == "__main__":
    main()
