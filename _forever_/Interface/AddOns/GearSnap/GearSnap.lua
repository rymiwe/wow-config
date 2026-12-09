-- GearSnap: write the equipped item links to GearSnapDB, nothing else.
--
-- GearSnapDB["Name - Realm"] = {
--   level = 40, class = "PALADIN", race = "Scourge", faction = "Horde",
--   time = 1796691897,
--   completedQuests = { 96078, ... },  -- sorted unique quest ids; omitted on older snapshots
--   slots = { [1] = "|cff...|Hitem:...|h[Name]|h|r", [2] = false, ... [19] = ... },
-- }
-- An empty slot is stored as false so a missing key never means "unknown".
-- Offline tools (tools/ah-upgrades) read this file from SavedVariables.
-- luacheck: globals GearSnapDB
-- luacheck: read globals GetInventoryItemLink UnitName UnitClass UnitLevel UnitRace UnitFactionGroup
-- luacheck: read globals CreateFrame time GetRealmName GetNormalizedRealmName
-- luacheck: read globals C_QuestLog GetQuestsCompleted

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
  GearSnapDB[name .. " - " .. realm] = {
    level = UnitLevel("player"),
    class = classToken,
    race = raceToken,
    faction = faction,
    completedQuests = completed_quest_ids(),
    time = time(),
    slots = slots,
  }
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
frame:RegisterEvent("PLAYER_LOGOUT")
frame:SetScript("OnEvent", snapshot)
