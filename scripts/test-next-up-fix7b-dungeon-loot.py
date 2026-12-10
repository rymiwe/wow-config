#!/usr/bin/env python3
"""NextUp fix 7b: tools/owned-tooltip-cache --dungeon-loot fills the required-level cache (no network in this test).

Added with the fix commit (the fail-first test is test-next-up-fix7b-req-default.py).
Fixture: scripts/fixtures/next-up/fix7b/world/forever-data (one dungeon, one loot item, 8144).
Checks:
  (f1) --dry-run lists the missing file and writes nothing;
  (f2) a fetch writes <id>.json into --out; a second run finds it and fetches nothing;
  (f3) a failed fetch is reported, writes no file, and the exit code is 1;
  (f4) with no --out the folder is the one next-up reads by default (NEXTUP_REQ_CACHE, else ~/.cache/next-up/req-tooltips).
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOREVER = ROOT / "scripts" / "fixtures" / "next-up" / "fix7b" / "world" / "forever-data"
TOOL = ROOT / "tools" / "owned-tooltip-cache"
sys.path.insert(0, str(ROOT / "tools"))


def fail(msg: str) -> None:
    raise AssertionError(msg)


def main() -> None:
    mod = SourceFileLoader("owned_tooltip_cache", str(TOOL)).load_module()
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "req"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.fetch_dungeon_loot(FOREVER, out, True)
        print("(f1)", buf.getvalue().strip().replace("\n", " | "))
        if rc != 0 or "would fetch 8144.json" not in buf.getvalue() or out.exists():
            fail("(f1) --dry-run should list 8144.json and write nothing")
        calls = []

        def ok(iid, bonus):
            calls.append(iid)
            return b'{"tooltip": "Requires Level <!--rlvl-->45"}'

        with contextlib.redirect_stdout(io.StringIO()):
            rc = mod.fetch_dungeon_loot(FOREVER, out, False, fetcher=ok)
            rc2 = mod.fetch_dungeon_loot(FOREVER, out, False, fetcher=ok)
        print("(f2) fetched:", calls, "files:", sorted(p.name for p in out.glob("*.json")))
        if rc != 0 or rc2 != 0 or calls != [8144] or not (out / "8144.json").exists():
            fail("(f2) expected one fetch of 8144 and nothing the second time")
        bad_out = Path(td) / "bad"

        def boom(iid, bonus):
            raise OSError("HTTP 404")

        with contextlib.redirect_stdout(io.StringIO()):
            rc3 = mod.fetch_dungeon_loot(FOREVER, bad_out, False, fetcher=boom)
        print("(f3) rc:", rc3)
        if rc3 != 1 or list(bad_out.glob("*.json")):
            fail("(f3) a failed fetch should exit 1 and write no file")
        env = {k: v for k, v in os.environ.items() if k != "NEXTUP_REQ_CACHE"}
        env["HOME"] = env["USERPROFILE"] = td
        r = subprocess.run([sys.executable, str(TOOL), "--dungeon-loot", "--dry-run", "--forever-data", str(FOREVER)],
                           capture_output=True, text=True, env=env, check=False)
        print("(f4)", r.stdout.strip().replace("\n", " | "))
        want = str(Path(td) / ".cache" / "next-up" / "req-tooltips")
        if r.returncode != 0 or want not in r.stdout:
            fail(f"(f4) expected the default folder {want} in the output, got rc={r.returncode}: {r.stdout} {r.stderr}")
    print("test-next-up-fix7b-dungeon-loot: ok")


if __name__ == "__main__":
    main()
