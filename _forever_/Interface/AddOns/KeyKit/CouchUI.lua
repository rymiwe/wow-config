-- KeyKit couch UI: chat dock and TSM task-list gate.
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

local boot = CreateFrame("Frame")
boot:RegisterEvent("PLAYER_LOGIN")
boot:RegisterEvent("ADDON_LOADED")
boot:SetScript("OnEvent", function(_, event, name)
  if event == "ADDON_LOADED" then
    if name == "Blizzard_AuctionUI" or name == "Blizzard_AuctionHouseUI"
       or name == "TradeSkillMaster" or (name and name:find("TradeSkillMaster", 1, true)) then
      HookTSMTaskList()
    end
    return
  end
  C_Timer.After(0.5, DockChats)
  C_Timer.After(2, DockChats)
  HookTSMTaskList()
end)
