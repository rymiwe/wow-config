-- KeyKit couch UI: fold Loot / Trade into the left chat dock.
-- Forever-safe login hook. Hides the right chat panel; left size stays.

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

local boot = CreateFrame("Frame")
boot:RegisterEvent("PLAYER_LOGIN")
boot:SetScript("OnEvent", function()
  C_Timer.After(0.5, DockChats)
  C_Timer.After(2, DockChats)
end)
