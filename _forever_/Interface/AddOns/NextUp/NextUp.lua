-- NextUp stage 0: prove that a data file rewritten outside the game is picked up on /reload.
--
-- NextUpData.lua (listed in the toc, written by scripts/next-up-handoff.py, never tracked by git)
-- sets the global NextUpData = { schema, seq, generated_at, from_sv_time, note }.
-- On ADDON_LOADED this file records one line per load in NextUpProbeDB.loads:
--   { t = time(), uptime = GetTime(), seq = ..., generated_at = ... }   (newest last, at most 50)
-- and prints one chat line after the first PLAYER_ENTERING_WORLD of the session.
-- Advice only: it reads its own data file and writes its own SavedVariables, nothing else.
-- luacheck: globals NextUpProbeDB NextUpData
-- luacheck: read globals CreateFrame time GetTime

local MAX_LOADS = 50
local loaded_t = nil
local printed = false

local function record_load()
  NextUpProbeDB = NextUpProbeDB or {}
  NextUpProbeDB.loads = NextUpProbeDB.loads or {}
  local data = type(NextUpData) == "table" and NextUpData or {}
  loaded_t = time()
  local loads = NextUpProbeDB.loads
  loads[#loads + 1] = {
    t = loaded_t,
    uptime = GetTime(),
    seq = data.seq,
    generated_at = data.generated_at,
  }
  while #loads > MAX_LOADS do
    table.remove(loads, 1)
  end
end

local function say_once()
  if printed then
    return
  end
  printed = true
  local data = type(NextUpData) == "table" and NextUpData or nil
  if not data or not data.generated_at then
    print("NextUp: no data file loaded")
    return
  end
  local age = (loaded_t or time()) - data.generated_at
  print(string.format("NextUp: data seq=%s generated_at=%s (%ds old) loaded_at=%s",
    tostring(data.seq), tostring(data.generated_at), age, tostring(loaded_t)))
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("ADDON_LOADED")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:SetScript("OnEvent", function(_, event, arg1)
  if event == "ADDON_LOADED" then
    if arg1 == "NextUp" then
      record_load()
    end
  elseif event == "PLAYER_ENTERING_WORLD" then
    say_once()
  end
end)
