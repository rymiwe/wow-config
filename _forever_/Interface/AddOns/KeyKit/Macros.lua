-- KeyKit Macros: per-character Smart Z, mount, mouseover dispel and CC, and
-- Spell Lock for the opt-in Optimal profiles. One press, one cast.
local _, ns = ...
ns.Macros = ns.Macros or {}

local SMART = {
  DRUID = true, MAGE = true, WARLOCK = true,
  WARRIOR = true, PRIEST = true, HUNTER = true, ROGUE = true, SHAMAN = true,
  PALADIN = true,
}
-- Z ("Mount") on an Optimal profile, per class. Druid has Smart Z instead.
local MOUNT_MACRO = {
  MAGE = "KK_ZMAGE", WARLOCK = "KK_ZLOCK", WARRIOR = "KK_ZWAR", PRIEST = "KK_ZPRIEST",
  HUNTER = "KK_ZHUNTER", ROGUE = "KK_ZROGUE", SHAMAN = "KK_ZSHAMAN",
  PALADIN = "KK_ZPAL",
}
-- Mouseover macros (macro name -> spell). Help: a friend, else you. Harm: an
-- enemy under the mouse, else your target.
local HELP_MACROS = {
  KK_CUREPOISONMO = "Cure Poison",
  KK_ABOLISHPOISONMO = "Abolish Poison",
  KK_DECURSEMO = "Remove Lesser Curse",
  KK_DISPELMO = "Dispel Magic",
  KK_CUREDISEASEMO = "Cure Disease",
  KK_ABOLISHDISMO = "Abolish Disease",
}
local HARM_MACROS = {
  KK_POLYMO = "Polymorph",
  KK_FEARMO = "Fear",
  KK_PURGEMO = "Purge",
}
local ICON = "INV_MISC_QUESTIONMARK"

local function Print(msg)
  local line = "KeyKit: " .. msg
  if DEFAULT_CHAT_FRAME and DEFAULT_CHAT_FRAME.AddMessage then
    DEFAULT_CHAT_FRAME:AddMessage(line)
  else
    print(line)
  end
end

local function Known(name)
  if ns.KnownSpell then return ns.KnownSpell(name) end
  if C_Spell and C_Spell.GetSpellInfo then
    local info = C_Spell.GetSpellInfo(name)
    if info and info.spellID and (not IsPlayerSpell or IsPlayerSpell(info.spellID)) then
      return info.spellID
    end
  end
  return nil
end

local function ZSafe()
  return KeyKitCharDB and KeyKitCharDB.zsafe == true
end

function ns.Macros.MountName()
  local db = KeyKitCharDB
  if db and type(db.mount) == "string" and db.mount ~= "" then
    return db.mount
  end
  local _, class = UnitClass("player")
  if class == "WARLOCK" then
    if Known("Summon Dreadsteed") then return "Summon Dreadsteed" end
    if Known("Summon Felsteed") then return "Summon Felsteed" end
  elseif class == "PALADIN" then
    if Known("Summon Charger") then return "Summon Charger" end
    if Known("Summon Warhorse") then return "Summon Warhorse" end
  end
  if C_MountJournal and C_MountJournal.GetMountIDs then
    local ids = C_MountJournal.GetMountIDs()
    for i = 1, #(ids or {}) do
      local name, _, _, _, _, _, _, _, _, _, isCollected = C_MountJournal.GetMountInfoByID(ids[i])
      if name and isCollected then return name end
    end
  end
  local candidates = { "Summon Felsteed", "Summon Dreadsteed", "Summon Warhorse", "Summon Charger" }
  for i = 1, #candidates do
    if Known(candidates[i]) then return candidates[i] end
  end
  return nil
end

local function DruidZBody(level, mount)
  if ZSafe() then
    if (level or 0) >= 30 and Known("Travel Form") then
      return "#showtooltip\n/cast Travel Form"
    end
    if Known("Aquatic Form") then
      return "#showtooltip\n/cast Aquatic Form"
    end
    return nil
  end
  if (level or 0) >= 40 and mount then
    return "#showtooltip\n/cast [nomounted,swimming] Aquatic Form; "
      .. "[nomounted,indoors] Cat Form; [nomounted,combat] Travel Form; "
      .. "[nomounted] " .. mount .. "\n/dismount [mounted]"
  end
  if (level or 0) >= 30 then
    return "#showtooltip\n/cast [swimming] Aquatic Form; [indoors] Cat Form; Travel Form"
  end
  if (level or 0) >= 16 then
    return "#showtooltip\n/cast [swimming] Aquatic Form"
  end
  return nil
end

local function MountZBody(mount)
  if not mount then return nil end
  if ZSafe() then
    return "#showtooltip " .. mount .. "\n/use " .. mount
  end
  return "#showtooltip " .. mount .. "\n/cast [nomounted,outdoors,nocombat] " .. mount .. "\n/dismount [mounted]"
end

local function MouseoverBody(spell)
  return "#showtooltip\n/cast [@mouseover,harm,nodead][] " .. spell
end

-- Friend-dispel (same targeting as Paladin Mouse 5 Purify / Cleanse).
local function HelpMouseoverBody(spell)
  return "#showtooltip\n/cast [@mouseover,help,nodead][@player] " .. spell
end

local function SpellLockBody()
  if ZSafe() then
    return "#showtooltip Spell Lock\n/cast Spell Lock"
  end
  return "#showtooltip Spell Lock\n/cast [pet:Felhunter] Spell Lock\n"
    .. "/stopmacro [pet:Felhunter]\n"
    .. "/run print(\"KeyKit: Spell Lock needs a Felhunter out.\")"
end

local function Uses(profile, name, label)
  for _, b in ipairs(profile.binds or {}) do
    if b.value == name or b.label == label then return true end
  end
  return false
end

-- Edit an existing per-character macro, or create it. nil if the character
-- macro slots are full (same "full" handling as EnsureM5Macro).
local function EnsureOne(name, body)
  if not body or not name then return nil end
  local idx = GetMacroIndexByName(name)
  if idx and idx > 0 then
    EditMacro(idx, name, ICON, body)
    return name
  end
  local _, nChar = GetNumMacros()
  if (nChar or 0) >= (MAX_CHARACTER_MACROS or 18) then
    return nil
  end
  CreateMacro(name, ICON, body, true)
  idx = GetMacroIndexByName(name)
  return idx and idx > 0 and name or nil
end

-- EditMacro only: used on login and level-up, never creates a new macro.
local function EditOne(name, body)
  if not body or not name then return end
  local idx = GetMacroIndexByName(name)
  if idx and idx > 0 then
    EditMacro(idx, name, ICON, body)
  end
end

local function BodiesFor(profile)
  local _, class = UnitClass("player")
  local level = UnitLevel("player") or 1
  local mount = ns.Macros.MountName()
  local out, missingMount = {}, false
  if class == "DRUID" and Uses(profile, "KK_ZDRUID", "Smart Z") then
    if level >= 40 and not mount then
      out.KK_ZDRUID = DruidZBody(30, nil)
      missingMount = true
    else
      out.KK_ZDRUID = DruidZBody(level, mount)
    end
  end
  local zName = MOUNT_MACRO[class]
  if zName and Uses(profile, zName, "Mount") then
    if not mount then missingMount = true else out[zName] = MountZBody(mount) end
  end
  for name, spell in pairs(HELP_MACROS) do
    if Uses(profile, name) and Known(spell) then out[name] = HelpMouseoverBody(spell) end
  end
  for name, spell in pairs(HARM_MACROS) do
    if Uses(profile, name) and Known(spell) then out[name] = MouseoverBody(spell) end
  end
  if class == "WARLOCK" and Uses(profile, "KK_SPELLLOCK", "Spell Lock") then
    out.KK_SPELLLOCK = SpellLockBody()
  end
  return out, missingMount
end

-- True when this KeyKit macro exists (or can be created) because its spell
-- is known. FlushPendingBinds uses this so a queued mouseover key binds on learn.
function ns.Macros.Ready(name)
  if not name then return false end
  local spell = HELP_MACROS[name] or HARM_MACROS[name]
  if spell then
    if not Known(spell) then return false end
    local body = HELP_MACROS[name] and HelpMouseoverBody(spell) or MouseoverBody(spell)
    return EnsureOne(name, body) ~= nil
  end
  local idx = GetMacroIndexByName(name)
  return idx and idx > 0
end

function ns.Macros.Ensure(profile, _saveKey)
  local _, class = UnitClass("player")
  if not SMART[class] then return end
  if not profile or profile.smart ~= true then return end
  if profile.class and profile.class:upper() ~= class then return end
  local bodies, missingMount = BodiesFor(profile)
  local full
  for name, body in pairs(bodies) do
    if not EnsureOne(name, body) then full = true end
  end
  if missingMount then
    Print("no mount found. Run /kk mount <name> to add it to Z.")
  end
  return full and "full" or true
end

function ns.Macros.RefreshBodies(profile)
  local _, class = UnitClass("player")
  if not SMART[class] then return end
  if not profile or profile.smart ~= true then return end
  if profile.class and profile.class:upper() ~= class then return end
  local bodies = BodiesFor(profile)
  for name, body in pairs(bodies) do
    EditOne(name, body)
  end
end

function ns.Macros.HandleSlash(cmd, rest)
  if cmd == "zsafe" then
    KeyKitCharDB = KeyKitCharDB or {}
    rest = (rest or ""):match("^%s*(.-)%s*$") or ""
    if rest == "on" then
      KeyKitCharDB.zsafe = true
    elseif rest == "off" then
      KeyKitCharDB.zsafe = false
    end
    Print("zsafe " .. (KeyKitCharDB.zsafe and "on" or "off"))
    local applied
    for _, p in ipairs(ns.PROFILES or {}) do
      if KeyKitCharDB.appliedProfileId and p.id == KeyKitCharDB.appliedProfileId then
        applied = p
        break
      end
    end
    if applied then ns.Macros.RefreshBodies(applied) end
    return true
  end
  if cmd == "mount" then
    KeyKitCharDB = KeyKitCharDB or {}
    rest = (rest or ""):match("^%s*(.-)%s*$") or ""
    if rest == "" then
      Print("current mount: " .. (KeyKitCharDB.mount or "(none)") .. ". Set with /kk mount <name>.")
      return true
    end
    KeyKitCharDB.mount = rest
    Print("mount set to " .. rest)
    local applied
    for _, p in ipairs(ns.PROFILES or {}) do
      if KeyKitCharDB.appliedProfileId and p.id == KeyKitCharDB.appliedProfileId then
        applied = p
        break
      end
    end
    if applied then ns.Macros.RefreshBodies(applied) end
    return true
  end
  return false
end

-- Login / level-up: EditMacro only, only when this character's applied
-- profile is one of the opt-in Optimal profiles. Never rebinds keys.
local waiter = CreateFrame("Frame")
waiter:RegisterEvent("PLAYER_LOGIN")
waiter:RegisterEvent("PLAYER_LEVEL_UP")
waiter:SetScript("OnEvent", function(self, event)
  if event == "PLAYER_REGEN_ENABLED" then
    self:UnregisterEvent("PLAYER_REGEN_ENABLED")
  elseif InCombatLockdown() then
    self:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  local _, class = UnitClass("player")
  if not SMART[class] then return end
  local id = KeyKitCharDB and KeyKitCharDB.appliedProfileId
  if not id then return end
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.id == id then
      ns.Macros.RefreshBodies(p)
      return
    end
  end
end)
