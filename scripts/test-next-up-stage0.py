#!/usr/bin/env python3
"""NextUp stage 0: file hand-off probe, atomic data-file writer, reload-lag harness, .gitignore.

Synthetic data only. Expected to FAIL before stage 0 exists and PASS after.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDONS = ROOT / "_forever_" / "Interface" / "AddOns"
ADDON = ADDONS / "NextUp"
TOC = ADDON / "NextUp.toc"
LUA = ADDON / "NextUp.lua"
KK_TOC = ADDONS / "KeyKit" / "KeyKit.toc"
HANDOFF = ROOT / "scripts" / "next-up-handoff.py"
AH = ROOT / "tools" / "ah-upgrades"


def fail(msg: str) -> None:
    raise AssertionError(msg)


def interface_line(path: Path) -> str:
    m = re.search(r"^## Interface: .*$", path.read_text(encoding="utf-8"), re.M)
    if not m:
        fail(f"{path} has no Interface line")
    return m.group(0)


def assert_toc() -> None:
    if not TOC.exists():
        fail(f"{TOC} is missing")
    if interface_line(TOC) != interface_line(KK_TOC):
        fail("NextUp Interface line must match KeyKit's")
    toc = TOC.read_text(encoding="utf-8")
    if not re.search(r"^## SavedVariables: NextUpProbeDB(, NextUpDB)?\s*$", toc, re.M):
        fail("NextUp.toc must declare '## SavedVariables: NextUpProbeDB, NextUpDB'")
    if re.search(r"^## (SavedVariablesPerCharacter|Dependencies|RequiredDeps|OptionalDeps):", toc, re.M):
        fail("NextUp.toc must not declare per-character variables or dependencies")
    files = [ln.strip() for ln in toc.splitlines() if ln.strip() and not ln.startswith("##")]
    if files != ["NextUpData.lua", "NextUpSnapshot.lua", "NextUpCore.lua", "NextUp.lua"]:
        fail(f"NextUp.toc must load NextUpData.lua, NextUpSnapshot.lua, NextUpCore.lua, then NextUp.lua, got {files}")


LUA_HARNESS = r"""
local events, handler = {}, nil
local now = 1796857000
local printed = {}
SlashCmdList = {}  -- the client always has these three; the stage 0 data (schema 1) never opens the window
UIParent, UISpecialFrames = {}, {}
function tinsert(t, v) t[#t + 1] = v end
function CreateFrame()
  local f = {}
  function f:RegisterEvent(e) events[#events + 1] = e end
  function f:SetScript(kind, fn) assert(kind == "OnEvent", "only OnEvent is set"); handler = fn end
  return f
end
function time() return now end
function GetTime() return 5000.25 end
function print(...) printed[#printed + 1] = table.concat({ ... }, " ") end

local function boot(data_lua, saved)
  events, handler, printed = {}, nil, {}
  NextUpData, NextUpProbeDB = nil, saved
  if data_lua then (loadstring or load)(data_lua)() end
  dofile(LUA_PATH)
end

boot("NextUpData = { schema = 1, seq = 7, generated_at = 1796856940, from_sv_time = 1796856000 }", nil)
table.sort(events)
local out = {}
out[#out + 1] = "events=" .. table.concat(events, ",")
handler(nil, "ADDON_LOADED", "OtherAddon")
assert(NextUpProbeDB == nil or #(NextUpProbeDB.loads or {}) == 0, "must ignore other addons")
handler(nil, "ADDON_LOADED", "NextUp")
local rec = NextUpProbeDB.loads[1]
out[#out + 1] = string.format("load1 t=%d seq=%s generated_at=%s uptime=%s", rec.t, tostring(rec.seq),
  tostring(rec.generated_at), tostring(rec.uptime))
handler(nil, "PLAYER_ENTERING_WORLD", true, false)
handler(nil, "PLAYER_ENTERING_WORLD", false, false)
out[#out + 1] = "printed=" .. #printed
out[#out + 1] = "line=" .. printed[1]

-- second load: stub (generated_at = 0) appends, keeps the first record
now = now + 90
boot("NextUpData = { schema = 1, seq = 8, generated_at = 1796857080, from_sv_time = 0 }", NextUpProbeDB)
handler(nil, "ADDON_LOADED", "NextUp")
out[#out + 1] = "loads=" .. #NextUpProbeDB.loads .. " second_seq=" .. NextUpProbeDB.loads[2].seq

-- no data file at all (stub never written): must not error, records seq=nil
now = now + 5
boot(nil, NextUpProbeDB)
handler(nil, "ADDON_LOADED", "NextUp")
out[#out + 1] = "nodata_seq=" .. tostring(NextUpProbeDB.loads[3].seq)

-- cap at 50 records
for i = 1, 60 do now = now + 1; boot(nil, NextUpProbeDB); handler(nil, "ADDON_LOADED", "NextUp") end
out[#out + 1] = "capped=" .. #NextUpProbeDB.loads
for _, l in ipairs(out) do io.write(l, "\n") end
"""


def assert_lua_behavior() -> None:
    if not LUA.exists():
        fail(f"{LUA} is missing")
    lua = shutil.which("lua") or shutil.which("lua5.1") or shutil.which("luajit")
    if not lua:
        fail("lua not found; the NextUp probe behavior cannot be checked")
    with tempfile.TemporaryDirectory() as td:
        h = Path(td) / "harness.lua"
        h.write_text(f'LUA_PATH = "{LUA.as_posix()}"\n' + LUA_HARNESS, encoding="utf-8")
        out = subprocess.run([lua, str(h)], capture_output=True, text=True, check=False)
    if out.returncode != 0:
        fail(f"lua harness failed:\n{out.stdout}\n{out.stderr}")
    lines = out.stdout.splitlines()
    want_head = [
        "events=ADDON_LOADED,BAG_UPDATE_DELAYED,PLAYER_ENTERING_WORLD,PLAYER_EQUIPMENT_CHANGED,QUEST_LOG_UPDATE,QUEST_REMOVED,QUEST_TURNED_IN",
        "load1 t=1796857000 seq=7 generated_at=1796856940 uptime=5000.25",
        "printed=1",
    ]
    if lines[:3] != want_head:
        fail("lua harness head differs:\n" + "\n".join(lines))
    if not re.fullmatch(r"line=NextUp: data seq=7 generated_at=1796856940 \(60s old\) loaded_at=1796857000", lines[3]):
        fail(f"printed line differs: {lines[3]!r}")
    if lines[4:] != ["loads=2 second_seq=8", "nodata_seq=nil", "capped=50"]:
        fail("lua harness tail differs:\n" + "\n".join(lines))


def load_handoff():
    if not HANDOFF.exists():
        fail(f"{HANDOFF} is missing")
    return SourceFileLoader("next_up_handoff", str(HANDOFF)).load_module()


def lua_reader():
    return SourceFileLoader("ah_upgrades_tool", str(AH)).load_module().LuaReader


def assert_data_file_and_writer() -> None:
    h = load_handoff()
    LuaReader = lua_reader()
    text = h.render_data_lua(seq=3, generated_at=1796856940, from_sv_time=1796856000, note="probe")
    parsed = LuaReader(text).parse_file()
    want = {"schema": 1, "seq": 3, "generated_at": 1796856940, "from_sv_time": 1796856000, "note": "probe"}
    if parsed != {"NextUpData": want}:
        fail(f"data file parses to {parsed}")
    with tempfile.TemporaryDirectory() as td:
        addon = Path(td) / "Interface" / "AddOns" / "NextUp"
        # stub: created once, never overwrites
        if not h.write_stub(addon, now=1796857000):
            fail("write_stub must report it created the file")
        data = addon / "NextUpData.lua"
        stub = LuaReader(data.read_text(encoding="utf-8")).parse_file()["NextUpData"]
        if stub["seq"] != 0 or stub["generated_at"] != 0 or stub["note"] != "stub":
            fail(f"stub content wrong: {stub}")
        h.atomic_write(addon, h.render_data_lua(seq=5, generated_at=1796857100, from_sv_time=0, note="x"))
        if h.write_stub(addon, now=1796857200):
            fail("write_stub must not overwrite an existing data file")
        if LuaReader(data.read_text(encoding="utf-8")).parse_file()["NextUpData"]["seq"] != 5:
            fail("data file was overwritten by write_stub")
        leftovers = sorted(p.name for p in addon.iterdir())
        if leftovers != ["NextUpData.lua"]:
            fail(f"atomic_write left temp files behind: {leftovers}")
        # temp file is created in the same directory (so os.replace is atomic)
        seen = []
        real_replace = os.replace
        def spy(src, dst):
            seen.append((Path(src).parent, Path(dst)))
            return real_replace(src, dst)
        os.replace = spy
        try:
            h.atomic_write(addon, h.render_data_lua(seq=6, generated_at=1796857300, from_sv_time=0, note="y"))
        finally:
            os.replace = real_replace
        if seen != [(addon, data)]:
            fail(f"atomic_write must os.replace a same-directory temp onto the data file, saw {seen}")
        # size cap
        try:
            h.atomic_write(addon, "NextUpData = {}\n" + "-- pad\n" * 4000)
        except h.HandoffError:
            pass
        else:
            fail("atomic_write must refuse files over 20 KB")
        # safety: only an AddOns/NextUp directory, never WTF, never another addon
        for bad in (Path(td) / "WTF" / "Account" / "AddOns" / "NextUp", Path(td) / "Interface" / "AddOns" / "KeyKit",
                    Path(td) / "NextUp"):
            try:
                h.atomic_write(bad, "NextUpData = {}\n")
            except h.HandoffError:
                pass
            else:
                fail(f"atomic_write must refuse {bad}")
            if bad.exists():
                fail(f"atomic_write created {bad} despite refusing")


def assert_lag_harness() -> None:
    h = load_handoff()
    # fake world: a probe SV file whose mtime the test moves; injected clock and sleep
    with tempfile.TemporaryDirectory() as td:
        addon = Path(td) / "Interface" / "AddOns" / "NextUp"
        sv = Path(td) / "NextUp.lua"
        log = Path(td) / "lag-log.jsonl"
        sv.write_text("NextUpProbeDB = {}\n", encoding="utf-8")
        clock = {"t": 1000.0}
        mt = {"v": 900.0}
        def now() -> float:
            return clock["t"]
        def stat_mtime(_p: Path) -> float:
            return mt["v"]
        def sleep(s: float) -> None:
            clock["t"] += s
            # the "client" saves its SV at t=1002.0 and again at t=1010.0
            if clock["t"] >= 1002.0 and mt["v"] < 1002.0:
                mt["v"] = 1002.0
            if clock["t"] >= 1010.0 and mt["v"] < 1010.0:
                mt["v"] = 1010.0
        n = h.run_measure(addon_dir=addon, probe_sv=sv, log_path=log, timeout=30.0, poll=0.5, max_writes=2,
                          now=now, stat_mtime=stat_mtime, sleep=sleep)
        events = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines()]
        kinds = [e["event"] for e in events]
        if n != 2 or kinds != ["start", "write", "sv_change", "write", "sv_change", "write", "end"]:
            fail(f"measure events differ: n={n} kinds={kinds}")
        writes = [e for e in events if e["event"] == "write"]
        changes = [e for e in events if e["event"] == "sv_change"]
        if [w["seq"] for w in writes] != [1, 2, 3]:
            fail(f"seq values {[w['seq'] for w in writes]}")
        if changes[0]["mtime"] != 1002.0 or changes[1]["mtime"] != 1010.0:
            fail(f"sv mtimes {[c['mtime'] for c in changes]}")
        # the write for each save follows that save within one poll
        if not (0 <= writes[1]["t"] - changes[0]["t"] <= 0.5 + 1e-9):
            fail("a write must follow the SV change it answers within one poll")
        if [w["tag"] for w in writes] != ["armed", "after-save", "after-save"]:
            fail(f"write tags {[w['tag'] for w in writes]}")
        if (addon / "NextUpData.lua").read_text(encoding="utf-8").count("seq = 3") != 1:
            fail("the data file must hold the last seq")
    # timeout without any save: ends cleanly, logs the end
    with tempfile.TemporaryDirectory() as td:
        addon = Path(td) / "Interface" / "AddOns" / "NextUp"
        sv = Path(td) / "NextUp.lua"
        sv.write_text("NextUpProbeDB = {}\n", encoding="utf-8")
        clock = {"t": 0.0}
        n = h.run_measure(addon_dir=addon, probe_sv=sv, log_path=Path(td) / "log.jsonl", timeout=3.0, poll=1.0,
                          max_writes=5, now=lambda: clock["t"], stat_mtime=lambda _p: 1.0,
                          sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
        last = json.loads((Path(td) / "log.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        if n != 0 or last["event"] != "end" or last["reason"] != "timeout":
            fail(f"timeout handling wrong: n={n} last={last}")


def assert_analysis() -> None:
    h = load_handoff()
    # reload A: save at 1002.0, write seq 1 at 1002.4, client loads at 1004 and sees seq 1 -> landed same reload
    # reload B: save at 1010.0, write seq 2 at 1010.4, client loads at 1010 (before the write) and sees seq 1 -> one behind
    log = [
        {"event": "start", "t": 1000.0},
        {"event": "write", "t": 1000.1, "seq": 0},
        {"event": "sv_change", "t": 1002.4, "mtime": 1002.0},
        {"event": "write", "t": 1002.5, "seq": 1},
        {"event": "sv_change", "t": 1010.3, "mtime": 1010.0},
        {"event": "write", "t": 1010.4, "seq": 2},
    ]
    loads = [{"t": 1004, "seq": 1, "generated_at": 1002}, {"t": 1010, "seq": 1, "generated_at": 1002}]
    rows = h.analyze(log, loads)
    if [r["verdict"] for r in rows] != ["same-reload", "one-behind"]:
        fail(f"verdicts {[r['verdict'] for r in rows]}")
    if rows[0]["save_to_write_s"] != 0.5 or rows[0]["write_to_load_s"] != 1.5:
        fail(f"timings {rows[0]}")
    if rows[1]["write_to_load_s"] is not None and rows[1]["write_to_load_s"] >= 0:
        fail(f"second reload loaded before the write: {rows[1]}")
    text = h.render_analysis(rows)
    if "same-reload" not in text or "one-behind" not in text:
        fail("render_analysis must name both verdicts")
    if h.analyze(log, []) != []:
        fail("no probe loads must give no rows")


def assert_gitignore() -> None:
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / ".gitignore").write_text(gi, encoding="utf-8")
        d = repo / "_forever_" / "Interface" / "AddOns" / "NextUp"
        d.mkdir(parents=True)
        for name in ("NextUp.toc", "NextUp.lua", "NextUpData.lua"):
            (d / name).write_text("x\n", encoding="utf-8")
        sv = repo / "_forever_" / "WTF" / "Account" / "ACC" / "SavedVariables"
        sv.mkdir(parents=True)
        (sv / "NextUp.lua").write_text("x\n", encoding="utf-8")
        (sv / "KeyKit.lua").write_text("x\n", encoding="utf-8")
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
        tracked = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, check=True,
                                 env=env).stdout.split()
        want_tracked = {
            ".gitignore",
            "_forever_/Interface/AddOns/NextUp/NextUp.toc",
            "_forever_/Interface/AddOns/NextUp/NextUp.lua",
            "_forever_/WTF/Account/ACC/SavedVariables/KeyKit.lua",
        }
        if set(tracked) != want_tracked:
            fail(f"checkpoint-style `git add -A` would track {sorted(tracked)}, want {sorted(want_tracked)}")
        for ignored in ("_forever_/Interface/AddOns/NextUp/NextUpData.lua",
                        "_forever_/WTF/Account/ACC/SavedVariables/NextUp.lua"):
            r = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", ignored], env=env, check=False)
            if r.returncode != 0:
                fail(f"{ignored} must be git-ignored")


def main() -> None:
    assert_gitignore()
    assert_toc()
    assert_lua_behavior()
    assert_data_file_and_writer()
    assert_lag_harness()
    assert_analysis()
    print("test-next-up-stage0: ok")


if __name__ == "__main__":
    main()
