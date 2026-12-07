-- KeyKit Forms: Druid form-bar paging seam (AAWA-17).
-- KeyKit.lua calls only WantsPaging, Slot, and PagingFor so a later
-- form-bar design can swap this file.
local _, ns = ...
ns.Forms = ns.Forms or {}

-- Action-slot bases: cat page 7, prowl page 8, bear page 9.
local FORM_BASE = { cat = 72, prowl = 84, bear = 96 }

-- Design A. The prowl clause must come first: a bare [bonusbar:1] before
-- [bonusbar:1,stealth] would never reach the prowl page.
local DRUID_PAGING = "[bonusbar:1,stealth] 8; [bonusbar:1] 7; [bonusbar:3] 9;"

function ns.Forms.WantsPaging(profile)
  if not profile or profile.forms ~= true or profile.class ~= "druid" then
    return false
  end
  local _, class = UnitClass("player")
  -- UnitClass is always defined in game; tests may still pass a Druid profile
  -- while the player token is already DRUID (or, for negative cases, not).
  if class and class ~= "DRUID" then
    return false
  end
  return true
end

function ns.Forms.Slot(form, n)
  local base = FORM_BASE[form]
  n = tonumber(n)
  if not base or not n or n < 1 or n > 12 then return nil end
  return base + n
end

function ns.Forms.PagingFor(class)
  if type(class) == "string" and class:upper() == "DRUID" then
    return DRUID_PAGING
  end
  return nil
end
