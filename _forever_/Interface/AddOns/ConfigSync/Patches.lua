-- ConfigSync patches, applied in order, each at most once per account (ConfigSyncDB.applied[id]).
-- Add a patch by appending a block with the next id. Never renumber or edit an applied patch: write a new one.
-- needsReload = true when a step only takes effect after a /reload (DisableAddOn, values an addon read at load).
-- Steps:
--   ns.disableAddOn(addon)                          turn an addon off for every character
--   ns.setSaved(addon, "GlobalDB", { k = v, sub = { k = v } })   write SavedVariables values (subtables merged)
--   ns.setSaved(addon, "GlobalDB", { ... }, { existingOnly = true })   only overwrite keys that already exist
-- Check key names against the live WTF/Account/<ACCOUNT>/SavedVariables/<Addon>.lua before adding a patch.
local _, ns = ...

ns.patches = {
	{
		id = 1,
		name = "Tooltip cleanup: FLB primary, Pawn off, CU->FLB, TSM dupes off, AQH error fix",
		needsReload = true,
		steps = {
			ns.disableAddOn("Pawn"),
			ns.setSaved("CheapUpgrades", "CheapUpgradesDB", {
				useFLB = true, usePawn = false, tooltip = false, questRewards = false,
			}),
			-- questTargetFullHp compares the target's UnitHealth (a secret value) in Target.lua:416 and errors.
			ns.setSaved("AIQuestHelper", "AIQuestHelperDB", {
				options = { questArrow = false, questTarget = true, questTargetFullHp = false },
			}),
			-- TSM keeps settings as flat "<scope>@<scope value>@<namespace>@<key>" keys and refuses new keys.
			ns.setSaved("TradeSkillMaster", "TradeSkillMasterDB", {
				["g@ @tooltipOptions@vendorSellTooltip"] = false,
				["g@ @tooltipOptions@destroyTooltipFormat"] = "none",
			}, { existingOnly = true }),
		},
	},
}
