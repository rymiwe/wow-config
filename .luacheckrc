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
  "GetPhysicalScreenSize",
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
  "IsSpellKnown",
  "GetMacroInfo",
  "GetMacroIndexByName",
  "GetNumMacros",
  "CreateMacro",
  "EditMacro",
  "MAX_ACCOUNT_MACROS",
  "MAX_CHARACTER_MACROS",
  "C_MountJournal",
  "C_Spell",
  "C_Item",
  "C_SpellBook",
  "C_Timer",
  "C_SpecializationInfo",
  "C_ClassTalents",
  "C_Traits",
  "Enum",
  "ElvUI",
  -- OPie (OptionalDeps; Rings.lua)
  "OPie",
  -- Chat dock (CouchUI.lua)
  "FCF_DockFrame",
  "FCF_DockUpdate",
  "FCF_Close",
  "FCF_GetChatWindowInfo",
  "GetChatWindowMessages",
  "GetChatWindowChannels",
  "NUM_CHAT_WINDOWS",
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
  "GetTime",
}

-- ConfigSync (_forever_/Interface/AddOns/ConfigSync) and its plain-Lua test.
files["_forever_/Interface/AddOns/ConfigSync"] = {
  globals = { "ConfigSyncDB", "SLASH_CONFIGSYNC1", "SLASH_CONFIGSYNC2", "TrinketManagerDB", "CheapUpgrades" },
  read_globals = {
    "DisableAddOn", "GetAddOnInfo", "time", "date", "TrinketManagerBar",
    "Details", "ElvUI_MinimapHolder", "Minimap", "ZygorGuidesViewerFrame", "ElvAB_4", "ElvAB_5", "ElvAB_9", "ElvAB_10",
  },
}
files["scripts/test-config-sync.lua"] = {
  globals = {
    "print", "time", "SlashCmdList", "C_Timer", "CreateFrame", "C_AddOns",
    "ConfigSyncDB", "CheapUpgradesDB", "AIQuestHelperDB", "TradeSkillMasterDB",
    "TrinketManagerDB", "TrinketManagerBar", "CheapUpgrades",
    "Details", "ElvUI_MinimapHolder", "Minimap", "ZygorGuidesViewerFrame", "ElvAB_4", "ElvAB_5", "ElvAB_9", "ElvAB_10",
  },
}
