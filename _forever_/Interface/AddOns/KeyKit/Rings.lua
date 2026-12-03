-- KeyKit OPie rings: Paladin M4 seal ring and unit menu (blessings on a
-- helpful mouseover), Paladin M5 blessing ring, and a junk drawer on
-- SHIFT-BUTTON3 for every class. The Paladin rings register on
-- ADDON_LOADED (SavedVariables ready), before
-- PLAYER_LOGIN (OPie locks AddDefaultRing after that). The junk drawer (1.22)
-- is an OPie external ring, set after login and rebuilt whenever the spellbook,
-- talents, bars or the applied profile change.
-- 1.23: every KeyKit ring opens at the cursor, and ElvUI unit frames let
-- Mouse 4/5 pass through to the bindings (bottom of this file).
-- 1.24: M4 over a friend is blessings (unit menu); M4 over anything else is
-- seals, with no [harm]/[noharm] or combat branching. Auras stay on
-- Blizzard's aura bar; Righteous Fury is a plain bar button. The 1.13
-- combined PaladinTargetRing stays gone.
-- 1.27: the same context (seals, or blessings over a friend) also opens
-- on CTRL-BUTTON3, via PaladinSelfBuffsCtrl / PaladinUnitMenuCtrl. Bare
-- Ctrl is not a usable OPie 8.10 ring hotkey (/opie bind rejects LCTRL).
-- AddDefaultRing's hotkey is one SecureCmdOptionParse value, so the
-- second trigger is a pair of PALADIN-only default rings with unique
-- slice tokens, not a second bind on the Mouse 4 rings. Mouse 4, Mouse 5,
-- Shift-M3 and plain M3 are unchanged.
-- Spell IDs from Forever spellbook (questing.wiki / client 1.60.1), not TBC docs.
--
-- OPie soft defaults for PaladinTools / Alt-Q etc.: no documented public binding
-- API in 8.10 (only AddDefaultRing + /opie bind). Our rings claim BUTTON4/BUTTON5
-- via hotkey= (and CTRL-BUTTON3 on the 1.27 Ctrl copies). Ash unbinds
-- PaladinTools once in /opie bind if it still sticks.
local ADDON, ns = ...

local PALADIN_DONE = false

-- Every spell the rings below hold, by spellbook name (1.22). The junk drawer
-- leaves these out: they already have a ring. Other classes have no spell
-- rings. Keep this in step with the slices (the junk-drawer test checks it).
local RING_SPELLS = {
  paladin = {
    "Seal of Righteousness", "Seal of the Crusader", "Seal of Fury", "Seal of Justice",
    "Seal of Light", "Seal of Wisdom", "Seal of Command",
    "Blessing of Might", "Blessing of Wisdom", "Blessing of Kings",
    "Greater Blessing of Might", "Greater Blessing of Wisdom", "Greater Blessing of Kings",
  },
}

-- Out of every KeyKit ring (1.24) but still kept out of the junk drawer:
-- auras live on Blizzard's stance/aura bar; Righteous Fury is a plain bar
-- button on Holy Optimal (Alt-X from level 10) and on the other Paladin specs.
local JUNK_EXCLUDE = {
  paladin = {
    "Devotion Aura", "Retribution Aura", "Concentration Aura", "Shadow Resistance Aura",
    "Frost Resistance Aura", "Fire Resistance Aura", "Righteous Fury",
  },
}

-- Upgrades: the old spell stays out of the drawer once its successor is on a
-- key or a bar (audit 2026-11-30, section 4).
local SUPERSEDED = {
  paladin = { ["Purify"] = "Cleanse", ["Divine Protection"] = "Divine Shield" },
}

local function RegisterPaladinRings()
  if PALADIN_DONE then return end
  local R = OPie and OPie.CustomRings
  if not (R and R.AddDefaultRing) then return end
  PALADIN_DONE = true

  -- PaladinSelfBuffs (M4): seals only, always, with no show conditions and no
  -- combat or [harm]/[noharm] branching (1.24). Over a friend the unit menu
  -- takes M4 instead (blessings). Auras stay on Blizzard's aura bar;
  -- Righteous Fury is a plain bar button on Holy Optimal. One /cast per slice;
  -- Judgement is on Q, and Holy Optimal has no seal on a key (1.22). Quick
  -- action is an opt-in OPie option (/opie: mark a seal
  -- slice 'Allow as quick action' and enable 'Quick action if mouse remains
  -- still' for this ring), off by default.
  R:AddDefaultRing("PaladinSelfBuffs", {
    { id = "/cast {{spell:20154}}", sliceToken = "KKSealRighteousness" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKSealCrusader" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKSealFury" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKSealJustice" },
    { id = "/cast {{spell:20165}}", sliceToken = "KKSealLight" },
    { id = "/cast {{spell:20166}}", sliceToken = "KKSealWisdom" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKSealCommand" },
    name = "Seals",
    hotkey = "BUTTON4",
    limit = "PALADIN",
    _u = "KKPldSelf",
    v = 4,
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

  -- M4 unit menu (1.24). Middle mouse stays Blizzard ping. OPie owns this
  -- binding: a soft conditional hotkey claims BUTTON4 only while a helpful
  -- unit is under the cursor (world or unit frame, including yourself); "!"
  -- ranks it one step above PaladinSelfBuffs' plain BUTTON4, which takes M4
  -- for anything else (seals, the same in and out of combat, with or without
  -- a target). Because the ring opens through its own OPie binding, OPie
  -- latches BUTTON4 to it with a priority override until the ring closes, so
  -- the on-open /focus (and the cursor moving onto the ring) can't steal the
  -- release. Other classes don't load these rings (limit). Visibility keys
  -- off the mouseover at open; the hidden
  -- on-open slice snapshots that unit into focus, and blessings aim at @focus
  -- because the cursor is on the ring at release. Friend or yourself:
  -- blessings (fall back to you if the focus is dead). Enemy seal slices are
  -- gone: hovering an enemy opens the seal ring and does not set focus. One
  -- /cast per slice. The 1.19 Pings sub-ring is retired (1.22); pings stay on
  -- plain middle mouse (Blizzard).
  R:AddDefaultRing("PaladinUnitMenu", {
    { id = "/focus [@mouseover]", sliceToken = "KKUnitFocus" },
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
    name = "Unit menu",
    hotkey = "[@mouseover,exists,help] !BUTTON4",
    limit = "PALADIN",
    onOpen = 1,
    _u = "KKPldUnit",
    v = 4,
  })

  -- 1.27 Ctrl-M3 fallback: same 1.24 context as Mouse 4, on CTRL-BUTTON3.
  -- PingGuard 1.14 already swallows bare BUTTON3 while Ctrl is held, so
  -- plain M3 stays ping. Unique slice tokens: OPie requires them globally.
  R:AddDefaultRing("PaladinSelfBuffsCtrl", {
    { id = "/cast {{spell:20154}}", sliceToken = "KKSealRighteousnessCtrl" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKSealCrusaderCtrl" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKSealFuryCtrl" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKSealJusticeCtrl" },
    { id = "/cast {{spell:20165}}", sliceToken = "KKSealLightCtrl" },
    { id = "/cast {{spell:20166}}", sliceToken = "KKSealWisdomCtrl" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKSealCommandCtrl" },
    name = "Seals",
    hotkey = "CTRL-BUTTON3",
    limit = "PALADIN",
    _u = "KKPldSelfC",
    v = 1,
  })

  R:AddDefaultRing("PaladinUnitMenuCtrl", {
    { id = "/focus [@mouseover]", sliceToken = "KKUnitFocusCtrl" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19740}}",
      sliceToken = "KKUnitBlsMightCtrl", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19742}}",
      sliceToken = "KKUnitBlsWisdomCtrl", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:20217}}",
      sliceToken = "KKUnitBlsKingsCtrl", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25782}}",
      sliceToken = "KKUnitBlsGMightCtrl", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25894}}",
      sliceToken = "KKUnitBlsGWisdomCtrl", show = "[@mouseover,help]" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25898}}",
      sliceToken = "KKUnitBlsGKingsCtrl", show = "[@mouseover,help]" },
    name = "Unit menu",
    hotkey = "[@mouseover,exists,help] !CTRL-BUTTON3",
    limit = "PALADIN",
    onOpen = 1,
    _u = "KKPldUnitC",
    v = 1,
  })
end

-- Junk drawer (1.22). A slice is a spell this character knows, that is on no
-- key or bar, and that no other KeyKit ring holds. Built from the live
-- spellbook, not a fixed list, and rebuilt (throttled, never in combat) after
-- login, Apply, and spellbook, talent or action bar changes.

-- Profile whose keys count as taken: last Apply, else level-matched.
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

-- Spell ID if the character knows this name.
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

local function SpellName(id)
  if C_Spell and C_Spell.GetSpellName then return C_Spell.GetSpellName(id) end
  if GetSpellInfo then return (GetSpellInfo(id)) end
  return nil
end

local LAST_SLOT = 180 -- highest action slot KeyKit's bars use (KeyKit.lua)

-- Lowercased names on a key or a bar: the profile's spell keys (a talent swap's
-- spell takes its key once known, as on Apply), plus every spell sitting in an
-- action slot.
local function OnKeyOrBar(profile)
  local on = {}
  for _, b in ipairs((profile and profile.binds) or {}) do
    if b.kind == "spell" and b.value then on[b.value:lower()] = true end
  end
  for _, swap in ipairs(ns.TALENT_SWAPS or {}) do
    local old = swap.takes_slot_of and swap.takes_slot_of:lower()
    if swap.known and old and on[old] and KnownSpellId(swap.known) then
      on[old], on[swap.known:lower()] = nil, true
    end
  end
  if GetActionInfo then
    for slot = 1, LAST_SLOT do
      local kind, id = GetActionInfo(slot)
      if kind == "spell" and id then
        local name = SpellName(id)
        if name then on[name:lower()] = true end
      end
    end
  end
  return on
end

-- Known spells, in spellbook order ({ name, id }): the spellbook's active,
-- on-spec spells, then the generated profile.junk names that resolve to a known
-- spell (covers a client without the C_SpellBook API).
local function KnownCandidates(profile)
  local out, seen = {}, {}
  local function add(name, id)
    local low = name:lower()
    if not seen[low] then
      seen[low] = true
      out[#out + 1] = { name = name, id = id }
    end
  end
  if C_SpellBook and C_SpellBook.GetNumSpellBookSkillLines then
    local bank = Enum and Enum.SpellBookSpellBank and Enum.SpellBookSpellBank.Player or 0
    for line = 1, C_SpellBook.GetNumSpellBookSkillLines() do
      local info = C_SpellBook.GetSpellBookSkillLineInfo(line)
      if info and not info.isOffSpec then
        for i = info.itemIndexOffset + 1, info.itemIndexOffset + info.numSpellBookItems do
          local item = C_SpellBook.GetSpellBookItemInfo(i, bank)
          if item and item.name and item.spellID and not item.isPassive and not item.isOffSpec then
            add(item.name, item.spellID)
          end
        end
      end
    end
  end
  for _, name in ipairs((profile and profile.junk) or {}) do
    if not seen[name:lower()] then
      local id = KnownSpellId(name)
      if id then add(name, id) end
    end
  end
  return out
end

local function JunkSpells(class, profile)
  local on, claimed, newer = OnKeyOrBar(profile), {}, SUPERSEDED[class] or {}
  for _, name in ipairs(RING_SPELLS[class] or {}) do claimed[name:lower()] = true end
  for _, name in ipairs(JUNK_EXCLUDE[class] or {}) do claimed[name:lower()] = true end
  local out = {}
  for _, c in ipairs(KnownCandidates(profile)) do
    local low, successor = c.name:lower(), newer[c.name]
    if not on[low] and not claimed[low] and not (successor and on[successor:lower()]) then
      out[#out + 1] = c
    end
  end
  return out
end

local function Tokenize(name)
  return "KKJunk" .. (name:gsub("[^A-Za-z0-9]", ""))
end

-- One external ring for this character's class. OPie's SetExternalRing works
-- only after its PLAYER_LOGIN (before that it would queue the ring as a
-- default and refuse every later update), so nothing runs before login.
local JUNK_RING = "KeyKitJunk"
local watch = CreateFrame("Frame")
local loggedIn, queued, waitCombat, lastSig = false, false, false, nil

-- Open at the cursor (1.23), KeyKit rings only. OPie keeps this per ring and
-- writes it only while the ring has no RingAtMouse setting of its own (a choice
-- made in /opie wins). OPie's SetOption needs the ring to exist, which is after
-- OPie's PLAYER_LOGIN, so this runs after login, out of combat, in a pcall.
-- Where the ring opens does not change what [@mouseover] means at open.
local KK_RINGS = {
  "PaladinSelfBuffs", "PaladinBlessings", "PaladinUnitMenu",
  "PaladinSelfBuffsCtrl", "PaladinUnitMenuCtrl",
}
local atMouseDone, waitAtMouse = {}, false

local function RingAtMouse(name)
  if atMouseDone[name] or not loggedIn then return end
  local set = OPie and OPie.SetRingOpensAtMousePreference
  if type(set) ~= "function" then return end
  if InCombatLockdown and InCombatLockdown() then
    waitAtMouse = true
    watch:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  if pcall(set, OPie, name, true) then atMouseDone[name] = true end
end

local function AllRingsAtMouse()
  if PALADIN_DONE then
    for _, name in ipairs(KK_RINGS) do RingAtMouse(name) end
  end
  if lastSig then RingAtMouse(JUNK_RING) end
end

local function BuildJunk()
  local R = OPie and OPie.CustomRings
  if not (loggedIn and R and R.SetExternalRing and ns.PROFILES) then return end
  if InCombatLockdown and InCombatLockdown() then
    waitCombat = true
    watch:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  local _, token = UnitClass("player")
  if not token then return end
  local class = token:lower()
  local slices, ids = {}, {}
  for _, c in ipairs(JunkSpells(class, JunkProfile(class))) do
    slices[#slices + 1] = { id = "/cast {{spell:" .. c.id .. "}}", sliceToken = Tokenize(class .. c.name) }
    ids[#ids + 1] = c.id
  end
  local sig = table.concat(ids, ",")
  if sig == lastSig then return end
  -- Never empty, so SHIFT-BUTTON3 stays an OPie ring (the ping guard blocks
  -- the ping wheel on Shift+M3).
  if #slices == 0 then
    slices[1] = { id = "#label Junk\n/stopmacro", sliceToken = "KKJunk" .. class .. "Empty" }
  end
  slices.name = "Junk drawer"
  slices.hotkey = "SHIFT-BUTTON3"
  slices.limit = token
  slices._u = "KKJunk" .. class
  if pcall(R.SetExternalRing, R, JUNK_RING, slices) then
    lastSig = sig
    RingAtMouse(JUNK_RING)
  end
end

local function RequestJunk()
  if queued then return end
  queued = true
  C_Timer.After(0.5, function()
    queued = false
    BuildJunk()
  end)
end
ns.RebuildJunk = RequestJunk

-- M4/M5 through ElvUI unit frames (1.23). A mouse-enabled frame takes every
-- mouse button, whatever it registered for clicks, so M4 over a unit frame
-- went to the frame, not to the OPie binding. SetPassThroughButtons lets Button4/Button5
-- go past the frame. It is #nocombat, so in combat the frame waits for
-- PLAYER_REGEN_ENABLED. Every ElvUI unit frame (party and raid children made
-- later too) goes through UF:HandleRegisterClicks, so that is the hook; a
-- frame Clique owns (AllowRegisterClicks false) is left alone. Nothing is
-- moved or resized. Without ElvUI or the API this does nothing.
local hookedUF
local passDone = setmetatable({}, { __mode = "k" })
local passQueue = setmetatable({}, { __mode = "k" })

local function PassThrough(frame)
  if type(frame) ~= "table" or passDone[frame] or type(frame.SetPassThroughButtons) ~= "function" then return end
  if hookedUF and type(hookedUF.AllowRegisterClicks) == "function" then
    local ok, allow = pcall(hookedUF.AllowRegisterClicks, hookedUF, frame)
    if ok and not allow then return end
  end
  if InCombatLockdown and InCombatLockdown() then
    passQueue[frame] = true
    watch:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  passQueue[frame] = nil
  if pcall(frame.SetPassThroughButtons, frame, "Button4", "Button5") then passDone[frame] = true end
end

local function HookElvUF()
  if hookedUF or type(hooksecurefunc) ~= "function" then return end
  local E = type(ElvUI) == "table" and ElvUI[1]
  local UF = type(E) == "table" and E.UnitFrames
  if type(UF) ~= "table" or type(UF.HandleRegisterClicks) ~= "function" then return end
  hookedUF = UF
  hooksecurefunc(UF, "HandleRegisterClicks", function(_, frame) PassThrough(frame) end)
end

-- ElvUI (loaded before KeyKit) builds its frames in its PLAYER_LOGIN
-- OnEnable, after this file loads, so hooking now sees every frame.
HookElvUF()

-- Do not register at file load: KeyKitCharDB may not exist yet. ADDON_LOADED
-- for this addon runs after its SavedVariables are loaded, still before LOGIN.
watch:RegisterEvent("ADDON_LOADED")
watch:RegisterEvent("PLAYER_LOGIN")
for _, event in ipairs({
  "SPELLS_CHANGED", "LEARNED_SPELL_IN_TAB", "CHARACTER_POINTS_CHANGED",
  "PLAYER_TALENT_UPDATE", "ACTIVE_TALENT_GROUP_CHANGED", "ACTIONBAR_SLOT_CHANGED",
}) do
  pcall(watch.RegisterEvent, watch, event) -- not every client has every event
end
watch:SetScript("OnEvent", function(self, event, name)
  if event == "ADDON_LOADED" then
    if name == ADDON or name == "OPie" then RegisterPaladinRings() end
    if name == "ElvUI" then HookElvUF() end
  elseif event == "PLAYER_LOGIN" then
    loggedIn = true
    AllRingsAtMouse()
    RequestJunk()
  elseif event == "PLAYER_REGEN_ENABLED" then
    self:UnregisterEvent("PLAYER_REGEN_ENABLED")
    for frame in pairs(passQueue) do PassThrough(frame) end
    if waitAtMouse then
      waitAtMouse = false
      AllRingsAtMouse()
    end
    if waitCombat then
      waitCombat = false
      RequestJunk()
    end
  elseif loggedIn then
    RequestJunk()
  end
end)
