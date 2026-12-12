-- GearSnap: write the equipped item links to GearSnapDB, nothing else.
--
-- GearSnapDB["Name - Realm"] = {
--   level = 40, class = "PALADIN", race = "Scourge", faction = "Horde",
--   time = 1796691897,
--   completedQuests = { 96078, ... },  -- sorted unique quest ids; omitted on older snapshots
--   slots = { [1] = "|cff...|Hitem:...|h[Name]|h|r", [2] = false, ... [19] = ... },
--   sets = {  -- 1.3+; omitted when C_EquipmentSet is missing or on older snapshots
--     ["Holy"] = { [1] = 12345, [2] = false, ... },  -- item id, item link, or false
--   },
-- }
-- An empty slot is stored as false so a missing key never means "unknown".
-- Offline tools (tools/ah-upgrades) read this file from SavedVariables.
-- luacheck: globals GearSnapDB
-- luacheck: read globals GetInventoryItemLink UnitName UnitClass UnitLevel UnitRace UnitFactionGroup
-- luacheck: read globals CreateFrame time GetRealmName GetNormalizedRealmName
-- luacheck: read globals C_QuestLog GetQuestsCompleted C_EquipmentSet

GearSnapDB = GearSnapDB or {}

local FIRST_SLOT, LAST_SLOT = 1, 19

local function completed_quest_ids()
  local ids = {}
  local seen = {}
  local function add(id)
    id = tonumber(id)
    if id and not seen[id] then
      seen[id] = true
      ids[#ids + 1] = id
    end
  end
  local ok, result = pcall(function()
    if C_QuestLog and C_QuestLog.GetAllCompletedQuestIDs then
      return C_QuestLog.GetAllCompletedQuestIDs()
    end
  end)
  if ok and type(result) == "table" then
    for _, id in pairs(result) do
      add(id)
    end
  else
    ok, result = pcall(function()
      if GetQuestsCompleted then
        return GetQuestsCompleted()
      end
    end)
    if ok and type(result) == "table" then
      -- Classic-style map: [questId] = true
      for id, done in pairs(result) do
        if done then
          add(id)
        end
      end
    end
  end
  table.sort(ids)
  return ids
end

local function equipment_set_slots(setID)
  local slots = {}
  for slot = FIRST_SLOT, LAST_SLOT do
    slots[slot] = false
  end
  local ok, ids = pcall(function()
    if C_EquipmentSet and C_EquipmentSet.GetItemIDs then
      return C_EquipmentSet.GetItemIDs(setID)
    end
  end)
  if ok and type(ids) == "table" then
    for slot = FIRST_SLOT, LAST_SLOT do
      local v = ids[slot]
      if type(v) == "number" and v > 1 then
        slots[slot] = v
      else
        slots[slot] = false
      end
    end
    return slots
  end
  ok, ids = pcall(function()
    if C_EquipmentSet and C_EquipmentSet.GetItemLocations then
      return C_EquipmentSet.GetItemLocations(setID)
    end
  end)
  if not (ok and type(ids) == "table") then
    return slots
  end
  for slot = FIRST_SLOT, LAST_SLOT do
    local loc = ids[slot]
    if type(loc) == "number" and loc > 1 then
      -- Prefer a live inventory link when the location is the paperdoll slot itself.
      local link_ok, link = pcall(GetInventoryItemLink, "player", slot)
      if link_ok and type(link) == "string" and link ~= "" then
        slots[slot] = link
      else
        slots[slot] = false
      end
    else
      slots[slot] = false
    end
  end
  return slots
end

local function equipment_sets()
  local out = {}
  local ok, setIDs = pcall(function()
    if C_EquipmentSet and C_EquipmentSet.GetEquipmentSetIDs then
      return C_EquipmentSet.GetEquipmentSetIDs()
    end
  end)
  if not (ok and type(setIDs) == "table") then
    return nil
  end
  for _, setID in pairs(setIDs) do
    local info_ok, name = pcall(function()
      if C_EquipmentSet and C_EquipmentSet.GetEquipmentSetInfo then
        return C_EquipmentSet.GetEquipmentSetInfo(setID)
      end
    end)
    if info_ok and type(name) == "string" and name ~= "" then
      out[name] = equipment_set_slots(setID)
    end
  end
  return out
end

-- True when a record holds any worn item, set item or completed quest.
local function has_data(rec)
  if type(rec) ~= "table" then return false end
  if type(rec.completedQuests) == "table" and #rec.completedQuests > 0 then return true end
  if type(rec.slots) == "table" then
    for slot = FIRST_SLOT, LAST_SLOT do
      if rec.slots[slot] then return true end
    end
  end
  if type(rec.sets) == "table" then
    for _, set in pairs(rec.sets) do
      if type(set) == "table" then
        for slot = FIRST_SLOT, LAST_SLOT do
          if set[slot] then return true end
        end
      end
    end
  end
  return false
end

local function snapshot()
  local name = UnitName("player")
  if not name or name == "" then return end
  -- On Forever GetRealmName() returns "". Fall back to the normalized name, then a constant.
  local realm = GetRealmName()
  if not realm or realm == "" then
    realm = GetNormalizedRealmName and GetNormalizedRealmName()
  end
  if not realm or realm == "" then
    realm = "Forever"
  end
  local slots = {}
  for slot = FIRST_SLOT, LAST_SLOT do
    slots[slot] = GetInventoryItemLink("player", slot) or false
  end
  local _, classToken = UnitClass("player")
  local _, raceToken = UnitRace("player")
  local faction = UnitFactionGroup("player")
  local rec = {
    level = UnitLevel("player"),
    class = classToken,
    race = raceToken,
    faction = faction,
    completedQuests = completed_quest_ids(),
    time = time(),
    slots = slots,
  }
  local sets = equipment_sets()
  if sets ~= nil then
    rec.sets = sets
  end
  local key = name .. " - " .. realm
  -- On a real logout (not /reload) Forever fires PLAYER_LOGOUT after the character's gear,
  -- equipment sets and completed quests are already unloaded, so every slot and quest reads
  -- empty. Keep the last good record instead of overwriting it with that empty read.
  if not has_data(rec) and has_data(GearSnapDB[key]) then
    return
  end
  GearSnapDB[key] = rec
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
frame:RegisterEvent("EQUIPMENT_SETS_CHANGED")
frame:RegisterEvent("PLAYER_LOGOUT")
frame:SetScript("OnEvent", snapshot)
