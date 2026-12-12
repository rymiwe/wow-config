-- NextUp: shows the advice that scripts/next-up-handoff.py wrote, and proves that a data file rewritten outside the
-- game is picked up on /reload.
--
-- NextUpData.lua (listed in the toc, written by scripts/next-up-handoff.py, never tracked by git)
-- sets the global NextUpData = { schema, seq, generated_at, from_sv_time, note }; schema 2 adds status ("ok" or
-- "refused"), message, character, level, rows = { { rank, cls, title, where, why, notice } }, notes; schema 3
-- adds to each row key, act (what a click does), done (when the row is finished), lines (one clickable line each)
-- and extra (see NextUpCore.lua).
-- With schema 2 or 3 a window lists the rows after the first PLAYER_ENTERING_WORLD of a session; /nextup
-- shows or hides it and Escape closes it. Each row that has an action says in small text what one plain left-click
-- does (set a map waypoint, search the auction house, track a quest, open the map). Every action runs only from
-- that click. Game events only hide rows that are done and write them to NextUpDB.done; they never act. Nothing
-- here runs on a timer, and nothing buys, bids on or posts anything.
-- On ADDON_LOADED this file records one line per load in NextUpProbeDB.loads:
--   { t = time(), uptime = GetTime(), seq = ..., generated_at = ... }   (newest last, at most 50)
-- and prints one chat line after the first PLAYER_ENTERING_WORLD of the session.
-- It reads its own data file and writes its own SavedVariables, nothing else.
-- luacheck: globals NextUpProbeDB NextUpDB NextUpData NextUpCore SlashCmdList SLASH_NEXTUP1
-- luacheck: read globals CreateFrame time GetTime UIParent UISpecialFrames tinsert C_Map C_QuestLog C_Item C_SuperTrack
-- luacheck: read globals UiMapPoint TomTom Auctionator AuctionHouseFrame AuctionFrame BrowseName
-- luacheck: read globals AuctionFrameBrowse_Search
-- luacheck: read globals GetRealZoneText IsModifierKeyDown InCombatLockdown ToggleWorldMap WorldMapFrame AddQuestWatch
-- luacheck: read globals GetQuestLogIndexByID

local MAX_LOADS = 50
local KEEP_DONE_SECONDS = 7 * 24 * 3600
local loaded_t = nil
local printed = false
local core = nil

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

-- NextUpDB.done = { ["item:123"] = { t, reason, row }, ["quest:9"] = ..., ["zone:Name"] = ... }: what was seen done, so
-- the next scripts/next-up run (--nextup-sv) leaves it out and a /reload keeps the row hidden.
local function done_table()
  NextUpDB = NextUpDB or {}
  NextUpDB.done = NextUpDB.done or {}
  return NextUpDB.done
end

local function prune_done()
  local done = done_table()
  local cutoff = time() - KEEP_DONE_SECONDS
  for key, v in pairs(done) do
    if type(v) ~= "table" or (v.t or 0) < cutoff then
      done[key] = nil
    end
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

-- ---------------------------------------------------------------- game state, read only (each API checked first)
local map_ids = {}

local function find_map(zone)
  local key = NextUpCore.norm(zone)
  if map_ids[key] ~= nil then
    return map_ids[key] or nil
  end
  local found, fallback = nil, nil
  if C_Map and C_Map.GetMapInfo then
    for id = 1, 3000 do
      local ok, info = pcall(C_Map.GetMapInfo, id)
      if ok and type(info) == "table" and NextUpCore.norm(info.name) == key then
        if info.mapType == 3 then
          found = id
          break
        end
        fallback = fallback or id
      end
    end
  end
  found = found or fallback
  map_ids[key] = found or false
  return found
end

local function quest_log_ready()
  if not (C_QuestLog and C_QuestLog.GetNumQuestLogEntries) then
    return false
  end
  local ok, _, num = pcall(C_QuestLog.GetNumQuestLogEntries)
  return ok and type(num) == "number" and num > 0
end

local function quest_in_log(id)
  if C_QuestLog and C_QuestLog.GetLogIndexForQuestID then
    local ok, index = pcall(C_QuestLog.GetLogIndexForQuestID, id)
    return ok and index ~= nil
  end
  return false
end

local function any_modifier()
  return IsModifierKeyDown and IsModifierKeyDown() or false
end

local function ah_window_open()
  if AuctionHouseFrame and AuctionHouseFrame.IsShown and AuctionHouseFrame:IsShown() then
    return true
  end
  return AuctionFrame ~= nil and AuctionFrame.IsShown ~= nil and AuctionFrame:IsShown() or false
end

-- Fills the search box and starts a search. Never bids, buys out or posts: no such call appears in this addon.
local function ah_search(name)
  if Auctionator and Auctionator.API and Auctionator.API.v1 and Auctionator.API.v1.MultiSearch then
    if pcall(Auctionator.API.v1.MultiSearch, "NextUp", { name }) then
      return "searched"
    end
  end
  local ah = AuctionHouseFrame
  local bar = ah and ah.IsShown and ah:IsShown() and ah.SearchBar
  if bar and bar.SearchBox and bar.SearchBox.SetText then
    bar.SearchBox:SetText(name)
    if bar.StartSearch and pcall(function() bar:StartSearch() end) then
      return "searched"
    end
    return "filled"
  end
  if AuctionFrame and AuctionFrame.IsShown and AuctionFrame:IsShown() and BrowseName and BrowseName.SetText then
    BrowseName:SetText(name)
    if type(AuctionFrameBrowse_Search) == "function" and pcall(AuctionFrameBrowse_Search) then
      return "searched"
    end
    return "filled"
  end
  return nil
end

local env = {
  now = time,
  print = print,
  done_table = done_table,
  since = function()
    local data = type(NextUpData) == "table" and NextUpData or {}
    if (data.from_sv_time or 0) > 0 then
      return data.from_sv_time
    end
    return data.generated_at or 0
  end,
  item_state = function(id)
    if C_Item and C_Item.IsEquippedItem and C_Item.IsEquippedItem(id) then
      return "worn"
    end
    if C_Item and C_Item.GetItemCount and (C_Item.GetItemCount(id) or 0) > 0 then
      return "in your bags"
    end
    return nil
  end,
  quest_in_log = quest_in_log,
  quest_state = function(id)
    if C_QuestLog and C_QuestLog.IsQuestFlaggedCompleted and C_QuestLog.IsQuestFlaggedCompleted(id) then
      return "turned in"
    end
    if quest_log_ready() and not quest_in_log(id) then
      return "gone from the log"
    end
    return nil
  end,
  in_zone = function(name)
    return GetRealZoneText ~= nil and NextUpCore.norm(GetRealZoneText()) == NextUpCore.norm(name)
  end,
  user_waypoint = function(zone, x, y)
    local map = find_map(zone)
    if not (map and C_Map and C_Map.SetUserWaypoint and UiMapPoint and UiMapPoint.CreateFromCoordinates) then
      return false
    end
    if C_Map.CanSetUserWaypointOnMap and not C_Map.CanSetUserWaypointOnMap(map) then
      return false
    end
    if not pcall(function() C_Map.SetUserWaypoint(UiMapPoint.CreateFromCoordinates(map, x / 100, y / 100)) end) then
      return false
    end
    if C_SuperTrack and C_SuperTrack.SetSuperTrackedUserWaypoint then
      pcall(C_SuperTrack.SetSuperTrackedUserWaypoint, true)
    end
    return true
  end,
  tomtom_waypoint = function(zone, x, y, label)
    local map = find_map(zone)
    if not (map and TomTom and TomTom.AddWaypoint) then
      return false
    end
    return pcall(function() TomTom:AddWaypoint(map, x / 100, y / 100, { title = label }) end)
  end,
  track_quest = function(id)
    if C_QuestLog and C_QuestLog.AddQuestWatch then
      return pcall(C_QuestLog.AddQuestWatch, id)
    end
    if AddQuestWatch and GetQuestLogIndexByID then
      return pcall(function() AddQuestWatch(GetQuestLogIndexByID(id)) end)
    end
    return false
  end,
  open_map = function(zone)
    local map = find_map(zone)
    if not map or (InCombatLockdown and InCombatLockdown()) then
      return false
    end
    if C_Map and C_Map.OpenWorldMap then
      return pcall(C_Map.OpenWorldMap, map)
    end
    if WorldMapFrame and WorldMapFrame.SetMapID then
      if ToggleWorldMap and WorldMapFrame.IsShown and not WorldMapFrame:IsShown() then
        pcall(ToggleWorldMap)
      end
      return pcall(function() WorldMapFrame:SetMapID(map) end)
    end
    return false
  end,
  ah_open = ah_window_open,
  ah_search = ah_search,
}

-- ---------------------------------------------------------------- the window
local ROW_WIDTH = 536
local panel, head_text, notes_text = nil, nil, nil
local pool, used = {}, 0

local function esc(text)
  return (tostring(text or ""):gsub("|", "||"))
end

local function head_line(data, now)
  local who = "you"
  if data.character and data.character ~= "" then
    who = data.character .. (data.level and (" (L" .. data.level .. ")") or "")
  end
  local head = who == "you" and "Next up" or ("Next up for " .. who)
  if data.from_sv_time and data.from_sv_time > 0 then
    head = head .. "  -  from the save " .. math.max(0, math.floor((now - data.from_sv_time) / 60)) .. " min ago"
  end
  return esc(head)
end

-- a row with lines lists its picks as lines, so the header leaves the why text out (it repeats them) and shows extra
local function row_text(r, has_lines)
  local out = { esc(string.format("%s  [%s] %s", tostring(r.rank), tostring(r.cls), tostring(r.title))) }
  out[#out + 1] = "    where: " .. esc(r.where)
  if has_lines then
    if r.extra then
      out[#out + 1] = "    " .. esc(r.extra)
    end
  else
    out[#out + 1] = "    why: " .. esc(r.why)
  end
  if r.notice then
    out[#out + 1] = "    note: " .. esc(r.notice)
  end
  return table.concat(out, "\n")
end

local function on_click(self, button)
  if core then
    core:click(self.entry, button, any_modifier())
  end
end

local function on_enter(self)
  if self.glow then
    self.glow:Show()
  end
end

local function on_leave(self)
  if self.glow then
    self.glow:Hide()
  end
end

-- One block of text (and its hint) in the window. A block with an action takes the click; the others take no mouse.
local function place(text, hint, entry, y, indent)
  used = used + 1
  local b = pool[used]
  if not b then
    b = CreateFrame("Frame", nil, panel)
    b.glow = b:CreateTexture(nil, "BACKGROUND")
    b.glow:SetAllPoints()
    b.glow:SetColorTexture(1, 1, 1, 0.08)
    b.glow:Hide()
    b.body = b:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    b.body:SetJustifyH("LEFT")
    b.body:SetJustifyV("TOP")
    b.hint = b:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    b.hint:SetJustifyH("LEFT")
    pool[used] = b
  end
  local width = ROW_WIDTH - indent
  b:SetParent(panel)
  b:ClearAllPoints()
  b:SetPoint("TOPLEFT", panel, "TOPLEFT", 12 + indent, y)
  b.body:ClearAllPoints()
  b.body:SetPoint("TOPLEFT", b, "TOPLEFT", 0, 0)
  b.body:SetWidth(width)
  b.body:SetText(text)
  local h = b.body:GetStringHeight()
  if hint then
    b.hint:ClearAllPoints()
    b.hint:SetPoint("TOPLEFT", b, "TOPLEFT", 8, -h)
    b.hint:SetWidth(width - 8)
    b.hint:SetText(hint)
    b.hint:Show()
    h = h + b.hint:GetStringHeight()
  else
    b.hint:SetText("")
    b.hint:Hide()
  end
  b:SetSize(width, h)
  b.entry = entry
  if entry and entry.act then
    b:EnableMouse(true)
    b:SetScript("OnMouseUp", on_click)
    b:SetScript("OnEnter", on_enter)
    b:SetScript("OnLeave", on_leave)
  else
    b:EnableMouse(false)
    b:SetScript("OnMouseUp", nil)
    b:SetScript("OnEnter", nil)
    b:SetScript("OnLeave", nil)
  end
  b:Show()
  return y - h - 6
end

local function layout()
  local data = NextUpData
  used = 0
  local y = -12
  head_text:SetText(head_line(data, loaded_t or time()))
  y = y - head_text:GetStringHeight() - 8
  if data.status == "refused" then
    head_text:SetText(head_line(data, loaded_t or time()) .. "\n\nNo advice: " .. esc(data.message))
    y = -12 - head_text:GetStringHeight() - 8
  else
    local view = core:visible()
    if #view == 0 then
      y = place(esc(data.empty_message or "Nothing to show."), nil, nil, y, 0)
    end
    for _, v in ipairs(view) do
      local r = v.raw
      local text = row_text(r, #v.lines > 0)
      if #v.lines > 0 then
        y = place(text, nil, nil, y, 0)
        for _, l in ipairs(v.lines) do
          y = place("    - " .. esc(l.text), l.clickable and l.hint or nil, l.entry, y, 16)
        end
      else
        y = place(text, v.hint, v.entry, y, 0)
      end
    end
  end
  for i = used + 1, #pool do
    pool[i]:Hide()
    pool[i].entry = nil
  end
  local notes = {}
  if type(data.notes) == "table" then
    for _, n in ipairs(data.notes) do
      notes[#notes + 1] = "Note: " .. esc(n)
    end
  end
  notes_text:ClearAllPoints()
  notes_text:SetPoint("TOPLEFT", panel, "TOPLEFT", 12, y)
  notes_text:SetText(table.concat(notes, "\n"))
  if #notes > 0 then
    y = y - notes_text:GetStringHeight() - 4
  end
  panel:SetSize(560, -y + 12)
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
  head_text = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  head_text:SetPoint("TOPLEFT", panel, "TOPLEFT", 12, -12)
  head_text:SetWidth(ROW_WIDTH)
  head_text:SetJustifyH("LEFT")
  head_text:SetJustifyV("TOP")
  notes_text = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  notes_text:SetWidth(ROW_WIDTH)
  notes_text:SetJustifyH("LEFT")
  notes_text:SetJustifyV("TOP")
  tinsert(UISpecialFrames, "NextUpPanel")
end

local function show_panel()
  local data = type(NextUpData) == "table" and NextUpData or nil
  if not data or (data.schema or 1) < 2 then
    return false
  end
  if not core then
    core = NextUpCore.new(env)
    core:load(data)
  end
  if not panel then
    build_panel()
  end
  core:refresh()
  layout()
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

-- Events only hide finished rows and write NextUpDB.done; the game is never acted on from here.
local STATE_EVENTS = {
  "BAG_UPDATE_DELAYED", "PLAYER_EQUIPMENT_CHANGED", "QUEST_LOG_UPDATE", "QUEST_TURNED_IN", "QUEST_REMOVED",
  "ZONE_CHANGED_NEW_AREA",
}

local frame = CreateFrame("Frame")
frame:RegisterEvent("ADDON_LOADED")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
for _, e in ipairs(STATE_EVENTS) do
  pcall(frame.RegisterEvent, frame, e)
end
frame:SetScript("OnEvent", function(_, event, arg1)
  if event == "ADDON_LOADED" then
    if arg1 == "NextUp" then
      record_load()
      prune_done()
    end
  elseif event == "PLAYER_ENTERING_WORLD" then
    local first = not printed
    say_once()
    if first then
      show_panel()
    elseif core and core:refresh() and panel and panel:IsShown() then
      layout()
    end
  elseif core and core:refresh() and panel and panel:IsShown() then
    layout()
  end
end)
