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
--
-- 1.5 adds uiLayout to the same record, written 1s after PLAYER_ENTERING_WORLD, on PLAYER_LOGOUT and on /uiaudit:
--   uiLayout = {
--     time = 1796691897, uiScale = 0.4, screenWidth = 9600, screenHeight = 5400,
--     physWidth = 3840, physHeight = 2160,  -- omitted when GetPhysicalScreenSize is missing
--     elvUIScale = 0.4,                     -- omitted when ElvUI is not loaded
--     frames = {
--       ShiftAB = { left = 4995, bottom = 4, width = 120, height = 30, shown = true, moverShown = false,
--                   anchor = "BOTTOM,ElvUIParent,BOTTOM,255,4" },
--     },
--   }
-- left/bottom/width/height are in UIParent units (value * frame scale / UIParent scale, 1 decimal), so every
-- frame shares one grid. Read-only: frames are measured, never moved, shown or hidden.
-- scripts/check-ui-overlaps.py reads it offline.
-- luacheck: globals GearSnapDB SlashCmdList SLASH_GEARSNAPUIAUDIT1
-- luacheck: read globals GetInventoryItemLink UnitName UnitClass UnitLevel UnitRace UnitFactionGroup
-- luacheck: read globals CreateFrame time GetRealmName GetNormalizedRealmName
-- luacheck: read globals C_QuestLog GetQuestsCompleted C_EquipmentSet
-- luacheck: read globals UIParent ElvUI C_Timer GetScreenWidth GetScreenHeight GetPhysicalScreenSize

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

local function char_key()
  local name = UnitName("player")
  if not name or name == "" then return nil end
  -- On Forever GetRealmName() returns "". Fall back to the normalized name, then a constant.
  local realm = GetRealmName()
  if not realm or realm == "" then
    realm = GetNormalizedRealmName and GetNormalizedRealmName()
  end
  if not realm or realm == "" then
    realm = "Forever"
  end
  return name .. " - " .. realm
end

local function snapshot()
  local key = char_key()
  if not key then return end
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
  -- On a real logout (not /reload) Forever fires PLAYER_LOGOUT after the character's gear,
  -- equipment sets and completed quests are already unloaded, so every slot and quest reads
  -- empty. Keep the last good record instead of overwriting it with that empty read.
  if not has_data(rec) and has_data(GearSnapDB[key]) then
    return
  end
  local old = GearSnapDB[key]
  if type(old) == "table" then
    rec.uiLayout = old.uiLayout
  end
  GearSnapDB[key] = rec
end

-- ---------------------------------------------------------------------------------------------------------------
-- UI layout (1.5): read-only frame geometry for scripts/check-ui-overlaps.py
-- ---------------------------------------------------------------------------------------------------------------

-- Standalone addon and Blizzard frames measured when their global exists.
local STANDALONE_FRAMES = {
  "TrinketManagerBar", "ZygorGuidesViewerFrame", "DetailsBaseFrame1", "MinimapCluster", "BuffFrame", "DebuffFrame",
}

local function round1(v)
  return math.floor(v * 10 + 0.5) / 10
end

-- The frame's rect in UIParent units, or nil when it has no size or position yet.
local function frame_box(f, uiScale)
  local ok, left, bottom, width, height = pcall(f.GetRect, f)
  if not ok or not left or not bottom or not width or not height then return nil end
  local scale_ok, scale = pcall(f.GetEffectiveScale, f)
  if not scale_ok or type(scale) ~= "number" or scale <= 0 then
    scale = uiScale
  end
  local k = scale / uiScale
  return {
    left = round1(left * k), bottom = round1(bottom * k),
    width = round1(width * k), height = round1(height * k),
  }
end

local function is_visible(f)
  if type(f) ~= "table" then return false end
  local ok, visible = pcall(function()
    if f.IsVisible then return f:IsVisible() end
    return f:IsShown()
  end)
  return (ok and visible) and true or false
end

local function point_string(f)
  local ok, s = pcall(function()
    local point, rel, relPoint, x, y = f:GetPoint(1)
    if not point then return nil end
    local relName = rel and rel.GetName and rel:GetName() or "UIParent"
    return string.format("%s,%s,%s,%g,%g", point, relName, relPoint or point, round1(x or 0), round1(y or 0))
  end)
  if ok then return s end
  return nil
end

local function elvui_engine()
  local ok, E = pcall(function()
    if type(ElvUI) == "table" then return ElvUI[1] end
  end)
  if ok and type(E) == "table" then return E end
  return nil
end

local function capture_movers(E, uiScale, frames)
  local movers = E.CreatedMovers
  if type(movers) ~= "table" then return end
  local anchors = type(E.db) == "table" and type(E.db.movers) == "table" and E.db.movers or {}
  for name, info in pairs(movers) do
    pcall(function()
      local mover = _G[name]
      if type(mover) ~= "table" then return end
      local box = frame_box(mover, uiScale)
      if not box then return end
      local parent = (type(info) == "table" and info.parent) or mover.parent
      -- shown: the bar or unit frame the mover controls is on screen in normal play.
      -- moverShown: the mover itself, which is only visible in Toggle Anchors mode.
      box.shown = is_visible(parent)
      box.moverShown = is_visible(mover)
      if type(anchors[name]) == "string" then
        box.anchor = anchors[name]
      end
      frames[name] = box
    end)
  end
end

local function capture_standalone(uiScale, frames)
  for _, name in ipairs(STANDALONE_FRAMES) do
    pcall(function()
      local f = _G[name]
      if type(f) ~= "table" then return end
      local box = frame_box(f, uiScale)
      if not box then return end
      box.shown = is_visible(f)
      box.moverShown = false
      box.anchor = point_string(f)
      frames[name] = box
    end)
  end
end

local function capture_layout()
  local scale_ok, uiScale = pcall(function() return UIParent:GetEffectiveScale() end)
  if not scale_ok or type(uiScale) ~= "number" or uiScale <= 0 then return nil end
  local layout = { time = time(), uiScale = uiScale, frames = {} }
  local screen_ok, w, h = pcall(function() return GetScreenWidth(), GetScreenHeight() end)
  if screen_ok then
    layout.screenWidth, layout.screenHeight = w, h
  end
  local phys_ok, pw, ph = pcall(GetPhysicalScreenSize)
  if phys_ok and type(pw) == "number" and type(ph) == "number" then
    layout.physWidth, layout.physHeight = pw, ph
  end
  local E = elvui_engine()
  if E then
    pcall(function()
      local s = E.db and E.db.general and E.db.general.UIScale
      if type(s) == "number" then layout.elvUIScale = s end
    end)
    pcall(capture_movers, E, uiScale, layout.frames)
  end
  capture_standalone(uiScale, layout.frames)
  return layout
end

-- Visible frame pairs that overlap by more than 1 unit on both axes (before the checker's allowlist).
local function overlap_count(frames)
  local names = {}
  for name, f in pairs(frames) do
    if f.shown then names[#names + 1] = name end
  end
  local count = 0
  for i = 1, #names do
    local a = frames[names[i]]
    for j = i + 1, #names do
      local b = frames[names[j]]
      local w = math.min(a.left + a.width, b.left + b.width) - math.max(a.left, b.left)
      local h = math.min(a.bottom + a.height, b.bottom + b.height) - math.max(a.bottom, b.bottom)
      if w > 1 and h > 1 then count = count + 1 end
    end
  end
  return count
end

local function save_layout()
  local key = char_key()
  if not key then return nil end
  local layout = capture_layout()
  if not layout then return nil end
  local rec = GearSnapDB[key]
  if type(rec) ~= "table" then
    rec = {}
    GearSnapDB[key] = rec
  end
  -- Like the gear guard above: a read with no frames at all never replaces one that had frames.
  local prev = rec.uiLayout
  if next(layout.frames) == nil and type(prev) == "table" and type(prev.frames) == "table" and next(prev.frames) then
    return prev
  end
  rec.uiLayout = layout
  return layout
end

local function on_event(_, event)
  snapshot()
  if event == "PLAYER_ENTERING_WORLD" then
    -- Give ElvUI and other addons a moment to finish laying out their frames.
    if C_Timer and C_Timer.After then
      C_Timer.After(1, save_layout)
    else
      save_layout()
    end
  elseif event == "PLAYER_LOGOUT" then
    save_layout()
  end
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
frame:RegisterEvent("EQUIPMENT_SETS_CHANGED")
frame:RegisterEvent("PLAYER_LOGOUT")
frame:SetScript("OnEvent", on_event)

if SlashCmdList then
  SLASH_GEARSNAPUIAUDIT1 = "/uiaudit"
  SlashCmdList.GEARSNAPUIAUDIT = function()
    local layout = save_layout()
    if not layout then
      print("GearSnap: UI layout not captured")
      return
    end
    local n = 0
    for _ in pairs(layout.frames) do n = n + 1 end
    print(string.format("GearSnap: captured %d frames, %d visible overlaps", n, overlap_count(layout.frames)))
  end
end
