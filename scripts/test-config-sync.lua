-- ConfigSync unit test: run with `lua scripts/test-config-sync.lua` from the repo root. Exits 1 on any failure.
-- Loads the addon's files in .toc order with mocked WoW globals, fires PLAYER_LOGIN, and checks Patch 1:
--   1. a first login applies all four targets and records ConfigSyncDB.applied[1];
--   2. a second login is a no-op, so a manual change made in game in between is kept;
--   3. /cs reapply 1 applies it again;
--   4. missing addons and nil SavedVariables tables do not raise errors;
--   5. a failing step leaves the patch unapplied and warns in chat.
-- And the every-login TrinketManager default bar position:
--   6. no TrinketManagerDB is a quiet no-op;
--   7. a record with no saved position is seeded and the bar moved, even with lastActiveKey == nil;
--   8. a record with a dragged position is left alone and the bar is not moved;
--   9. in combat the record is seeded but the bar moves only on PLAYER_REGEN_ENABLED.
-- And the every-login CheapUpgrades Paladin FLB spec map:
--  10. RET "retribution" becomes "shockadin", the FLB cache is cleared and Refresh("flb") runs;
--  11. a map that already says "shockadin" is left alone, with no clear or refresh;
--  12. missing CheapUpgrades, FLBLink, SPEC or PALADIN is a quiet no-op.
local DIR = (arg and arg[0] or ""):match("^(.*)[/\\][^/\\]*$") or "."
local ADDON = DIR .. "/../_forever_/Interface/AddOns/ConfigSync/"

local say = print -- the mock game replaces print with a chat log
local failures, checks = 0, 0
local function check(cond, what)
	checks = checks + 1
	if not cond then
		failures = failures + 1
		say("FAIL: " .. what)
	end
end

-- ---------------------------------------------------------------------------------------------------------------
-- Mock game
-- ---------------------------------------------------------------------------------------------------------------
local chat, frames, timers, disabled, clock
local installed = {}
local inCombat = false

-- TrinketManager's bar frame: records every point it is given.
local function mockBar()
	local bar = { points = {}, setCalls = 0, clears = 0 }
	function bar:ClearAllPoints() self.points = {}; self.clears = self.clears + 1 end
	function bar:SetPoint(...)
		self.points[#self.points + 1] = { ... }
		self.setCalls = self.setCalls + 1
	end
	return bar
end

local function resetGame()
	chat, frames, timers, disabled = {}, {}, {}, {}
	clock = clock or 1797000000
	_G.print = function(msg) chat[#chat + 1] = tostring(msg) end
	_G.time = function() clock = clock + 60; return clock end
	_G.SlashCmdList = {}
	_G.C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
	_G.CreateFrame = function()
		local f = { events = {} }
		function f:RegisterEvent(e) self.events[e] = true end
		function f:UnregisterEvent(e) self.events[e] = nil end
		function f:SetScript(_, fn) self.onEvent = fn end
		frames[#frames + 1] = f
		return f
	end
	_G.C_AddOns = {
		IsAddOnLoaded = function(name) return installed[name] == true end,
		GetAddOnInfo = function(name)
			return name, name, "", installed[name] == true, installed[name] and "" or "MISSING", "INSECURE"
		end,
		DisableAddOn = function(name, character) disabled[#disabled + 1] = { name = name, character = character } end,
	}
	_G.UIParent = { name = "UIParent" }
	_G.InCombatLockdown = function() return inCombat end
	_G.TrinketManagerBar = mockBar()
end

local function fire(event)
	for _, f in ipairs(frames) do
		if f.events[event] then f.onEvent(f, event) end
	end
end

local function chatHas(text)
	for _, line in ipairs(chat) do
		if line:find(text, 1, true) then return true end
	end
	return false
end

local function tocFiles()
	local files = {}
	for raw in io.lines(ADDON .. "ConfigSync.toc") do
		local line = raw:gsub("\r$", "")
		if line ~= "" and not line:match("^##") then files[#files + 1] = line end
	end
	return files
end

-- One login (or /reload): load every file listed in the .toc, fire PLAYER_LOGIN, run the next-frame timers.
local function login()
	resetGame()
	local ns = {}
	for _, file in ipairs(tocFiles()) do
		assert(loadfile(ADDON .. file))("ConfigSync", ns)
	end
	fire("PLAYER_LOGIN")
	local pending = timers
	timers = {}
	for _, fn in ipairs(pending) do fn() end
	return ns
end

-- TradeSkillMaster's protected table (LibTSMTypes Settings/Internal/DB.lua): adding a new key raises an error.
local function tsmProtect(tbl)
	return setmetatable(tbl, {
		__newindex = function() error("Attempting to modify a protected table") end,
		__metatable = false,
	})
end

local TSM_VENDOR = "g@ @tooltipOptions@vendorSellTooltip"
local TSM_DESTROY = "g@ @tooltipOptions@destroyTooltipFormat"

-- SavedVariables as they are on BLD today (shapes taken from the live WTF files).
local function liveSaves()
	installed = { Pawn = true, CheapUpgrades = true, AIQuestHelper = true, TradeSkillMaster = true }
	_G.ConfigSyncDB = nil
	_G.CheapUpgradesDB = {
		tooltip = true, usePawn = false, useFLB = false, questRewards = true, pawnDefaultOff = true, maxPrice = 500000,
	}
	_G.AIQuestHelperDB = { options = { questArrow = false }, givers = {} }
	_G.TradeSkillMasterDB = tsmProtect({ [TSM_VENDOR] = true, [TSM_DESTROY] = "simple", _version = 155 })
end

local function patch1Values(label)
	local cu, aqh, tsm = CheapUpgradesDB, AIQuestHelperDB.options, TradeSkillMasterDB
	check(cu.useFLB == true, label .. ": CheapUpgradesDB.useFLB == true")
	check(cu.usePawn == false, label .. ": CheapUpgradesDB.usePawn == false")
	check(cu.tooltip == false, label .. ": CheapUpgradesDB.tooltip == false")
	check(cu.questRewards == false, label .. ": CheapUpgradesDB.questRewards == false")
	check(cu.maxPrice == 500000, label .. ": unrelated CheapUpgradesDB keys untouched")
	check(aqh.questArrow == false, label .. ": AIQuestHelperDB.options.questArrow == false")
	check(aqh.questTarget == true, label .. ": AIQuestHelperDB.options.questTarget == true")
	check(aqh.questTargetFullHp == false, label .. ": AIQuestHelperDB.options.questTargetFullHp == false")
	check(tsm[TSM_VENDOR] == false, label .. ": TSM vendorSellTooltip == false")
	check(tsm[TSM_DESTROY] == "none", label .. ": TSM destroyTooltipFormat == 'none'")
end

local function run(name, fn)
	local ok, err = pcall(fn)
	check(ok, name .. " raised: " .. tostring(err))
end

-- ---------------------------------------------------------------------------------------------------------------
-- Tests
-- ---------------------------------------------------------------------------------------------------------------

run("1 first login", function()
	liveSaves()
	login()
	patch1Values("first login")
	check(#disabled == 1 and disabled[1].name == "Pawn", "first login: DisableAddOn('Pawn') called once")
	check(disabled[1] and disabled[1].character == nil, "first login: Pawn disabled for every character")
	local rec = ConfigSyncDB.applied[1]
	check(type(rec) == "table" and type(rec.at) == "number", "first login: ConfigSyncDB.applied[1] = { at = time() }")
	check(chatHas("applied patch 1 ("), "first login: chat names the applied patch")
	check(chatHas("Type /reload once more to finish applying."), "first login: chat asks for one more /reload")
	check(not chatHas("skipped"), "first login: nothing skipped with every addon present")
end)

run("2 second login keeps manual changes", function()
	-- Ryan turns two things back on in game between logins.
	CheapUpgradesDB.tooltip = true
	rawset(TradeSkillMasterDB, TSM_DESTROY, "full")
	local at = ConfigSyncDB.applied[1].at
	login()
	check(CheapUpgradesDB.tooltip == true, "second login: manual CheapUpgradesDB.tooltip = true kept")
	check(TradeSkillMasterDB[TSM_DESTROY] == "full", "second login: manual TSM destroyTooltipFormat kept")
	check(#disabled == 0, "second login: DisableAddOn not called again")
	check(#chat == 0, "second login: silent")
	check(ConfigSyncDB.applied[1].at == at, "second login: applied[1] unchanged")
end)

run("3 /cs reapply 1", function()
	local at = ConfigSyncDB.applied[1].at
	SlashCmdList.CONFIGSYNC("reapply 1")
	patch1Values("reapply")
	check(#disabled == 1, "reapply: DisableAddOn('Pawn') called again")
	check(ConfigSyncDB.applied[1].at > at, "reapply: applied[1].at refreshed")
	check(chatHas("applied patch 1 ("), "reapply: chat confirms")
	chat = {}
	SlashCmdList.CONFIGSYNC("status")
	check(chatHas("#1 applied"), "status: lists patch 1 as applied")
	check(chatHas("CheapUpgradesDB: "), "status: shows the step notes")
	chat = {}
	SlashCmdList.CONFIGSYNC("run")
	check(chatHas("nothing pending."), "run: nothing pending once applied")
	chat = {}
	SlashCmdList.CONFIGSYNC("reapply 99")
	check(chatHas("no patch with id 99"), "reapply: unknown id reported")
end)

run("4a nothing installed, nil tables", function()
	installed = {}
	_G.ConfigSyncDB, _G.CheapUpgradesDB, _G.AIQuestHelperDB, _G.TradeSkillMasterDB = nil, nil, nil, nil
	login()
	check(type(ConfigSyncDB.applied[1]) == "table", "nothing installed: patch still recorded")
	check(#disabled == 0, "nothing installed: DisableAddOn not called for a missing Pawn")
	check(CheapUpgradesDB == nil and AIQuestHelperDB == nil and TradeSkillMasterDB == nil,
		"nothing installed: no tables created for addons that are not loaded")
	check(chatHas("4 skipped, see /cs status"), "nothing installed: summary counts 4 skipped steps")
end)

run("4b no C_AddOns API at all", function()
	installed = {}
	_G.ConfigSyncDB, _G.CheapUpgradesDB, _G.AIQuestHelperDB, _G.TradeSkillMasterDB = nil, nil, nil, nil
	local ns = login()
	_G.C_AddOns = nil
	ConfigSyncDB.applied[1] = nil
	check(ns.reapply(1) == true, "no C_AddOns: patch applies without errors")
end)

run("4c loaded addons with empty or partial tables", function()
	installed = { AIQuestHelper = true, TradeSkillMaster = true, CheapUpgrades = true }
	_G.ConfigSyncDB, _G.CheapUpgradesDB = nil, nil
	_G.AIQuestHelperDB = nil -- AIQuestHelper creates its tables lazily
	_G.TradeSkillMasterDB = tsmProtect({ [TSM_VENDOR] = true }) -- destroyTooltipFormat key missing
	login()
	check(AIQuestHelperDB and AIQuestHelperDB.options and AIQuestHelperDB.options.questTargetFullHp == false,
		"partial: AIQuestHelperDB.options created and set")
	check(CheapUpgradesDB and CheapUpgradesDB.useFLB == true, "partial: CheapUpgradesDB created and set")
	check(TradeSkillMasterDB[TSM_VENDOR] == false, "partial: existing TSM key set")
	check(rawget(TradeSkillMasterDB, TSM_DESTROY) == nil, "partial: missing TSM key not added")
	check(chatHas("2 skipped"), "partial: missing Pawn and missing TSM key reported as 2 skipped")
	check(type(ConfigSyncDB.applied[1]) == "table", "partial: patch recorded")
end)

run("5 a failing step leaves the patch unapplied", function()
	liveSaves()
	local ns = login()
	ns.patches[#ns.patches + 1] = { id = 99, name = "boom", steps = { function() error("kaboom") end } }
	chat = {}
	check(ns.runPending() == 0, "failing step: nothing applied")
	check(ConfigSyncDB.applied[99] == nil, "failing step: applied[99] not recorded")
	check(chatHas("patch 99 (boom) FAILED") and chatHas("kaboom"), "failing step: chat warns with id and error")
end)

local function barAtDefault(bar)
	local p = bar.points[1]
	return #bar.points == 1 and p[1] == "BOTTOM" and p[2] == UIParent and p[3] == "BOTTOM" and p[4] == 424
		and p[5] == 48
end

local function isDefaultPos(pos)
	return type(pos) == "table" and pos.point == "BOTTOM" and pos.relativePoint == "BOTTOM" and pos.x == 424
		and pos.y == 48
end

run("6 TrinketManager not installed", function()
	liveSaves()
	_G.TrinketManagerDB = nil
	inCombat = false
	local ns = login()
	check(TrinketManagerDB == nil, "no TM: TrinketManagerDB not created")
	check(TrinketManagerBar.setCalls == 0 and TrinketManagerBar.clears == 0, "no TM: bar untouched")
	check(not chatHas("TrinketManager"), "no TM: nothing in chat")
	_G.TrinketManagerDB = { characters = "corrupt" }
	check(ns.seedTrinketManagerPositions() == false, "no TM: non-table characters skipped")
	check(ns.placeTrinketManagerBar() == nil, "no TM: place reports no move")
end)

run("7 no saved position, lastActiveKey nil", function()
	liveSaves()
	inCombat = false
	_G.TrinketManagerDB = {
		lastActiveKey = nil,
		characters = {
			["Newalt - Realm"] = { uiLayout = { scale = 1 } },
			["Other - Realm"] = { uiLayout = { position = {} } },
			["Odd - Realm"] = "not a table",
		},
	}
	login()
	local chars = TrinketManagerDB.characters
	check(isDefaultPos(chars["Newalt - Realm"].uiLayout.position), "no position: default seeded")
	check(chars["Newalt - Realm"].uiLayout.scale == 1, "no position: other uiLayout keys kept")
	check(isDefaultPos(chars["Other - Realm"].uiLayout.position), "position without .point: default seeded")
	check(chars["Odd - Realm"] == "not a table", "non-table record left alone")
	check(barAtDefault(TrinketManagerBar), "no position: bar moved to BOTTOM, UIParent, BOTTOM, 424, 48")
	check(TrinketManagerBar.clears == 1, "no position: ClearAllPoints called once")
end)

run("8 dragged position kept", function()
	liveSaves()
	inCombat = false
	local mine = { point = "CENTER", relativePoint = "CENTER", x = -10, y = 200 }
	_G.TrinketManagerDB = {
		lastActiveKey = "Main - Realm",
		characters = { ["Main - Realm"] = { uiLayout = { position = mine } } },
	}
	local ns = login()
	local pos = TrinketManagerDB.characters["Main - Realm"].uiLayout.position
	check(pos == mine and pos.point == "CENTER" and pos.x == -10 and pos.y == 200, "dragged: position untouched")
	check(TrinketManagerBar.setCalls == 0 and TrinketManagerBar.clears == 0, "dragged: bar not moved")
	check(ns.placeTrinketManagerBar() == nil, "dragged: place reports no move")
end)

run("9 in combat: seed now, move after combat", function()
	liveSaves()
	inCombat = true
	_G.TrinketManagerDB = { characters = { ["Newalt - Realm"] = { uiLayout = {} } } }
	login()
	check(isDefaultPos(TrinketManagerDB.characters["Newalt - Realm"].uiLayout.position), "combat: default seeded")
	check(TrinketManagerBar.setCalls == 0 and TrinketManagerBar.clears == 0, "combat: bar untouched in lockdown")
	inCombat = false
	fire("PLAYER_REGEN_ENABLED")
	check(barAtDefault(TrinketManagerBar), "combat: bar moved on PLAYER_REGEN_ENABLED")
	fire("PLAYER_REGEN_ENABLED")
	check(TrinketManagerBar.setCalls == 1, "combat: PLAYER_REGEN_ENABLED unregistered after the move")
end)

-- CheapUpgrades as FLBLink.lua builds it on every load: the Paladin map plus the cache Clear and the Refresh it
-- calls. Counts each call.
local function mockCheapUpgrades(ret)
	local cu = { clears = 0, refreshes = {} }
	cu.FLBLink = {
		SPEC = { PALADIN = { HOLY = "holy", PROT = "protection", RET = ret } },
		Clear = function() cu.clears = cu.clears + 1 end,
	}
	function cu:Refresh(source) self.refreshes[#self.refreshes + 1] = source end
	return cu
end

run("10 remaps Paladin RET to shockadin", function()
	liveSaves()
	_G.CheapUpgrades = mockCheapUpgrades("retribution")
	local ns = login()
	local paladin = CheapUpgrades.FLBLink.SPEC.PALADIN
	check(paladin.RET == "shockadin", "remap: PALADIN.RET == 'shockadin' after login")
	check(paladin.HOLY == "holy" and paladin.PROT == "protection", "remap: HOLY and PROT untouched")
	check(CheapUpgrades.clears == 1, "remap: FLBLink.Clear called once")
	check(#CheapUpgrades.refreshes == 1 and CheapUpgrades.refreshes[1] == "flb", "remap: Refresh('flb') called once")
	_G.CheapUpgrades = mockCheapUpgrades("retribution")
	function CheapUpgrades.Refresh() error("refresh boom") end
	check(ns.remapCheapUpgradesPaladin() == true, "remap: a failing Refresh does not raise")
	check(CheapUpgrades.FLBLink.SPEC.PALADIN.RET == "shockadin", "remap: map set even when Refresh fails")
end)

run("11 already shockadin is left alone", function()
	liveSaves()
	_G.CheapUpgrades = mockCheapUpgrades("shockadin")
	local ns = login()
	check(CheapUpgrades.FLBLink.SPEC.PALADIN.RET == "shockadin", "idempotent: RET still 'shockadin'")
	check(CheapUpgrades.clears == 0 and #CheapUpgrades.refreshes == 0, "idempotent: no clear or refresh on login")
	check(ns.remapCheapUpgradesPaladin() == false, "idempotent: returns false")
	check(CheapUpgrades.clears == 0 and #CheapUpgrades.refreshes == 0, "idempotent: no clear or refresh on rerun")
end)

run("12 CheapUpgrades missing", function()
	liveSaves()
	_G.CheapUpgrades = nil
	local ns = login()
	check(CheapUpgrades == nil, "missing: CheapUpgrades not created")
	check(ns.remapCheapUpgradesPaladin() == false, "missing: no CheapUpgrades returns false")
	local partial = { {}, { FLBLink = {} }, { FLBLink = { SPEC = {} } }, { FLBLink = { SPEC = { PALADIN = "x" } } } }
	for _, shape in ipairs(partial) do
		_G.CheapUpgrades = shape
		check(ns.remapCheapUpgradesPaladin() == false, "missing: partial CheapUpgrades returns false")
	end
	local cu = mockCheapUpgrades("retribution")
	cu.FLBLink.SPEC.PALADIN = nil
	_G.CheapUpgrades = cu
	check(ns.remapCheapUpgradesPaladin() == false, "missing: no PALADIN returns false")
	check(cu.clears == 0 and #cu.refreshes == 0, "missing: no PALADIN means no clear or refresh")
	_G.CheapUpgrades = nil
end)

say(string.format("test-config-sync: %d checks, %d failed", checks, failures))
os.exit(failures == 0 and 0 or 1)
