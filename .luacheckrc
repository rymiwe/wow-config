-- KeyKit luacheck config (WoW: Forever addon, Lua 5.1 dialect).
std = "lua51"
max_line_length = 120

-- Generated Profiles.lua is one bind per long line; length is not actionable there.
files["_forever_/Interface/AddOns/KeyKit/Profiles.lua"] = {
  max_line_length = false,
}

globals = {
  -- SavedVariables
  "KeyKitDB",
  "KeyKitCharDB",
  -- Slash commands
  "SLASH_KEYKIT1",
  "SLASH_KEYKIT2",
  "SlashCmdList",
  -- WoW frame / UI
  "CreateFrame",
  "UIParent",
  "UISpecialFrames",
  "DEFAULT_CHAT_FRAME",
  "BackdropTemplateMixin",
  "ChatFontNormal",
  -- WoW API used by KeyKit
  "UnitName",
  "UnitClass",
  "UnitLevel",
  "GetRealmName",
  "InCombatLockdown",
  "RegisterStateDriver",
  "SetBinding",
  "SetBindingSpell",
  "SetBindingItem",
  "SetBindingMacro",
  "SetBindingClick",
  "GetBindingAction",
  "GetBindingKey",
  "GetCurrentBindingSet",
  "SaveBindings",
  "GetActionInfo",
  "PlaceAction",
  "PickupAction",
  "ClearCursor",
  "GetCursorInfo",
  "PickupSpell",
  "PickupItem",
  "PickupMacro",
  "GetSpellInfo",
  "IsPlayerSpell",
  "GetMacroInfo",
  "GetMacroIndexByName",
  "GetNumMacros",
  "CreateMacro",
  "MAX_ACCOUNT_MACROS",
  "C_Spell",
  "C_Item",
  "C_SpellBook",
  "C_Timer",
  "Enum",
  "ElvUI",
  -- OPie (OptionalDeps; Rings.lua)
  "OPie",
  -- Chat dock (CouchUI.lua)
  "FCF_DockFrame",
  "FCF_DockUpdate",
  "CHAT_FRAMES",
  "ChatFrame1",
  "GeneralDockManager",
  "RightChatPanel",
  "RightChatToggleButton",
  "RightChatDataPanel",
  -- TSM / profession frames (CouchUI.lua)
  "TSM",
  "TSM_API",
  "AuctionFrame",
  "AuctionHouseFrame",
  "TradeSkillFrame",
  "CraftFrame",
  "ClassTrainerFrame",
  -- Zygor (CouchUI.lua)
  "ZygorGuidesViewerForeverSettings",
  "ZygorGuidesViewerClassicSettings",
  "ZygorGuidesViewerSettings",
  "ZygorGuidesViewerFrame",
  "ZGV",
  "ElvUIParent",
  "C_AddOns",
  "IsAddOnLoaded",
  -- WoW Lua helpers
  "date",
  "debugstack",
  "tinsert",
  "hooksecurefunc",
}
