#!/usr/bin/env python3
"""NextUp stage 0: write the data file the NextUp addon loads, and measure the reload lag.

WoW only reads an addon file that is already listed in the toc when the client starts, so the file
must exist before the first launch (`stub`) and can then be rewritten freely (`write`); /reload
picks the new content up. Never write into SavedVariables: the game overwrites them on save.

Commands (all manual, bounded, and foreground; nothing here registers a task or stays running):
  stub     create NextUpData.lua with seq 0 if it does not exist yet
  write    atomically rewrite NextUpData.lua with the next seq
  measure  poll the probe SavedVariables file for up to --timeout seconds; whenever the game saves
           it (a /reload or logout), rewrite the data file at once and log both times
  analyze  join a measure log with the probe SavedVariables (NextUpProbeDB.loads) and say, per
           reload, whether the rewrite landed in the same reload or one reload later

This script only reads the probe SavedVariables file and writes <AddOns>/NextUp/NextUpData.lua. It
refuses any other destination, anything under WTF, and any file over 20 KB.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from importlib.machinery import SourceFileLoader
from pathlib import Path

MAX_BYTES = 20 * 1024
DATA_NAME = "NextUpData.lua"
HERE = Path(__file__).resolve().parent


class HandoffError(Exception):
    pass


def render_data_lua(*, seq: int, generated_at: int, from_sv_time: int, note: str) -> str:
    safe = note.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return (
        "-- NextUpData.lua: written by scripts/next-up-handoff.py. Generated, never edited by hand, never committed.\n"
        "NextUpData = {\n"
        "  schema = 1,\n"
        f"  seq = {int(seq)},\n"
        f"  generated_at = {int(generated_at)},\n"
        f"  from_sv_time = {int(from_sv_time)},\n"
        f'  note = "{safe}",\n'
        "}\n"
    )


def check_addon_dir(addon_dir: Path) -> Path:
    addon_dir = Path(addon_dir)
    parts = [p.lower() for p in addon_dir.parts]
    if "wtf" in parts:
        raise HandoffError(f"{addon_dir}: never write under WTF")
    if addon_dir.name != "NextUp" or addon_dir.parent.name != "AddOns":
        raise HandoffError(f"{addon_dir}: only an AddOns/NextUp directory may be written")
    return addon_dir


def atomic_write(addon_dir: Path, text: str) -> Path:
    addon_dir = check_addon_dir(addon_dir)
    data = text.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise HandoffError(f"data file would be {len(data)} bytes, over the {MAX_BYTES} byte limit")
    addon_dir.mkdir(parents=True, exist_ok=True)
    target = addon_dir / DATA_NAME
    fd, tmp = tempfile.mkstemp(prefix=".NextUpData.", suffix=".tmp", dir=str(addon_dir))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return target


def write_stub(addon_dir: Path, now: int | None = None) -> bool:
    addon_dir = check_addon_dir(addon_dir)
    if (addon_dir / DATA_NAME).exists():
        return False
    atomic_write(addon_dir, render_data_lua(seq=0, generated_at=0, from_sv_time=0, note="stub"))
    return True


def _lua_reader():
    return SourceFileLoader("ah_upgrades_tool", str(HERE.parent / "tools" / "ah-upgrades")).load_module().LuaReader


def current_seq(addon_dir: Path) -> int:
    path = Path(addon_dir) / DATA_NAME
    if not path.exists():
        return -1
    data = _lua_reader()(path.read_text(encoding="utf-8")).parse_file().get("NextUpData") or {}
    return int(data.get("seq", -1))


def _log(fh, **event) -> None:
    fh.write(json.dumps(event, sort_keys=True) + "\n")
    fh.flush()


def run_measure(*, addon_dir: Path, probe_sv: Path, log_path: Path, timeout: float, poll: float, max_writes: int,
                now=time.time, stat_mtime=lambda p: os.stat(p).st_mtime, sleep=time.sleep) -> int:
    """Rewrite the data file each time the probe SavedVariables file changes. Returns the write count."""
    addon_dir = check_addon_dir(addon_dir)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    writes = 0
    with open(log_path, "a", encoding="utf-8") as fh:
        t0 = now()
        seq = max(current_seq(addon_dir), 0)
        last = stat_mtime(probe_sv)
        _log(fh, event="start", t=t0, probe_mtime=last, timeout=timeout, poll=poll)

        def write_next(tag: str) -> None:
            nonlocal seq, writes
            seq += 1
            t = now()
            atomic_write(addon_dir, render_data_lua(seq=seq, generated_at=int(t), from_sv_time=int(last), note=tag))
            writes += 1
            _log(fh, event="write", t=t, seq=seq, tag=tag)

        write_next("armed")
        writes = 0  # the arming write is not an answer to a save
        reason = "timeout"
        while now() - t0 < timeout:
            sleep(poll)
            try:
                m = stat_mtime(probe_sv)
            except OSError:
                continue
            if m != last:
                last = m
                _log(fh, event="sv_change", t=now(), mtime=m)
                write_next("after-save")
                if writes >= max_writes:
                    reason = "max-writes"
                    break
        _log(fh, event="end", t=now(), reason=reason, writes=writes)
    return writes


def analyze(log: list[dict], loads: list[dict]) -> list[dict]:
    """One row per probe load: which seq it saw and whether the rewrite after the previous save made it."""
    changes = sorted((e for e in log if e["event"] == "sv_change"), key=lambda e: e["mtime"])
    writes = sorted((e for e in log if e["event"] == "write"), key=lambda e: e["t"])
    rows = []
    for load in sorted(loads, key=lambda r: r["t"]):
        saves = [c for c in changes if c["mtime"] <= load["t"] + 1]
        if not saves:
            continue
        save = saves[-1]
        answer = next((w for w in writes if w["t"] >= save["t"] and w.get("tag") != "armed"), None)
        if answer is None:
            answer = next((w for w in writes if w["t"] >= save["t"]), None)
        if answer is None:
            continue
        verdict = "same-reload" if load.get("seq") is not None and load["seq"] >= answer["seq"] else "one-behind"
        rows.append({
            "load_t": load["t"], "load_seq": load.get("seq"), "save_mtime": save["mtime"],
            "answer_seq": answer["seq"], "save_to_write_s": round(answer["t"] - save["mtime"], 3),
            "write_to_load_s": round(load["t"] - answer["t"], 3), "verdict": verdict,
        })
    return rows


def render_analysis(rows: list[dict]) -> str:
    if not rows:
        return "no reloads to analyze: the probe SavedVariables holds no load after a logged save\n"
    out = ["load_t        loaded_seq  save_mtime    answer_seq  save->write(s)  write->load(s)  verdict"]
    for r in rows:
        out.append(f"{r['load_t']:<13} {str(r['load_seq']):<11} {r['save_mtime']:<13} {r['answer_seq']:<11} "
                   f"{r['save_to_write_s']:<15} {r['write_to_load_s']:<15} {r['verdict']}")
    return "\n".join(out) + "\n"


def _probe_loads(probe_sv: Path) -> list[dict]:
    db = _lua_reader()(Path(probe_sv).read_text(encoding="utf-8", errors="replace")).parse_file().get("NextUpProbeDB") or {}
    loads = db.get("loads") or {}
    return [loads[k] for k in sorted(loads)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("stub", "write", "measure"):
        p = sub.add_parser(name)
        p.add_argument("--addon-dir", required=True, help="<...>/Interface/AddOns/NextUp")
    sub.choices["write"].add_argument("--note", default="manual")
    m = sub.choices["measure"]
    m.add_argument("--probe-sv", required=True, help="WTF/Account/<ACCOUNT>/SavedVariables/NextUpProbe.lua (read only)")
    m.add_argument("--log", required=True, help="JSON lines log, outside the repo and outside WTF")
    m.add_argument("--timeout", type=float, default=300.0)
    m.add_argument("--poll", type=float, default=0.25)
    m.add_argument("--max-writes", type=int, default=2)
    a_ = sub.add_parser("analyze")
    a_.add_argument("--log", required=True)
    a_.add_argument("--probe-sv", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "stub":
            created = write_stub(Path(a.addon_dir))
            print("created stub" if created else "data file already exists; left alone")
        elif a.cmd == "write":
            seq = current_seq(Path(a.addon_dir)) + 1
            now = int(time.time())
            atomic_write(Path(a.addon_dir), render_data_lua(seq=seq, generated_at=now, from_sv_time=0, note=a.note))
            print(f"wrote seq={seq} generated_at={now}")
        elif a.cmd == "measure":
            n = run_measure(addon_dir=Path(a.addon_dir), probe_sv=Path(a.probe_sv), log_path=Path(a.log),
                            timeout=a.timeout, poll=a.poll, max_writes=a.max_writes)
            print(f"measure done: {n} write(s) after saves; log {a.log}")
        else:
            log = [json.loads(ln) for ln in Path(a.log).read_text(encoding="utf-8").splitlines() if ln.strip()]
            sys.stdout.write(render_analysis(analyze(log, _probe_loads(Path(a.probe_sv)))))
    except (HandoffError, OSError) as e:
        print(f"next-up-handoff: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
