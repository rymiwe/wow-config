#!/usr/bin/env python3
"""NextUp stage 0: write the data file the NextUp addon loads, and measure the reload lag.

WoW only reads an addon file that is already listed in the toc when the client starts, so the file
must exist before the first launch (`stub`) and can then be rewritten freely (`write`); /reload
picks the new content up. Never write into SavedVariables: the game overwrites them on save.

Commands (all manual, bounded, and foreground; nothing here registers a task or stays running):
  stub     create NextUpData.lua with seq 0 if it does not exist yet
  write    atomically rewrite NextUpData.lua with the next seq. With `-- <next-up arguments>` it runs the ranker once
           (tools/next-up, in this process) and writes the ranked rows too (schema 2), so a /reload shows the advice;
           a refused run (for example an empty save with nothing to fall back to) writes the reason and no rows
  measure  poll the probe SavedVariables file for up to --timeout seconds; whenever the game saves
           it (a /reload or logout), rewrite the data file at once and log both times
  analyze  join a measure log with the probe SavedVariables (NextUpProbeDB.loads) and say, per
           reload, whether the rewrite landed in the same reload or one reload later

This script only reads the probe SavedVariables file and writes <AddOns>/NextUp/NextUpData.lua. It
refuses any other destination, anything under WTF, and any file over 20 KB.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from importlib.machinery import SourceFileLoader
from pathlib import Path

MAX_BYTES = 20 * 1024
MAX_ROWS = 8
MAX_NOTES = 5
MAX_TEXT = 320  # characters per text field in the data file
DATA_NAME = "NextUpData.lua"
HERE = Path(__file__).resolve().parent


class HandoffError(Exception):
    pass


def _lua_str(text) -> str:
    out = []
    for ch in str(text):
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch in "\n\r\t":
            out.append(" ")
        elif ord(ch) < 32:
            continue
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _clip(text, limit: int = MAX_TEXT) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def _clip_deep(v):
    """Strings in the interactive fields are clipped like the text fields; numbers and lists pass through."""
    if isinstance(v, str):
        return _clip(v)
    if isinstance(v, dict):
        return {k: _clip_deep(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clip_deep(x) for x in v]
    return v


def _ui_fields(ui: dict) -> dict:
    """fix 8: key, act (what the click does), done (what hides the row), lines (one clickable line per entry), extra."""
    return {k: _clip_deep(ui[k]) for k in ("key", "act", "done", "lines", "extra") if ui.get(k)}


def advice_fields(res: dict) -> dict:
    """What the panel needs from `tools/next-up --out json`: the ranked rows, the notes and the save and price times."""
    fresh = res.get("freshness") or {}
    rows = []
    for r in (res.get("rows") or [])[:MAX_ROWS]:
        row = {"rank": int(r["rank"]), "cls": str(r["cls"]), "title": _clip(r["title"]), "where": _clip(r.get("where") or ""),
               "why": _clip(r.get("why") or "")}
        if r.get("notice"):
            row["notice"] = _clip(r["notice"])
        row.update(_ui_fields(r.get("ui") or {}))
        rows.append(row)
    return {
        "status": "ok", "character": str(res.get("character") or ""), "level": int(res.get("level") or 0),
        "from_sv_time": int((fresh.get("snapshot") or {}).get("time") or 0),
        "prices_time": int((fresh.get("prices") or {}).get("time") or 0),
        "rows": rows, "notes": [_clip(n) for n in (res.get("notes") or [])[:MAX_NOTES]],
        "empty_message": _clip(res.get("empty_message") or "") if not rows else "",
    }


def refused_fields(message: str) -> dict:
    return {"status": "refused", "message": _clip(message, 600), "rows": [], "notes": []}


def collect_advice(rank_args: list) -> dict:
    """Run tools/next-up once, in this process, and return advice_fields or refused_fields."""
    cli = SourceFileLoader("next_up_cli", str(HERE.parent / "tools" / "next-up")).load_module()
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main([str(a) for a in rank_args] + ["--out", "json"])
    if rc != 0:
        msg = err.getvalue().strip() or f"next-up exited {rc}"
        return refused_fields(msg[len("next-up: "):] if msg.startswith("next-up: ") else msg)
    return advice_fields(json.loads(out.getvalue()))


def _lua_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(int(v)) if isinstance(v, int) or float(v).is_integer() else repr(float(v))
    if isinstance(v, dict):
        return "{ " + ", ".join(f"[{_lua_str(k)}] = {_lua_value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(_lua_value(x) for x in v) + " }"
    return _lua_str(v)


def _lua_rows(rows: list) -> list:
    lines = ["  rows = {"]
    for r in rows:
        keys = [k for k in ("rank", "cls", "title", "where", "why", "notice", "key", "act", "done", "lines", "extra") if k in r]
        body = ", ".join(f"{k} = " + (str(int(r[k])) if k == "rank" else _lua_value(r[k])) for k in keys)
        lines.append("    { " + body + " },")
    lines.append("  },")
    return lines


def render_data_lua(*, seq: int, generated_at: int, from_sv_time: int, note: str, advice: dict | None = None) -> str:
    safe = note.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    head = (
        "-- NextUpData.lua: written by scripts/next-up-handoff.py. Generated, never edited by hand, never committed.\n"
        "NextUpData = {\n"
        f"  schema = {1 if advice is None else 3},\n"
        f"  seq = {int(seq)},\n"
        f"  generated_at = {int(generated_at)},\n"
        f"  from_sv_time = {int(from_sv_time)},\n"
        f'  note = "{safe}",\n'
    )
    if advice is None:
        return head + "}\n"
    lines = [f"  status = {_lua_str(advice['status'])},"]
    for k in ("character", "message", "empty_message"):
        if advice.get(k):
            lines.append(f"  {k} = {_lua_str(advice[k])},")
    for k in ("level", "prices_time"):
        if advice.get(k):
            lines.append(f"  {k} = {int(advice[k])},")
    lines += _lua_rows(advice.get("rows") or [])
    lines.append("  notes = {" + ", ".join(_lua_str(n) for n in advice.get("notes") or []) + "},")
    return head + "\n".join(lines) + "\n}\n"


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
    m.add_argument("--probe-sv", required=True, help="WTF/Account/<ACCOUNT>/SavedVariables/NextUp.lua (read only)")
    m.add_argument("--log", required=True, help="JSON lines log, outside the repo and outside WTF")
    m.add_argument("--timeout", type=float, default=300.0)
    m.add_argument("--poll", type=float, default=0.25)
    m.add_argument("--max-writes", type=int, default=2)
    a_ = sub.add_parser("analyze")
    a_.add_argument("--log", required=True)
    a_.add_argument("--probe-sv", required=True)
    argv = list(sys.argv[1:] if argv is None else argv)
    rank_args = None
    if "--" in argv:
        i = argv.index("--")
        argv, rank_args = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    if rank_args is not None and a.cmd != "write":
        ap.error("-- <next-up arguments> only goes with write")
    try:
        if a.cmd == "stub":
            created = write_stub(Path(a.addon_dir))
            print("created stub" if created else "data file already exists; left alone")
        elif a.cmd == "write":
            seq = current_seq(Path(a.addon_dir)) + 1
            now = int(time.time())
            advice = collect_advice(rank_args) if rank_args else None
            atomic_write(Path(a.addon_dir), render_data_lua(
                seq=seq, generated_at=now, from_sv_time=(advice or {}).get("from_sv_time", 0), note=a.note, advice=advice))
            print(f"wrote seq={seq} generated_at={now}" + (
                "" if advice is None else f" status={advice['status']} rows={len(advice['rows'])}"
                + (f" ({advice['message']})" if advice["status"] == "refused" else "")))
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
