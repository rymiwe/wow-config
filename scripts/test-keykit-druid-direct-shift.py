#!/usr/bin/env python3
"""KeyKit 1.33 box test: Druid Shift-` / 3 / C / V / B resolve to the spell.

On 1.32 those keys fire the plain button (Shift-` / Shift-3 / Shift-C /
Shift-V) or open bags (Shift-B). After Apply of a forms profile they must
be SetBindingSpell (or equivalent). Fail-first on current code.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Reuse the Optimal opt-in harness, which includes the direct-shift box test.
import importlib.util

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "test_keykit_optimal_opt_in", ROOT / "test-keykit-optimal-opt-in.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def main() -> int:
    errors = 0
    for step, name in (
        (mod.assert_lua_source, "lua source (Forms/Apply path)"),
        (mod.assert_direct_shift_and_forms_harness, "direct-shift / forms harness"),
    ):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-druid-direct-shift: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-druid-direct-shift: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
