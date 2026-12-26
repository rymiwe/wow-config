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
-- And the Details! window 1 placement next to the ElvUI minimap (screens modelled in UIParent units):
--  13. BLD 4K @ 0.4: full width, right edge 38 left of the minimap, bottom level with it; login retries at 0/1/3/5 s;
--  14. IBP 1080p @ 0.71: width clamped to the room left; back on BLD the saved base width returns;
--  15. Steam Deck 1280x800 @ 0.96: stacked 8 above the tallest bar in the way, clear of the Zygor viewer;
--  16. in combat nothing moves until PLAYER_REGEN_ENABLED;
--  17. /cs details off stops it, /cs details on starts it again, /cs details places it now;
--  18. no Details!, no window 1, no baseframe or no minimap is a quiet no-op;
--  19. ElvUI's E:UIScale and E:PixelScaleChanged are hooked once, and calling either re-places the window;
--  20. no ElvUI, no ElvUI[1], no hooksecurefunc or no scale functions is a quiet no-op;
--  21. PLAYER_ENTERING_WORLD queues a placement, which still waits out combat and respects /cs details off.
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
local chat, frames, timers, delays, disabled, clock
local installed = {}
local inCombat = false
local scene -- when set, resetGame calls it to build the screen's frames (Details! tests)
local SCENE_GLOBALS = {
	"Details", "ElvUI_MinimapHolder", "Minimap", "ZygorGuidesViewerFrame", "ElvAB_4", "ElvAB_5", "ElvAB_9", "ElvAB_10",
	"ElvUI", "hooksecurefunc",
}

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
	chat, frames, timers, delays, disabled = {}, {}, {}, {}, {}
	clock = clock or 1797000000
	_G.print = function(msg) chat[#chat + 1] = tostring(msg) end
	_G.time = function() clock = clock + 60; return clock end
	_G.SlashCmdList = {}
	_G.C_Timer = {
		After = function(delay, fn)
			timers[#timers + 1] = fn
			delays[#delays + 1] = delay
		end,
	}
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
	for _, name in ipairs(SCENE_GLOBALS) do _G[name] = nil end
	if scene then scene() end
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

-- Runs the timers queued so far (not the ones they queue).
local function runTimers()
	local pending = timers
	timers = {}
	for _, fn in ipairs(pending) do fn() end
end

-- One login (or /reload): load every file listed in the .toc, fire PLAYER_LOGIN, run the next-frame timers.
local function login()
	resetGame()
	local ns = {}
	for _, file in ipairs(tocFiles()) do
		assert(loadfile(ADDON .. file))("ConfigSync", ns)
	end
	fire("PLAYER_LOGIN")
	runTimers()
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

-- ---------------------------------------------------------------------------------------------------------------
-- Details! window 1 placement
-- ---------------------------------------------------------------------------------------------------------------

-- A frame with a rectangle in its own units and an effective scale. SetPoint against UIParent's BOTTOMRIGHT moves
-- the rectangle the way WoW does: offsets are in the frame's own units.
local function mockFrame(left, bottom, w, h, es, shown)
	local fr = { l = left, b = bottom, w = w, h = h, es = es, shown = shown ~= false, points = {}, widths = {} }
	function fr:GetLeft() return self.l end
	function fr:GetRight() return self.l + self.w end
	function fr:GetBottom() return self.b end
	function fr:GetTop() return self.b + self.h end
	function fr:GetWidth() return self.w end
	function fr:GetHeight() return self.h end
	function fr:GetEffectiveScale() return self.es end
	function fr:IsShown() return self.shown end
	function fr:SetWidth(v)
		self.w = v
		self.widths[#self.widths + 1] = v
	end
	function fr:ClearAllPoints() self.points = {} end
	function fr:SetPoint(point, rel, relPoint, x, y)
		self.points[#self.points + 1] = { point, rel, relPoint, x, y }
		assert(point == "BOTTOMRIGHT" and relPoint == "BOTTOMRIGHT", "mock resolves BOTTOMRIGHT only")
		local rightEff = rel:GetRight() * rel.es + x * self.es
		local bottomEff = rel:GetBottom() * rel.es + y * self.es
		self.l = rightEff / self.es - self.w
		self.b = bottomEff / self.es
	end
	return fr
end

-- Details! window 1, kept across logins like Details! keeps it in its SavedVariables. Window scale 0.9, so the
-- frame's effective scale differs from UIParent's and every conversion is exercised.
local DETAILS_SCALE, DETAILS_W, DETAILS_H = 0.9, 300, 150
local win

local function newDetailsWindow()
	win = { reajusta = 0, saves = 0 }
	win.baseframe = mockFrame(0, 0, DETAILS_W, DETAILS_H, DETAILS_SCALE)
	function win:ReajustaGump() self.reajusta = self.reajusta + 1 end
	function win:SaveMainWindowPosition() self.saves = self.saves + 1 end
end

-- A screen in UIParent units: the minimap holder at BOTTOMRIGHT -4, 49 (228 with border), the right-hand bars from
-- KeyKit's layout (6 buttons, 234 x 75, centred 255 and 510 right of centre), the TrinketManager bar at
-- BOTTOM 424, 48, and an optional Zygor viewer 4 above the minimap's top right.
local SCREENS = {
	BLD = { us = 0.4, w = 768 * 16 / 9 / 0.4, h = 768 / 0.4, bars = { 4, 5, 9, 10 } },
	IBP = { us = 0.71, w = 768 * 16 / 9 / 0.71, h = 768 / 0.71, bars = { 4, 5 } },
	Deck = { us = 0.96, w = 1280, h = 800, bars = { 4, 5 } },
}
local BAR_X = { [4] = 255, [5] = 255, [9] = 510, [10] = 510 }
local BAR_Y = { [4] = 130, [5] = 52, [9] = 130, [10] = 52 }

local function useScreen(name, opts)
	opts = opts or {}
	local sc = SCREENS[name]
	scene = function()
		local us, mid = sc.us, sc.w / 2
		_G.UIParent = mockFrame(0, 0, sc.w, sc.h, us)
		_G.UIParent.name = "UIParent"
		local holder = mockFrame(sc.w - 4 - 228, 49, 228, 228, us)
		if opts.minimapOnly then _G.Minimap = holder else _G.ElvUI_MinimapHolder = holder end
		for _, n in ipairs(sc.bars) do
			_G["ElvAB_" .. n] = mockFrame(mid + BAR_X[n] - 117, BAR_Y[n], 234, 75, us)
		end
		_G.TrinketManagerBar = mockFrame(mid + 424 - 40, 48, 80, 40, us)
		if opts.zygor then
			_G.ZygorGuidesViewerFrame = mockFrame(holder:GetRight() - 330, holder:GetTop() + 4, 330, 300, us,
				opts.zygor ~= "hidden")
		end
		_G.Details = { GetWindow = function(_, id) if id == 1 then return win end end }
		_G.ElvAB_9 = _G.ElvAB_9 or mockFrame(mid + 393, 130, 234, 75, us, false) -- hidden on narrow screens
	end
	return sc
end

local function near(a, b) return math.abs(a - b) < 1e-6 end

-- The window's edges in UIParent units.
local function windowRect(sc)
	local f, k = win.baseframe, win.baseframe.es / sc.us
	return { left = f:GetLeft() * k, right = f:GetRight() * k, bottom = f:GetBottom() * k, top = f:GetTop() * k,
		width = f:GetWidth() }
end

local function minimapLeft(sc) return sc.w - 4 - 228 end

local function hasDelay(d)
	for _, v in ipairs(delays) do
		if v == d then return true end
	end
	return false
end

run("13 BLD 4K: full width beside the minimap", function()
	liveSaves()
	inCombat = false
	_G.ConfigSyncDB = nil
	newDetailsWindow()
	local sc = useScreen("BLD")
	local ns = login()
	check(hasDelay(0) and hasDelay(1) and hasDelay(3) and hasDelay(5),
		"BLD: PLAYER_LOGIN schedules placement at 0, 1, 3 and 5 s")
	local r = windowRect(sc)
	check(near(r.width, DETAILS_W), "BLD: full base width kept")
	check(#win.baseframe.widths == 0 and win.reajusta == 0, "BLD: no resize, so no ReajustaGump")
	check(near(r.right, minimapLeft(sc) - 38), "BLD: right edge 38 UIParent units left of the minimap")
	check(near(r.bottom, 49), "BLD: bottom level with the minimap bottom")
	local p = win.baseframe.points[1]
	check(#win.baseframe.points == 1 and p[1] == "BOTTOMRIGHT" and p[2] == UIParent and p[3] == "BOTTOMRIGHT",
		"BLD: one BOTTOMRIGHT, UIParent, BOTTOMRIGHT point")
	check(near(p[4], (minimapLeft(sc) - 38 - sc.w) * sc.us / win.baseframe.es), "BLD: x offset in window units")
	check(near(p[5], 49 * sc.us / win.baseframe.es), "BLD: y offset in window units")
	check(win.saves == 4, "BLD: SaveMainWindowPosition after each of the 4 login placements")
	check(ConfigSyncDB.detailsBaseWidth == DETAILS_W, "BLD: base width saved on first read")
	check(ns.placeDetailsWindow() == "placed", "BLD: reports placed")
	_G.ElvUI_MinimapHolder = nil
	_G.Minimap = mockFrame(sc.w - 232, 49, 228, 228, sc.us)
	check(ns.placeDetailsWindow() == "placed", "BLD: falls back to Minimap without ElvUI_MinimapHolder")
	check(near(windowRect(sc).right, minimapLeft(sc) - 38), "BLD: Minimap fallback gives the same edge")
end)

run("14 IBP 1080p: clamped, then BLD restores the base width", function()
	liveSaves()
	inCombat = false
	local sc = useScreen("IBP")
	local ns = login()
	local right = minimapLeft(sc) - 38
	local tmRight = sc.w / 2 + 424 + 40
	local want = (right - (tmRight + 8)) * sc.us / win.baseframe.es
	local r = windowRect(sc)
	check(want < DETAILS_W and want >= 160, "IBP: the screen leaves less than the base width (" .. want .. ")")
	check(near(r.width, want), "IBP: width clamped to the room right of the TrinketManager bar")
	check(near(r.left, tmRight + 8), "IBP: left edge 8 right of the TrinketManager bar")
	check(near(r.right, right) and near(r.bottom, 49), "IBP: still beside the minimap, level with its bottom")
	check(win.reajusta == 1, "IBP: ReajustaGump once after the resize (later passes keep the width)")
	check(ConfigSyncDB.detailsBaseWidth == DETAILS_W, "IBP: saved base width not shrunk")
	check(ns.placeDetailsWindow() == "placed", "IBP: reports placed")

	-- Back on BLD after a /reload: Details! restores the clamped width, ConfigSync widens it again.
	sc = useScreen("BLD")
	login()
	check(near(windowRect(sc).width, DETAILS_W), "back on BLD: full base width restored")
	check(win.reajusta == 2, "back on BLD: ReajustaGump after widening")

	-- And without a reload: a display change is debounced into one placement 0.1 s later.
	sc = useScreen("IBP")
	scene()
	fire("DISPLAY_SIZE_CHANGED")
	fire("UI_SCALE_CHANGED")
	fire("DISPLAY_SIZE_CHANGED")
	check(#timers == 1 and delays[#delays] == 0.1, "display change: one placement queued 0.1 s later")
	runTimers()
	check(near(windowRect(sc).width, want), "display change: clamped on IBP")
	fire("UI_SCALE_CHANGED")
	check(#timers == 1, "display change: a later event queues again")
	runTimers()
end)

run("15 Steam Deck: stacked above the bars, clear of Zygor", function()
	liveSaves()
	inCombat = false
	newDetailsWindow()
	_G.ConfigSyncDB = nil
	local sc = useScreen("Deck")
	local ns = login()
	local ab4Top = BAR_Y[4] + 75
	local r = windowRect(sc)
	check(near(r.bottom, ab4Top + 8), "Deck: bottom 8 above ElvAB_4's top (" .. r.bottom .. ")")
	check(near(r.bottom, 213), "Deck: that is y = 213")
	check(near(r.right, minimapLeft(sc) - 38), "Deck: right edge still 38 left of the minimap without Zygor")
	check(near(r.width, DETAILS_W), "Deck: full width once above the bars")
	check(ns.placeDetailsWindow() == "stacked", "Deck: reports stacked")

	sc = useScreen("Deck", { zygor = true })
	local ns2 = login()
	local zygor = ZygorGuidesViewerFrame
	r = windowRect(sc)
	check(near(r.right, zygor:GetLeft() - 8), "Deck + Zygor: right edge 8 left of the Zygor viewer")
	check(near(r.bottom, 213), "Deck + Zygor: still stacked at y = 213")
	check(ns2.placeDetailsWindow() == "stacked", "Deck + Zygor: reports stacked")

	sc = useScreen("Deck", { zygor = "hidden" })
	login()
	check(near(windowRect(sc).right, minimapLeft(sc) - 38), "Deck + hidden Zygor: Zygor ignored")

	-- Zygor above the stacked band does not push the window left.
	sc = useScreen("Deck", { zygor = true })
	resetGame()
	ZygorGuidesViewerFrame.b = 600
	check(ns2.placeDetailsWindow() == "stacked", "Deck + high Zygor: stacked")
	check(near(windowRect(sc).right, minimapLeft(sc) - 38), "Deck + high Zygor: no Zygor clearance")
	scene = nil
end)

run("16 combat defers the placement", function()
	liveSaves()
	newDetailsWindow()
	_G.ConfigSyncDB = nil
	local sc = useScreen("BLD")
	inCombat = true
	local ns = login()
	check(#win.baseframe.points == 0 and #win.baseframe.widths == 0 and win.saves == 0, "combat: nothing moves")
	check(ns.placeDetailsWindow() == "deferred", "combat: reports deferred")
	inCombat = false
	fire("PLAYER_REGEN_ENABLED")
	check(#win.baseframe.points == 1 and win.saves == 1, "combat: placed once on PLAYER_REGEN_ENABLED")
	check(near(windowRect(sc).right, minimapLeft(sc) - 38), "combat: placed beside the minimap")
	fire("PLAYER_REGEN_ENABLED")
	check(win.saves == 1, "combat: a later PLAYER_REGEN_ENABLED does not place again")
	check(ns.flushDetailsWindow() == nil, "combat: nothing left to flush")
	scene = nil
end)

run("17 /cs details on|off", function()
	liveSaves()
	inCombat = false
	newDetailsWindow()
	local sc = useScreen("BLD")
	local ns = login()
	local saves = win.saves
	chat = {}
	SlashCmdList.CONFIGSYNC("details off")
	check(ConfigSyncDB.dynamicDetails == false, "off: ConfigSyncDB.dynamicDetails == false")
	check(chatHas("placement off"), "off: chat confirms")
	check(ns.placeDetailsWindow() == nil and win.saves == saves, "off: placement does nothing")
	login()
	fire("DISPLAY_SIZE_CHANGED")
	runTimers()
	check(win.saves == saves, "off: login and display changes do not move it")
	chat = {}
	SlashCmdList.CONFIGSYNC("details")
	check(win.saves == saves and chatHas("placement is off"), "off: /cs details says it is off")
	win.baseframe.l = 5
	chat = {}
	SlashCmdList.CONFIGSYNC("details on")
	check(ConfigSyncDB.dynamicDetails == true, "on: ConfigSyncDB.dynamicDetails == true")
	check(win.saves == saves + 1 and near(windowRect(sc).right, minimapLeft(sc) - 38), "on: placed straight away")
	check(chatHas("placed next to the minimap"), "on: chat confirms")
	win.baseframe.l = 5
	SlashCmdList.CONFIGSYNC("details")
	check(win.saves == saves + 2 and near(windowRect(sc).right, minimapLeft(sc) - 38), "/cs details: re-snaps now")
	inCombat = true
	chat = {}
	SlashCmdList.CONFIGSYNC("details")
	check(chatHas("after combat"), "/cs details in combat: says it waits for combat to end")
	inCombat = false
	fire("PLAYER_REGEN_ENABLED")
	check(win.saves == saves + 3, "/cs details in combat: placed after combat")
	chat = {}
	SlashCmdList.CONFIGSYNC("help")
	check(chatHas("/cs details [on|off]"), "help line lists /cs details")
	scene = nil
end)

run("18 missing Details!, window or minimap", function()
	liveSaves()
	inCombat = false
	_G.ConfigSyncDB = nil
	local ns = login()
	check(ns.placeDetailsWindow() == nil, "no Details!: nil")
	newDetailsWindow()
	useScreen("BLD")
	scene()
	_G.Details = { GetWindow = function() return nil end }
	check(ns.placeDetailsWindow() == nil, "no window 1: nil")
	_G.Details = { GetWindow = function() return {} end }
	check(ns.placeDetailsWindow() == nil, "no baseframe: nil")
	_G.Details = { GetWindow = function() return win end }
	_G.ElvUI_MinimapHolder = nil
	check(ns.placeDetailsWindow() == nil, "no minimap: nil")
	_G.Minimap = mockFrame(0, 0, 10, 10, 1)
	function Minimap.GetLeft() return nil end
	check(ns.placeDetailsWindow() == nil, "minimap without a rect: nil")
	check(#win.baseframe.points == 0 and win.saves == 0, "missing pieces: window untouched")
	check(ConfigSyncDB.detailsBaseWidth == nil, "missing pieces: no base width saved")
	scene = nil
	resetGame()
end)

-- ElvUI as KeyKit's Scale.lua drives it: E:UIScale() and E:PixelScaleChanged() set UIParent's scale themselves
-- and fire no UI_SCALE_CHANGED. Added to the current scene. hooksecurefunc runs the hook after the original, as WoW
-- does, and records each name it hooks in E.hooks.
local function withElvUI(opts)
	opts = opts or {}
	local base = scene
	scene = function()
		base()
		local E = { scaled = 0, hooks = {} }
		if not opts.noUIScale then function E:UIScale() self.scaled = self.scaled + 1 end end
		if not opts.noPixel then function E:PixelScaleChanged() self.scaled = self.scaled + 1 end end
		_G.ElvUI = { E }
		if not opts.noHook then
			_G.hooksecurefunc = function(tbl, name, hook)
				local orig = tbl[name]
				E.hooks[#E.hooks + 1] = name
				tbl[name] = function(...)
					orig(...)
					hook(...)
				end
			end
		end
	end
end

run("19 ElvUI scale changes re-place the window", function()
	liveSaves()
	inCombat = false
	newDetailsWindow()
	_G.ConfigSyncDB = nil
	local sc = useScreen("BLD")
	withElvUI()
	local ns = login()
	local E = ElvUI[1]
	check(#E.hooks == 2 and E.hooks[1] == "UIScale" and E.hooks[2] == "PixelScaleChanged",
		"ElvUI: UIScale and PixelScaleChanged hooked on login")
	ns.hookElvUIScale()
	fire("PLAYER_ENTERING_WORLD")
	runTimers()
	check(#E.hooks == 2, "ElvUI: not hooked again by a second call or by PLAYER_ENTERING_WORLD")
	local saves = win.saves
	win.baseframe.l = 5
	E:UIScale()
	check(E.scaled == 1, "ElvUI: the original UIScale still runs")
	check(#timers == 1 and delays[#delays] == 0.1, "ElvUI: UIScale queues one placement 0.1 s later")
	runTimers()
	check(win.saves == saves + 1 and near(windowRect(sc).right, minimapLeft(sc) - 38),
		"ElvUI: UIScale re-snaps the window beside the minimap")
	win.baseframe.l = 5
	E:PixelScaleChanged()
	check(E.scaled == 2, "ElvUI: the original PixelScaleChanged still runs")
	E:UIScale()
	check(#timers == 1, "ElvUI: a burst of scale calls queues one placement")
	runTimers()
	check(win.saves == saves + 2 and near(windowRect(sc).right, minimapLeft(sc) - 38),
		"ElvUI: PixelScaleChanged re-snaps the window beside the minimap")
	scene = nil
end)

run("20 ElvUI hook is a quiet no-op without ElvUI or hooksecurefunc", function()
	liveSaves()
	inCombat = false
	newDetailsWindow()
	useScreen("BLD")
	local ns = login()
	check(ElvUI == nil and hooksecurefunc == nil, "no ElvUI: login ran without ElvUI or hooksecurefunc")
	check(pcall(ns.hookElvUIScale), "no ElvUI: hookElvUIScale does not raise")
	_G.ElvUI = {}
	check(pcall(ns.hookElvUIScale), "no ElvUI[1]: hookElvUIScale does not raise")

	useScreen("BLD")
	withElvUI({ noHook = true })
	scene()
	local E = ElvUI[1]
	local uiScale, pixel = E.UIScale, E.PixelScaleChanged
	check(pcall(ns.hookElvUIScale), "no hooksecurefunc: hookElvUIScale does not raise")
	check(E.UIScale == uiScale and E.PixelScaleChanged == pixel, "no hooksecurefunc: ElvUI functions untouched")

	useScreen("BLD")
	withElvUI({ noUIScale = true, noPixel = true })
	scene()
	check(pcall(ns.hookElvUIScale), "no scale functions: hookElvUIScale does not raise")
	check(#ElvUI[1].hooks == 0, "no scale functions: nothing hooked")
	scene = nil
end)

run("21 PLAYER_ENTERING_WORLD queues a placement", function()
	liveSaves()
	inCombat = false
	newDetailsWindow()
	_G.ConfigSyncDB = nil
	local sc = useScreen("BLD")
	login()
	local saves = win.saves
	win.baseframe.l = 5
	fire("PLAYER_ENTERING_WORLD")
	check(#timers == 1 and delays[#delays] == 0.1, "entering world: one placement queued 0.1 s later")
	check(win.saves == saves, "entering world: nothing moves before the timer")
	runTimers()
	check(win.saves == saves + 1 and near(windowRect(sc).right, minimapLeft(sc) - 38),
		"entering world: re-snapped beside the minimap")

	inCombat = true
	win.baseframe.l = 5
	fire("PLAYER_ENTERING_WORLD")
	runTimers()
	check(win.saves == saves + 1, "entering world in combat: nothing moves")
	inCombat = false
	fire("PLAYER_REGEN_ENABLED")
	check(win.saves == saves + 2, "entering world in combat: placed on PLAYER_REGEN_ENABLED")

	SlashCmdList.CONFIGSYNC("details off")
	win.baseframe.l = 5
	fire("PLAYER_ENTERING_WORLD")
	runTimers()
	check(win.saves == saves + 2 and win.baseframe.l == 5, "entering world with /cs details off: not moved")
	scene = nil
end)

say(string.format("test-config-sync: %d checks, %d failed", checks, failures))
os.exit(failures == 0 and 0 or 1)
