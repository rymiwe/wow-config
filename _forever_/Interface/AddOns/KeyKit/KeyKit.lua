-- KeyKit: pick a keybind profile, preview it on a keyboard, apply it on click.
-- Bindings change when the player presses Apply or Undo, or by auto-apply when
-- the player turned it on (1.42; on by default for a character that applied an
-- Optimal profile). Auto-apply only sets the player's own keybinds and bars to
-- the profile for the active talents and level; it never casts or targets.
local ADDON, ns = ...

local ACCOUNT, CHARACTER = 1, 2
local UNIT, KEY_H, GAP = 50, 46, 4
local NEUTRAL = { 0.45, 0.47, 0.52 }

local db                         -- KeyKitDB (SavedVariables, account-wide)
local char                       -- KeyKitCharDB (per-character: undo, direct, barsPlaced)
local frame, importFrame
local selected, layer = nil, "none"
local applying                   -- the profile ApplyProfile is applying, else nil
local keyFrames = {}             -- base key -> key widget
local listButtons = {}

local function Print(msg)
  DEFAULT_CHAT_FRAME:AddMessage("|cffd4af5aKeyKit:|r " .. msg)
end

local function CharId()
  return UnitName("player") .. "-" .. GetRealmName()
end

-- Undo is only valid for the character that took the snapshot.
local function UndoUsable()
  local snap = char and char.undo
  return snap ~= nil and snap.char == CharId()
end

---------------------------------------------------------------------------
-- Binding work
---------------------------------------------------------------------------
-- BUTTON3 is always denied (pings: TOGGLEPINGLISTENER). BUTTON4, BUTTON5,
-- SHIFT-BUTTON3, CTRL-BUTTON3, and CTRL-SPACE are denied only on
-- template/bar-button unbind and stale-direct reset (SoftSetBinding).
-- Profile-owned YAML binds still go through SetOne, so Mage/Rogue/etc.
-- Mouse 4/5 spells apply exactly as before this series.
local BIND_ALWAYS_DENY = { BUTTON3 = true }
local BIND_TEMPLATE_DENY = {
  BUTTON3 = true, BUTTON4 = true, BUTTON5 = true, ["SHIFT-BUTTON3"] = true,
  ["CTRL-BUTTON3"] = true, ["CTRL-SPACE"] = true,
}

-- Template/bar unbind path only. Never used for a profile's own SetBindingSpell.
local function SoftSetBinding(key, cmd)
  if BIND_TEMPLATE_DENY[key] then return false end
  if cmd then return SetBinding(key, cmd) end
  return SetBinding(key)
end

local function SetOne(key, kind, value)
  if BIND_ALWAYS_DENY[key] then return false end
  if kind == "spell" then return SetBindingSpell and SetBindingSpell(key, value) end
  if kind == "item" then return SetBindingItem and SetBindingItem(key, value) end
  if kind == "macro" then return SetBindingMacro(key, value) end
  if kind == "click" then
    local button, mouse = value:match("^([^:]+):?(.*)$")
    return SetBindingClick(key, button, mouse ~= "" and mouse or nil)
  end
  return SetBinding(key, value)
end

local function SetStatus(msg)
  if frame then frame.status:SetText(msg) end
end

-- WoW: Forever uses the modern API: the old globals (GetSpellInfo, PickupSpell,
-- PickupItem) are gone, and looking a spell up by name is unreliable. So find
-- spells in the spellbook by name, and pick things up through C_Spell/C_Item.
local PickupSpellFn = (C_Spell and C_Spell.PickupSpell) or PickupSpell
local PickupItemFn = (C_Item and C_Item.PickupItem) or PickupItem
local PickupMacroFn = PickupMacro

-- Spell ID of the highest rank the character knows, else nil.
local function KnownSpell(name)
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
            found = item.spellID   -- later entries are higher ranks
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
    return nil
  end
  if GetSpellInfo then return select(7, GetSpellInfo(name)) end
  return nil
end
ns.KnownSpell = KnownSpell

-- Mounts (1.40). GetActionInfo reports a mount button as "summonmount" plus the
-- mount's journal ID (Wesso's Undo snapshot: slot 32 = 2923/summonmount, Summon
-- Warhorse). C_MountJournal.Pickup takes the mount's index in the journal's
-- displayed list, not that ID, so look the index up. The displayed list follows
-- the journal's search and filters; if the mount is not in it, nothing is picked
-- up and RestoreSlot leaves the slot as it is.
local RANDOM_FAVORITE_MOUNT = 268435455   -- 0x0FFFFFFF: the random-favorite button

local function MountDisplayIndex(mountID)
  if not (C_MountJournal and mountID) then return nil end
  if mountID == RANDOM_FAVORITE_MOUNT then return 0 end
  local mj = C_MountJournal
  if not (mj.GetNumDisplayedMounts and mj.GetDisplayedMountID) then return nil end
  for i = 1, mj.GetNumDisplayedMounts() do
    if mj.GetDisplayedMountID(i) == mountID then return i end
  end
  return nil
end

local function PickupThing(kind, id)
  if kind == "spell" and PickupSpellFn then PickupSpellFn(id)
  elseif kind == "item" and PickupItemFn then PickupItemFn(id)
  elseif kind == "macro" and PickupMacroFn then PickupMacroFn(id)
  elseif kind == "summonmount" and C_MountJournal and C_MountJournal.Pickup then
    local i = MountDisplayIndex(id)
    if i then C_MountJournal.Pickup(i) end
  end
end

-- Put a spell/item/macro on the cursor. Returns true if something landed there.
local function PickUp(kind, value)
  ClearCursor()
  if kind == "spell" then
    local id = KnownSpell(value)
    if not id then return false end
    PickupThing("spell", id)
  elseif kind == "item" or kind == "macro" then
    PickupThing(kind, value)
  else
    return false
  end
  local onCursor = GetCursorInfo()
  return onCursor == kind
end

-- Empty a slot, or put back what GetActionInfo reported for it.
local function RestoreSlot(slot, kind, id)
  ClearCursor()
  PickupThing(kind, id)
  if GetCursorInfo() then
    PlaceAction(slot)
  elseif kind ~= "summonmount" then
    PickupAction(slot)       -- nothing to put back: lift the slot's contents off
  end
  -- A saved mount that could not be picked up leaves the slot as it is.
  ClearCursor()
end

-- A mount the player put on a bar button by hand (Wesso: Warhorse on plain Z,
-- slot 32, 2026-12-09). Apply keeps it when the profile puts nothing there.
-- A Mount Journal drag reports "summonmount"; a class mount dragged from the
-- Spellbook reports "spell", so match those by name.
local CLASS_MOUNTS = {
  ["Summon Warhorse"] = true, ["Summon Charger"] = true,
  ["Summon Felsteed"] = true, ["Summon Dreadsteed"] = true,
}

local function SpellName(id)
  if C_Spell and C_Spell.GetSpellName then return C_Spell.GetSpellName(id) end
  if GetSpellInfo then return (GetSpellInfo(id)) end
  return nil
end

local function IsMount(slot)
  local t, id = GetActionInfo(slot)
  if t == "summonmount" then return true end
  if t == "spell" and id then
    local name = SpellName(id)
    return name ~= nil and CLASS_MOUNTS[name] == true
  end
  return false
end

-- Placeholder: an empty account-wide macro put on bar buttons a key fires but
-- the profile leaves empty, so the bars show which buttons the keys use.
-- Unique name, because the empty checks key off it. KeyKit treats a slot
-- holding it as empty: Clear clears it, Apply places over it. Off by default
-- since 1.20; with the box unticked, Apply lifts every pad off the bars.
local PAD_NAME, PAD_ICON = "KK_pad", 135864
local LAST_SLOT = 180          -- highest action slot KeyKit's bars use (Core.lua BAR_BASE)

local function IsPad(slot)
  local t, id = GetActionInfo(slot)
  return t == "macro" and GetMacroInfo(id) == PAD_NAME
end

-- Macro index of KK_pad, created if missing. nil if the account macros are full.
local function EnsurePad()
  local idx = GetMacroIndexByName(PAD_NAME)
  if idx and idx > 0 then return idx end
  if GetNumMacros() >= (MAX_ACCOUNT_MACROS or 120) then return nil end
  CreateMacro(PAD_NAME, PAD_ICON, "", false)
  idx = GetMacroIndexByName(PAD_NAME)
  return idx and idx > 0 and idx or nil
end

-- Paladin Mouse 5 (1.29): a plain macro, one cast per press. Bound only from
-- ApplyProfile (the Apply button or auto-apply), never at login. Body is
-- /cast [@mouseover,help,nodead][@player] Purify, or Cleanse once this
-- character knows Cleanse (spell 4987). A profile that lists Cleanse on a
-- later level row must not pick Cleanse while the spell is unknown (Wesso
-- at 40: Purify known, Cleanse not). Two macros, so Undo can restore the
-- other bind without rewriting a shared body.
local M5_PURIFY, M5_CLEANSE = "KK_M5Purify", "KK_M5Cleanse"
local M5_ICON = 135894
local CLEANSE_SPELL_ID = 4987
local M5_BODY = {
  Purify = "/cast [@mouseover,help,nodead][@player] Purify",
  Cleanse = "/cast [@mouseover,help,nodead][@player] Cleanse",
}

local function KnowsCleanse()
  if IsSpellKnown and IsSpellKnown(CLEANSE_SPELL_ID) then return true end
  if IsPlayerSpell and IsPlayerSpell(CLEANSE_SPELL_ID) then return true end
  return false
end

local function PaladinM5Spell()
  if KnowsCleanse() then return "Cleanse" end
  return "Purify"
end

local function EnsureOneM5(spell)
  local name = (spell == "Cleanse") and M5_CLEANSE or M5_PURIFY
  local idx = GetMacroIndexByName(name)
  if idx and idx > 0 then return name end
  local n = GetNumMacros()
  if n and n >= (MAX_ACCOUNT_MACROS or 120) then return nil end
  CreateMacro(name, M5_ICON, M5_BODY[spell], false)
  idx = GetMacroIndexByName(name)
  return idx and idx > 0 and name or nil
end

-- Recreate both macros if either is missing. Apply binds only the known spell.
local function EnsureM5Macros()
  return EnsureOneM5("Purify"), EnsureOneM5("Cleanse")
end

-- saveKey is Apply's SaveKey, so Undo can put the previous BUTTON5 back.
local function BindPaladinM5(_, saveKey)
  local _, class = UnitClass("player")
  if class ~= "PALADIN" then return end
  local purifyName, cleanseName = EnsureM5Macros()
  local spell = PaladinM5Spell()
  local name = (spell == "Cleanse") and cleanseName or purifyName
  if not name then return "full" end
  if saveKey then saveKey("BUTTON5") end
  local ok = SetOne("BUTTON5", "macro", name)
  if not ok then
    Print("could not bind Mouse 5 to " .. name .. ".")
    return "bind-failed"
  end
  return true
end

-- Classes with no forms or stances get full Shift and Ctrl layers: copies of the
-- plain layer on ElvUI bars 2 and 8 (Shift) and 9 and 10 (Ctrl). Druid, Rogue and
-- Warrior use pages 7 to 10 for forms and stances, so they keep the compact Shift
-- bar (bar 2) and bind Ctrl keys straight to the spell.
local FORMLESS = { HUNTER = true, MAGE = true, PALADIN = true, PRIEST = true, SHAMAN = true, WARLOCK = true }

local function Formless()
  local _, class = UnitClass("player")
  return FORMLESS[class] == true
end

-- True when a profile places at least one spell on a Ctrl key. Formless classes
-- whose profiles never use Ctrl (Paladin, Shaman) skip bars 9 and 10.
local function ProfileHasCtrl(p)
  if not p or not p.binds then return false end
  for _, b in ipairs(p.binds) do
    if b.layer == "ctrl" then return true end
  end
  return false
end

-- Ctrl block (bars 9+10) only for formless classes with Ctrl binds on the
-- selected profile, or on any class-default profile when nothing is selected.
local function WantCtrlBlock()
  if not Formless() then return false end
  local _, class = UnitClass("player")
  local cls = class and class:lower()
  local cur = applying or selected
  if cur and cur.class == cls then
    return ProfileHasCtrl(cur)
  end
  -- At login nothing is selected: use the profile this character last applied,
  -- so the block count (and the bar positions that follow it) stays the same
  -- between login and Apply.
  local applied = char and char.appliedProfileId
  if applied then
    for _, p in ipairs(ns.PROFILES or {}) do
      if p.id == applied and p.class == cls then return ProfileHasCtrl(p) end
    end
  end
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.class == cls and ProfileHasCtrl(p) then return true end
  end
  return false
end

-- The profile being applied, else the selected one (Apply calls SetupBars before
-- appliedProfileId is set), else the last applied profile. Used by form paging
-- and the bar 7 -> 14 move.
local function FormsProfile()
  local _, class = UnitClass("player")
  local cls = class and class:lower()
  local cur = applying or selected
  if cur and cur.class == cls then return cur end
  local applied = char and char.appliedProfileId
  if applied then
    for _, p in ipairs(ns.PROFILES or {}) do
      if p.id == applied then return p end
    end
  end
end

local function WantFormPaging()
  return ns.Forms and ns.Forms.WantsPaging and ns.Forms.WantsPaging(FormsProfile())
end

-- 1.34: Druid Optimal only. A key the profile reserves for an unlearned spell
-- is cleared (per-character), then rebound when the spell is learned.
local pendingQueued, pendingWaitCombat = false, false

local function IsDruidFormsProfile(p)
  return p and p.class == "druid" and p.forms == true
end

local function IsFormPageSlot(slot)
  -- Cat 73-84, prowl 85-96, bear 97-108 (Forms.lua FORM_BASE).
  return slot and slot >= 73 and slot <= 108
end

local function QueueUnknownBind(b, slot)
  if not b or not b.key then return end
  if BIND_ALWAYS_DENY[b.key] then return end
  -- Form-page slots share the page-1 key (Q stays ACTIONBUTTON8). Do not
  -- clear it; record the slot so a later learn can replace the placeholder.
  -- Other bar slots (e.g. leftover SHIFT-Z on ELVUIBAR2BUTTON11) still
  -- clear the key, as 1.34 does, and rebind with SetBindingSpell on learn.
  if IsFormPageSlot(slot) then
    char.pendingSlots = char.pendingSlots or {}
    char.pendingSlots[slot] = { kind = b.kind, value = b.value, key = b.key }
    return
  end
  SetBinding(b.key)
  char.pendingBinds = char.pendingBinds or {}
  char.pendingBinds[b.key] = { kind = b.kind, value = b.value }
end

local function FlushPendingBinds()
  if not char or not char.formsActive then return end
  if InCombatLockdown and InCombatLockdown() then
    pendingWaitCombat = true
    return
  end
  local n = 0
  local function pendingReady(info)
    if not (info and info.value) then return false end
    if info.kind == "spell" then return KnownSpell(info.value) end
    if info.kind == "macro" and ns.Macros and ns.Macros.Ready then
      return ns.Macros.Ready(info.value)
    end
    return false
  end
  local slots = char.pendingSlots
  if slots then
    for slot, info in pairs(slots) do
      if pendingReady(info) then
        -- Only fill a leftover pad or an empty slot; never clobber a real spell.
        if (IsPad(slot) or not GetActionInfo(slot)) and PickUp(info.kind, info.value) then
          PlaceAction(slot)
          ClearCursor()
          slots[slot] = nil
          n = n + 1
        else
          ClearCursor()
        end
      end
    end
  end
  local pending = char.pendingBinds
  if pending then
    for key, info in pairs(pending) do
      if pendingReady(info) then
        if not BIND_ALWAYS_DENY[key] and SetOne(key, info.kind, info.value) then
          char.direct[key] = true
          pending[key] = nil
          n = n + 1
        end
      end
    end
  end
  if n > 0 then SaveBindings(CHARACTER) end
end

local function SchedulePendingBinds()
  if not char or not char.formsActive then return end
  if pendingQueued then return end
  pendingQueued = true
  C_Timer.After(0.5, function()
    pendingQueued = false
    FlushPendingBinds()
    if ns.RefreshDruidForms then
      ns.RefreshDruidForms(char.formsActive and FormsProfile() or nil)
    end
  end)
end

-- Key -> bar button: the wow-config bindings template (ns.BAR_KEYS, generated),
-- plus the full Shift and Ctrl layers (ns.FORMLESS_KEYS) for classes that have them.
local barKeys
local function BarKeys()
  if not barKeys then
    barKeys = {}
    for k, cmd in pairs(ns.BAR_KEYS or {}) do barKeys[k] = cmd end
    if Formless() then
      for k, cmd in pairs(ns.FORMLESS_KEYS or {}) do barKeys[k] = cmd end
    end
  end
  return barKeys
end

-- The bar button a key fires: the wow-config bindings template first, since
-- Apply rebinds the bars to it. Keys the template does not list keep whatever
-- bar button they fire now.
local function BarCommandFor(key)
  local cmd = BarKeys()[key]
  if ns.SlotForCommand(cmd) then return cmd end
  local current = GetBindingAction(key)
  if ns.SlotForCommand(current) then return current end
  return nil
end

-- Plain and Alt keys go on bars. Shift keys go on the Shift bars (ElvUI bars 2
-- and 8) and Ctrl keys on the Ctrl bars (9 and 10, formless classes only), and
-- only when their button is on one of those bars. A form class's other Shift keys
-- (Shift-3, Shift-C...) fire the plain key's button, so a Shift spell there would
-- replace the plain key's spell. Those, mouse keys and any key without a bar
-- button are bound straight to the spell.
local MOD_BAR = {
  shift = { ELVUIBAR2BUTTON = true, ELVUIBAR8BUTTON = true },
  ctrl  = { ELVUIBAR9BUTTON = true, ELVUIBAR10BUTTON = true },
}
-- Shift and Ctrl bars come in pairs, like plain bars 1 and 3.
-- The two bars of each block. The Plain and Alt blocks are pairs for every class;
-- the Shift and Ctrl pairs exist only for formless classes.
local PAIRS = {
  { "ACTIONBUTTON", "MULTIACTIONBAR3BUTTON" },
  { "MULTIACTIONBAR4BUTTON", "MULTIACTIONBAR2BUTTON" },
  { "ELVUIBAR2BUTTON", "ELVUIBAR8BUTTON", formless = true },
  { "ELVUIBAR9BUTTON", "ELVUIBAR10BUTTON", formless = true },
}
-- Template binding of a formless-layer key that is not a bar button.
local TEMPLATE_OTHER = { ["SHIFT-B"] = "OPENALLBAGS" }

local function OnBar(modLayer, cmd)
  if modLayer == "none" or modLayer == "alt" then return true end
  if modLayer == "ctrl" and not Formless() then return false end
  return MOD_BAR[modLayer] ~= nil and MOD_BAR[modLayer][(ns.BarSlots(cmd))] == true
end

-- A block shows both its bars or neither: add the partner of any bar in t, so a
-- bar whose keys the profile leaves empty still gets its placeholders.
local function CompletePairs(t, make)
  local formless = Formless()
  for _, p in ipairs(PAIRS) do
    if (formless or not p.formless) and (t[p[1]] or t[p[2]]) then
      for _, bar in ipairs(p) do t[bar] = t[bar] or make(bar) end
    end
  end
end

local LAYER_ORDER = { none = 1, alt = 2, ctrl = 3, shift = 4 }

-- Racials: Alt-4 and Alt-5 are free in every class's profile, so every race's
-- active racials go there, on top of whatever profile is applied. KeyKit looks the
-- names up in the spellbook, so a racial this character does not have is never
-- added. Combat racials come first, so they get Alt-4. A profile that binds
-- Alt-4 or Alt-5 itself keeps its own spell.
local RACIAL_KEYS = { "ALT-4", "ALT-5" }
local RACIALS = {
  -- Forever's two active racials per race (Warcraft Tavern and Method, Nov 2026).
  -- Combat first. A race has two, so its first known one takes Alt-4.
  "Will to Survive", "Stoneform", "Escape Artist", "Eureka!", "Elune's Light",
  "Blood Fury", "Shatter Curse", "War Stomp", "Berserking", "Will of the Forsaken",
  "Read Ley Line", "Read Leyline",
  -- Utility and movement.
  "Perception", "Find Treasure", "Shadowmeld", "Rapid Regeneration", "Cannibalize",
  "Cultivation", "Skysight", "Walk on Air",
}

-- When a talent swap's `known` spell is learned, it takes the key that held
-- `takes_slot_of` (preview and Apply). The displaced spell goes to the junk
-- drawer unless a ring already holds it (Rings.lua).
local function ApplyTalentSwaps(binds)
  local swaps = ns.TALENT_SWAPS
  if not swaps or #swaps == 0 then return binds end
  local _, token = UnitClass("player")
  local cls = token and token:lower()
  local out = {}
  for _, b in ipairs(binds) do
    local bb = b
    if b.kind == "spell" and b.value then
      for _, swap in ipairs(swaps) do
        if swap.class == cls and b.value == swap.takes_slot_of and KnownSpell(swap.known) then
          bb = {}
          for k, v in pairs(b) do bb[k] = v end
          bb.value, bb.label = swap.known, swap.known
          break
        end
      end
    end
    out[#out + 1] = bb
  end
  return out
end

-- The profile's binds plus this character's racials on the racial keys.
local function WithRacials(p)
  if not p then return {} end
  local binds, used = {}, {}
  for _, b in ipairs(p.binds) do
    binds[#binds + 1] = b
    used[b.key] = true
  end
  local i = 1
  for _, name in ipairs(RACIALS) do
    while RACIAL_KEYS[i] and used[RACIAL_KEYS[i]] do i = i + 1 end
    local key = RACIAL_KEYS[i]
    if not key then break end
    if KnownSpell(name) then
      local base, l = ns.SplitKey(key)
      binds[#binds + 1] = { key = key, base = base, layer = l, label = name,
                            kind = "spell", value = name, role = "utility" }
      used[key] = true
      i = i + 1
    end
  end
  return ApplyTalentSwaps(binds)
end

local function InCombat(what)
  if InCombatLockdown() then
    SetStatus("|cffff6060You're in combat. " .. what .. " once the fight is over.|r")
    return true
  end
  return false
end

-- Place the ten ElvUI bars of the layout, through ElvUI's own settings. Every class
-- gets the utility row and the Plain and Alt blocks. Formless classes also get the
-- Shift block (bars 2 and 8) and the Ctrl block (bars 9 and 10). Form classes get
-- the compact 4-wide Shift bar (bar 2) and no bars 8, 9 or 10.
--
-- Buttons are 36 wide with 3 between them, and no bar has a backdrop, so a bar's
-- frame is exactly its buttons: n buttons are n*36 + (n-1)*3 wide. A mover's x is
-- the center of its bar and its y the bottom edge.
--   Utility row, y 4: bar 6 (12 buttons, 465 wide) then bar 7 (6 buttons, 231 wide),
--     3 apart, 699 in all, from -349.5 to 349.5. Centers: -349.5 + 465/2 = -117
--     and 349.5 - 231/2 = 234.
--   Blocks: each is two bars of 12 buttons, 6 per row, so 231 wide and 4 rows
--     tall. Left to right: Shift, Plain, Alt, and Ctrl when the class shows it.
--     The visible blocks are centered on x 0.
--       3 blocks (no Ctrl, e.g. Paladin; the `full` table): version 8 (KeyKit
--         1.26) widens only the horizontal gutters to 24 px (vertical stays
--         12). Stride 255, 741 wide, -370.5 to 370.5. Shift -255, Plain 0,
--         Alt 255. The hidden Ctrl bars keep the next column, 510. Lower y
--         stays 52, upper y stays 139, block top 214. Version 9 (KeyKit 1.41)
--         drops the upper bars 9 px, to y 130, so the gap between the Q-row
--         bar and the F-row bar is 3, the same as the spacing between slots
--         (lower top 52 + 75 = 127, 127 + 3 = 130). Block top 205. The lower
--         bars stay at 52, so the 12 px gap above the utility row is unchanged.
--         This `full` table is
--         shared by every formless class whose applied profile has no Ctrl
--         binds (Paladin, Shaman, Priest Discipline/Holy, Mage Fire/Frost,
--         and low-level Mage Arcane, Priest Shadow and Hunter), not only
--         Paladin.
--       4 blocks (Ctrl shown, `full4`): unchanged from version 6. Centers 234
--         apart. 933 wide, -466.5 to 466.5. Shift -351, Plain -117, Alt 117,
--         Ctrl 351. Lower y 43, upper y 121, block top 196.
--       2 blocks (form classes: Plain and Alt, with the compact Shift bar on the
--         utility row): Plain -117, Alt 117, the same strings as `full4`.
--     A bar is 2 rows: 36 + 3 + 36 = 75 tall.
--   Stance bar: formless 3-block (version 8) sits in the column right of Alt,
--     12 above the blocks' top: x 510, y 226. Formless 4-block stays over Ctrl
--     at 351,199. Form classes have no Ctrl block, so theirs stays centered
--     over the Plain and Alt blocks at x 0, y 199.
-- A bar's position is set once per layout version, so a bar you move stays where
-- you put it. Out of combat only.
-- Movers are account-wide but the tags are per character, so a form-class
-- character can leave bar 2 and the stance bar at its compact spots for a
-- formless one (or the reverse), and a character with the other block count
-- leaves the blocks at its centers. When a mover sits exactly on another known
-- position of that bar, it is moved to this character's. Any other position is
-- left alone: it may be a bar you dragged.
-- Version 6 (KeyKit 1.21) centered the visible blocks. Version 7 (KeyKit 1.25)
-- set 12 px gutters on the 3-block (`full`) row. Version 8 (KeyKit 1.26)
-- widens only the 3-block horizontal gutters to 24 px (vertical stays 12).
-- Version 9 (KeyKit 1.41) closes the 3-block gap between the two bars of each
-- block to 3 px (upper y 139 -> 130). full4 and compact are unchanged.
-- Tags name the block count ("9full3", "9full4", "9compact"), so every bar is
-- placed once again on the first 1.41 login, whatever its saved position.
local BAR_LAYOUT_VERSION = 9       -- bump to place the bars again, once
local BAR_SETUP = {
  -- name = { mover, full = position with 3 blocks, full4 = with 4 blocks (Ctrl
  --          shown), compact = bar 2's position for form classes, row = buttons
  --          in a one-row utility bar, formless = formless classes only,
  --          ctrl = Ctrl block only when the profile uses Ctrl binds }
  bar6  = { mover = "ElvAB_6",  full = "BOTTOM,ElvUIParent,BOTTOM,-117,4", row = 12 },
  bar7  = { mover = "ElvAB_7",  full = "BOTTOM,ElvUIParent,BOTTOM,234,4", row = 6 },
  -- Druid Optimal only: the 6-button utility half moves here so page 7 is the cat page.
  bar14 = { mover = "ElvAB_14", full = "BOTTOM,ElvUIParent,BOTTOM,234,4", row = 6, formsDruid = true },
  bar1  = { mover = "ElvAB_1",  full = "BOTTOM,ElvUIParent,BOTTOM,0,130",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,-117,121" },
  bar3  = { mover = "ElvAB_3",  full = "BOTTOM,ElvUIParent,BOTTOM,0,52",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,-117,43" },
  bar4  = { mover = "ElvAB_4",  full = "BOTTOM,ElvUIParent,BOTTOM,255,130",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,117,121" },
  bar5  = { mover = "ElvAB_5",  full = "BOTTOM,ElvUIParent,BOTTOM,255,52",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,117,43" },
  bar2  = { mover = "ElvAB_2",  full = "BOTTOM,ElvUIParent,BOTTOM,-255,130",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,-351,121",
            compact = "BOTTOM,ElvUIParent,BOTTOM,-442,4" },
  bar8  = { mover = "ElvAB_8",  full = "BOTTOM,ElvUIParent,BOTTOM,-255,52",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,-351,43", formless = true },
  bar9  = { mover = "ElvAB_9",  full = "BOTTOM,ElvUIParent,BOTTOM,510,130",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,351,121", formless = true, ctrl = true },
  bar10 = { mover = "ElvAB_10", full = "BOTTOM,ElvUIParent,BOTTOM,510,52",
            full4 = "BOTTOM,ElvUIParent,BOTTOM,351,43", formless = true, ctrl = true },
}
-- The stance bar is not one of the ten bars: ElvUI gives it a mover (ShiftAB) and no
-- AB.handledBars entry. Only its position is set here, never its button settings.
local STANCE_MOVER = "ShiftAB"
local STANCE_AT = { full = "BOTTOM,ElvUIParent,BOTTOM,510,226", compact = "BOTTOM,ElvUIParent,BOTTOM,0,199",
                    full4 = "BOTTOM,ElvUIParent,BOTTOM,351,199" }
-- Its own version: 5 moved the form classes' stance bar off the top of the Alt
-- block; 6 (1.21) follows the centered blocks; 7 (1.25) follows the 12 px
-- 3-block gutters; 8 (1.26) follows the 24 px horizontal 3-block gutters.
-- compact and full4 positions are unchanged.
local STANCE_LAYOUT_VERSION = 8

-- Another known position of a bar than `at`: one this layout writes for the
-- other class kind or the other block count.
local function KnownOther(s, at, current)
  if current == nil or current == at then return false end
  return current == s.full or current == s.full4 or current == s.compact
end
-- The pet bar is not one of the ten bars: ElvUI gives it a mover (PetAB) and
-- updates it through AB:PositionAndSizeBarPet, not UpdateButtonSettings.
-- Same position for every class. Height stays 22 so it fits under the unit frames.
local PET_MOVER = "PetAB"
-- Same x for every class. Version 2 (1.25) raises it to 226 so it sits with
-- the 3-block stance row and stays out of the raised Plain block; 4-block
-- and form-class characters share this one string. Version 8 does not move
-- it, so PET_LAYOUT_VERSION stays 2.
local PET_AT = "BOTTOM,ElvUIParent,BOTTOM,0,226"
local PET_LAYOUT_VERSION = 2
-- Shown only while a pet is out. ElvUI's own Forever default
-- (Defaults/Profile.lua), written out so the bar stays hidden whatever the
-- profile had: [pet] show; hide, plus hidden in a vehicle, override or possess bar.
local PET_VISIBILITY = "[novehicleui,pet,nooverridebar,nopossessbar] show; hide"

-- ElvUI swaps bar 1 to another page in a form or stance (bear form shows page 9,
-- cat 7, a warrior's stances 7 to 9, shadowform 7). KeyKit profiles have one plain
-- layer and put it on page 1, so those swaps hide the profile's spells. Drop every
-- paging clause that follows a form, stance or stealth; keep the rest (possess).
local function StripFormPaging(paging)
  local kept = {}
  for clause in (paging or ""):gmatch("[^;]+") do
    local c = clause:gsub("^%s+", ""):gsub("%s+$", "")
    if c ~= "" and not (c:find("bonusbar") or c:find("form") or c:find("stance") or c:find("stealth")) then
      kept[#kept + 1] = c .. ";"
    end
  end
  return table.concat(kept, " ")
end

local CAT_UTIL = { 73, 74, 75, 76, 77, 78 }
local BAR14_UTIL = { 157, 158, 159, 160, 161, 162 }

local function MigrateUtil(fromSlots, toSlots, saveSlot)
  for i = 1, #fromSlots do
    local src, dst = fromSlots[i], toSlots[i]
    if GetActionInfo(src) and not GetActionInfo(dst) then
      if saveSlot then saveSlot(src) saveSlot(dst) end
      ClearCursor()
      PickupAction(src)
      PlaceAction(dst)
      ClearCursor()
    end
  end
end

local function SetupBars(saveSlot)
  if InCombatLockdown() then return end
  local E = ElvUI and ElvUI[1]
  local AB = E and E.GetModule and E:GetModule("ActionBars", true)
  if not (AB and AB.handledBars and AB.UpdateButtonSettings and E.db and E.db.actionbar) then return end
  char.barsPlaced = char.barsPlaced or {}
  local formless = Formless()
  local wantCtrl = WantCtrlBlock()
  local wantForms = WantFormPaging()
  local blocks = formless and (wantCtrl and 4 or 3) or 2
  for name, s in pairs(BAR_SETUP) do
    -- Ctrl bars (9+10) need a formless class that actually binds Ctrl. Other
    -- formless-only bars (Shift bar 8) stay on for every formless class.
    -- Utility row (bar6/7) stays on: Ash has not confirmed those slots are empty.
    local want
    if s.ctrl then
      want = wantCtrl
    elseif s.formsDruid then
      want = wantForms
    else
      want = formless or not s.formless
    end
    if name == "bar7" and wantForms then want = false end
    -- Bar 2 has a form-class position, and the block bars one per block count.
    -- The utility row sits in the same place for everyone, so it keeps one tag.
    local compact = not formless and s.compact ~= nil
    local four = not compact and blocks ~= 3 and s.full4 ~= nil
    local at = compact and s.compact or (four and s.full4) or s.full
    local tag = BAR_LAYOUT_VERSION .. (compact and "compact" or "full")
                .. ((not compact and s.full4) and blocks or "")
    local set = { buttons = s.row or 12, buttonsPerRow = s.row or (compact and 4 or 6),
                  buttonSize = 36, buttonSpacing = 3, backdrop = false }
    -- Every bar hides empty slots (an empty slot keeps its place, it just isn't
    -- drawn). Block bars also fill from the top left. Nothing here touches what
    -- is on a bar's buttons, so items on the utility row stay.
    set.showGrid = false
    if not s.row then set.point = "TOPLEFT" end
    local bar = E.db.actionbar[name]
    if bar and AB.handledBars[name] then
      local changed = bar.enabled ~= want
      if name == "bar1" and type(bar.paging) == "table" and E.myclass then
        -- Save ElvUI's original (or profile default) once, before the first strip
        -- or Design A write, so switching off a forms profile can restore it.
        if char.formPagingSaved == nil then
          local current = bar.paging[E.myclass] or ""
          local designed = ns.Forms and ns.Forms.PagingFor and ns.Forms.PagingFor(E.myclass)
          if current == "" or current == designed then
            local default = E.P and E.P.actionbar and E.P.actionbar.bar1
              and E.P.actionbar.bar1.paging and E.P.actionbar.bar1.paging[E.myclass]
            char.formPagingSaved = default or current or ""
          else
            char.formPagingSaved = current
          end
        end
        local paging
        if wantForms and ns.Forms.PagingFor then
          paging = ns.Forms.PagingFor(E.myclass)
        else
          paging = StripFormPaging(char.formPagingSaved)
        end
        if paging and bar.paging[E.myclass] ~= paging then bar.paging[E.myclass] = paging changed = true end
      end
      bar.enabled = want
      if want then
        for k, v in pairs(set) do
          if bar[k] ~= v then bar[k] = v changed = true end
        end
      end
      -- Place movers for enabled bars, and for disabled Ctrl bars so the
      -- reserved column is parked (1.25). The bar itself stays off.
      local place = false
      if at ~= nil and (want or s.ctrl) then
        place = char.barsPlaced[name] ~= tag
        if not place and E.db.movers and KnownOther(s, at, E.db.movers[s.mover]) then
          place = true       -- another character's layout left it there
        end
        if place then
          E.db.movers = E.db.movers or {}
          E.db.movers[s.mover] = at
          char.barsPlaced[name] = tag
          changed = true
        end
      end
      if changed then
        AB:UpdateButtonSettings(name)
        if place then E:SetMoverPoints(s.mover) end
      end
    end
  end
  -- Utility half: on a forms Druid, move slots 73-78 (cat page) to bar 14
  -- (157-162). Switch back to any other profile and they come home.
  if wantForms then
    if not char.utilityOnBar14 then
      MigrateUtil(CAT_UTIL, BAR14_UTIL, saveSlot)
      char.utilityOnBar14 = true
    end
  elseif char.utilityOnBar14 then
    MigrateUtil(BAR14_UTIL, CAT_UTIL, saveSlot)
    char.utilityOnBar14 = false
  end

  -- Like bar 2, the stance bar has one position per class kind and block count,
  -- so it is placed again when either changes, or when it sits exactly on another
  -- known spot. Skipped until ElvUI has made its mover.
  local kind = formless and ("full" .. blocks) or "compact"
  local stanceAt = formless and (blocks == 4 and STANCE_AT.full4 or STANCE_AT.full) or STANCE_AT.compact
  local stolen = E.db.movers and KnownOther(STANCE_AT, stanceAt, E.db.movers[STANCE_MOVER])
  if (char.barsPlaced.stanceBar ~= STANCE_LAYOUT_VERSION .. kind or stolen)
     and E.CreatedMovers and E.CreatedMovers[STANCE_MOVER] then
    E.db.movers = E.db.movers or {}
    E.db.movers[STANCE_MOVER] = stanceAt
    char.barsPlaced.stanceBar = STANCE_LAYOUT_VERSION .. kind
    E:SetMoverPoints(STANCE_MOVER)
  end
  -- Pet bar: settings plus one shared position. Skipped until ElvUI has made its mover.
  local pet = E.db.actionbar.barPet
  if pet and E.CreatedMovers and E.CreatedMovers[PET_MOVER] and AB.PositionAndSizeBarPet then
    local changed = false
    local set = {
      buttons = 10, buttonsPerRow = 10, point = "TOPLEFT",
      buttonSize = 36, buttonSpacing = 3, keepSizeRatio = false,
      buttonHeight = 22, backdrop = false, showGrid = false,
      visibility = PET_VISIBILITY,
    }
    for k, v in pairs(set) do
      if pet[k] ~= v then pet[k] = v changed = true end
    end
    local place = char.barsPlaced.barPet ~= PET_LAYOUT_VERSION
    if place then
      E.db.movers = E.db.movers or {}
      E.db.movers[PET_MOVER] = PET_AT
      char.barsPlaced.barPet = PET_LAYOUT_VERSION
      changed = true
    end
    if changed then
      AB:PositionAndSizeBarPet()
      if place then E:SetMoverPoints(PET_MOVER) end
    end
  end
end

---------------------------------------------------------------------------
-- Auto-apply (1.42): the active talent group's top tab picks the profile
-- family, the level picks its row. Forever keeps talent points in C_Traits:
-- one CamelotCombat config per spec group, one trait group per tab.
---------------------------------------------------------------------------
local function PlayerClass()
  local _, token = UnitClass("player")
  return token and token:lower()
end

-- ListRows' "your level" test, shared with auto-apply.
local function IsHere(p, cls, lvl)
  return p.class == cls and p.minLevel ~= nil and lvl >= p.minLevel and lvl <= (p.maxLevel or p.minLevel)
end

local function Try(fn, ...)
  if type(fn) ~= "function" then return nil end
  local ok, v = pcall(fn, ...)
  if ok then return v end
end

local function ActiveGroup()
  local si = C_SpecializationInfo
  return tonumber(si and Try(si.GetActiveSpecGroup)) or 1
end

-- Points spent per tab group (groupID -> n), or nil. Forever 1.60 counts them
-- from the tree's nodes, as ForeverDungeonJournal's CharacterSnapshot does: a
-- visible node's purchased (else active) rank goes to the first of its groups
-- that is a tab, once. GetGroupCurrencyInfo is the fallback for a client
-- without the node API; a tab with nothing spent can be missing from it.
local function TabPoints(tr, configID, treeID, tabs)
  local isTab, ids = {}, {}
  for _, t in ipairs(tabs) do
    isTab[t.groupID] = true
    ids[#ids + 1] = t.groupID
  end
  local nodeIDs = type(tr.GetNodeInfo) == "function" and Try(tr.GetTreeNodes, treeID)
  if type(nodeIDs) == "table" then
    local spent, any = {}, false
    for _, nodeID in ipairs(nodeIDs) do
      local node = Try(tr.GetNodeInfo, configID, nodeID)
      if type(node) == "table" then
        any = true
        local rank = tonumber(node.ranksPurchased) or 0
        if rank <= 0 then rank = tonumber(node.activeRank) or 0 end
        if node.isVisible ~= false and rank > 0 and type(node.groupIDs) == "table" then
          for _, groupID in ipairs(node.groupIDs) do
            if isTab[groupID] then
              spent[groupID] = (spent[groupID] or 0) + rank
              break
            end
          end
        end
      end
    end
    if any then return spent end
  end
  local currency = Try(tr.GetGroupCurrencyInfo, configID, ids)
  if type(currency) ~= "table" then return nil end
  local spent = {}
  for _, c in pairs(currency) do
    local id = type(c) == "table" and (c.traitNodeGroupID or c.groupID)
    if id then spent[id] = tonumber(c.spent or c.quantity or c.amount) or 0 end
  end
  return spent
end

-- Display name of the tab with the most points, or nil and why: "no trait
-- data" (the trait API missing or failing), "no talent points" or "tie".
local function TopTalentTab(g)
  local tr, ct, si = C_Traits, C_ClassTalents, C_SpecializationInfo
  if not tr then return nil, "no trait data" end
  local configID = ct and Try(ct.GetActiveConfigID)
  if not configID and si then configID = Try(si.GetCombatConfigIDForSpecGroup, g) end
  local info = configID and Try(tr.GetConfigInfo, configID)
  local treeID = info and info.treeIDs and info.treeIDs[1]
  local tabs = treeID and Try(tr.GetGroupDisplayInfoByTreeID, treeID)
  if type(tabs) ~= "table" then return nil, "no trait data" end
  local spent = TabPoints(tr, configID, treeID, tabs)
  if not spent then return nil, "no trait data" end
  local best, top, tie = nil, 0, false
  for _, t in ipairs(tabs) do
    local n = spent[t.groupID] or 0
    if n > top then
      best, top, tie = t.displayName, n, false
    elseif n > 0 and n == top then
      tie = true
    end
  end
  if tie then return nil, "tie" end
  if not best then return nil, "no talent points" end
  return best
end

local function IsOptimal(spec) return spec ~= nil and spec:find(" Optimal$") ~= nil end

-- 2 when the names are equal, 1 when one starts the other at a word break
-- ("Feral" and "Feral Combat"), else 0. Case is ignored.
local function NameMatch(a, b)
  a, b = a:lower(), b:lower()
  if a == b then return 2 end
  if a:sub(1, #b + 1) == b .. " " or b:sub(1, #a + 1) == a .. " " then return 1 end
  return 0
end

-- Tab name -> this class's family: "<name> Optimal" when it exists, else the
-- plain family. An equal name wins over a prefix, which counts only when it is
-- the one match.
local function FamilyForTab(name)
  if not name then return nil end
  local cls, fams, seen = PlayerClass(), {}, {}
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.class == cls and p.spec and not seen[p.spec] then
      seen[p.spec] = true
      fams[#fams + 1] = p.spec
    end
  end
  for _, optimal in ipairs({ true, false }) do
    for _, want in ipairs({ 2, 1 }) do
      local hit, n = nil, 0
      for _, f in ipairs(fams) do
        if IsOptimal(f) == optimal and NameMatch(name, (f:gsub(" Optimal$", ""))) == want then
          hit, n = f, n + 1
        end
      end
      if n == 1 then return hit end
    end
  end
end

-- An override (a spec name, or a personal profile id) or the talent pick.
local function AutoFamily(g)
  local override = char.autoFamily and char.autoFamily[g]
  return override or FamilyForTab(TopTalentTab(g))
end

-- A personal profile has no level rows: it is its own target.
local function AutoTarget(g)
  local family = AutoFamily(g)
  if not family then return nil end
  for _, p in ipairs(db.personal or {}) do
    if p.id == family then return p end
  end
  local cls, lvl = PlayerClass(), UnitLevel("player") or 0
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.spec == family and IsHere(p, cls, lvl) then return p end
  end
end

-- 4.1: off until set, except that a character whose applied profile is an
-- Optimal profile of its class turns it on (stored, so a later auto-apply of a
-- plain family does not turn it off again).
local function AutoEnabled()
  if char.autoApply == nil and char.appliedProfileId then
    local cls = PlayerClass()
    for _, p in ipairs(ns.PROFILES or {}) do
      if p.id == char.appliedProfileId then
        if p.class == cls and IsOptimal(p.spec) then char.autoApply = true end
        break
      end
    end
  end
  return char.autoApply == true
end

local function AutoLabel(p)
  if p.personal or not p.spec then return p.title or p.id end
  return (p.spec:gsub("^Retribution", "Ret")) .. " " .. tostring(p.minLevel)
end

-- True when a key or slot Apply recorded in snap differs from its saved value.
-- Apply saves every key and slot before it writes one, so this is the
-- before/after fingerprint of everything it can touch.
local function Changed(snap)
  for key, before in pairs(snap.keys) do
    if (GetBindingAction(key) or "") ~= before then return true end
  end
  for slot, before in pairs(snap.slots) do
    local t, id = GetActionInfo(slot)
    if (t or "") ~= before.kind or id ~= before.id then return true end
  end
  return false
end

-- 1.44: which of a row's spells (and Cleanse, for Mouse 5) this character
-- knows, as one sorted string. Login and /reload fire SPELLS_CHANGED with
-- nothing learned; auto-apply compares this with the last check or Apply of
-- the row to tell. Memory only: a /reload starts it empty.
local knownSig = {}
local function KnownSignature(p)
  local parts = {}
  for _, b in ipairs(WithRacials(p)) do
    if b.kind == "spell" then parts[#parts + 1] = b.value .. "=" .. tostring(KnownSpell(b.value) or 0) end
  end
  table.sort(parts)
  parts[#parts + 1] = "Cleanse=" .. tostring(KnowsCleanse())
  return table.concat(parts, ";")
end

-- opts.auto: no window access, the window's default binding set, and no chat
-- (the caller prints its one line). Returns the undo snapshot, or nil.
local function ApplyProfile(p, opts)
  if InCombat("Apply again") then return nil end
  local auto = opts and opts.auto
  applying = p
  -- Snapshot every key and bar slot this touches, so Undo can put them back.
  local snap = {
    set = GetCurrentBindingSet(), keys = {}, slots = {}, profile = p.title,
    direct = {}, char = CharId(), appliedProfileId = char.appliedProfileId or false,
  }
  for k in pairs(char.direct) do snap.direct[k] = true end
  local function SaveKey(key)
    if snap.keys[key] == nil then snap.keys[key] = GetBindingAction(key) or "" end
  end
  local function SaveSlot(slot)
    if not snap.slots[slot] then
      local t, id = GetActionInfo(slot)
      snap.slots[slot] = { kind = t or "", id = id }
    end
  end
  -- Rebuild the reserved-unlearned list for this Apply (Undo clears it).
  char.pendingBinds = {}
  char.pendingSlots = {}
  char.formsActive = IsDruidFormsProfile(p)
  SetupBars(SaveSlot)
  -- Macros must exist before PickUp places them on a bar button.
  if ns.Macros and ns.Macros.Ensure then
    ns.Macros.Ensure(p, SaveKey)
  end

  -- 0. Make the bars keyboard-shaped. For each bar the profile uses, every
  --    template key fires its template button, and any other key still firing
  --    a button on that bar (mouse buttons, stray Shift binds) is unbound,
  --    unless the profile binds that key itself.
  local profileKeys, useBars = {}, {}
  for _, b in ipairs(WithRacials(p)) do
    if b.kind then
      profileKeys[b.key] = true
      local cmd = BarKeys()[b.key]
      if cmd and OnBar(b.layer, cmd) then
        local bar = ns.BarSlots(cmd)
        if bar then useBars[bar] = true end
      end
    end
  end
  CompletePairs(useBars, function() return true end)
  local rebound = 0
  for key, cmd in pairs(BarKeys()) do
    local bar = ns.BarSlots(cmd)
    if bar and useBars[bar] and (GetBindingAction(key) or "") ~= cmd then
      SaveKey(key)
      if SoftSetBinding(key, cmd) then rebound = rebound + 1 end
    end
  end
  for bar in pairs(useBars) do
    for n = 1, 12 do
      local cmd = bar .. n
      for _, key in ipairs({ GetBindingKey(cmd) }) do
        if BarKeys()[key] ~= cmd and not profileKeys[key] then
          SaveKey(key)
          if SoftSetBinding(key) then rebound = rebound + 1 end
        end
      end
    end
  end

  -- Classes with forms have no Shift bar 8 or Ctrl bars: a key an earlier Apply (on a
  -- formless character) left on one goes back to its template binding, or to unbound.
  if not Formless() then
    for key, cmd in pairs(ns.FORMLESS_KEYS or {}) do
      if GetBindingAction(key) == cmd and not profileKeys[key] then
        local want = (ns.BAR_KEYS or {})[key] or TEMPLATE_OTHER[key]
        if want ~= cmd then
          SaveKey(key)
          if SoftSetBinding(key, want) then rebound = rebound + 1 end
        end
      end
    end
  end

  -- 1. Plan: which keys put their spell on a bar button, which bind directly.
  local order = {}
  for _, b in ipairs(WithRacials(p)) do
    if b.kind then order[#order + 1] = b end
  end
  table.sort(order, function(x, y)
    local lx, ly = LAYER_ORDER[x.layer] or 5, LAYER_ORDER[y.layer] or 5
    if lx ~= ly then return lx < ly end
    return x.key < y.key
  end)
  local plan, taken, bars, inProfile = {}, {}, {}, {}
  for _, b in ipairs(order) do
    inProfile[b.key] = true
    if b.form and ns.Forms and ns.Forms.Slot then
      -- The key stays the plain bar-1 button; the game pages to 7/8/9.
      local page1 = BarKeys()[b.base or b.key] or BarCommandFor(b.base or b.key)
      local n = page1 and ns.SlotForCommand(page1)
      local slot = n and ns.Forms.Slot(b.form, n)
      if slot and not taken[slot] then
        taken[slot] = true
        plan[#plan + 1] = { b = b, cmd = page1, slot = slot }
      else
        plan[#plan + 1] = { b = b }
      end
    else
      local placeable = b.kind == "spell" or b.kind == "item" or b.kind == "macro"
      local cmd = placeable and BarCommandFor(b.key)
      if cmd and not OnBar(b.layer, cmd) then cmd = nil end
      local slot = cmd and ns.SlotForCommand(cmd)
      if slot and not taken[slot] then
        taken[slot] = true
        local bar, slots = ns.BarSlots(cmd)
        bars[bar] = slots
        plan[#plan + 1] = { b = b, cmd = cmd, slot = slot }
      else
        plan[#plan + 1] = { b = b }
      end
    end
  end

  CompletePairs(bars, function(bar) return select(2, ns.BarSlots(bar .. "1")) end)

  -- 2. Keys an earlier Apply bound straight to a spell, that this profile
  --    leaves empty: give them back their wow-config binding (or none).
  local reset = 0
  for key in pairs(char.direct) do
    if not inProfile[key] then
      SaveKey(key)
      SoftSetBinding(key, BarKeys()[key])
      char.direct[key] = nil
      reset = reset + 1
    end
  end

  -- 3. Clear these bars first (checkbox): empty every slot on each bar used.
  local cleared = 0
  if db.clearBars then
    for _, slots in pairs(bars) do
      for _, slot in ipairs(slots) do
        if GetActionInfo(slot) and not (IsMount(slot) and not taken[slot]) then
          if not IsPad(slot) then cleared = cleared + 1 end
          SaveSlot(slot)
          ClearCursor()
          PickupAction(slot)
          ClearCursor()
        end
      end
    end
  end

  -- 4. Place and bind.
  local placed, bound, skipped = 0, 0, {}
  for _, step in ipairs(plan) do
    local b = step.b
    SaveKey(b.key)
    if step.slot then
      if PickUp(b.kind, b.value) then
        SaveSlot(step.slot)
        PlaceAction(step.slot)
        ClearCursor()
        if GetBindingAction(b.key) ~= step.cmd then SoftSetBinding(b.key, step.cmd) end
        char.direct[b.key] = nil
        placed = placed + 1
      else
        ClearCursor()
        skipped[#skipped + 1] = b.key .. " " .. b.value
        if char.formsActive then QueueUnknownBind(b, step.slot) end
      end
    elseif SetOne(b.key, b.kind, b.value) then
      char.direct[b.key] = true
      bound = bound + 1
    else
      skipped[#skipped + 1] = b.key .. " " .. b.value
      if char.formsActive then QueueUnknownBind(b) end
    end
  end

  -- 5. Fill with placeholders (checkbox): every empty button a key fires, on
  --    the bars this profile uses. Unlearned spells leave theirs empty, so
  --    they get one too.
  local pads, padsFull, unpadded = 0, false, 0
  if not db.placeholders then
    -- Box unticked: lift every pad off every bar (not only this profile's), so
    -- turning placeholders off clears an earlier Apply's pads. Only KK_pad goes.
    for slot = 1, LAST_SLOT do
      if IsPad(slot) then
        SaveSlot(slot)
        ClearCursor()
        PickupAction(slot)
        ClearCursor()
        unpadded = unpadded + 1
      end
    end
  else
    local padIdx = EnsurePad()
    padsFull = not padIdx
    for key, cmd in pairs(padIdx and BarKeys() or {}) do
      local bar = ns.BarSlots(cmd)
      local slot = ns.SlotForCommand(cmd)
      if bar and bars[bar] and slot and GetBindingAction(key) == cmd and not GetActionInfo(slot) then
        SaveSlot(slot)
        ClearCursor()
        PickupMacroFn(padIdx)
        PlaceAction(slot)
        ClearCursor()
        pads = pads + 1
      end
    end
    -- 1.35: Druid Optimal form pages (cat 73-84, prowl 85-96, bear 97-108)
    -- show on bar 1 via paging, so they are not in BarKeys() and were left
    -- blank. Same KK_pad as the other bars; never place over a real spell.
    -- Turning the checkbox off already lifts every pad through LAST_SLOT.
    if padIdx and char.formsActive and ns.Forms and ns.Forms.Slot then
      for _, form in ipairs({ "cat", "prowl", "bear" }) do
        for btn = 1, 12 do
          local slot = ns.Forms.Slot(form, btn)
          if slot and not GetActionInfo(slot) then
            SaveSlot(slot)
            ClearCursor()
            PickupMacroFn(padIdx)
            PlaceAction(slot)
            ClearCursor()
            pads = pads + 1
          end
        end
      end
    end
  end

  -- Paladin M5 macro (1.29). SaveKey first so Undo can restore the previous bind.
  local m5
  if p.class == "paladin" then
    m5 = BindPaladinM5(p, SaveKey)
  end

  local which
  if auto or not frame then
    -- The window's OnShow default.
    which = (GetCurrentBindingSet() == CHARACTER or Formless()) and CHARACTER or ACCOUNT
  else
    which = frame.charOnly:GetChecked() and CHARACTER or ACCOUNT
  end
  -- Reserved-key clears are character bindings so the account template
  -- (SHIFT-` = ACTIONBUTTON1, etc.) is left alone for other characters.
  if char.formsActive then which = CHARACTER end
  local savedOk, saved = pcall(SaveBindings, which)
  if not savedOk or saved == false then
    Print("SaveBindings failed.")
  end
  char.undo = snap
  char.appliedProfileId = p.id
  knownSig[p.id] = KnownSignature(p)
  -- The junk drawer follows the applied profile's keys (Rings.lua, 1.22).
  if ns.RebuildJunk then ns.RebuildJunk() end
  -- Forms ring: create or refresh on Druid Optimal; remove otherwise.
  if ns.RefreshDruidForms then
    ns.RefreshDruidForms(char.formsActive and p or nil)
  end
  applying = nil
  if frame then frame.undo:Enable() end
  if auto then return snap end
  local msg = ("Applied %s: placed %d on bars, %d placeholders, %d keys bound, saved for %s."):format(
    p.title, placed, pads, bound, which == CHARACTER and "this character" or "all characters")
  if cleared > 0 then msg = msg .. (" Cleared %d bar buttons first."):format(cleared) end
  if padsFull then msg = msg .. " Macro slots are full, so no placeholders." end
  if m5 == "full" then msg = msg .. " Macro slots are full, so Mouse 5 was not bound." end
  if unpadded > 0 then msg = msg .. (" Removed %d placeholders."):format(unpadded) end
  if rebound > 0 then msg = msg .. (" Rebound %d keys to the keyboard layout."):format(rebound) end
  if reset > 0 then msg = msg .. (" Reset %d keys this level leaves empty."):format(reset) end
  if #skipped > 0 then
    msg = msg .. (" Skipped %d (not learned yet?)."):format(#skipped)
    Print("Skipped: " .. table.concat(skipped, ", "))
  end
  SetStatus(msg)
  Print(msg)
  return snap
end

-- The Apply button. 4.7: applying another family than the talents pick makes
-- it this group's auto-apply family, also when talents pick nothing (a tie,
-- no points yet); applying the picked family clears that.
local function Apply()
  if not selected then return end
  if not ApplyProfile(selected, { auto = false }) then return end
  char.autoHold = {}
  local family = selected.personal and selected.id or (selected.class == PlayerClass() and selected.spec)
  if not family then return end
  local g = ActiveGroup()
  local picked = FamilyForTab(TopTalentTab(g))
  char.autoFamily = char.autoFamily or {}
  if family == picked then
    char.autoFamily[g] = nil
  else
    char.autoFamily[g] = family
  end
end

local function Undo()
  if not UndoUsable() then
    if frame then frame.undo:Disable() end
    return
  end
  local snap = char.undo
  if InCombat("Undo") then return end
  for slot, old in pairs(snap.slots or {}) do
    RestoreSlot(slot, old.kind, old.id)
  end
  for key, action in pairs(snap.keys) do
    if action == "" then
      -- Undo clear is not a template/stale path: only BUTTON3 stays denied.
      if not BIND_ALWAYS_DENY[key] then SetBinding(key) end
    else
      SetOne(key, ns.ActionToEntry(action))
    end
  end
  if snap.direct then char.direct = snap.direct end
  SaveBindings(snap.set or GetCurrentBindingSet())
  char.undo = nil
  char.formsActive = false
  char.pendingBinds = nil
  char.pendingSlots = nil
  -- 4.7: auto-apply leaves the undone row alone for this group until its
  -- target changes. Snapshots from before 1.42 have no appliedProfileId.
  char.autoHold = char.autoHold or {}
  char.autoHold[ActiveGroup()] = char.appliedProfileId
  if snap.appliedProfileId ~= nil then char.appliedProfileId = snap.appliedProfileId or nil end
  if ns.RefreshDruidForms then ns.RefreshDruidForms(nil) end
  if frame then frame.undo:Disable() end
  local msg = "Put back the keys and bar buttons from before " .. (snap.profile or "the last Apply") .. "."
  SetStatus(msg)
  Print(msg)
end

-- Run a click handler; if it fails, say so in the window and chat.
local function Safe(what, fn)
  local ok, err = xpcall(fn, function(e) return tostring(e) .. "\n" .. (debugstack and debugstack(2, 3, 0) or "") end)
  if not ok then
    ClearCursor()
    applying = nil
    SetStatus("|cffff6060" .. what .. " failed. The error is in chat; please send it to Ryan's addon helper.|r")
    Print(what .. " failed: " .. err)
  end
end

-- 4.4-4.6: check after talent, level, learn and zone events. A talent event
-- waits for 2 s with no further talent event or SPELLS_CHANGED (the post-swap
-- burst re-learns spells; Dual Spec Action Bars restores 1.5 s after it, so
-- KeyKit lands last). Other events wait 0.5 s. No wait runs past 6 s from the
-- first event, and none before 3 s after the first PLAYER_ENTERING_WORLD.
local autoTalent, autoLearn, autoWaitCombat = false, false, false
local autoToken, autoFirstAt, autoNotBefore, autoReady = 0, nil, 0, false
local ScheduleAuto

local function RunAutoCheck()
  if not (char and AutoEnabled()) then
    autoTalent, autoLearn = false, false
    return
  end
  if InCombatLockdown() then
    autoWaitCombat = true
    return
  end
  if GetCursorInfo() then          -- the player is dragging something
    C_Timer.After(1, function() ScheduleAuto() end)
    return
  end
  local talent, learn = autoTalent, autoLearn
  autoTalent, autoLearn = false, false
  local g = ActiveGroup()
  local target = AutoTarget(g)
  if not target then return end
  char.autoHold = char.autoHold or {}
  if char.autoHold[g] then
    if char.autoHold[g] == target.id then return end
    char.autoHold[g] = nil
  end
  -- A talent change or a learn can change slots or Mouse 5 within one row. A
  -- learn counts only when the row's known spells changed since the last
  -- check or Apply: login and /reload fire SPELLS_CHANGED too, and a same-row
  -- Apply with Clear bars on would wipe hand-placed buttons.
  if target.id == char.appliedProfileId and not talent then
    if not learn then return end
    local sig = KnownSignature(target)
    if knownSig[target.id] == nil or knownSig[target.id] == sig then
      knownSig[target.id] = sig
      return
    end
  end
  local before = char.undo
  local snap = ApplyProfile(target, { auto = true })
  if not snap then return end
  if not Changed(snap) then
    char.undo = before
    return
  end
  Print(AutoLabel(target) .. " applied.")
end

ScheduleAuto = function(kind)
  if not char then return end
  if kind == "talent" then autoTalent = true elseif kind == "learn" then autoLearn = true end
  local now = GetTime and GetTime() or 0
  if kind == "login" then
    autoReady = true
    autoNotBefore = now + 3        -- after SetupBars (1 s) and DSAB's login restore (3 s)
  end
  if not autoReady then return end
  autoFirstAt = autoFirstAt or now
  local wait = math.min(autoTalent and 2 or 0.5, math.max(0, autoFirstAt + 6 - now))
  wait = math.max(wait, autoNotBefore - now)
  autoToken = autoToken + 1
  local token = autoToken
  C_Timer.After(wait, function()
    if token ~= autoToken then return end
    autoFirstAt = nil
    Safe("Auto-apply", RunAutoCheck)
  end)
end

local AUTO_EVENTS = {
  PLAYER_ENTERING_WORLD = "world", PLAYER_LEVEL_UP = "level",
  SPELLS_CHANGED = "learn", LEARNED_SPELL_IN_TAB = "learn",
  ACTIVE_TALENT_GROUP_CHANGED = "talent", ACTIVE_COMBAT_CONFIG_CHANGED = "talent",
  PLAYER_TALENT_UPDATE = "talent", TRAIT_CONFIG_UPDATED = "talent", CHARACTER_POINTS_CHANGED = "talent",
}

-- One event path: Druid Optimal pending binds (1.34) and auto-apply (1.42).
local function RegisterEvents()
  local events = CreateFrame("Frame")
  for ev in pairs(AUTO_EVENTS) do pcall(events.RegisterEvent, events, ev) end
  pcall(events.RegisterEvent, events, "PLAYER_REGEN_ENABLED")
  local sawWorld = false
  events:SetScript("OnEvent", function(_, ev)
    if ev == "PLAYER_REGEN_ENABLED" then
      if pendingWaitCombat then
        pendingWaitCombat = false
        FlushPendingBinds()
        if ns.RefreshDruidForms then
          ns.RefreshDruidForms(char.formsActive and FormsProfile() or nil)
        end
      end
      if autoWaitCombat then
        autoWaitCombat = false
        Safe("Auto-apply", RunAutoCheck)
      end
      return
    end
    local kind = AUTO_EVENTS[ev]
    -- Rebind reserved keys as spells are learned (Druid Optimal only).
    -- SPELLS_CHANGED can fire in bursts: SchedulePendingBinds throttles to 0.5s.
    -- In combat it waits for PLAYER_REGEN_ENABLED (SetBinding is protected).
    if kind == "learn" then SchedulePendingBinds() end
    if kind == "world" and not sawWorld then
      sawWorld = true
      kind = "login"
    end
    ScheduleAuto(kind)
  end)
end

local function SetAuto(on)
  char.autoApply = on and true or false
  if on then
    char.autoHold = {}
    ScheduleAuto("manual")
  end
  if frame then frame.auto:SetChecked(char.autoApply) end
end

local function AutoStatus()
  local g = ActiveGroup()
  local target = AutoTarget(g)
  local msg = "auto-apply " .. (AutoEnabled() and "on" or "off") .. ". Talent group " .. g .. ": "
  if target then
    msg = msg .. AutoLabel(target)
    if char.autoFamily and char.autoFamily[g] then msg = msg .. " (picked by your last Apply)" end
    if char.autoHold and char.autoHold[g] == target.id then msg = msg .. ", held after Undo" end
  else
    local family = AutoFamily(g)
    local why
    if family then
      why = ("no profile for \"%s\" at level %d"):format(family, UnitLevel("player") or 0)
    else
      local tab, reason = TopTalentTab(g)
      why = tab and ("no profile for \"%s\""):format(tab) or reason
    end
    msg = msg .. "nothing to apply (" .. why .. ")"
  end
  Print(msg .. ". /kk auto on / off / reset")
end

local function ExportCurrent()
  local p = { name = "My bindings " .. date("%Y-%m-%d"), class = "any", levels = "any", binds = {} }
  for _, key in ipairs(ns.AllKeys()) do
    local kind, value = ns.ActionToEntry(GetBindingAction(key))
    if kind then p.binds[#p.binds + 1] = { key = key, kind = kind, value = value } end
  end
  return ns.Format(p)
end

---------------------------------------------------------------------------
-- Preview
---------------------------------------------------------------------------
local function Paint(w, color, text)
  local c = color or NEUTRAL
  local a = color and 0.55 or 0.18
  w.fill:SetColorTexture(c[1] * a, c[2] * a, c[3] * a, 0.95)
  w.edge:SetColorTexture(c[1] * 0.7, c[2] * 0.7, c[3] * 0.7, color and 1 or 0.4)
  w.action:SetText(text or "")
end

local function RefreshPreview()
  if not frame then return end
  for _, w in pairs(keyFrames) do Paint(w, nil, nil) end
  for _, b in ipairs(frame.layerButtons) do
    if b.layer == layer then b:LockHighlight() else b:UnlockHighlight() end
  end
  if not selected then
    frame.title:SetText("Pick a profile on the left")
    frame.info:SetText("")
    frame.note:SetText("")
    frame.url:SetText("")
    frame.apply:Disable()
    frame.delete:Hide()
    return
  end
  for _, b in ipairs(WithRacials(selected)) do
    local w = keyFrames[b.base]
    if w and b.layer == layer then
      local color = ns.ROLE_COLORS[b.role or ""] or (b.kind and NEUTRAL)
      Paint(w, color, b.label or b.value)
      if not b.kind then w.action:SetText((b.label or "") .. "\n|cff999999(look only)|r") end
    end
  end
  frame.title:SetText(selected.title)
  frame.info:SetText(("Class: %s   Levels: %s%s"):format(selected.class or "any", selected.levels or "any",
    selected.credit and selected.credit ~= "" and ("   By: " .. selected.credit) or ""))
  frame.note:SetText(selected.note or "")
  frame.url:SetText(selected.url or "")
  frame.url:SetCursorPosition(0)
  frame.apply:Enable()
  if selected.personal then frame.delete:Show() else frame.delete:Hide() end
end

local function Cap(s) return (s or ""):gsub("^%l", string.upper) end

-- Rows for the list: headers ("Retribution") and profiles. Your class only,
-- unless "Show all classes" is ticked.
local function ListRows()
  local rows, cls, lvl = {}, PlayerClass(), UnitLevel("player") or 0
  if #db.personal > 0 then
    rows[#rows + 1] = { header = "Your profiles" }
    for _, p in ipairs(db.personal) do rows[#rows + 1] = { profile = p } end
  end
  local haveClass = false
  for _, p in ipairs(ns.PROFILES or {}) do
    if p.class == cls then haveClass = true break end
  end
  local showAll = db.showAll or not haveClass
  local group
  for _, p in ipairs(ns.PROFILES or {}) do
    if showAll or p.class == cls or p.class == "any" then
      local g = p.spec and (showAll and (p.spec .. " " .. p.class) or p.spec) or Cap(p.class)
      if g ~= group then
        rows[#rows + 1] = { header = Cap(g) }
        group = g
      end
      rows[#rows + 1] = { profile = p, here = IsHere(p, cls, lvl) }
    end
  end
  return rows
end

local function RefreshList()
  local rows = ListRows()
  local child = frame.listChild
  local y = 0
  for i, row in ipairs(rows) do
    local b = listButtons[i]
    if not b then
      b = CreateFrame("Button", nil, child)
      b:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
      b.top = b:CreateFontString(nil, "OVERLAY", "GameFontNormal")
      b.top:SetPoint("TOPLEFT", 6, -4)
      b.top:SetWidth(200)
      b.top:SetJustifyH("LEFT")
      b.sub = b:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
      b.sub:SetPoint("TOPLEFT", b.top, "BOTTOMLEFT", 0, -2)
      b.sub:SetWidth(200)
      b.sub:SetJustifyH("LEFT")
      b:SetScript("OnClick", function(self)
        if not self.profile then return end
        selected = self.profile
        RefreshPreview()
        for _, o in ipairs(listButtons) do o:UnlockHighlight() end
        self:LockHighlight()
      end)
      listButtons[i] = b
    end
    b:ClearAllPoints()
    b:SetPoint("TOPLEFT", 0, -y)
    b:UnlockHighlight()
    if row.header then
      b.profile = nil
      b:SetSize(210, 22)
      b:EnableMouse(false)
      b.top:SetText("|cffd4af5a" .. row.header .. "|r")
      b.sub:SetText("")
      y = y + 24
    else
      local p = row.profile
      b.profile = p
      b:SetSize(210, 38)
      b:EnableMouse(true)
      b.top:SetText((row.here and "|cff33ff99" or "|cffffffff") .. (p.title or "") .. "|r")
      local sub = p.personal and ((p.class or "any") .. ", yours")
        or ("Level " .. (p.levels or "any"))
      if row.here then sub = sub .. "  |cff33ff99< your level|r" end
      b.sub:SetText(sub)
      if p == selected then b:LockHighlight() end
      y = y + 40
    end
    b:Show()
  end
  for i = #rows + 1, #listButtons do listButtons[i]:Hide() end
  child:SetHeight(math.max(1, y))
end

---------------------------------------------------------------------------
-- Import / export window
---------------------------------------------------------------------------
local function ShowTextWindow(mode)
  if not importFrame then
    local f = CreateFrame("Frame", "KeyKitImportFrame", UIParent, BackdropTemplateMixin and "BackdropTemplate")
    f:SetSize(520, 380)
    f:SetPoint("CENTER", 0, 40)
    f:SetFrameStrata("DIALOG")
    f:SetBackdrop({ bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
      edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border", tile = true, tileSize = 32, edgeSize = 24,
      insets = { left = 6, right = 6, top = 6, bottom = 6 } })
    f:EnableMouse(true)
    tinsert(UISpecialFrames, "KeyKitImportFrame")
    f.head = f:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    f.head:SetPoint("TOP", 0, -16)
    f.help = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    f.help:SetPoint("TOPLEFT", 20, -42)
    f.help:SetWidth(480)
    f.help:SetJustifyH("LEFT")
    local scroll = CreateFrame("ScrollFrame", "KeyKitImportScroll", f, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 20, -80)
    scroll:SetPoint("BOTTOMRIGHT", -40, 50)
    local edit = CreateFrame("EditBox", nil, scroll)
    edit:SetMultiLine(true)
    edit:SetFontObject(ChatFontNormal)
    edit:SetWidth(450)
    edit:SetAutoFocus(false)
    edit:SetScript("OnEscapePressed", edit.ClearFocus)
    scroll:SetScrollChild(edit)
    f.edit = edit
    f.save = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    f.save:SetSize(140, 24)
    f.save:SetPoint("BOTTOMLEFT", 20, 16)
    f.save:SetText("Add as my profile")
    f.save:SetScript("OnClick", function()
      local p, err = ns.Parse(edit:GetText())
      if not p then
        f.help:SetText("|cffff6060Could not read that: " .. err .. "|r")
        return
      end
      p.personal = true
      for i = #db.personal, 1, -1 do
        if db.personal[i].id == p.id then table.remove(db.personal, i) end
      end
      db.personal[#db.personal + 1] = p
      RefreshList()
      selected = p
      RefreshPreview()
      f:Hide()
      Print("Added " .. p.title .. ". Check the preview, then press Apply.")
    end)
    local close = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    close:SetSize(90, 24)
    close:SetPoint("BOTTOMRIGHT", -20, 16)
    close:SetText("Close")
    close:SetScript("OnClick", function() f:Hide() end)
    importFrame = f
  end
  local f = importFrame
  if mode == "export" then
    f.head:SetText("Export current bindings")
    f.help:SetText("Ctrl-A then Ctrl-C to copy. Paste it into Import on another character or computer.")
    f.edit:SetText(ExportCurrent())
    f.edit:HighlightText()
    f.edit:SetFocus()
  else
    f.head:SetText("Import a profile")
    f.help:SetText("Paste a KeyKit profile (Ctrl-V). One line each: 'name = ...', then 'KEY = spell Name', "
      .. "'KEY = cmd BINDING', 'KEY = macro Name'. It is saved on this computer only.")
    f.edit:SetText("")
    f.edit:SetFocus()
  end
  f:Show()
end

---------------------------------------------------------------------------
-- Main window
---------------------------------------------------------------------------
local function MakeKey(parent, base, cap, x, y, w)
  local k = CreateFrame("Frame", nil, parent)
  k:SetSize(w, KEY_H)
  k:SetPoint("TOPLEFT", x, -y)
  k.edge = k:CreateTexture(nil, "BACKGROUND")
  k.edge:SetAllPoints()
  k.fill = k:CreateTexture(nil, "BORDER")
  k.fill:SetPoint("TOPLEFT", 1, -1)
  k.fill:SetPoint("BOTTOMRIGHT", -1, 1)
  k.cap = k:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  k.cap:SetPoint("TOPLEFT", 4, -3)
  k.cap:SetText(cap)
  k.action = k:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  k.action:SetPoint("TOPLEFT", 3, -15)
  k.action:SetPoint("BOTTOMRIGHT", -3, 2)
  k.action:SetJustifyH("CENTER")
  k.action:SetJustifyV("MIDDLE")
  keyFrames[base] = k
  return k
end

local function Button(parent, text, w, onClick)
  local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
  b:SetSize(w, 24)
  b:SetText(text)
  b:SetScript("OnClick", onClick)
  return b
end

local function BuildFrame()
  local f = CreateFrame("Frame", "KeyKitFrame", UIParent, BackdropTemplateMixin and "BackdropTemplate")
  f:SetSize(860, 552)
  f:SetPoint("CENTER")
  f:SetFrameStrata("HIGH")
  f:SetBackdrop({ bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background-Dark",
    edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border", tile = true, tileSize = 32, edgeSize = 24,
    insets = { left = 6, right = 6, top = 6, bottom = 6 } })
  f:EnableMouse(true)
  f:SetMovable(true)
  f:RegisterForDrag("LeftButton")
  f:SetScript("OnDragStart", f.StartMoving)
  f:SetScript("OnDragStop", f.StopMovingOrSizing)
  f:Hide()
  tinsert(UISpecialFrames, "KeyKitFrame")
  frame = f

  local head = f:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
  head:SetPoint("TOPLEFT", 20, -16)
  head:SetText("KeyKit - keybind profiles")
  local close = CreateFrame("Button", nil, f, "UIPanelCloseButton")
  close:SetPoint("TOPRIGHT", -4, -4)

  -- Profile list
  f.showAll = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
  f.showAll:SetPoint("TOPLEFT", 14, -38)
  f.showAll:SetScript("OnClick", function(self)
    db.showAll = self:GetChecked() and true or false
    RefreshList()
  end)
  local sal = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  sal:SetPoint("LEFT", f.showAll, "RIGHT", 2, 0)
  sal:SetText("Show all classes")
  local scroll = CreateFrame("ScrollFrame", "KeyKitListScroll", f, "UIPanelScrollFrameTemplate")
  scroll:SetPoint("TOPLEFT", 16, -68)
  scroll:SetSize(214, 376)
  local child = CreateFrame("Frame", nil, scroll)
  child:SetSize(214, 1)
  scroll:SetScrollChild(child)
  f.listChild = child

  -- Profile details
  local px = 262
  f.title = f:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
  f.title:SetPoint("TOPLEFT", px, -44)
  f.info = f:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  f.info:SetPoint("TOPLEFT", f.title, "BOTTOMLEFT", 0, -4)
  f.note = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  f.note:SetPoint("TOPLEFT", f.info, "BOTTOMLEFT", 0, -4)
  f.note:SetWidth(570)
  f.note:SetJustifyH("LEFT")
  local srcLabel = f:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  srcLabel:SetPoint("TOPLEFT", px, -118)
  srcLabel:SetText("Source (copy with Ctrl-C):")
  f.url = CreateFrame("EditBox", nil, f, "InputBoxTemplate")
  f.url:SetSize(400, 18)
  f.url:SetPoint("LEFT", srcLabel, "RIGHT", 10, 0)
  f.url:SetAutoFocus(false)
  f.url:SetScript("OnEditFocusGained", function(self) self:HighlightText() end)
  f.url:SetScript("OnEscapePressed", f.url.ClearFocus)
  f.url:SetScript("OnChar", function(self) self:SetText(selected and selected.url or "") end)

  -- Layer tabs
  f.layerButtons = {}
  local names = { none = "Plain keys", shift = "Shift", alt = "Alt", ctrl = "Ctrl" }
  for i, l in ipairs(ns.LAYERS) do
    local b = Button(f, names[l], 90, function()
      layer = l
      RefreshPreview()
    end)
    b:SetPoint("TOPLEFT", px + (i - 1) * 94, -140)
    b.layer = l
    f.layerButtons[i] = b
  end

  -- Keyboard
  local top = 172
  for r, row in ipairs(ns.ROWS) do
    local x = px
    for _, k in ipairs(row) do
      local w = math.floor(k[3] * UNIT + 0.5)
      MakeKey(f, k[1], k[2], x, top + (r - 1) * (KEY_H + GAP), w)
      x = x + w + GAP
    end
  end
  local mouseLabel = f:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  mouseLabel:SetPoint("TOPLEFT", px + 8 * (UNIT + GAP) + 20, -(top - 14))
  mouseLabel:SetText("Mouse")
  for i, m in ipairs(ns.MOUSE) do
    MakeKey(f, m[1], m[2], px + 8 * (UNIT + GAP) + 20, top + (i - 1) * (KEY_H + GAP), 120)
  end

  -- Actions
  f.apply = Button(f, "Apply", 100, function() Safe("Apply", Apply) end)
  f.apply:SetPoint("BOTTOMLEFT", px, 44)
  f.undo = Button(f, "Undo", 80, function() Safe("Undo", Undo) end)
  f.undo:SetPoint("LEFT", f.apply, "RIGHT", 6, 0)
  f.clearBars = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
  f.clearBars:SetPoint("BOTTOMLEFT", px - 4, 96)
  f.clearBars:SetScript("OnClick", function(self) db.clearBars = self:GetChecked() and true or false end)
  local cbl = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  cbl:SetPoint("LEFT", f.clearBars, "RIGHT", 2, 0)
  cbl:SetText("Clear these bars first")
  f.placeholders = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
  f.placeholders:SetPoint("TOPLEFT", f.clearBars, "BOTTOMLEFT", 0, 6)
  f.placeholders:SetScript("OnClick", function(self) db.placeholders = self:GetChecked() and true or false end)
  local pl = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  pl:SetPoint("LEFT", f.placeholders, "RIGHT", 2, 0)
  pl:SetText("Fill empty keys with placeholders")
  f.charOnly = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
  f.charOnly:SetPoint("LEFT", f.clearBars, "RIGHT", 150, 0)
  local cl = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  cl:SetPoint("LEFT", f.charOnly, "RIGHT", 2, 0)
  cl:SetText("Only this character")
  f.auto = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
  f.auto:SetPoint("LEFT", f.charOnly, "RIGHT", 130, 0)
  f.auto:SetScript("OnClick", function(self) SetAuto(self:GetChecked()) end)
  local al = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  al:SetPoint("LEFT", f.auto, "RIGHT", 2, 0)
  al:SetText("Auto-apply spec and level")
  f.import = Button(f, "Import...", 90, function() ShowTextWindow("import") end)
  f.import:SetPoint("BOTTOMRIGHT", -112, 44)
  f.export = Button(f, "Export", 90, function() ShowTextWindow("export") end)
  f.export:SetPoint("LEFT", f.import, "RIGHT", 6, 0)
  f.delete = Button(f, "Delete", 80, function()
    for i = #db.personal, 1, -1 do
      if db.personal[i] == selected then table.remove(db.personal, i) end
    end
    selected = nil
    RefreshList()
    RefreshPreview()
  end)
  f.delete:SetPoint("BOTTOMLEFT", 20, 44)
  f.status = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  f.status:SetPoint("BOTTOMLEFT", 20, 20)
  f.status:SetWidth(820)
  f.status:SetJustifyH("LEFT")

  f:SetScript("OnShow", function()
    -- Formless classes default to this character: their Shift and Ctrl keys fire
    -- bars 8 to 10, which the account template and the form classes' Apply reset.
    f.charOnly:SetChecked(GetCurrentBindingSet() == CHARACTER or Formless())
    f.clearBars:SetChecked(db.clearBars)
    f.placeholders:SetChecked(db.placeholders)
    f.showAll:SetChecked(db.showAll)
    f.auto:SetChecked(AutoEnabled())
    if UndoUsable() then f.undo:Enable() else f.undo:Disable() end
    RefreshList()
    RefreshPreview()
  end)
end

---------------------------------------------------------------------------
-- Startup
---------------------------------------------------------------------------
local loader = CreateFrame("Frame")
loader:RegisterEvent("ADDON_LOADED")
loader:RegisterEvent("PLAYER_LOGIN")
loader:SetScript("OnEvent", function(self, event, name)
  if event == "PLAYER_LOGIN" then
    C_Timer.After(1, function()      -- after ElvUI has built its bars
      SetupBars()
      if char and char.formsActive then
        FlushPendingBinds()
        if ns.RefreshDruidForms then ns.RefreshDruidForms(FormsProfile()) end
      end
    end)
    return
  end
  if name ~= ADDON then return end
  KeyKitDB = KeyKitDB or {}
  KeyKitDB.personal = KeyKitDB.personal or {}
  -- Old account-wide undo/direct/barsPlaced belonged to an unknown character: drop.
  KeyKitDB.undo = nil
  KeyKitDB.direct = nil
  KeyKitDB.barsPlaced = nil
  if KeyKitDB.clearBars == nil then KeyKitDB.clearBars = true end
  -- Placeholders are off for a new account (1.20). A saved choice is kept as it
  -- is: 1.20 also switched an account saved with the old default off once, and
  -- 1.21 drops that, since the synced account file still says on.
  if KeyKitDB.placeholders == nil then KeyKitDB.placeholders = false end
  db = KeyKitDB
  KeyKitCharDB = KeyKitCharDB or {}
  KeyKitCharDB.direct = KeyKitCharDB.direct or {}
  KeyKitCharDB.barsPlaced = KeyKitCharDB.barsPlaced or {}
  KeyKitCharDB.pendingBinds = KeyKitCharDB.pendingBinds or {}
  KeyKitCharDB.pendingSlots = KeyKitCharDB.pendingSlots or {}
  char = KeyKitCharDB
  self:UnregisterEvent("ADDON_LOADED")
  RegisterEvents()
end)

SLASH_KEYKIT1 = "/keykit"
SLASH_KEYKIT2 = "/kk"
SlashCmdList.KEYKIT = function(msg)
  msg = (msg or ""):match("^%s*(.-)%s*$") or ""
  local cmd, rest = msg:lower():match("^(%S+)%s*(.*)$")
  if cmd == "scale" then
    if ns.HandleScaleSlash then ns.HandleScaleSlash(rest) end
    return
  end
  if cmd == "cdm" then
    if ns.HandleCDMSlash then ns.HandleCDMSlash(rest) end
    return
  end
  if cmd == "auto" and char then
    if rest == "on" then
      SetAuto(true)
    elseif rest == "off" then
      SetAuto(false)
    elseif rest == "reset" then
      char.autoFamily, char.autoHold = {}, {}
    end
    AutoStatus()
    return
  end
  if ns.Macros and ns.Macros.HandleSlash and cmd and ns.Macros.HandleSlash(cmd, rest) then
    return
  end
  if msg:lower() == "zygor" then
    if ns.SnapZygor and ns.SnapZygor() then
      print("KeyKit: Zygor viewer placed above the minimap. Drag it anywhere; KeyKit won't move it again.")
    else
      print("KeyKit: Zygor or the minimap isn't ready yet; try /kk zygor again in a moment.")
    end
    return
  end
  if not frame then BuildFrame() end
  if frame:IsShown() then frame:Hide() else frame:Show() end
end
