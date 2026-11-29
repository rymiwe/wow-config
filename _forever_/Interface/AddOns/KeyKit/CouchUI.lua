-- KeyKit couch UI: chat dock, TSM task-list gate, Zygor corner anchor.
-- Forever-safe login hooks. No-op when the target addon or frame is missing.

local function DockChats()
  if not FCF_DockFrame then return end
  for _, frameName in ipairs(CHAT_FRAMES or {}) do
    local chat = _G[frameName]
    if chat and chat ~= ChatFrame1 then
      if not chat.isDocked then
        FCF_DockFrame(chat)
      end
    end
  end
  if FCF_DockUpdate then FCF_DockUpdate() end
  if GeneralDockManager and ChatFrame1 then
    GeneralDockManager.primary = ChatFrame1
  end
  if RightChatPanel then
    RightChatPanel:SetAlpha(0)
    RightChatPanel:EnableMouse(false)
  end
  if RightChatToggleButton then
    RightChatToggleButton:SetAlpha(0)
    RightChatToggleButton:EnableMouse(false)
  end
  if RightChatDataPanel then
    RightChatDataPanel:SetAlpha(0)
    RightChatDataPanel:EnableMouse(false)
  end
end

---------------------------------------------------------------------------
-- TSM Task List: show only at the Auction House or a profession / trainer.
---------------------------------------------------------------------------
local tsmHooked = false

local function FindTSMTaskList()
  -- TradeSkillMaster exposes the frame via TaskListUI; name varies by build.
  if TSM and TSM.UI and TSM.UI.TaskListUI then
    local ui = TSM.UI.TaskListUI
    if type(ui.GetFrame) == "function" then
      local ok, frame = pcall(ui.GetFrame, ui)
      if ok and frame then return frame end
    end
    if ui.frame then return ui.frame end
  end
  for _, name in ipairs({
    "TSMTaskListFrame", "TSMTaskListUI", "TSM_TaskListFrame",
  }) do
    local f = _G[name]
    if f then return f end
  end
  return nil
end

local function TSMShouldShow()
  if AuctionFrame and AuctionFrame:IsShown() then return true end
  if AuctionHouseFrame and AuctionHouseFrame:IsShown() then return true end
  if TradeSkillFrame and TradeSkillFrame:IsShown() then return true end
  if CraftFrame and CraftFrame:IsShown() then return true end
  if ClassTrainerFrame and ClassTrainerFrame:IsShown() then return true end
  return false
end

local function SyncTSMTaskList()
  local frame = FindTSMTaskList()
  if not frame then return end
  if TSMShouldShow() then
    if frame.Show then frame:Show() end
  else
    if frame.Hide then frame:Hide() end
  end
end

local function HookTSMTaskList()
  if tsmHooked then return end
  if not FindTSMTaskList() and not TSM and not TSM_API then return end
  tsmHooked = true
  local events = {
    "AUCTION_HOUSE_SHOW", "AUCTION_HOUSE_CLOSED",
    "TRADE_SKILL_SHOW", "TRADE_SKILL_CLOSE",
    "CRAFT_SHOW", "CRAFT_CLOSE",
    "TRAINER_SHOW", "TRAINER_CLOSED",
    "PLAYER_ENTERING_WORLD",
  }
  local f = CreateFrame("Frame")
  for _, e in ipairs(events) do
    pcall(f.RegisterEvent, f, e)
  end
  f:SetScript("OnEvent", function()
    C_Timer.After(0.1, SyncTSMTaskList)
  end)
  C_Timer.After(1, SyncTSMTaskList)
  C_Timer.After(3, SyncTSMTaskList)
end

---------------------------------------------------------------------------
-- Zygor viewer: bottom-right corner, grows up, clear of the bar cluster.
--
-- At UIScale 0.75 on 1920x1080 the UI parent is 2560x1920 units (1920/0.75).
-- Formless bar cluster: four 231-wide blocks, 3 apart = 933 wide, centers at
-- ±117 / ±351, so the right edge sits at 351 + 115.5 = 466.5 from center
-- (screen x = 1280 + 466.5 = 1746.5). That leaves 2560 - 1746.5 = 813.5 units
-- on the right for minimap (~200) + Zygor. Minimap is already
-- BOTTOMRIGHT,-4,49. Zygor anchors BOTTOMRIGHT,-280,260 (left of minimap,
-- above the utility row / chat), resizeup so it grows up.
---------------------------------------------------------------------------
local ZYGOR_NAMES = {
  "ZygorGuidesViewerForever",
  "ZygorGuidesViewerClassicTBCAnniv",
  "ZygorGuidesViewerClassic",
  "ZygorGuidesViewer",
}
local ZYGOR_ANCHOR = { "BOTTOMRIGHT", "BOTTOMRIGHT", -280, 260 }

local function ZygorSV()
  return _G.ZygorGuidesViewerForeverSettings
      or _G.ZygorGuidesViewerClassicSettings
      or _G.ZygorGuidesViewerSettings
end

local function ApplyZygorAnchor()
  local sv = ZygorSV()
  if not sv or type(sv) ~= "table" then return false end
  sv.char = sv.char or {}
  local name = UnitName("player")
  local realm = GetRealmName()
  local keys = { name }
  if realm and realm ~= "" then
    keys[#keys + 1] = name .. " - " .. realm
  end
  for _, key in ipairs(keys) do
    sv.char[key] = sv.char[key] or {}
    sv.char[key].resizeup = true
    sv.char[key].frame_anchor = {
      ZYGOR_ANCHOR[1], nil, ZYGOR_ANCHOR[2], ZYGOR_ANCHOR[3], ZYGOR_ANCHOR[4],
    }
  end
  local viewer = _G.ZygorGuidesViewerFrame or (_G.ZGV and _G.ZGV.Frame)
  if viewer and viewer.ClearAllPoints then
    local parent = ElvUIParent or UIParent
    viewer:ClearAllPoints()
    viewer:SetPoint(ZYGOR_ANCHOR[1], parent, ZYGOR_ANCHOR[2], ZYGOR_ANCHOR[3], ZYGOR_ANCHOR[4])
  end
  return true
end

local function ZygorInstalled()
  if ZygorSV() then return true end
  for _, n in ipairs(ZYGOR_NAMES) do
    if C_AddOns and C_AddOns.IsAddOnLoaded and C_AddOns.IsAddOnLoaded(n) then
      return true
    end
    if IsAddOnLoaded and IsAddOnLoaded(n) then
      return true
    end
  end
  return false
end

local function StartZygor()
  if not ZygorInstalled() then return end
  if ApplyZygorAnchor() then return end
  local attempts = 0
  local function retry()
    attempts = attempts + 1
    if ApplyZygorAnchor() then return end
    if attempts < 5 then C_Timer.After(1, retry) end
  end
  C_Timer.After(1, retry)
end

local boot = CreateFrame("Frame")
boot:RegisterEvent("PLAYER_LOGIN")
boot:RegisterEvent("ADDON_LOADED")
boot:SetScript("OnEvent", function(_, event, name)
  if event == "ADDON_LOADED" then
    if name == "Blizzard_AuctionUI" or name == "Blizzard_AuctionHouseUI"
       or name == "TradeSkillMaster" or (name and name:find("TradeSkillMaster", 1, true)) then
      HookTSMTaskList()
    end
    for _, z in ipairs(ZYGOR_NAMES) do
      if name == z then StartZygor() end
    end
    return
  end
  C_Timer.After(0.5, DockChats)
  C_Timer.After(2, DockChats)
  HookTSMTaskList()
  StartZygor()
end)
