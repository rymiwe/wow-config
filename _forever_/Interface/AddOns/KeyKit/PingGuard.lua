-- KeyKit ping guard (1.14) and Paladin M3 unit menu (1.18 prototype, Design C).
-- Plain middle mouse stays Blizzard's ping (the saved BUTTON3 bind is never
-- touched). While Shift, Ctrl, Alt or Meta is held, bare BUTTON3 is
-- priority-override-bound to a no-op secure button, so modifier+M3 opens only
-- the OPie ring (SHIFT-BUTTON3 junk drawer, CTRL-BUTTON3 Paladin ring) and never
-- the ping wheel. With no modifier and a help or harm unit under the cursor
-- (world or unit frame), a Paladin's bare BUTTON3 is override-click-bound to
-- OPie's own click proxy for the "Unit menu" ring, so the ring opens through
-- OPie's binding path and its on-open /focus snapshot runs. Anything else
-- (no unit, a neutral, or another class) clears the override and ping is back.
-- Secure state driver + restricted snippet, so it also works in combat. This
-- is not a saved keybind: Apply, Undo and SoftSetBinding never see it, and
-- nothing is saved. Only bare BUTTON3 is ever bound here; the modifier chords
-- stay with OPie. ClearBindings only clears this header's own overrides.
local _, ns = ...

local block = CreateFrame("Button", "KeyKitPingBlock", UIParent, "SecureActionButtonTemplate")
block:Hide()
-- No "type" attribute, so a click does nothing. Both edges are registered
-- because the ping command acts on key down and on key up.
block:RegisterForClicks("AnyDown", "AnyUp")

local guard = CreateFrame("Frame", "KeyKitPingGuard", UIParent, "SecureHandlerStateTemplate")
guard:SetAttribute("_onstate-mod", [[
  if newstate == "none" then
    self:ClearBindings()
  elseif newstate == "unit" then
    local proxy, vkey = self:GetAttribute("kk-unit-proxy"), self:GetAttribute("kk-unit-vkey")
    if proxy and vkey then
      self:SetBindingClick(true, "BUTTON3", proxy, vkey)
    else
      self:ClearBindings()
    end
  else
    self:SetBindingClick(true, "BUTTON3", "KeyKitPingBlock")
  end
]])
-- Modifier states come first, so a held modifier always wins over a hovered unit.
RegisterStateDriver(guard, "mod",
  "[mod:ctrl] ctrl; [mod:shift] shift; [mod:alt] alt; [mod:meta] meta; [@mouseover,exists,harm][@mouseover,exists,help] unit; none") -- luacheck: ignore 631

-- OPie creates one secure click proxy per ring, ORL_RProxy<id>; its virtual
-- button r<id> opens that ring as its own binding would (on-open slice runs).
-- The ring ids are assigned at runtime and the unit menu has no soft hotkey
-- (OPie drops a soft BUTTON3 because ping owns it), so find the proxy by its
-- binding label once, out of combat. No match, or more than one: store nothing,
-- so M3 stays ping.
local function FindUnitMenuProxy()
  local want = ns.UNIT_MENU_NAME
  if type(want) ~= "string" or want == "" then return nil end
  local found
  for id = 1, 512 do
    local name = "ORL_RProxy" .. id
    local label = _G["BINDING_NAME_CLICK " .. name .. ":r" .. id]
    if _G[name] and type(label) == "string" and label:sub(-#want) == want then
      if found then return nil end
      found = id
    end
  end
  return found
end

local wire = CreateFrame("Frame")
wire:RegisterEvent("PLAYER_LOGIN")
wire:RegisterEvent("PLAYER_ENTERING_WORLD")
wire:RegisterEvent("UPDATE_BINDINGS")
wire:RegisterEvent("PLAYER_REGEN_ENABLED")
wire:SetScript("OnEvent", function(self)
  local _, class = UnitClass("player")
  if class ~= "PALADIN" then
    self:UnregisterAllEvents()
    return
  end
  -- Attributes on the secure header can't change in combat; retry after it.
  if InCombatLockdown() then return end
  local id = FindUnitMenuProxy()
  if not id then return end
  guard:SetAttribute("kk-unit-vkey", "r" .. id)
  guard:SetAttribute("kk-unit-proxy", "ORL_RProxy" .. id)
  self:UnregisterAllEvents()
end)
