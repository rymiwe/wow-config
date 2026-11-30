-- KeyKit OPie rings: Paladin M4/M5 buff rings, a Paladin Ctrl-M3 target-context
-- ring, a Paladin M4 unit menu (mouseover help/harm; 1.19), and a junk drawer
-- on SHIFT-BUTTON3 for every class. Registers on
-- ADDON_LOADED (SavedVariables ready), before
-- PLAYER_LOGIN (OPie locks AddDefaultRing after that).
-- Spell IDs from Forever spellbook (questing.wiki / client 1.60.1), not TBC docs.
--
-- OPie soft defaults for PaladinTools / Alt-Q etc.: no documented public binding
-- API in 8.10 (only AddDefaultRing + /opie bind). Our rings claim BUTTON4/BUTTON5
-- via hotkey=; Ash unbinds PaladinTools once in /opie bind if it still sticks.
local ADDON, ns = ...

local PALADIN_DONE, JUNK_DONE = false, false

local JUNK_CLASSES = {
  "druid", "hunter", "mage", "paladin", "priest", "rogue", "shaman", "warlock", "warrior",
}

local function RegisterPaladinRings()
  if PALADIN_DONE then return end
  local R = OPie and OPie.CustomRings
  if not (R and R.AddDefaultRing) then return end
  PALADIN_DONE = true

  -- PaladinSelfBuffs (M4): auras+Righteous Fury show with no enemy target
  -- ([noharm]: no target, friendly target, or unattackable target); seals show
  -- only with an enemy target ([harm]). Conditions are evaluated in secure code
  -- each time the ring opens, so it works in combat. One /cast per slice; main
  -- seal stays on Q. Quick action is an opt-in OPie option (/opie: mark a seal
  -- slice 'Allow as quick action' and enable 'Quick action if mouse remains
  -- still' for this ring), off by default.
  R:AddDefaultRing("PaladinSelfBuffs", {
    { id = "/cast [@player] {{spell:465}}", sliceToken = "KKAuraDevotion",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:7294}}", sliceToken = "KKAuraRetribution",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:19746}}", sliceToken = "KKAuraConcentration",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:19876}}", sliceToken = "KKAuraShadowRes",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:19888}}", sliceToken = "KKAuraFrostRes",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:19891}}", sliceToken = "KKAuraFireRes",
      show = "[noharm]" },
    { id = "/cast [@player] {{spell:25780}}", sliceToken = "KKRighteousFury",
      show = "[noharm]" },
    { id = "/cast {{spell:20154}}", sliceToken = "KKSealRighteousness",
      show = "[harm]" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKSealCrusader",
      show = "[harm]" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKSealFury", show = "[harm]" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKSealJustice",
      show = "[harm]" },
    { id = "/cast {{spell:20165}}", sliceToken = "KKSealLight",
      show = "[harm]" },
    { id = "/cast {{spell:20166}}", sliceToken = "KKSealWisdom",
      show = "[harm]" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKSealCommand",
      show = "[harm]" },
    name = "Auras or seals",
    hotkey = "BUTTON4",
    limit = "PALADIN",
    _u = "KKPldSelf",
    v = 3,
  })

  R:AddDefaultRing("PaladinBlessings", {
    { id = "/focus [@mouseover,help,nodead]", sliceToken = "KKBlsFocus" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19740}}",
      sliceToken = "KKBlsMight" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19742}}",
      sliceToken = "KKBlsWisdom" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:20217}}",
      sliceToken = "KKBlsKings" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25782}}",
      sliceToken = "KKBlsGMight" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25894}}",
      sliceToken = "KKBlsGWisdom" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25898}}",
      sliceToken = "KKBlsGKings" },
    name = "Blessings",
    hotkey = "BUTTON5",
    limit = "PALADIN",
    onOpen = 1,
    _u = "KKPldBls",
    v = 2,
  })

  -- PaladinTargetRing (Ctrl-M3, backup for M4/M5): one ring, three-way by target.
  -- Enemy ([harm]): the seals (same set as M4). Friendly ([help], includes
  -- yourself and dead friends): blessings on the current target, falling back to
  -- yourself when the target is dead (no mouseover/focus step here). Anything
  -- else ([noharm,nohelp]: no target, or a neutral/unattackable non-friendly
  -- target): auras + Righteous Fury. The three conditions cover every case, so the
  -- ring is never empty (same never-empty choice as M4).
  R:AddDefaultRing("PaladinTargetRing", {
    { id = "/cast {{spell:20154}}", sliceToken = "KKCtrlSealRighteousness",
      show = "[harm]" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKCtrlSealCrusader",
      show = "[harm]" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKCtrlSealFury", show = "[harm]" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKCtrlSealJustice",
      show = "[harm]" },
    { id = "/cast {{spell:20165}}", sliceToken = "KKCtrlSealLight",
      show = "[harm]" },
    { id = "/cast {{spell:20166}}", sliceToken = "KKCtrlSealWisdom",
      show = "[harm]" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKCtrlSealCommand",
      show = "[harm]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:19740}}",
      sliceToken = "KKCtrlBlsMight", show = "[help]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:19742}}",
      sliceToken = "KKCtrlBlsWisdom", show = "[help]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:20217}}",
      sliceToken = "KKCtrlBlsKings", show = "[help]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:25782}}",
      sliceToken = "KKCtrlBlsGMight", show = "[help]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:25894}}",
      sliceToken = "KKCtrlBlsGWisdom", show = "[help]" },
    { id = "/cast [@target,help,nodead][@player] {{spell:25898}}",
      sliceToken = "KKCtrlBlsGKings", show = "[help]" },
    { id = "/cast [@player] {{spell:465}}", sliceToken = "KKCtrlAuraDevotion",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:7294}}", sliceToken = "KKCtrlAuraRetribution",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:19746}}", sliceToken = "KKCtrlAuraConcentration",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:19876}}", sliceToken = "KKCtrlAuraShadowRes",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:19888}}", sliceToken = "KKCtrlAuraFrostRes",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:19891}}", sliceToken = "KKCtrlAuraFireRes",
      show = "[noharm,nohelp]" },
    { id = "/cast [@player] {{spell:25780}}", sliceToken = "KKCtrlRighteousFury",
      show = "[noharm,nohelp]" },
    name = "Seals, blessings or auras",
    hotkey = "CTRL-BUTTON3",
    limit = "PALADIN",
    _u = "KKPldCtrl",
    v = 1,
  })

  -- M4 unit menu (1.19). Middle mouse stays Blizzard ping. OPie owns this
  -- binding: a soft conditional hotkey claims BUTTON4 only while a help or harm
  -- unit is under the cursor (world or unit frame); "!" ranks it one step above
  -- PaladinSelfBuffs' plain BUTTON4, which takes M4 back when nothing is
  -- hovered. Because the ring opens through its own OPie binding, OPie latches
  -- BUTTON4 to it with a priority override until the ring closes, so the
  -- on-open /focus (and the cursor moving onto the ring) can't steal the
  -- release. Other classes don't load these rings (limit). Visibility keys
  -- off the mouseover at open; the hidden
  -- on-open slice snapshots that unit into focus, and blessings and pings aim
  -- at @focus because the cursor is on the ring at release. Enemy: the seals
  -- (unknown ones are hidden by OPie) + Pings. Friend or yourself: blessings
  -- (fall back to you if the focus is dead) + Pings. One /cast or one /ping per
  -- slice; Pings is a jump slice, not a nested-ring-on-middle-click.
  R:AddDefaultRing("PaladinUnitPings", {
    { id = "/ping [@focus] 1", sliceToken = "KKUnitPingAttack" },
    { id = "/ping [@focus] 2", sliceToken = "KKUnitPingWarning" },
    { id = "/ping [@focus] 4", sliceToken = "KKUnitPingAssist" },
    { id = "/ping [@focus] 3", sliceToken = "KKUnitPingOnMyWay" },
    name = "Pings",
    limit = "PALADIN",
    _u = "KKPldUnitPing",
    v = 1,
  })

  R:AddDefaultRing("PaladinUnitMenu", {
    { id = "/focus [@mouseover]", sliceToken = "KKUnitFocus" },
    { id = "/cast {{spell:20154}}", sliceToken = "KKUnitSealRighteousness",
      show = "[@mouseover,harm]" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKUnitSealCrusader",
      show = "[@mouseover,harm]" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKUnitSealFury", show = "[@mouseover,harm]" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKUnitSealJustice",
      show = "[@mouseover,harm]" },
    { id = "/cast {{spell:20165}}", sliceToken = "KKUnitSealLight",
      show = "[@mouseover,harm]" },
    { id = "/cast {{spell:20166}}", sliceToken = "KKUnitSealWisdom",
      show = "[@mouseover,harm]" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKUnitSealCommand",
      show = "[@mouseover,harm]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19740}}",
      sliceToken = "KKUnitBlsMight", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19742}}",
      sliceToken = "KKUnitBlsWisdom", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:20217}}",
      sliceToken = "KKUnitBlsKings", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25782}}",
      sliceToken = "KKUnitBlsGMight", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25894}}",
      sliceToken = "KKUnitBlsGWisdom", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25898}}",
      sliceToken = "KKUnitBlsGKings", show = "[@mouseover,help]" },
    { "ring", "PaladinUnitPings", rotationMode = "jump", sliceToken = "KKUnitPings" },
    name = "Unit menu",
    hotkey = "[@mouseover,exists,harm][@mouseover,exists,help] !BUTTON4",
    limit = "PALADIN",
    onOpen = 1,
    _u = "KKPldUnit",
    v = 2,
  })
end

-- Profile whose junk list feeds the drawer: last Apply, else level-matched.
local function JunkProfile(class)
  local db = KeyKitCharDB
  if db and db.appliedProfileId then
    for _, p in ipairs(ns.PROFILES or {}) do
      if p.id == db.appliedProfileId and p.class == class then return p end
    end
  end
  local lvl = UnitLevel and UnitLevel("player") or 0
  local best
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.class == class and p.minLevel and lvl >= p.minLevel and lvl <= (p.maxLevel or p.minLevel) then
      best = p
    end
  end
  return best
end

local function BoundSpellSet(profile)
  local bound = {}
  if not profile then return bound end
  for _, b in ipairs(profile.binds or {}) do
    if b.kind == "spell" and b.value then
      bound[b.value:lower()] = true
    end
  end
  return bound
end

-- Spell ID if the character knows this name (for {{spell:id}} junk slices).
local function KnownSpellId(name)
  local want = name:lower()
  if C_SpellBook and C_SpellBook.GetNumSpellBookSkillLines then
    local bank = Enum and Enum.SpellBookSpellBank and Enum.SpellBookSpellBank.Player or 0
    local found
    for line = 1, C_SpellBook.GetNumSpellBookSkillLines() do
      local info = C_SpellBook.GetSpellBookSkillLineInfo(line)
      if info then
        for i = info.itemIndexOffset + 1, info.itemIndexOffset + info.numSpellBookItems do
          local item = C_SpellBook.GetSpellBookItemInfo(i, bank)
          if item and item.name and item.name:lower() == want and item.spellID
             and not item.isPassive and not item.isOffSpec then
            found = item.spellID
          end
        end
      end
    end
    if found then return found end
  end
  if C_Spell and C_Spell.GetSpellInfo then
    local info = C_Spell.GetSpellInfo(name)
    if info and info.spellID and (not IsPlayerSpell or IsPlayerSpell(info.spellID)) then
      return info.spellID
    end
  end
  return nil
end

-- Talent swap: when Command is known, Righteousness is junk and Command is not.
local function ApplyTalentJunk(spells, bound)
  local swaps = ns.TALENT_SWAPS
  if not swaps then return spells end
  local out, drop = {}, {}
  for _, swap in ipairs(swaps) do
    if swap.known and swap.takes_slot_of and KnownSpellId(swap.known) then
      drop[swap.known:lower()] = true
    end
  end
  local have = {}
  for _, name in ipairs(spells) do
    if not drop[name:lower()] then
      out[#out + 1] = name
      have[name:lower()] = true
    end
  end
  for _, swap in ipairs(swaps) do
    local displaced = swap.takes_slot_of
    if drop[swap.known:lower()] and displaced and not have[displaced:lower()]
       and not bound[displaced:lower()] then
      out[#out + 1] = displaced
      have[displaced:lower()] = true
    end
  end
  return out
end

local function SpellbookAppend(class, bound, have)
  local extra = {}
  if not (C_SpellBook and C_SpellBook.GetNumSpellBookSkillLines) then return extra end
  local _, playerClass = UnitClass("player")
  if not playerClass or playerClass:lower() ~= class then return extra end
  local bank = Enum and Enum.SpellBookSpellBank and Enum.SpellBookSpellBank.Player or 0
  for line = 1, C_SpellBook.GetNumSpellBookSkillLines() do
    local info = C_SpellBook.GetSpellBookSkillLineInfo(line)
    if info and not info.isOffSpec then
      for i = info.itemIndexOffset + 1, info.itemIndexOffset + info.numSpellBookItems do
        local item = C_SpellBook.GetSpellBookItemInfo(i, bank)
        if item and item.name and item.spellID and not item.isPassive and not item.isOffSpec then
          local low = item.name:lower()
          if not bound[low] and not have[low] then
            extra[#extra + 1] = item.name
            have[low] = true
          end
        end
      end
    end
  end
  return extra
end

local function Tokenize(name)
  return "KKJunk" .. (name:gsub("[^A-Za-z0-9]", ""))
end

local function RegisterJunkRings()
  if JUNK_DONE then return end
  local R = OPie and OPie.CustomRings
  if not (R and R.AddDefaultRing) then return end
  if not ns.PROFILES then return end
  -- SavedVariables are ready on KeyKit's ADDON_LOADED; do not latch earlier.
  if KeyKitCharDB == nil then return end
  JUNK_DONE = true

  local _, playerToken = UnitClass("player")
  local playerClass = playerToken and playerToken:lower()

  for _, class in ipairs(JUNK_CLASSES) do
    local profile = JunkProfile(class)
    local bound = BoundSpellSet(profile)
    local spells = {}
    local have = {}
    for _, name in ipairs((profile and profile.junk) or {}) do
      local low = name:lower()
      if not have[low] and not bound[low] then
        spells[#spells + 1] = name
        have[low] = true
      end
    end
    spells = ApplyTalentJunk(spells, bound)
    for _, name in ipairs(spells) do have[name:lower()] = true end
    for _, name in ipairs(SpellbookAppend(class, bound, have)) do
      spells[#spells + 1] = name
    end

    -- OPie hides empty {{spell:id}} macros
    -- (https://www.townlong-yak.com/addons/opie/macros). That token needs a
    -- numeric ID. For the player's class, resolve known spells to IDs at
    -- registration. Other class rings (limit=) never open on this character;
    -- keep a placeholder so SHIFT-BUTTON3 stays claimed per class.
    local slices = {}
    if class == playerClass then
      for _, name in ipairs(spells) do
        local id = KnownSpellId(name)
        if id then
          slices[#slices + 1] = {
            id = "/cast {{spell:" .. id .. "}}",
            sliceToken = Tokenize(class .. name),
          }
        end
      end
    end
    if #slices == 0 then
      slices[1] = { id = "#label Junk\n/stopmacro", sliceToken = "KKJunk" .. class .. "Empty" }
    end
    slices.name = "Junk drawer"
    slices.hotkey = "SHIFT-BUTTON3"
    slices.limit = class:upper()
    slices._u = "KKJunk" .. class
    slices.v = 2
    R:AddDefaultRing("KeyKitJunk_" .. class, slices)
  end
end

local function RegisterAll()
  RegisterPaladinRings()
  RegisterJunkRings()
end

-- Do not register at file load: KeyKitCharDB may not exist yet. ADDON_LOADED
-- for this addon runs after its SavedVariables are loaded, still before LOGIN.
local watch = CreateFrame("Frame")
watch:RegisterEvent("ADDON_LOADED")
watch:SetScript("OnEvent", function(_, _, name)
  if name == ADDON or name == "OPie" then
    RegisterAll()
  end
end)
