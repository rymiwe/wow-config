-- NextUpSnapshot: keeps NextUpDB.snapshot, what scripts/next-up needs to know about the character, fresh while you
-- play.
--
-- WoW writes SavedVariables on /reload and on logout. PLAYER_LOGOUT fires after the character, the bags and the quest
-- log are unloaded, so a capture there saves nobody. This file never listens to PLAYER_LOGOUT. It captures during play:
-- at once on PLAYER_ENTERING_WORLD, and DELAY seconds after the first of a burst of the EVENTS below. It stops between
-- PLAYER_LEAVING_WORLD and the next PLAYER_ENTERING_WORLD. The game then saves the last good capture as it is.
-- A capture never replaces a snapshot with less (Snap.merge):
--   - no character name, or level 0: nothing is written;
--   - for the same character, a part the game has not loaded yet (no bag item, no worn item, a quest log that reads
--     empty before the first QUEST_LOG_UPDATE) keeps that part of the last snapshot;
--   - no bag item and no worn item left after that: nothing is written.
--
-- NextUpDB.snapshot = {
--   time = <unix time of the capture>,
--   player = { name, realm, level, class, race, zone, subzone, money, xp, xpMax },
--   bags = { { id, name, count, equipped = true or nil } },   -- bag and worn items, one entry per item id, by name
--   gear = { { slot, id, name, stats, dur, durMax } },        -- worn items; stats like "+10 Strength, +9 Stamina"
--   quests = { { id, title, level, zone, objectives = { { text, done } } } },
-- }
-- Read only: it reads game state and writes NextUpDB.snapshot, nothing else. It never acts in the game. The bank is not
-- read (bags 0 to NUM_BAG_SLOTS only), and quests under a collapsed header of the old quest log API are not seen.
-- luacheck: globals NextUpDB NextUpSnapshot
-- luacheck: read globals CreateFrame C_Timer C_Container C_QuestLog C_Item time
-- luacheck: read globals UnitName UnitLevel UnitClass UnitRace UnitXP UnitXPMax GetRealmName GetMoney GetRealZoneText
-- luacheck: read globals GetSubZoneText GetInventoryItemLink GetInventoryItemDurability GetItemInfo GetItemStats
-- luacheck: read globals GetContainerNumSlots GetContainerItemInfo GetNumQuestLogEntries GetQuestLogTitle
-- luacheck: read globals GetNumQuestLeaderBoards GetQuestLogLeaderBoard NUM_BAG_SLOTS UNKNOWNOBJECT

local Snap = {}
NextUpSnapshot = Snap

Snap.DELAY = 1.5
Snap.EVENTS = {
  "PLAYER_ENTERING_WORLD", "BAG_UPDATE_DELAYED", "PLAYER_LEVEL_UP", "PLAYER_MONEY", "PLAYER_EQUIPMENT_CHANGED",
  "QUEST_LOG_UPDATE", "ZONE_CHANGED_NEW_AREA",
}

local function list(t)
  return type(t) == "table" and t or {}
end

local function item_id(link)
  return tonumber(tostring(link or ""):match("item:(%d+)"))
end

local function item_name(link)
  return tostring(link or ""):match("%[(.-)%]")
end

-- ---------------------------------------------------------------- reading the game
local function player()
  local _, class = UnitClass("player")
  local _, race = UnitRace("player")
  return {
    name = UnitName("player"), realm = GetRealmName and GetRealmName() or nil, level = UnitLevel("player"),
    class = class, race = race, zone = GetRealZoneText and GetRealZoneText() or nil,
    subzone = GetSubZoneText and GetSubZoneText() or nil, money = GetMoney and GetMoney() or nil,
    xp = UnitXP and UnitXP("player") or nil, xpMax = UnitXPMax and UnitXPMax("player") or nil,
  }
end

-- "+10 Strength, +9 Stamina": the game's own stat labels, sorted.
local function stat_text(link)
  local get = (C_Item and C_Item.GetItemStats) or GetItemStats
  local stats = get and get(link)
  if type(stats) ~= "table" then
    return nil
  end
  local parts = {}
  for key, value in pairs(stats) do
    local label = _G[key]
    if type(label) == "string" and type(value) == "number" and not key:find("^EMPTY_SOCKET") then
      local fmt = value == math.floor(value) and "%+d %s" or "%+.1f %s"
      parts[#parts + 1] = string.format(fmt, value, label)
    end
  end
  table.sort(parts)
  return #parts > 0 and table.concat(parts, ", ") or nil
end

local function worn_items()
  local gear = {}
  for slot = 1, 19 do
    local link = GetInventoryItemLink("player", slot)
    local id = item_id(link)
    if id then
      local cur, max
      if GetInventoryItemDurability then
        cur, max = GetInventoryItemDurability(slot)
      end
      gear[#gear + 1] = { slot = slot, id = id, name = item_name(link) or "?", stats = stat_text(link) or "-",
                          dur = cur, durMax = max }
    end
  end
  return gear
end

local function container_items()
  local items = {}
  local C = C_Container or {}
  local num_slots = C.GetContainerNumSlots or GetContainerNumSlots
  for bag = 0, NUM_BAG_SLOTS or 4 do
    for slot = 1, (num_slots and num_slots(bag)) or 0 do
      local id, count, link
      if C.GetContainerItemInfo then
        local info = C.GetContainerItemInfo(bag, slot)
        if type(info) == "table" then
          id, count, link = info.itemID, info.stackCount, info.hyperlink
        end
      elseif GetContainerItemInfo then
        local _
        _, count, _, _, _, _, link, _, _, id = GetContainerItemInfo(bag, slot)
        id = id or item_id(link)
      end
      if id then
        items[#items + 1] = { id = id, count = count or 1, name = item_name(link) }
      end
    end
  end
  return items
end

local function objectives(id, index)
  local out = {}
  local objs = C_QuestLog and C_QuestLog.GetQuestObjectives and C_QuestLog.GetQuestObjectives(id)
  for _, o in ipairs(list(objs)) do
    if type(o) == "table" and type(o.text) == "string" and o.text ~= "" then
      out[#out + 1] = { text = o.text, done = o.finished and true or false }
    end
  end
  if #out == 0 and GetNumQuestLeaderBoards and GetQuestLogLeaderBoard then
    for j = 1, GetNumQuestLeaderBoards(index) or 0 do
      local text, _, done = GetQuestLogLeaderBoard(j, index)
      if text and text ~= "" then
        out[#out + 1] = { text = text, done = done and true or false }
      end
    end
  end
  return out
end

-- the quests in the log, and whether the log had any entry at all
local function quest_log()
  local Q = C_QuestLog or {}
  local n = (Q.GetNumQuestLogEntries and Q.GetNumQuestLogEntries())
    or (GetNumQuestLogEntries and GetNumQuestLogEntries()) or 0
  local quests, zone = {}, nil
  for i = 1, n do
    local title, level, header, id, hidden
    if Q.GetInfo then
      local info = Q.GetInfo(i)
      if type(info) == "table" then
        title, level, header, id, hidden = info.title, info.level, info.isHeader, info.questID, info.isHidden
      end
    elseif GetQuestLogTitle then
      local _
      title, level, _, header, _, _, _, id = GetQuestLogTitle(i)
    end
    if header then
      zone = title
    elseif id and id > 0 and not hidden then
      quests[#quests + 1] = { id = id, title = title or "?", level = level or 0, zone = zone,
                              objectives = objectives(id, i) }
    end
  end
  return quests, n > 0
end

-- What the game shows now, or nil when reading it failed. log_seen: a QUEST_LOG_UPDATE has fired this session, so an
-- empty quest log is really empty.
function Snap.read(log_seen)
  local ok, scan = pcall(function()
    local quests, has_entries = quest_log()
    return { player = player(), container = container_items(), gear = worn_items(), quests = quests,
             quest_log_read = has_entries or log_seen == true }
  end)
  return ok and scan or nil
end

-- ---------------------------------------------------------------- what to keep
local function valid_player(p)
  return type(p) == "table" and type(p.name) == "string" and p.name ~= "" and p.name ~= UNKNOWNOBJECT
    and p.name ~= "Unknown" and type(p.level) == "number" and p.level > 0
end

-- the bag part of an earlier snapshot's bag list (worn entries come from the gear part)
local function in_bags(bags)
  local out = {}
  for _, b in ipairs(list(bags)) do
    if type(b) == "table" and b.id and not b.equipped then
      out[#out + 1] = { id = b.id, count = b.count, name = b.name }
    end
  end
  return out
end

local function bag_list(container, gear)
  local by_id, out = {}, {}
  local function add(id, count, name, equipped)
    local e = by_id[id]
    if not e then
      e = { id = id, count = 0, name = name or (GetItemInfo and GetItemInfo(id)) or "?" }
      by_id[id] = e
      out[#out + 1] = e
    end
    e.count = e.count + (count or 1)
    if equipped then
      e.equipped = true
    end
  end
  for _, it in ipairs(container) do
    add(it.id, it.count, it.name, false)
  end
  for _, g in ipairs(gear) do
    add(g.id, 1, g.name, true)
  end
  table.sort(out, function(a, b) return tostring(a.name) < tostring(b.name) end)
  return out
end

-- The snapshot to store for scan, given the old one; nil keeps the old one as it is.
function Snap.merge(old, scan, now)
  if type(scan) ~= "table" or not valid_player(scan.player) then
    return nil
  end
  local container, gear, quests = list(scan.container), list(scan.gear), list(scan.quests)
  local op = type(old) == "table" and old.player or nil
  if type(op) == "table" and op.name == scan.player.name and op.realm == scan.player.realm then
    if #container == 0 then
      container = in_bags(old.bags)
    end
    if #gear == 0 then
      gear = list(old.gear)
    end
    if not scan.quest_log_read then
      quests = list(old.quests)
    end
  end
  if #container == 0 and #gear == 0 then
    return nil
  end
  return { time = now, player = scan.player, bags = bag_list(container, gear), gear = gear, quests = quests }
end

-- Reads the game and stores the result when merge keeps it. Returns true when NextUpDB.snapshot was written.
function Snap.capture(log_seen)
  NextUpDB = type(NextUpDB) == "table" and NextUpDB or {}
  local snap = Snap.merge(NextUpDB.snapshot, Snap.read(log_seen), time())
  if snap then
    NextUpDB.snapshot = snap
  end
  return snap ~= nil
end

-- ---------------------------------------------------------------- events
local pending, log_seen, away = false, false, false

local function capture_now()
  if not away then
    Snap.capture(log_seen)
  end
end

local function capture_soon()
  if pending then
    return
  end
  if not (C_Timer and C_Timer.After) then
    capture_now()
    return
  end
  pending = true
  C_Timer.After(Snap.DELAY, function()
    pending = false
    capture_now()
  end)
end

local frame = CreateFrame("Frame")
for _, e in ipairs(Snap.EVENTS) do
  pcall(frame.RegisterEvent, frame, e)
end
pcall(frame.RegisterEvent, frame, "PLAYER_LEAVING_WORLD")
frame:SetScript("OnEvent", function(_, event)
  if event == "PLAYER_LEAVING_WORLD" then
    away = true
    return
  end
  if event == "QUEST_LOG_UPDATE" then
    log_seen = true
  elseif event == "PLAYER_ENTERING_WORLD" then
    away = false
    capture_now()
  end
  capture_soon()
end)
