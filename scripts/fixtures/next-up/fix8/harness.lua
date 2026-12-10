-- Mocked-frame harness for NextUp fix 8 (run by scripts/test-next-up-fix8-lua.py with plain `lua`).
-- usage: lua harness.lua <NextUp addon folder> <NextUpData.lua written by the pipeline>
-- Prints key=value lines; the Python test asserts them. Nothing here talks to a game.
local ADDON, PIPE = arg[1], arg[2]
local NOW = 1796860000

local out = {}
local function emit(k, v) out[#out + 1] = k .. "=" .. tostring(v) end

-- ---------------------------------------------------------------- world state and spies
local W, calls, printed
local frames, handlers = {}, {}

local function spy(name)
  return function(...)
    local a = { ... }
    for i = 1, #a do a[i] = tostring(a[i]) end
    calls[#calls + 1] = name .. "(" .. table.concat(a, ",") .. ")"
  end
end

local function reset_world()
  W = { bags = {}, equipped = {}, log = {}, completed = {}, zone = "Elsewhere", ah = nil, mods = {}, numquests = 0,
        maps = { [7] = "Stonemarch", [8] = "Greenvale", [9] = "Frostreach" }, tomtom = false, user_wp = true,
        auctionator = false, old_ah = false }
  calls, printed = {}, {}
end

local noop = function() end
local frame_mt = { __index = function() return noop end }

local function visible(f)
  while type(f) == "table" do
    if rawget(f, "shown") == false then return false end
    f = rawget(f, "parent")
  end
  return true
end

local function new_fontstring(owner)
  local s = { text = "", shown = true, owner = owner }
  function s:SetText(t) self.text = t or "" end
  function s:GetText() return self.text end
  function s:GetStringHeight() return 14 end
  function s:GetStringWidth() return 100 end
  function s:Show() self.shown = true end
  function s:Hide() self.shown = false end
  function s:IsShown() return self.shown end
  function s:SetShown(v) self.shown = v and true or false end
  return setmetatable(s, frame_mt)
end

function CreateFrame(kind, name, parent)
  local f = { kind = kind, name = name, parent = parent, shown = true, scripts = {}, events = {}, strings = {}, kids = {},
              mouse = false }
  frames[#frames + 1] = f
  if parent and type(parent) == "table" then parent.kids[#parent.kids + 1] = f end
  function f:RegisterEvent(e) self.events[e] = true end
  function f:UnregisterEvent(e) self.events[e] = nil end
  function f:SetScript(k, fn) self.scripts[k] = fn end
  function f:GetScript(k) return self.scripts[k] end
  function f:HasScript() return true end
  function f:EnableMouse(v) self.mouse = v and true or false end
  function f:Show() self.shown = true end
  function f:Hide() self.shown = false end
  function f:IsShown() return self.shown end
  function f:SetShown(v) self.shown = v and true or false end
  function f:SetParent(p) self.parent = p end
  function f:GetParent() return self.parent end
  function f:CreateTexture() return setmetatable({ SetColorTexture = noop, Show = noop, Hide = noop, SetShown = noop }, frame_mt) end
  function f:CreateFontString() local s = new_fontstring(self); self.strings[#self.strings + 1] = s; return s end
  return setmetatable(f, frame_mt)
end
UIParent = setmetatable({ kids = {} }, frame_mt)
UISpecialFrames = {}
function tinsert(t, v) t[#t + 1] = v end
SlashCmdList = {}
function time() return NOW end
function GetTime() return 1.5 end
function print(...)
  local a = { ... }
  for i = 1, #a do a[i] = tostring(a[i]) end
  printed[#printed + 1] = table.concat(a, " ")
end
function InCombatLockdown() return false end
function IsShiftKeyDown() return W.mods.shift or false end
function IsControlKeyDown() return W.mods.ctrl or false end
function IsAltKeyDown() return W.mods.alt or false end
function IsModifierKeyDown() return (W.mods.shift or W.mods.ctrl or W.mods.alt) and true or false end
function GetRealZoneText() return W.zone end
C_Timer = { After = spy("TIMER"), NewTicker = spy("TIMER"), NewTimer = spy("TIMER") }

-- game state APIs, as the Forever client documents them
C_Item = {
  GetItemCount = function(id) return W.bags[id] or 0 end,
  IsEquippedItem = function(id) return W.equipped[id] and true or false end,
}
C_QuestLog = {
  GetLogIndexForQuestID = function(id) return W.log[id] end,
  IsOnQuest = function(id) return W.log[id] ~= nil end,
  IsQuestFlaggedCompleted = function(id) return W.completed[id] and true or false end,
  GetNumQuestLogEntries = function() return W.numquests, W.numquests end,
  AddQuestWatch = function(id) calls[#calls + 1] = "AddQuestWatch(" .. tostring(id) .. ")"; return true end,
}

local function install_map_apis()
  C_Map = {
    GetMapInfo = function(id) if W.maps[id] then return { mapID = id, name = W.maps[id], mapType = 3 } end end,
    OpenWorldMap = spy("OpenWorldMap"),
    CanSetUserWaypointOnMap = function() return true end,
  }
  if W.user_wp then
    C_Map.SetUserWaypoint = function(p)
      calls[#calls + 1] = string.format("SetUserWaypoint(%s,%s,%s)", tostring(p.uiMapID), tostring(p.x), tostring(p.y))
      return true
    end
    UiMapPoint = { CreateFromCoordinates = function(m, x, y) return { uiMapID = m, x = x, y = y } end }
    C_SuperTrack = { SetSuperTrackedUserWaypoint = spy("SuperTrack") }
  else
    UiMapPoint, C_SuperTrack = nil, nil
  end
  TomTom = nil
  if W.tomtom then
    TomTom = { AddWaypoint = function(_, m, x, y) calls[#calls + 1] = string.format("TomTom(%s,%s,%s)", tostring(m), tostring(x), tostring(y)) end }
  end
  Auctionator = nil
  if W.auctionator then
    Auctionator = { API = { v1 = { MultiSearch = function(_, terms) calls[#calls + 1] = "Auctionator.MultiSearch(" .. table.concat(terms, "|") .. ")" end } } }
  end
  AuctionHouseFrame, AuctionFrame, BrowseName, AuctionFrameBrowse_Search = nil, nil, nil, nil
  if W.ah == "blizzard" then
    local box = { SetText = function(_, t) calls[#calls + 1] = "AH.SetText(" .. t .. ")" end, GetText = function() return "" end }
    AuctionHouseFrame = setmetatable({ SearchBar = { SearchBox = box, StartSearch = function() calls[#calls + 1] = "AH.StartSearch()" end },
                                       IsShown = function() return true end }, frame_mt)
  elseif W.ah == "old" then
    AuctionFrame = { IsShown = function() return true end }
    BrowseName = { SetText = function(_, t) calls[#calls + 1] = "Browse.SetText(" .. t .. ")" end }
    AuctionFrameBrowse_Search = spy("AuctionFrameBrowse_Search")
  end
end

-- anything that would spend gold: if NextUp ever reaches one of these, the test fails
local function install_forbidden()
  for _, n in ipairs({ "PlaceAuctionBid", "StartAuction", "PostAuction", "CancelAuction", "BuyMerchantItem" }) do
    _G[n] = spy("FORBIDDEN:" .. n)
  end
  C_AuctionHouse = setmetatable({}, { __index = function(_, k) return spy("FORBIDDEN:C_AuctionHouse." .. k) end })
end

-- ---------------------------------------------------------------- driving the addon
local function boot(data, db)
  frames, handlers = {}, {}
  NextUpData = data
  NextUpDB = db
  NextUpProbeDB = nil
  NextUpCore = nil
  SlashCmdList = {}
  UISpecialFrames = {}
  install_map_apis()
  install_forbidden()
  local core = io.open(ADDON .. "/NextUpCore.lua", "r")
  if core then core:close(); dofile(ADDON .. "/NextUpCore.lua") end
  dofile(ADDON .. "/NextUp.lua")
end

local function fire(event, ...)
  for _, f in ipairs(frames) do
    if f.events[event] and f.scripts.OnEvent then f.scripts.OnEvent(f, event, ...) end
  end
end

local function enter()
  fire("ADDON_LOADED", "NextUp")
  fire("PLAYER_ENTERING_WORLD", true, false)
end

local function texts()
  local t = {}
  for _, f in ipairs(frames) do
    if visible(f) then
      for _, s in ipairs(f.strings) do
        if s.shown ~= false and s.text ~= "" then t[#t + 1] = s.text end
      end
    end
  end
  return table.concat(t, "\n")
end

local function logged(key)
  return type(NextUpDB) == "table" and type(NextUpDB.done) == "table" and NextUpDB.done[key] or nil
end

local function has(s, needle) return s:find(needle, 1, true) ~= nil end

local function clickables()
  local list = {}
  for _, f in ipairs(frames) do
    if f.scripts.OnMouseUp and visible(f) then
      local parts = {}
      for _, s in ipairs(f.strings) do parts[#parts + 1] = s.text end
      list[#list + 1] = { frame = f, text = table.concat(parts, "\n") }
    end
  end
  return list
end

local function find_click(needle)
  for _, c in ipairs(clickables()) do if has(c.text, needle) then return c end end
end

local function click(needle, button, mods)
  local c = find_click(needle)
  if not c then return false end
  W.mods = mods or {}
  c.frame.scripts.OnMouseUp(c.frame, button or "LeftButton")
  W.mods = {}
  return true
end

local function took(prefix)
  for _, c in ipairs(calls) do if c:sub(1, #prefix) == prefix then return true end end
  return false
end

local function forbidden()
  for _, c in ipairs(calls) do if c:sub(1, 10) == "FORBIDDEN:" then return c end end
  return "none"
end

local function printed_has(needle)
  for _, p in ipairs(printed) do if has(p, needle) then return true end end
  return false
end

local function data_inline()
  return { schema = 3, seq = 3, generated_at = NOW - 100, from_sv_time = NOW - 1000, character = "Testy", level = 42, status = "ok", note = "t",
    rows = {
      { rank = 1, cls = "P0", title = "Repair your gear", where = "any repair vendor", why = "Chest 10/100 (10%)", key = "repair" },
      { rank = 2, cls = "P1", title = "Turn in Ore for the Smith", where = "Stonemarch 22.4, 71.6", why = "same continent, about 8 min",
        key = "turnin:Stonemarch", act = { kind = "quest", quests = { 2001 }, label = "Ore for the Smith", where = "Stonemarch 22.4, 71.6" },
        done = { quests = { 2001 } } },
      { rank = 3, cls = "P2", title = "Next zone: Stonemarch (41-42)", where = "Stonemarch", why = "1 quest there",
        key = "zone:Stonemarch", act = { kind = "waypoint", zone = "Stonemarch", x = 22.4, y = 71.6, label = "Ore for the Smith" },
        done = { zones = { "Stonemarch" } } },
      { rank = 4, cls = "P3", title = "Ret auction picks: buy 2, about 1g", where = "auction house",
        why = "Test Chromite Pauldrons 6s (+9.11 over empty); Test Cloak 99s (+4.01 over empty). Caveat: small gains",
        key = "shop:Ret", extra = "Caveat: small gains",
        lines = {
          { key = "item:8144", text = "Test Chromite Pauldrons 6s (+9.11 over empty)", act = { kind = "auction", item = 8144, name = "Test Chromite Pauldrons" },
            done = { item = 8144 } },
          { key = "item:2316", text = "Test Cloak 99s (+4.01 over empty)", act = { kind = "auction", item = 2316, name = "Test Cloak" },
            done = { item = 2316 } },
        } },
      { rank = 5, cls = "P4", title = "Run Quiet Mine", where = "Quiet Mine (entrance: Stonemarch)", why = "expected +6.7 per run",
        key = "dungeon:Quiet Mine", act = { kind = "dungeon", quests = {}, zone = "Stonemarch", label = "Quiet Mine" } },
      { rank = 6, cls = "P4", title = "Run Hollow Keep", where = "Hollow Keep (entrance: Greenvale)", why = "7 of 10 Pale Shard (your log)",
        key = "dungeon:Hollow Keep", act = { kind = "dungeon", quests = { 2004 }, zone = "Greenvale", label = "Hollow Keep" },
        done = { quests = { 2004 } } },
    },
    notes = { "Ret scale: test" } }
end

-- ---------------------------------------------------------------- S1: rows, hints, header
reset_world()
boot(data_inline(), nil)
enter()
local t = texts()
emit("s1_header", has(t, "from the save 16 min ago"))
emit("s1_has_rows", has(t, "Turn in Ore for the Smith") and has(t, "Next zone: Stonemarch") and has(t, "Run Quiet Mine") and has(t, "Ret auction picks"))
emit("s1_item_lines", has(t, "Test Chromite Pauldrons 6s") and has(t, "Test Cloak 99s"))
emit("s1_extra_shown", has(t, "Caveat: small gains"))
emit("s1_clickables", #clickables())
local all_hint = true
for _, c in ipairs(clickables()) do if not has(c.text, "left-click") then all_hint = false end end
emit("s1_every_clickable_has_hint", all_hint)
emit("s1_hint_zone", (find_click("Next zone") or { text = "" }).text:find("left-click: set a map waypoint", 1, true) ~= nil)
emit("s1_hint_auction", (find_click("Test Cloak") or { text = "" }).text:find("left-click: search the auction house", 1, true) ~= nil)
emit("s1_hint_quest", (find_click("Turn in Ore") or { text = "" }).text:find("left-click: track the quest", 1, true) ~= nil)
emit("s1_nothing_to_click_row", has(t, "Repair your gear") and find_click("Repair your gear") == nil)
emit("s1_p0_hint", has(t, "no click action"))
emit("s1_slash", type(SlashCmdList["NEXTUP"]) == "function" and SLASH_NEXTUP1 == "/nextup")
local panel
for _, f in ipairs(frames) do if f.name == "NextUpPanel" then panel = f end end
emit("s1_escape", panel ~= nil and UISpecialFrames[1] == "NextUpPanel")
SlashCmdList["NEXTUP"]("")
emit("s1_slash_hides", panel ~= nil and panel.shown == false)
SlashCmdList["NEXTUP"]("")
emit("s1_slash_shows", panel ~= nil and panel.shown == true)
emit("s1_scripts_on_events_only", (function()
  local bad = {}
  for _, f in ipairs(frames) do
    for k in pairs(f.scripts) do
      if k ~= "OnEvent" and k ~= "OnMouseUp" and k ~= "OnDragStart" and k ~= "OnDragStop" and k ~= "OnEnter" and k ~= "OnLeave" then bad[#bad + 1] = k end
    end
  end
  return #bad == 0 and "ok" or table.concat(bad, ",")
end)())
emit("s1_no_timers", took("TIMER") == false)

-- ---------------------------------------------------------------- S2: click dispatch
-- zone row: the built-in user waypoint and supertracking
reset_world()
boot(data_inline(), nil)
enter()
W.maps = { [7] = "Stonemarch", [8] = "Greenvale" }
calls = {}
click("Next zone")
emit("s2_waypoint_calls", table.concat(calls, ";"))
emit("s2_waypoint_chat", printed_has("waypoint"))
-- only a plain left-click acts
calls = {}
click("Next zone", "RightButton")
click("Next zone", "LeftButton", { shift = true })
click("Next zone", "LeftButton", { ctrl = true })
click("Next zone", "LeftButton", { alt = true })
emit("s2_modified_clicks_do_nothing", #calls)
-- no user waypoint API: TomTom, only when installed
reset_world(); W.user_wp = false; W.tomtom = true
boot(data_inline(), nil); enter(); calls = {}
click("Next zone")
emit("s2_tomtom_calls", table.concat(calls, ";"))
-- neither: print the coordinates
reset_world(); W.user_wp = false; W.tomtom = false
boot(data_inline(), nil); enter(); calls = {}
click("Next zone")
emit("s2_chat_coords", printed_has("22.4") and printed_has("71.6") and printed_has("Stonemarch"))
emit("s2_chat_calls", #calls)
-- auction line, house closed
reset_world(); W.ah = nil
boot(data_inline(), nil); enter(); calls = {}
click("Test Cloak")
emit("s2_ah_closed_msg", printed_has("open the auction house first"))
emit("s2_ah_closed_calls", #calls)
-- auction line, Blizzard window open
reset_world(); W.ah = "blizzard"
boot(data_inline(), nil); enter(); calls = {}
click("Test Cloak")
emit("s2_ah_blizzard_calls", table.concat(calls, ";"))
-- auction line, Auctionator present
reset_world(); W.ah = "blizzard"; W.auctionator = true
boot(data_inline(), nil); enter(); calls = {}
click("Test Cloak")
emit("s2_ah_auctionator_calls", table.concat(calls, ";"))
-- auction line, old-style window
reset_world(); W.ah = "old"
boot(data_inline(), nil); enter(); calls = {}
click("Test Cloak")
emit("s2_ah_old_calls", table.concat(calls, ";"))
emit("s2_forbidden", forbidden())
-- quest rows: in the log, track it
reset_world(); W.log = { [2001] = 1, [2004] = 2 }; W.numquests = 2
boot(data_inline(), nil); enter(); calls = {}
click("Turn in Ore")
emit("s2_quest_calls", table.concat(calls, ";"))
calls = {}
click("Run Hollow Keep")
emit("s2_dungeon_quest_calls", table.concat(calls, ";"))
-- dungeon row with no quest in the log: open the map at the entrance
calls = {}
click("Run Quiet Mine")
emit("s2_dungeon_map_calls", table.concat(calls, ";"))
W.log = {}; W.numquests = 1
calls = {}
click("Run Hollow Keep")
emit("s2_dungeon_quest_gone_map_calls", table.concat(calls, ";"))
emit("s2_forbidden_all", forbidden())

-- ---------------------------------------------------------------- S3: hide when done, no reload
local function visible_has(needle) return has(texts(), needle) end
reset_world(); W.log = { [2001] = 1, [2004] = 2 }; W.numquests = 2
local db = {}
boot(data_inline(), db); enter(); calls = {}
emit("s3_start_all_visible", visible_has("Test Chromite Pauldrons") and visible_has("Test Cloak") and visible_has("Turn in Ore"))
W.bags[8144] = 1
fire("BAG_UPDATE_DELAYED")
emit("s3_bag_hides_item_line", (not visible_has("Test Chromite Pauldrons")) and visible_has("Test Cloak") and visible_has("Ret auction picks"))
local d = logged("item:8144")
emit("s3_bag_logged", d ~= nil and d.t == NOW and type(d.reason) == "string" and d.reason ~= "")
W.equipped[2316] = true
fire("PLAYER_EQUIPMENT_CHANGED")
emit("s3_equipped_hides_line_and_header", (not visible_has("Test Cloak")) and (not visible_has("Ret auction picks")))
emit("s3_equipped_logged", logged("item:2316") ~= nil)
W.completed[2001] = true; W.log[2001] = nil
fire("QUEST_TURNED_IN", 2001)
emit("s3_turned_in_hides_row", not visible_has("Turn in Ore for the Smith"))
emit("s3_turned_in_logged", logged("quest:2001") ~= nil)
W.log[2004] = nil
fire("QUEST_LOG_UPDATE")
emit("s3_gone_from_log_hides_row", not visible_has("Run Hollow Keep"))
emit("s3_gone_logged", logged("quest:2004") ~= nil)
W.zone = "Stonemarch"
fire("ZONE_CHANGED_NEW_AREA")
emit("s3_zone_arrival_hides_row", not visible_has("Next zone: Stonemarch"))
emit("s3_zone_logged", logged("zone:Stonemarch") ~= nil)
emit("s3_untouched_row_still_there", visible_has("Run Quiet Mine"))
emit("s3_events_took_no_action", #calls == 0 and not took("TIMER"))
-- an empty quest log right after login is not "every quest is gone"
reset_world(); W.log = {}; W.numquests = 0
local db2 = {}
boot(data_inline(), db2); enter()
fire("QUEST_LOG_UPDATE")
emit("s3_empty_log_hides_nothing", visible_has("Run Hollow Keep") and visible_has("Turn in Ore"))
-- reload: what was logged after the save stays hidden without any event
reset_world(); W.log = { [2001] = 1, [2004] = 2 }; W.numquests = 2
local db3 = { done = { ["item:8144"] = { t = NOW - 50, reason = "in your bags" }, ["quest:2001"] = { t = NOW - 5000, reason = "turned in" } } }
boot(data_inline(), db3); enter()
emit("s3_reload_hides_logged_after_save", (not visible_has("Test Chromite Pauldrons")) and visible_has("Test Cloak"))
emit("s3_reload_shows_logged_before_save", visible_has("Turn in Ore"))
emit("s3_forbidden", forbidden())

-- ---------------------------------------------------------------- S4: the file the pipeline wrote
reset_world(); W.log = { [2001] = 1 }; W.numquests = 1; W.ah = "blizzard"
local f = loadfile(PIPE)
if f then f() end
local pdata = NextUpData
boot(pdata, nil); enter()
local pt = texts()
emit("s4_rows_from_pipeline", #(pdata.rows or {}))
emit("s4_clickables", #clickables())
emit("s4_all_hints", (function()
  for _, c in ipairs(clickables()) do if not has(c.text, "left-click") then return false end end
  return #clickables() > 0
end)())
calls = {}
emit("s4_header", has(pt, "Testy"))
local item_line
for _, r in ipairs(pdata.rows or {}) do
  for _, l in ipairs(r.lines or {}) do item_line = item_line or l end
end
if item_line then
  click(item_line.act.name)
  emit("s4_item_click", table.concat(calls, ";"))
else
  emit("s4_item_click", "no item line in the pipeline data")
end
emit("s4_forbidden", forbidden())

io.write(table.concat(out, "\n"), "\n")
