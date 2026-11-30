-- KeyKit ping guard (1.14). Plain middle mouse stays Blizzard's ping (the saved
-- BUTTON3 bind is never touched). While Shift, Ctrl, Alt or Meta is held, bare
-- BUTTON3 is priority-override-bound to a no-op secure button, so modifier+M3
-- opens only the OPie ring (SHIFT-BUTTON3 junk drawer, CTRL-BUTTON3 Paladin
-- ring) and never the ping wheel. Secure state driver + restricted snippet, so
-- it also works in combat. This is not a saved keybind: Apply, Undo and
-- SoftSetBinding never see it, and nothing is saved. Only bare BUTTON3 is ever
-- bound here; the modifier chords stay with OPie. ClearBindings only clears
-- this header's own overrides.

local block = CreateFrame("Button", "KeyKitPingBlock", UIParent, "SecureActionButtonTemplate")
block:Hide()
-- No "type" attribute, so a click does nothing. Both edges are registered
-- because the ping command acts on key down and on key up.
block:RegisterForClicks("AnyDown", "AnyUp")

local guard = CreateFrame("Frame", "KeyKitPingGuard", UIParent, "SecureHandlerStateTemplate")
guard:SetAttribute("_onstate-mod", [[
  if newstate == "none" then
    self:ClearBindings()
  else
    self:SetBindingClick(true, "BUTTON3", "KeyKitPingBlock")
  end
]])
RegisterStateDriver(guard, "mod", "[mod:ctrl] ctrl; [mod:shift] shift; [mod:alt] alt; [mod:meta] meta; none")
