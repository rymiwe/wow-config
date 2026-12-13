#!/usr/bin/env python3
"""NextUp watcher: regenerate NextUpData.lua after the game saves GearSnap and NextUp.

Polls the two saved-variable files (stdlib only, no watchdog). The game writes them on /reload and on logout, so:
  - debounce: wait until neither file has changed for --settle seconds (the game writes its files in a burst);
  - empty saves are skipped: a GearSnap logout save written after the character is unloaded, or a NextUp.lua with no
    character in NextUpDB.snapshot (the addon keeps its last good snapshot through logout, so that means it has not
    captured one yet), and the ranker would fall back to the .bak anyway, so there is nothing new to say;
  - cooldown: at most one regeneration per --cooldown seconds (default 600 = 10 minutes). A change that arrives inside
    the cooldown is not lost: it waits and is regenerated once, with the newest save, when the cooldown ends;
  - the data file is written by next-up-handoff.py: a temp file in the same folder, fsync, then os.replace, so the game
    never reads a half-written file. A refused run (no usable save) keeps the old file.
It only reads the saved files and writes <AddOns>/NextUp/NextUpData.lua. Never writes under WTF, never talks to the game.
Items, required levels and prices come from files already on disk (nothing is fetched): the cache folder
(--cache-dir, default ~/.cache/next-up) may hold req-tooltips/, items-cache/, owned-cache/ and Item.csv.

  python scripts/next-up-watch.py                      run until stopped (what the scheduled task does)
  python scripts/next-up-watch.py --once [--dry-run]   one check now, ignoring settle and cooldown
  python scripts/next-up-watch.py ... -- --character Wesso   anything after -- goes to tools/next-up last
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))

import next_up_parse as parse  # noqa: E402

WATCHED = ("GearSnap.lua", "NextUp.lua")
LOG_LIMIT = 256 * 1024
RETRY_SECONDS = 30  # a failed write (for example the file is open in the game) is retried after this long


def _handoff():
    return SourceFileLoader("next_up_handoff", str(HERE / "next-up-handoff.py")).load_module()


class Watch:
    """The debounce, empty-skip and cooldown rules. No file or clock access of its own: stat, check and regen are injected."""

    def __init__(self, *, stat, check, regen, log, cooldown: float, settle: float, initial=None, stale: bool = False):
        self.stat, self.check, self.regen, self.log = stat, check, regen, log
        self.cooldown, self.settle = cooldown, settle
        self.sig = initial if initial is not None else stat()
        self.changed_at = None          # when the files last changed and have not been judged yet
        self.wanted = False             # a good save is waiting to be regenerated
        self.last_regen = None
        self.retry_at = 0.0
        self.said_wait = False
        if stale:
            self.changed_at = float("-inf")

    def step(self, now: float) -> bool:
        """One poll. Returns True when it regenerated."""
        sig = self.stat()
        if sig is not None and sig != self.sig:
            self.sig, self.changed_at = sig, now
        if self.changed_at is not None and now - self.changed_at >= self.settle:
            self.changed_at = None
            ok, why = self.check()
            if ok:
                self.wanted = True
            else:
                self.log(f"skipped the save: {why}")
        if not self.wanted or now < self.retry_at:
            return False
        if self.last_regen is not None and now - self.last_regen < self.cooldown:
            if not self.said_wait:
                self.said_wait = True
                self.log(f"changed again {int(now - self.last_regen)}s after the last run; waiting {int(self.cooldown - (now - self.last_regen))}s more (cooldown {int(self.cooldown)}s)")
            return False
        try:
            self.regen(now)
        except Exception as e:  # noqa: BLE001 - a watcher must outlive one bad run
            self.retry_at = now + RETRY_SECONDS
            self.log(f"write failed ({type(e).__name__}: {e}); retrying in {RETRY_SECONDS}s")
            return False
        self.wanted, self.said_wait, self.last_regen = False, False, now
        return True


# ---------------------------------------------------------------- where things are

def find_account(game_dir: Path, account: str | None) -> Path:
    root = Path(game_dir) / "_forever_" / "WTF" / "Account"
    found = sorted(p for p in root.glob("*") if (p / "SavedVariables").is_dir()) if root.is_dir() else []
    if account:
        found = [p for p in found if p.name == account]
    if len(found) != 1:
        raise SystemExit(f"next-up-watch: expected one account folder under {root}, found {[p.name for p in found]}; use --account")
    return found[0]


def rank_args(game_dir: Path, account_dir: Path, cache_dir: Path, extra: list) -> list:
    """The tools/next-up arguments, from files that exist; extra goes last so it can override."""
    sv = account_dir / "SavedVariables"
    addons = Path(game_dir) / "_forever_" / "Interface" / "AddOns"
    args = ["--gearsnap", sv / "GearSnap.lua", "--nextup-sv", sv / "NextUp.lua", "--game-dir", game_dir, "--top", "8"]
    optional = [
        ("--zygor-sv", sv / "ZygorGuidesViewerForever.lua"),
        ("--zygor-guides", addons / "ZygorGuidesViewerForever" / "Guides-Forever" / "Leveling" / "ZygorLevelingHordeCLASSIC.lua"),
        ("--prices", addons / "TradeSkillMaster_AppHelper" / "AppData.lua"),
        ("--req-cache", cache_dir / "req-tooltips"),
        ("--items-cache", cache_dir / "items-cache"),
        ("--owned-cache", cache_dir / "owned-cache"),
        ("--item-csv", cache_dir / "Item.csv"),
    ]
    fdj = sorted(account_dir.glob("*/*/SavedVariables/ForeverDungeonJournal.lua"), key=lambda p: p.stat().st_mtime)
    if fdj:
        optional.append(("--fdj", fdj[-1]))
    for flag, path in optional:
        if Path(path).exists():
            args += [flag, path]
    return [str(a) for a in args] + [str(a) for a in extra]


def make_stat(sv: Path):
    def stat():
        try:
            return tuple((st.st_mtime_ns, st.st_size) for st in (os.stat(sv / n) for n in WATCHED))
        except OSError:
            return None  # a file is missing for a moment; look again next poll
    return stat


def make_check(sv: Path):
    """(True, "") when both saves have a character in them; (False, why) for an empty save or an unreadable file."""
    def check():
        try:
            snap = parse.parse_nextup_snapshot(parse.read_lua_file(sv / "NextUp.lua").get("NextUpDB"))
            if parse.snapshot_is_empty(snap):
                return False, "NextUp save has no snapshot yet (NextUpDB.snapshot)"
            gs = parse.parse_gearsnap(parse.read_lua_file(sv / "GearSnap.lua")["GearSnapDB"], snap["player"]["name"])
        except (parse.ParseError, OSError, KeyError, ValueError) as e:
            return False, f"unreadable ({e})"
        if gs is None or parse.gearsnap_is_empty(gs):
            return False, "GearSnap save is empty (logout save)"
        return True, ""
    return check


def make_regen(addon_dir: Path, args: list, log, dry_run: bool = False):
    h = _handoff()

    def regen(now: float) -> None:
        advice = h.collect_advice(args)
        if advice["status"] != "ok":
            log(f"no advice, kept the old file: {advice.get('message')}")
            return
        seq = h.current_seq(addon_dir) + 1
        summary = f"seq={seq} level={advice['level']} rows={len(advice['rows'])} save={advice['from_sv_time']} prices={advice['prices_time']}"
        if dry_run:
            log(f"dry run, nothing written: {summary}")
            return
        h.atomic_write(addon_dir, h.render_data_lua(seq=seq, generated_at=int(now), from_sv_time=advice["from_sv_time"],
                                                     note="watch", advice=advice))
        log(f"wrote {summary}")
    return regen


def make_log(path: Path | None):
    def log(msg: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        print(line, flush=True)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_LIMIT:
            os.replace(path, path.with_suffix(path.suffix + ".old"))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    return log


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-dir", default=str(ROOT), help="World of Warcraft folder (default: the repo)")
    ap.add_argument("--account", help="account folder name under WTF/Account (default: the only one)")
    ap.add_argument("--cache-dir", default=str(Path.home() / ".cache" / "next-up"))
    ap.add_argument("--cooldown", type=float, default=600.0, help="seconds between regenerations (default 600)")
    ap.add_argument("--settle", type=float, default=5.0, help="seconds the files must stay unchanged (default 5)")
    ap.add_argument("--poll", type=float, default=5.0)
    ap.add_argument("--log", help="log file (default <cache-dir>/watch.log)")
    ap.add_argument("--once", action="store_true", help="check once now, ignoring settle and cooldown, then exit")
    ap.add_argument("--dry-run", action="store_true", help="with --once: rank and say what would be written, write nothing")
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    if a.dry_run and not a.once:
        ap.error("--dry-run goes with --once")
    game = Path(a.game_dir)
    account = find_account(game, a.account)
    sv = account / "SavedVariables"
    addon_dir = game / "_forever_" / "Interface" / "AddOns" / "NextUp"
    cache = Path(a.cache_dir)
    log = make_log(Path(a.log) if a.log else cache / "watch.log")
    args = rank_args(game, account, cache, extra)
    regen = make_regen(addon_dir, args, log, a.dry_run)
    check = make_check(sv)
    if a.once:
        ok, why = check()
        if not ok:
            log(f"nothing to do: {why}")
            return 0
        regen(time.time())
        return 0
    data = addon_dir / "NextUpData.lua"
    stat = make_stat(sv)
    first = stat()
    newest = max((m for m, _ in first), default=0) / 1e9 if first else 0
    stale = first is not None and (not data.exists() or data.stat().st_mtime < newest)
    w = Watch(stat=stat, check=check, regen=regen, log=log, cooldown=a.cooldown, settle=a.settle, initial=first, stale=stale)
    log(f"watching {sv} (cooldown {int(a.cooldown)}s, settle {int(a.settle)}s{', saves are newer than the data file' if stale else ''})")
    try:
        while True:
            w.step(time.time())
            time.sleep(a.poll)
    except KeyboardInterrupt:
        log("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
