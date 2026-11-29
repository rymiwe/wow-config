-- KeyKit couch UI: chat dock, TSM task-list gate, Zygor one-time minimap placement.
-- Forever-safe login hooks. No-op when the target addon or frame is missing.
local _, ns = ...

---------------------------------------------------------------------------
-- Chat dock: close the unused chat slots, then dock only Loot / Trade.
-- The client always has NUM_CHAT_WINDOWS (10) chat slots. Unused ones are
-- hidden and unnamed (the tab says "Chat 6" ... "Chat 10"). Docking every
-- CHAT_FRAMES entry (KeyKit 1.10-1.14) showed those slots and Voice as tabs
-- and saved them docked in chat-cache.txt, so they came back every login.
-- Anniversary ElvUIFixes prunes the same way. Never open or reset a chat
-- window here; only close empty spare slots and dock by name.
---------------------------------------------------------------------------
local DOCK_CHAT_NAMES = { ["loot / trade"] = true, ["loot"] = true, ["trade"] = true }
local SPARE_CHAT_NAMES = { ["voice"] = true }
local warnedNoLootChat = false

-- Lower-case, trimmed window name; "" when unnamed, nil when unknown.
local function ChatWindowKey(index)
  if not FCF_GetChatWindowInfo then return nil end
  local name = FCF_GetChatWindowInfo(index)
  if type(name) ~= "string" then return "" end
  return (name:match("^%s*(.-)%s*$") or ""):lower()
end

-- True only when the window has no message groups and no channels.
local function ChatWindowEmpty(index)
  if not GetChatWindowMessages or not GetChatWindowChannels then return false end
  return select("#", GetChatWindowMessages(index)) == 0
     and select("#", GetChatWindowChannels(index)) == 0
end

-- Spare slot: unnamed, default "Chat N", or Voice, and empty. Never 1 or 2.
local function IsSpareChatWindow(index)
  if index <= 2 then return false end
  local key = ChatWindowKey(index)
  if key == nil then return false end
  if key ~= "" and not key:match("^chat %d+$") and not SPARE_CHAT_NAMES[key] then
    return false
  end
  return ChatWindowEmpty(index)
end

local function PruneSpareChatWindows()
  if not FCF_Close then return end
  for index = (NUM_CHAT_WINDOWS or 10), 3, -1 do
    local chat = _G["ChatFrame" .. index]
    if chat and (chat.isDocked or chat:IsShown()) and IsSpareChatWindow(index) then
      pcall(FCF_Close, chat)
    end
  end
end

local function FindLootChat()
  for index = 2, (NUM_CHAT_WINDOWS or 10) do
    local key = ChatWindowKey(index)
    if key and DOCK_CHAT_NAMES[key] then
      local chat = _G["ChatFrame" .. index]
      if chat then return chat end
    end
  end
  return nil
end

local function DockChats()
  if not FCF_DockFrame then return end
  PruneSpareChatWindows()
  local loot = FindLootChat()
  if loot then
    if not loot.isDocked then FCF_DockFrame(loot) end
  elseif not warnedNoLootChat then
    warnedNoLootChat = true
    print("|cff33ff99KeyKit|r: no Loot / Trade chat window found; chat tabs left as they are.")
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
-- Zygor viewer: placed ONCE per character just above the ElvUI minimap.
--
-- Zygor drags ZygorGuidesViewerFrameMaster (parent of ZGV.Frame) and saves
-- it as ZGV.db.profile.frame_anchor = { point, nil, relPoint, x, y } against
-- UIParent (Zygor Functions.lua SaveFrameAnchor / SetFrameAnchor). KeyKit
-- puts the master's BOTTOMRIGHT ZYGOR_GAP above the minimap holder's
-- TOPRIGHT, converts that to UIParent offsets (so it follows the minimap at
-- any UI scale), writes it in Zygor's own format with resizeup (grows up),
-- then sets KeyKitCharDB.zygorPlaced and never touches Zygor on login again.
-- No hooks and no repeated SetPoint: Zygor owns the frame and saves your
-- drags. /kk zygor re-snaps on demand (and re-saves).
---------------------------------------------------------------------------
local ZYGOR_NAMES = {
  "ZygorGuidesViewerForever",
  "ZygorGuidesViewerClassicTBCAnniv",
  "ZygorGuidesViewerClassic",
  "ZygorGuidesViewer",
}

local function ZygorSV()
  return _G.ZygorGuidesViewerForeverSettings
      or _G.ZygorGuidesViewerClassicSettings
      or _G.ZygorGuidesViewerSettings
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

local ZYGOR_GAP = 4
local ZYGOR_HOLDERS = { "ElvUI_MinimapHolder", "MMHolder", "Minimap" }

local function MinimapHolder()
  for _, n in ipairs(ZYGOR_HOLDERS) do
    local f = _G[n]
    if f and f.GetRight and f:GetRight() and f:GetTop() then return f end
  end
end

-- Place the viewer above the minimap and save it Zygor's way. True on success.
local function SnapZygor()
  local zgv = _G.ZGV
  if not (zgv and zgv.db and zgv.db.profile and zgv.Frame) then return false end
  local master = _G.ZygorGuidesViewerFrameMaster or zgv.Frame:GetParent()
  local holder = MinimapHolder()
  if not (master and master ~= UIParent and master.ClearAllPoints and holder) then
    return false
  end
  local hs, ms = holder:GetEffectiveScale(), master:GetEffectiveScale()
  local screenRight = UIParent:GetRight() * UIParent:GetEffectiveScale()
  local x = (holder:GetRight() * hs - screenRight) / ms
  local y = holder:GetTop() * hs / ms + ZYGOR_GAP
  local anchor = { "BOTTOMRIGHT", nil, "BOTTOMRIGHT", x, y }
  zgv.db.profile.resizeup = true
  zgv.db.profile.frame_anchor = anchor
  master:ClearAllPoints()
  master:SetPoint("BOTTOMRIGHT", UIParent, "BOTTOMRIGHT", x, y)
  KeyKitCharDB = KeyKitCharDB or {}
  KeyKitCharDB.zygorPlaced = true
  return true
end
ns.SnapZygor = SnapZygor

-- Login: only until the first successful placement for this character.
local function StartZygor()
  if KeyKitCharDB and KeyKitCharDB.zygorPlaced then return end
  if not ZygorInstalled() then return end
  local attempts = 0
  local function try()
    if KeyKitCharDB and KeyKitCharDB.zygorPlaced then return end
    attempts = attempts + 1
    if SnapZygor() then return end
    if attempts < 10 then C_Timer.After(1, try) end
  end
  -- Wait for Zygor's own frame_anchor restore and ElvUI's minimap layout.
  C_Timer.After(3, try)
end

-- Zygor quest-item bar (ZygorGuidesViewer_ActionBar = ZGV.ActionBar.Frame): keep it
-- on the guide window's left side (toward screen center), top edges aligned. Zygor's
-- own snapped spot is above the window's top edge, which ends up on the step rows once
-- the viewer grows upward. Anchored to UIParent at the window's current coordinates,
-- like Zygor does, never to the window itself: a secure frame anchored to the viewer
-- would make Zygor's own viewer moves blocked in combat. Re-applied from hooks only
-- (no timer); in combat it is queued until PLAYER_REGEN_ENABLED. Zygor's saved
-- actionbar_anchor and frame_anchor are left alone.
local ITEMBAR_GAP = 4
local itemBarPending = false
local itemBarTableHooked = false
local itemBarFrameHooked = false

local function PlaceZygorItemBar()
  local zgv = _G.ZGV
  local bar = zgv and zgv.ActionBar and zgv.ActionBar.Frame
  local guide = zgv and zgv.Frame
  if not (bar and guide and bar.SetPoint) then return end
  if InCombatLockdown() then
    itemBarPending = true
    return
  end
  local left, top = guide:GetLeft(), guide:GetTop()
  if not (left and top) then return end
  itemBarPending = false
  local gs, bs = guide:GetEffectiveScale(), bar:GetEffectiveScale()
  bar:ClearAllPoints()
  bar:SetPoint("TOPRIGHT", UIParent, "BOTTOMLEFT", left * gs / bs - ITEMBAR_GAP, top * gs / bs)
end

local function HookZygorItemBarFrames()
  if itemBarFrameHooked then return end
  local zgv = _G.ZGV
  local guide = zgv and zgv.Frame
  local master = guide and guide.GetParent and guide:GetParent()
  if not (master and master ~= UIParent) then return end
  itemBarFrameHooked = true
  guide:HookScript("OnSizeChanged", PlaceZygorItemBar)   -- viewer grows/shrinks
  hooksecurefunc(master, "SetPoint", PlaceZygorItemBar)   -- frame_anchor restore, flip, /kk zygor
  if type(guide.ResetWindow) == "function" then
    hooksecurefunc(guide, "ResetWindow", PlaceZygorItemBar) -- Zygor's reset re-anchors the bar on top
  end
end

local function HookZygorItemBar()
  local zgv = _G.ZGV
  local ab = zgv and zgv.ActionBar
  if not ab then return end
  if not itemBarTableHooked then
    itemBarTableHooked = true
    if type(ab.SavePosition) == "function" then
      hooksecurefunc(ab, "SavePosition", PlaceZygorItemBar)   -- Zygor's own bar placement
    end
    if type(ab.SetScale) == "function" then
      hooksecurefunc(ab, "SetScale", PlaceZygorItemBar)       -- bar scale changes the offsets
    end
    if type(ab.Initialise) == "function" then
      hooksecurefunc(ab, "Initialise", function()            -- bar frame created
        HookZygorItemBarFrames()
        PlaceZygorItemBar()
      end)
    end
    if type(zgv.ReanchorFrame) == "function" then
      hooksecurefunc(zgv, "ReanchorFrame", PlaceZygorItemBar) -- resizeup flip
    end
    if type(zgv.AlignFrame) == "function" then
      hooksecurefunc(zgv, "AlignFrame", PlaceZygorItemBar)    -- end of viewer drag
    end
  end
  HookZygorItemBarFrames()
  PlaceZygorItemBar()
end

local itemBarEvents = CreateFrame("Frame")
itemBarEvents:RegisterEvent("PLAYER_REGEN_ENABLED")
itemBarEvents:SetScript("OnEvent", function()
  if itemBarPending then PlaceZygorItemBar() end
end)

local boot = CreateFrame("Frame")
boot:RegisterEvent("PLAYER_LOGIN")
boot:RegisterEvent("ADDON_LOADED")
boot:SetScript("OnEvent", function(_, event, name)
  if event == "ADDON_LOADED" then
    if name == "Blizzard_AuctionUI" or name == "Blizzard_AuctionHouseUI"
       or name == "TradeSkillMaster" or (name and name:find("TradeSkillMaster", 1, true)) then
      HookTSMTaskList()
    end
    if name == "ZygorGuidesViewerForever" then HookZygorItemBar() end
    return
  end
  C_Timer.After(0.5, DockChats)
  C_Timer.After(2, DockChats)
  HookTSMTaskList()
  StartZygor()
  HookZygorItemBar()
end)
