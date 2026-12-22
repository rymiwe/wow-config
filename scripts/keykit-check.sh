#!/usr/bin/env bash
# KeyKit pre-commit checks: profile generator --check + luacheck.
# --check exits 0 while the 8 pending-ryan vanishings are only listed (not blocking).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PATH="${HOME}/.local/bin:${HOME}/.luarocks/bin:/home/linuxbrew/.linuxbrew/opt/lua@5.4/bin:/home/linuxbrew/.linuxbrew/bin:${PATH:-/usr/bin:/bin}"

echo "==> python3 scripts/gen-keykit-profiles.py --check"
python3 scripts/gen-keykit-profiles.py --check

echo "==> python3 scripts/test-keykit-mouse-deny.py"
python3 scripts/test-keykit-mouse-deny.py

echo "==> python3 scripts/test-keykit-ping-guard.py"
python3 scripts/test-keykit-ping-guard.py

echo "==> python3 scripts/test-keykit-m4-context-ring.py"
python3 scripts/test-keykit-m4-context-ring.py

echo "==> python3 scripts/test-keykit-m5-purify.py"
python3 scripts/test-keykit-m5-purify.py

echo "==> python3 scripts/test-keykit-bar-declutter.py"
python3 scripts/test-keykit-bar-declutter.py

echo "==> python3 scripts/test-keykit-bar-gutters.py"
python3 scripts/test-keykit-bar-gutters.py

echo "==> python3 scripts/test-keykit-shift-plain-alt-row.py"
python3 scripts/test-keykit-shift-plain-alt-row.py

echo "==> python3 scripts/test-keykit-junk-drawer-seals.py"
python3 scripts/test-keykit-junk-drawer-seals.py

echo "==> python3 scripts/test-keykit-autoscale.py"
python3 scripts/test-keykit-autoscale.py
echo "==> python3 scripts/test-keykit-cdm-sticky.py"
python3 scripts/test-keykit-cdm-sticky.py

echo "==> python3 scripts/test-keykit-chat-dock.py"
python3 scripts/test-keykit-chat-dock.py

echo "==> python3 scripts/check-keykit-anchors.py"
python3 scripts/check-keykit-anchors.py

echo "==> python3 scripts/test-keykit-optimal-opt-in.py"
python3 scripts/test-keykit-optimal-opt-in.py

echo "==> python3 scripts/test-keykit-druid-direct-shift.py"
python3 scripts/test-keykit-druid-direct-shift.py
echo "==> python3 scripts/test-keykit-druid-forms-ring.py"
python3 scripts/test-keykit-druid-forms-ring.py
echo "==> python3 scripts/test-keykit-druid-form-page-pads.py"
python3 scripts/test-keykit-druid-form-page-pads.py
echo "==> python3 scripts/test-keykit-mount-slot.py"
python3 scripts/test-keykit-mount-slot.py
echo "==> python3 scripts/test-keykit-ret-optimal.py"
python3 scripts/test-keykit-ret-optimal.py
echo "==> python3 scripts/test-keykit-druid-optimal-poison.py"
python3 scripts/test-keykit-druid-optimal-poison.py
echo "==> python3 scripts/test-keykit-auto-apply.py"
python3 scripts/test-keykit-auto-apply.py

for t in test-next-up-deny test-next-up-stage0 test-next-up-parse test-next-up-rank test-next-up-ah-floor test-next-up-baseline test-next-up-fix2-suffix test-next-up-fix2-waist test-next-up-fix2-rings test-next-up-fix3-pawn test-next-up-fix3-baseline test-next-up-fix4-owned test-next-up-fix4-pawn-default test-next-up-fix5-symlink test-next-up-fix5-empty-save test-next-up-fix5-healing test-next-up-fix5-panel test-next-up-fix6-spec-picks test-next-up-fix6-dungeons test-next-up-fix7-dungeon-levels test-next-up-fix7b-req-default test-next-up-fix7b-dungeon-loot test-next-up-fix8-rows test-next-up-fix8-lua test-next-up-watch test-next-up-bags test-next-up-snapshot; do
  echo "==> python3 scripts/$t.py"
  python3 "scripts/$t.py"
done

if ! command -v luacheck >/dev/null 2>&1; then
  echo "ERROR: luacheck not found on PATH. Install user-level, e.g.:" >&2
  echo "  luarocks --lua-dir=\$(brew --prefix lua@5.4) --lua-version=5.4 --local install luacheck" >&2
  exit 1
fi

echo "==> luacheck KeyKit Lua"
luacheck \
  _forever_/Interface/AddOns/KeyKit/KeyKit.lua \
  _forever_/Interface/AddOns/KeyKit/Core.lua \
  _forever_/Interface/AddOns/KeyKit/Profiles.lua \
  _forever_/Interface/AddOns/KeyKit/Forms.lua \
  _forever_/Interface/AddOns/KeyKit/Macros.lua \
  _forever_/Interface/AddOns/KeyKit/Rings.lua \
  _forever_/Interface/AddOns/KeyKit/CouchUI.lua \
  _forever_/Interface/AddOns/KeyKit/PingGuard.lua \
  _forever_/Interface/AddOns/KeyKit/Scale.lua

echo "==> luacheck NextUp Lua"
luacheck _forever_/Interface/AddOns/NextUp/NextUp.lua \
  _forever_/Interface/AddOns/NextUp/NextUpCore.lua \
  _forever_/Interface/AddOns/NextUp/NextUpSnapshot.lua \
  scripts/fixtures/next-up/snapshot/harness.lua

echo "==> luacheck ConfigSync Lua"
luacheck _forever_/Interface/AddOns/ConfigSync/ConfigSync.lua \
  _forever_/Interface/AddOns/ConfigSync/Patches.lua \
  scripts/test-config-sync.lua

echo "==> lua scripts/test-config-sync.lua"
lua scripts/test-config-sync.lua

echo "keykit-check: ok"
