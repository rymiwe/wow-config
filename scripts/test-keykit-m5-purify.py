#!/usr/bin/env python3
"""KeyKit 1.29: Paladin Mouse 5 is a Purify/Cleanse mouseover macro, not an OPie ring."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
TOC = KEYKIT / "KeyKit.toc"
RINGS = KEYKIT / "Rings.lua"
KK_LUA = KEYKIT / "KeyKit.lua"
GEN = ROOT / "scripts" / "gen-keykit-profiles.py"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"
YAML = ROOT / "profiles" / "source" / "forever-keymaps.yaml"
PROFILES = KEYKIT / "Profiles.lua"

PURIFY_BODY = "/cast [@mouseover,help,nodead][@player] Purify"
CLEANSE_BODY = "/cast [@mouseover,help,nodead][@player] Cleanse"


def fail(msg: str) -> None:
    raise AssertionError(msg)


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 29):
        fail('KeyKit.toc must have "## Version: 1.29" or later')
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-m5-purify.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-m5-purify.py")


def assert_rings() -> None:
    rings = RINGS.read_text(encoding="utf-8")
    if re.search(r'AddDefaultRing\(\s*"PaladinBlessings"', rings):
        fail("Rings.lua must not register PaladinBlessings (removed from BUTTON5 in 1.29)")
    if 'hotkey = "BUTTON5"' in rings:
        fail("Rings.lua must not claim BUTTON5 as an OPie hotkey")
    if re.search(r'KK_RINGS = \{[^}]*"PaladinBlessings"', rings):
        fail("KK_RINGS must not list PaladinBlessings")
    # Unchanged rings still present.
    for name, hk in (
        ("PaladinSelfBuffs", 'hotkey = "BUTTON4"'),
        ("PaladinUnitMenu", "BUTTON4"),
        ("PaladinSelfBuffsCtrl", 'hotkey = "CTRL-SPACE"'),
        ("PaladinUnitMenuCtrl", "CTRL-SPACE"),
    ):
        if f'AddDefaultRing("{name}"' not in rings:
            fail(f"Rings.lua must keep {name}")
        if hk not in rings:
            fail(f"{name} hotkey must still mention {hk}")


def assert_keykit_macro() -> None:
    src = KK_LUA.read_text(encoding="utf-8")
    if PURIFY_BODY not in src:
        fail(f"KeyKit.lua must contain the Purify macro body {PURIFY_BODY!r}")
    if CLEANSE_BODY not in src:
        fail(f"KeyKit.lua must contain the Cleanse macro body {CLEANSE_BODY!r}")
    if "KK_M5Purify" not in src or "KK_M5Cleanse" not in src:
        fail("KeyKit.lua must create KK_M5Purify and KK_M5Cleanse macros")
    if not re.search(r'SetOne\(\s*"BUTTON5"\s*,\s*"macro"', src):
        fail('KeyKit.lua must SetOne("BUTTON5", "macro", ...) for Paladins')
    # Reuse the profile's existing Cleanse-on-a-key upgrade (Holy Optimal C at 42),
    # not a hard-coded parallel level table or a YAML Mouse 5 bind.
    if not re.search(r'b\.value == "Cleanse"|b\.label == "Cleanse"', src):
        fail("Paladin M5 must follow a profile bind whose value/label is Cleanse")
    if re.search(r'UnitLevel\([^)]*\)\s*[>=]+\s*42', src):
        fail("do not invent a parallel level-42 check; reuse the profile Cleanse bind")
    # Bindings only change on Apply/Undo, not on login (ToS: no automation).
    login = re.search(
        r'if event == "PLAYER_LOGIN" then\n(.*?)\n\s*end',
        src,
        re.S,
    )
    if login and re.search(r"BindPaladinM5|KK_M5Purify|BUTTON5", login.group(1)):
        fail("PLAYER_LOGIN must not bind BUTTON5 (Apply/Undo only)")
    tmpl = re.search(r"local BIND_TEMPLATE_DENY = \{([^}]*)\}", src, re.S)
    if not tmpl or "BUTTON5" not in tmpl.group(1):
        fail("BIND_TEMPLATE_DENY must keep BUTTON5")
    # Apply must invoke the Paladin M5 bind (SaveKey so Undo can restore).
    apply = re.search(r"local function Apply\(\)(.*?)\nend\n", src, re.S)
    if not apply or "BindPaladinM5" not in apply.group(1):
        fail("Apply() must call BindPaladinM5 for the Paladin M5 macro")


def assert_preview_and_yaml() -> None:
    gen = GEN.read_text(encoding="utf-8")
    if 'action": "Blessings (OPie)"' in gen or "Blessings (OPie)" in gen:
        fail("gen-keykit-profiles.py must not inject Blessings (OPie) on Mouse 5")
    if "Purify (mouseover)" not in gen or "Cleanse (mouseover)" not in gen:
        fail("look_only_binds must inject Purify (mouseover) / Cleanse (mouseover) on Paladin M5")
    yaml = YAML.read_text(encoding="utf-8")
    # Paladin YAML must still have no Mouse 5 / BUTTON5 key (no YAML change).
    in_paladin = False
    for line in yaml.splitlines():
        if re.match(r"^[a-z].*:", line):
            in_paladin = line.startswith("paladin:")
        if in_paladin and re.search(r'Mouse 5|BUTTON5|MOUSE5', line, re.I):
            fail(f"forever-keymaps.yaml must not gain a Paladin Mouse 5 bind: {line.strip()}")
    profiles = PROFILES.read_text(encoding="utf-8")
    if 'label = "Blessings (OPie)"' in profiles:
        fail('Profiles.lua must not still label Paladin BUTTON5 as "Blessings (OPie)"')
    if 'label = "Purify (mouseover)"' not in profiles:
        fail('Profiles.lua must preview Paladin BUTTON5 as "Purify (mouseover)" on pre-Cleanse steps')
    if 'label = "Cleanse (mouseover)"' not in profiles:
        fail('Profiles.lua must preview Paladin BUTTON5 as "Cleanse (mouseover)" once Cleanse is on a key')
    # Parentheses keep the preview look-only (Apply must not SetBindingSpell).
    for label in ("Purify (mouseover)", "Cleanse (mouseover)"):
        # A kind= spell/macro on the same table as this look-only label would be wrong.
        if re.search(
            r'key = "BUTTON5"[^}]*label = "%s"[^}]*kind =' % re.escape(label),
            profiles,
        ):
            fail(f"Paladin BUTTON5 {label!r} must stay look-only (no kind=); the macro is bound in Apply")


def main() -> int:
    errors = 0
    for step in (assert_toc_and_check, assert_rings, assert_keykit_macro, assert_preview_and_yaml):
        try:
            step()
        except AssertionError as e:
            print(f"FAIL: {e}", file=sys.stderr)
            errors += 1
    if errors:
        print(f"test-keykit-m5-purify: {errors} failure(s)", file=sys.stderr)
        return 1
    print("test-keykit-m5-purify: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
