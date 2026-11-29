#!/usr/bin/env python3
"""Fail-first: KeyKit 1.15 chat dock must not dock the unused chat slots.

KeyKit 1.10-1.14 DockChats() docked every CHAT_FRAMES entry, so the hidden
unused slots ("Chat 6" ... "Chat 10") and Voice showed up as tabs and were
saved docked in chat-cache.txt. This test runs the CouchUI.lua chat section
under a mocked chat API (needs a lua interpreter) and checks the source.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYKIT_DIR = ROOT / "_forever_" / "Interface" / "AddOns" / "KeyKit"
COUCH = KEYKIT_DIR / "CouchUI.lua"
CHECK_SH = ROOT / "scripts" / "keykit-check.sh"

SECTION_START = "local _, ns = ..."
SECTION_END = "---------------------------------------------------------------------------\n-- TSM Task List"

FORBIDDEN = ("FCF_OpenNewWindow", "FCF_ResetChatWindows", "FCF_ResetChatWindow")

# Mocked WoW chat API. Each scenario: 10 windows {name, docked, shown, msgs, chans}.
HARNESS = r"""
local unpack = table.unpack or unpack
local section_path = arg[1]
local f = assert(io.open(section_path, "r"))
local section = f:read("*a")
f:close()

local failures = 0
local function fail(msg)
  failures = failures + 1
  io.stderr:write("FAIL: " .. msg .. "\n")
end

local function run(label, windows, passes)
  local log = { dock = {}, close = {}, forbidden = {}, prints = 0, hidden = {} }
  local env = {
    pcall = pcall, type = type, select = select, ipairs = ipairs, pairs = pairs,
    tostring = tostring, string = string, table = table,
  }
  env._G = env
  env.NUM_CHAT_WINDOWS = #windows
  env.CHAT_FRAMES = {}
  for i, w in ipairs(windows) do
    local frame = { id = i, isDocked = w.docked, shown = w.shown }
    function frame:IsShown() return self.shown end
    function frame:GetID() return self.id end
    function frame:GetName() return "ChatFrame" .. self.id end
    env["ChatFrame" .. i] = frame
    env.CHAT_FRAMES[i] = "ChatFrame" .. i
  end
  env.print = function() log.prints = log.prints + 1 end
  env.FCF_GetChatWindowInfo = function(i) return windows[i].name end
  env.GetChatWindowMessages = function(i) return unpack(windows[i].msgs) end
  env.GetChatWindowChannels = function(i) return unpack(windows[i].chans) end
  env.FCF_DockFrame = function(frame)
    log.dock[#log.dock + 1] = frame.id
    frame.isDocked = true
  end
  env.FCF_Close = function(frame)
    log.close[#log.close + 1] = frame.id
    frame.isDocked = false
    frame.shown = false
  end
  env.FCF_DockUpdate = function() end
  for _, name in ipairs({ "FCF_OpenNewWindow", "FCF_ResetChatWindows", "FCF_ResetChatWindow" }) do
    env[name] = function() log.forbidden[#log.forbidden + 1] = name end
  end
  env.GeneralDockManager = {}
  local function panel(name)
    local p = {}
    function p:SetAlpha(a) if a == 0 then log.hidden[name] = true end end
    function p:EnableMouse() end
    return p
  end
  env.RightChatPanel = panel("RightChatPanel")
  env.RightChatToggleButton = panel("RightChatToggleButton")
  env.RightChatDataPanel = panel("RightChatDataPanel")

  local src = section .. "\nreturn DockChats\n"
  local chunk, err
  if setfenv then
    chunk, err = loadstring(src, "=CouchUI-chat")
    if chunk then setfenv(chunk, env) end
  else
    chunk, err = load(src, "=CouchUI-chat", "t", env)
  end
  if not chunk then
    fail(label .. ": chat section does not load: " .. tostring(err))
    return log
  end
  local dock = chunk(nil, {})
  if type(dock) ~= "function" then
    fail(label .. ": DockChats not defined")
    return log
  end
  for _ = 1, passes do dock() end  -- login runs it at 0.5 s and 2 s
  if #log.forbidden > 0 then
    fail(label .. ": called " .. table.concat(log.forbidden, ", "))
  end
  if not log.hidden.RightChatPanel then fail(label .. ": RightChatPanel not hidden") end
  if env.GeneralDockManager.primary ~= env.ChatFrame1 then
    fail(label .. ": GeneralDockManager.primary is not ChatFrame1")
  end
  return log
end

local function same(a, b)
  if #a ~= #b then return false end
  for i = 1, #a do if a[i] ~= b[i] then return false end end
  return true
end

local function expect(label, what, got, want)
  if not same(got, want) then
    fail(string.format("%s: %s = {%s}, want {%s}", label, what,
      table.concat(got, ","), table.concat(want, ",")))
  end
end

local function W(name, docked, shown, msgs, chans)
  return { name = name, docked = docked, shown = shown, msgs = msgs or {}, chans = chans or {} }
end

-- A: Wesso before KeyKit 1.10 (spare slots and Voice hidden, Loot / Trade undocked).
local clean = {
  W("General", true, true, { "SAY" }), W("Log", true, false, { "COMBAT_XP_GAIN" }),
  W("Voice", false, false), W("Loot / Trade", false, true, { "LOOT" }),
  W("Signal", true, false, { "WHISPER" }), W(""), W(""), W(""), W(""), W(""),
}
local a = run("A clean cache", clean, 2)
expect("A clean cache", "docked", a.dock, { 4 })
expect("A clean cache", "closed", a.close, {})

-- B: Wesso after 1.10-1.14 (Voice and slots 6-10 docked in chat-cache.txt), plus
-- windows that must be left alone: a user-named empty window, a "Chat N" window
-- with messages, and an unnamed window with a channel.
local stale = {
  W("General", true, true, { "SAY" }), W("Log", true, false, { "COMBAT_XP_GAIN" }),
  W("Voice", true, false), W("Loot / Trade", true, false, { "LOOT" }),
  W("Signal", true, false, { "WHISPER" }), W("", true, false), W("Chat 7", true, false),
  W("", true, false, {}, { "Trade - City", 0 }), W("Raid Notes", true, false),
  W("Chat 10", true, false, { "WHISPER" }),
}
local b = run("B stale cache", stale, 2)
expect("B stale cache", "docked", b.dock, {})
expect("B stale cache", "closed", b.close, { 7, 6, 3 })

-- C: no Loot / Trade window: never open one, warn once, dock nothing.
local noloot = {
  W("General", true, true, { "SAY" }), W("Combat Log", true, false, { "COMBAT_XP_GAIN" }),
  W("Voice", false, false), W("Party", false, false, { "PARTY" }), W(""), W(""), W(""),
  W(""), W(""), W(""),
}
local c = run("C no loot window", noloot, 2)
expect("C no loot window", "docked", c.dock, {})
expect("C no loot window", "closed", c.close, {})
if c.prints ~= 1 then fail("C no loot window: printed " .. c.prints .. " times, want 1") end

if failures > 0 then os.exit(1) end
print("behavior ok")
"""


def find_lua() -> str | None:
    for name in ("lua", "lua5.1", "luajit", "lua5.4", "lua5.3"):
        path = shutil.which(name)
        if path:
            return path
    return None


def code_only(text: str) -> str:
    text = re.sub(r"--\[(=*)\[.*?\]\1\]", "", text, flags=re.S)
    return re.sub(r"--[^\n]*", "", text)


def main() -> int:
    errors: list[str] = []
    if not COUCH.is_file():
        print("FAIL: CouchUI.lua missing", file=sys.stderr)
        return 1
    text = COUCH.read_text(encoding="utf-8")
    code = code_only(text)

    if "FCF_DockFrame" not in code:
        errors.append("CouchUI.lua no longer calls FCF_DockFrame (Loot / Trade dock)")
    if "RightChatPanel" not in code:
        errors.append("CouchUI.lua no longer hides RightChatPanel")
    if not re.search(r"pcall\(\s*FCF_Close\b", code):
        errors.append("CouchUI.lua has no pcall(FCF_Close, ...) prune path")
    if not re.search(r"\^[Cc]hat %d\+\$", code):
        errors.append('CouchUI.lua has no "^chat %d+$" spare-slot name check')
    for name in FORBIDDEN:
        if re.search(r"\b" + name + r"\b", code):
            errors.append(f"CouchUI.lua must not call {name}")
    if re.search(r"CHAT_FRAMES", code):
        errors.append("CouchUI.lua still loops CHAT_FRAMES (docks every slot)")

    check_text = CHECK_SH.read_text(encoding="utf-8") if CHECK_SH.is_file() else ""
    if "test-keykit-chat-dock.py" not in check_text:
        errors.append("scripts/keykit-check.sh does not run test-keykit-chat-dock.py")

    if SECTION_START not in text or SECTION_END not in text:
        errors.append("cannot find the chat section in CouchUI.lua")
    else:
        start = text.index(SECTION_START) + len(SECTION_START)
        section = text[start:text.index(SECTION_END)]
        lua = find_lua()
        if not lua:
            errors.append("no lua interpreter on PATH (lua, lua5.1, luajit, lua5.4)")
        else:
            with tempfile.TemporaryDirectory() as tmp:
                sec = Path(tmp) / "section.lua"
                harness = Path(tmp) / "harness.lua"
                sec.write_text(section, encoding="utf-8")
                harness.write_text(HARNESS, encoding="utf-8")
                proc = subprocess.run([lua, str(harness), str(sec)], capture_output=True, text=True)
                if proc.returncode != 0:
                    out = (proc.stderr + proc.stdout).strip()
                    errors.extend(line.removeprefix("FAIL: ") for line in out.splitlines() if line.strip())

    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("test-keykit-chat-dock: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
