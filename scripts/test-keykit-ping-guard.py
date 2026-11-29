#!/usr/bin/env python3
"""Fail-first: KeyKit 1.14 ping guard — modifier+M3 must not open the ping wheel.

Asserts PingGuard.lua, KeyKit.toc, keykit-check.sh, and that KeyKit never
saved-binds bare BUTTON3 (BIND_ALWAYS_DENY stays).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
PING = KEYKIT_DIR / "PingGuard.lua"
KEYKIT = KEYKIT_DIR / "KeyKit.lua"
TOC = KEYKIT_DIR / "KeyKit.toc"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

BINDING_FNS = (
    "SetBinding",
    "SetBindingClick",
    "SetBindingSpell",
    "SetBindingItem",
    "SetBindingMacro",
    "SetOverrideBinding",
    "SetOverrideBindingClick",
    "SetOverrideBindingSpell",
    "SetOverrideBindingItem",
    "SetOverrideBindingMacro",
)

FORBIDDEN = (
    "C_Ping",
    "TogglePingListener",
    "SetCVar",
    "pingMode",
    "PingFrame",
    "PingListenerFrame",
    "C_Timer",
    "SaveBindings",
    "ClearOverrideBindings",
    "SetOverrideBinding",
    "hooksecurefunc",
    "HookScript",
    "OnUpdate",
)


def fail(msg: str) -> None:
    raise AssertionError(msg)


def assert_ping_guard() -> None:
    if not PING.is_file():
        fail("PingGuard.lua missing")
    src = PING.read_text(encoding="utf-8")

    if "SecureHandlerStateTemplate" not in src:
        fail("PingGuard.lua missing SecureHandlerStateTemplate")

    rsd = re.search(r"RegisterStateDriver\s*\(", src)
    if not rsd:
        fail("PingGuard.lua missing RegisterStateDriver(")
    # Driver string must include [mod:ctrl], [mod:shift], and end with none.
    driver = re.search(
        r'RegisterStateDriver\s*\([^)]*["\']([^"\']+)["\']\s*\)',
        src,
        re.S,
    )
    if not driver:
        # Multi-arg form: RegisterStateDriver(guard, "mod", "...")
        driver = re.search(
            r'RegisterStateDriver\s*\(\s*\w+\s*,\s*["\'][^"\']+["\']\s*,\s*["\']([^"\']+)["\']\s*\)',
            src,
            re.S,
        )
    if not driver:
        fail("could not parse RegisterStateDriver driver string")
    driver_str = driver.group(1)
    if "[mod:ctrl]" not in driver_str:
        fail('RegisterStateDriver driver missing "[mod:ctrl]"')
    if "[mod:shift]" not in driver_str:
        fail('RegisterStateDriver driver missing "[mod:shift]"')
    if not driver_str.rstrip().endswith("none"):
        fail('RegisterStateDriver driver must end with "none"')

    if 'CreateFrame("Button", "KeyKitPingBlock"' not in src and \
       "CreateFrame('Button', 'KeyKitPingBlock'" not in src:
        # Allow whitespace variants
        if not re.search(
            r'CreateFrame\s*\(\s*["\']Button["\']\s*,\s*["\']KeyKitPingBlock["\']',
            src,
        ):
            fail('PingGuard.lua must create button named "KeyKitPingBlock"')
    if "SecureActionButtonTemplate" not in src:
        fail("KeyKitPingBlock must use SecureActionButtonTemplate")
    if 'RegisterForClicks("AnyDown", "AnyUp")' not in src and \
       "RegisterForClicks('AnyDown', 'AnyUp')" not in src:
        if not re.search(
            r'RegisterForClicks\s*\(\s*["\']AnyDown["\']\s*,\s*["\']AnyUp["\']\s*\)',
            src,
        ):
            fail('must call RegisterForClicks("AnyDown", "AnyUp")')
    if re.search(r'SetAttribute\s*\(\s*["\']type["\']', src):
        fail('PingGuard.lua must never SetAttribute("type" ...)')

    # Every binding call binds exactly BUTTON3.
    for fn in BINDING_FNS:
        for m in re.finditer(rf"\b{fn}\s*\(", src):
            # Find the call args roughly (to closing paren at nesting 1).
            start = m.end()
            depth = 1
            i = start
            while i < len(src) and depth:
                if src[i] == "(":
                    depth += 1
                elif src[i] == ")":
                    depth -= 1
                i += 1
            args = src[start : i - 1]
            keys = re.findall(r'["\']([A-Z0-9\-]+)["\']', args)
            # Key is typically the second string arg for SetBinding*, or after
            # priority bool for SetBindingClick(true, "BUTTON3", ...).
            # Require every quoted key-looking token that looks like a bind key
            # involving BUTTON to be exactly BUTTON3 — and at least one BUTTON3.
            button_keys = [k for k in keys if "BUTTON" in k]
            if not button_keys:
                # Also accept self:SetBindingClick(true, "BUTTON3", ...) pattern
                # where we already extract BUTTON3 above; if no BUTTON at all,
                # that's a failure for a binding call.
                fail(f"{fn}(...) must bind exactly BUTTON3 (no BUTTON key found)")
            for k in button_keys:
                if k != "BUTTON3":
                    fail(f"{fn}(...) must bind exactly BUTTON3, got {k!r}")

    if 'self:SetBindingClick(true, "BUTTON3", "KeyKitPingBlock")' not in src:
        fail(
            'PingGuard.lua must contain '
            'self:SetBindingClick(true, "BUTTON3", "KeyKitPingBlock");'
        )

    # _onstate-mod snippet: ClearBindings in newstate == "none" branch.
    onstate = re.search(
        r'SetAttribute\s*\(\s*["\']_onstate-mod["\']\s*,\s*\[\[(.*?)\]\]\s*\)',
        src,
        re.S,
    )
    if not onstate:
        fail('missing SetAttribute("_onstate-mod", [[...]])')
    snippet = onstate.group(1)
    none_branch = re.search(
        r'if\s+newstate\s*==\s*["\']none["\']\s+then(.*?)(?:else|end)',
        snippet,
        re.S,
    )
    if not none_branch:
        fail('_onstate-mod must branch on newstate == "none"')
    if "self:ClearBindings()" not in none_branch.group(1):
        fail('newstate == "none" branch must call self:ClearBindings()')

    if re.search(r'["\'][A-Z]+-BUTTON3["\']', src):
        fail("PingGuard.lua must not contain quoted modified BUTTON3 chords")

    for word in FORBIDDEN:
        if word in src:
            fail(f"PingGuard.lua must not contain {word!r}")


def assert_across_keykit() -> None:
    for path in sorted(KEYKIT_DIR.glob("*.lua")):
        text = path.read_text(encoding="utf-8")
        if re.search(r'SetBinding\s*\(\s*["\']BUTTON3["\']', text):
            fail(f'{path.name}: must not SetBinding("BUTTON3" / SetBinding(\'BUTTON3\'')
    ping_src = PING.read_text(encoding="utf-8") if PING.is_file() else ""
    if "SaveBindings" in ping_src:
        fail("SaveBindings in PingGuard.lua")
    keykit = KEYKIT.read_text(encoding="utf-8")
    always = re.search(
        r"local BIND_ALWAYS_DENY = \{([^}]*)\}",
        keykit,
        re.S,
    )
    if not always:
        fail("could not find BIND_ALWAYS_DENY in KeyKit.lua")
    if "BUTTON3 = true" not in always.group(1) and \
       '["BUTTON3"] = true' not in always.group(1):
        # Accept either BUTTON3 = true or ["BUTTON3"] = true
        if not re.search(r'\bBUTTON3\b\s*=\s*true', always.group(1)):
            fail("KeyKit.lua BIND_ALWAYS_DENY must contain BUTTON3 = true")


def assert_toc_and_check() -> None:
    toc = TOC.read_text(encoding="utf-8")
    ver = re.search(r"^## Version: (\d+)\.(\d+)\s*$", toc, re.M)
    if not ver or (int(ver.group(1)), int(ver.group(2))) < (1, 14):
        fail('KeyKit.toc must have "## Version: 1.14" or later')
    if "PingGuard.lua" not in toc:
        fail("KeyKit.toc must list PingGuard.lua")
    sh = CHECK_SH.read_text(encoding="utf-8")
    if "scripts/test-keykit-ping-guard.py" not in sh:
        fail("keykit-check.sh must run scripts/test-keykit-ping-guard.py")
    if "PingGuard.lua" not in sh:
        fail("keykit-check.sh must pass PingGuard.lua to luacheck")


def main() -> int:
    assert_ping_guard()
    assert_across_keykit()
    assert_toc_and_check()
    print("test-keykit-ping-guard: ok")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
