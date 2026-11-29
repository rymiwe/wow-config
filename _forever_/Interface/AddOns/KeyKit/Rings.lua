-- KeyKit OPie rings: Paladin M4/M5 buff rings.
-- Registers on ADDON_LOADED before PLAYER_LOGIN (OPie locks AddDefaultRing after).
-- Spell IDs from Forever spellbook (questing.wiki / client 1.60.1), not TBC docs.
--
-- OPie soft defaults for PaladinTools / Alt-Q etc.: no documented public binding
-- API in 8.10 (only AddDefaultRing + /opie bind). Our rings claim BUTTON4/BUTTON5
-- via hotkey=; Ash unbinds PaladinTools once in /opie bind if it still sticks.
local ADDON = ...

local PALADIN_DONE = false

local function RegisterPaladinRings()
  if PALADIN_DONE then return end
  local R = OPie and OPie.CustomRings
  if not (R and R.AddDefaultRing) then return end
  PALADIN_DONE = true

  R:AddDefaultRing("PaladinSelfBuffs", {
    { id = "/cast [@player] {{spell:465}}", sliceToken = "KKAuraDevotion" },
    { id = "/cast [@player] {{spell:7294}}", sliceToken = "KKAuraRetribution" },
    { id = "/cast [@player] {{spell:19746}}", sliceToken = "KKAuraConcentration" },
    { id = "/cast [@player] {{spell:19876}}", sliceToken = "KKAuraShadowRes" },
    { id = "/cast [@player] {{spell:19888}}", sliceToken = "KKAuraFrostRes" },
    { id = "/cast [@player] {{spell:19891}}", sliceToken = "KKAuraFireRes" },
    { id = "/cast [@player] {{spell:25780}}", sliceToken = "KKRighteousFury" },
    { id = "/cast {{spell:20154}}", sliceToken = "KKSealRighteousness" },
    { id = "/cast {{spell:21082}}", sliceToken = "KKSealCrusader" },
    { id = "/cast {{spell:1311649/1311656/20163/20419/20421/20422/20423}}",
      sliceToken = "KKSealFury" },
    { id = "/cast {{spell:20164}}", sliceToken = "KKSealJustice" },
    { id = "/cast {{spell:20375}}", sliceToken = "KKSealCommand" },
    name = "Auras & seals",
    hotkey = "BUTTON4",
    limit = "PALADIN",
    _u = "KKPldSelf",
    v = 1,
  })

  R:AddDefaultRing("PaladinBlessings", {
    { id = "/focus [@mouseover,help,nodead]", sliceToken = "KKBlsFocus" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19740}}",
      sliceToken = "KKBlsMight" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19742}}",
      sliceToken = "KKBlsWisdom" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:20217}}",
      sliceToken = "KKBlsKings" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:1038}}",
      sliceToken = "KKBlsSalvation" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:19977}}",
      sliceToken = "KKBlsLight" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25782}}",
      sliceToken = "KKBlsGMight" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25894}}",
      sliceToken = "KKBlsGWisdom" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25898}}",
      sliceToken = "KKBlsGKings" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25895}}",
      sliceToken = "KKBlsGSalvation" },
    { id = "/cast [@focus,help,nodead][@player] {{spell:25890}}",
      sliceToken = "KKBlsGLight" },
    name = "Blessings",
    hotkey = "BUTTON5",
    limit = "PALADIN",
    onOpen = 1,
    _u = "KKPldBls",
    v = 1,
  })
end

local watch = CreateFrame("Frame")
watch:RegisterEvent("ADDON_LOADED")
watch:SetScript("OnEvent", function(_, _, name)
  if name == ADDON or name == "OPie" then
    RegisterPaladinRings()
  end
end)
