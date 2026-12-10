-- NextUp: shows the advice that scripts/next-up-handoff.py wrote, and proves that a data file rewritten outside the
-- game is picked up on /reload.
--
-- NextUpData.lua (listed in the toc, written by scripts/next-up-handoff.py, never tracked by git)
-- sets the global NextUpData = { schema, seq, generated_at, from_sv_time, note }; schema 2 adds status ("ok" or
-- "refused"), message, character, level, rows = { { rank, cls, title, where, why, notice } }, notes.
-- With schema 2 a plain text window lists the rows after the first PLAYER_ENTERING_WORLD of a session; /nextup
-- shows or hides it and Escape closes it. The window only displays text: advice, never an action.
-- On ADDON_LOADED this file records one line per load in NextUpProbeDB.loads:
--   { t = time(), uptime = GetTime(), seq = ..., generated_at = ... }   (newest last, at most 50)
-- and prints one chat line after the first PLAYER_ENTERING_WORLD of the session.
-- Advice only: it reads its own data file and writes its own SavedVariables, nothing else.
-- luacheck: globals NextUpProbeDB NextUpData SlashCmdList SLASH_NEXTUP1
-- luacheck: read globals CreateFrame time GetTime UIParent UISpecialFrames tinsert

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

local panel, panel_text = nil, nil

local function esc(text)
  return (tostring(text or ""):gsub("|", "||"))
end

local function panel_lines(data, now)
  local out = {}
  local who = "you"
  if data.character and data.character ~= "" then
    who = data.character .. (data.level and (" (L" .. data.level .. ")") or "")
  end
  local head = who == "you" and "Next up" or ("Next up for " .. who)
  if data.from_sv_time and data.from_sv_time > 0 then
    head = head .. "  -  from the save " .. math.max(0, math.floor((now - data.from_sv_time) / 60)) .. " min ago"
  end
  out[#out + 1] = esc(head)
  if data.status == "refused" then
    out[#out + 1] = ""
    out[#out + 1] = "No advice: " .. esc(data.message)
    return out
  end
  local rows = type(data.rows) == "table" and data.rows or {}
  if #rows == 0 then
    out[#out + 1] = ""
    out[#out + 1] = esc(data.empty_message or "Nothing to show.")
  end
  for _, r in ipairs(rows) do
    out[#out + 1] = ""
    out[#out + 1] = esc(string.format("%s  [%s] %s", tostring(r.rank), tostring(r.cls), tostring(r.title)))
    out[#out + 1] = "    where: " .. esc(r.where)
    out[#out + 1] = "    why: " .. esc(r.why)
    if r.notice then
      out[#out + 1] = "    note: " .. esc(r.notice)
    end
  end
  if type(data.notes) == "table" and #data.notes > 0 then
    out[#out + 1] = ""
    for _, n in ipairs(data.notes) do
      out[#out + 1] = "Note: " .. esc(n)
    end
  end
  return out
end

local function build_panel()
  panel = CreateFrame("Frame", "NextUpPanel", UIParent)
  panel:SetSize(560, 200)
  panel:SetPoint("CENTER", UIParent, "CENTER", 0, 120)
  panel:SetFrameStrata("DIALOG")
  panel:SetMovable(true)
  panel:EnableMouse(true)
  panel:RegisterForDrag("LeftButton")
  panel:SetScript("OnDragStart", panel.StartMoving)
  panel:SetScript("OnDragStop", panel.StopMovingOrSizing)
  local bg = panel:CreateTexture(nil, "BACKGROUND")
  bg:SetAllPoints()
  bg:SetColorTexture(0, 0, 0, 0.8)
  panel_text = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  panel_text:SetPoint("TOPLEFT", panel, "TOPLEFT", 12, -12)
  panel_text:SetWidth(536)
  panel_text:SetJustifyH("LEFT")
  panel_text:SetJustifyV("TOP")
  tinsert(UISpecialFrames, "NextUpPanel")
end

local function show_panel()
  local data = type(NextUpData) == "table" and NextUpData or nil
  if not data or (data.schema or 1) < 2 then
    return false
  end
  if not panel then
    build_panel()
  end
  panel_text:SetText(table.concat(panel_lines(data, loaded_t or time()), "\n"))
  panel:SetSize(560, panel_text:GetStringHeight() + 24)
  panel:Show()
  return true
end

SLASH_NEXTUP1 = "/nextup"
SlashCmdList["NEXTUP"] = function()
  if panel and panel:IsShown() then
    panel:Hide()
  elseif not show_panel() then
    print("NextUp: no advice in the data file; run scripts/next-up-handoff.py write, then /reload")
  end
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
    local first = not printed
    say_once()
    if first then
      show_panel()
    end
  end
end)
