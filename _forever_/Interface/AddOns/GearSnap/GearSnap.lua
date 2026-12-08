-- GearSnap: write the equipped item links to GearSnapDB, nothing else.
--
-- GearSnapDB["Name - Realm"] = {
--   level = 40, class = "PALADIN", time = 1796691897,
--   slots = { [1] = "|cff...|Hitem:...|h[Name]|h|r", [2] = false, ... [19] = ... },
-- }
-- An empty slot is stored as false so a missing key never means "unknown".
-- Offline tools (tools/ah-upgrades) read this file from SavedVariables.
-- luacheck: globals GearSnapDB
-- luacheck: read globals GetInventoryItemLink UnitName UnitClass UnitLevel GetRealmName CreateFrame time

GearSnapDB = GearSnapDB or {}

local FIRST_SLOT, LAST_SLOT = 1, 19

local function snapshot()
  local name, realm = UnitName("player"), GetRealmName()
  if not name or not realm or realm == "" then return end
  local slots = {}
  for slot = FIRST_SLOT, LAST_SLOT do
    slots[slot] = GetInventoryItemLink("player", slot) or false
  end
  local _, classToken = UnitClass("player")
  GearSnapDB[name .. " - " .. realm] = {
    level = UnitLevel("player"),
    class = classToken,
    time = time(),
    slots = slots,
  }
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
frame:RegisterEvent("PLAYER_LOGOUT")
frame:SetScript("OnEvent", snapshot)
