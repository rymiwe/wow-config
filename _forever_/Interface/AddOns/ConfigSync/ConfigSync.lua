-- ConfigSync: applies the numbered patches in Patches.lua to other addons' settings, each at most once per account.
-- A patch is a list of steps. A step is a function that changes one addon's live SavedVariables (or calls a WoW
-- API) and returns a short note; a note starting with "skip" means the step had nothing to act on. The runner
-- records a patch in ConfigSyncDB.applied only when every step ran without error, so a later manual change in
-- game is never overwritten. On every login it also gives TrinketManager characters with no saved bar position a
-- default one (see placeTrinketManagerBar) and points CheapUpgrades' Paladin RET spec at FLB's shockadin weights
-- (see remapCheapUpgradesPaladin). On login, on entering the world and on every display size or UI scale change
-- (ElvUI's included, see hookElvUIScale) it moves Details! window 1 next to the ElvUI minimap for the current screen
-- (see placeDetailsWindow). Everything above the "WoW glue"
-- section runs under plain `lua` for the tests.
local _, ns = ...
ns = ns or {}

local PREFIX = "|cff33ff99ConfigSync|r: "

local function say(msg)
	print(PREFIX .. msg)
end

local function db()
	if type(ConfigSyncDB) ~= "table" then ConfigSyncDB = {} end
	if type(ConfigSyncDB.applied) ~= "table" then ConfigSyncDB.applied = {} end
	return ConfigSyncDB
end

local function isLoaded(addon)
	local api = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	return api ~= nil and api(addon) and true or false
end

-- ---------------------------------------------------------------------------------------------------------------
-- Step builders (used by Patches.lua)
-- ---------------------------------------------------------------------------------------------------------------

-- Turns an addon off for every character. It stays loaded until the next /reload.
function ns.disableAddOn(addon)
	return function()
		local api = C_AddOns or {}
		local disable = api.DisableAddOn or DisableAddOn
		if not disable then return "skip " .. addon .. ": no DisableAddOn API" end
		local info = api.GetAddOnInfo or GetAddOnInfo
		if info then
			local ok, _, _, _, _, reason = pcall(info, addon)
			if not ok or reason == "MISSING" then return "skip " .. addon .. ": not installed" end
		end
		disable(addon)
		return addon .. ": disabled"
	end
end

-- Writes `values` into the SavedVariables table `global` of `addon`. A table value is merged one level down
-- (creating the subtable if missing). A key whose current value has another type is left alone with a note.
-- opts.existingOnly: only overwrite keys that already hold a value (for addons that refuse new keys).
local function merge(tbl, values, path, opts, notes)
	local keys = {}
	for k in pairs(values) do keys[#keys + 1] = k end
	table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
	local set = {}
	for _, k in ipairs(keys) do
		local want, have, name = values[k], tbl[k], path .. "." .. tostring(k)
		if have == nil and opts.existingOnly then
			notes[#notes + 1] = "skip " .. name .. ": key not present"
		elseif have ~= nil and type(have) ~= type(want) then
			notes[#notes + 1] = "skip " .. name .. ": is a " .. type(have) .. ", expected a " .. type(want)
		elseif type(want) == "table" then
			if have == nil then
				have = {}
				tbl[k] = have
			end
			merge(have, want, name, opts, notes)
		else
			tbl[k] = want
			set[#set + 1] = tostring(k) .. "=" .. tostring(want)
		end
	end
	if #set > 0 then table.insert(notes, 1, path .. ": " .. table.concat(set, ", ")) end
end

function ns.setSaved(addon, global, values, opts)
	opts = opts or {}
	return function()
		local tbl = _G[global]
		if tbl == nil then
			if not isLoaded(addon) then return "skip " .. global .. ": " .. addon .. " is not loaded" end
			if opts.existingOnly then return "skip " .. global .. ": does not exist yet" end
			tbl = {}
			_G[global] = tbl
		elseif type(tbl) ~= "table" then
			return "skip " .. global .. ": is a " .. type(tbl) .. ", not a table"
		end
		local notes = {}
		merge(tbl, values, global, opts, notes)
		return table.concat(notes, "; ")
	end
end

-- ---------------------------------------------------------------------------------------------------------------
-- Runner
-- ---------------------------------------------------------------------------------------------------------------

local function findPatch(id)
	for _, patch in ipairs(ns.patches or {}) do
		if patch.id == id then return patch end
	end
end

local function countSkips(notes)
	local n = 0
	for _, note in ipairs(notes) do
		for _ in note:gmatch("skip ") do n = n + 1 end
	end
	return n
end

-- Runs every step of one patch. Returns true and the notes, or false and the error. Records it only on success.
function ns.apply(patch)
	local notes = {}
	local ok, err = pcall(function()
		for i, step in ipairs(patch.steps) do
			notes[#notes + 1] = step() or ("step " .. i .. ": done")
		end
	end)
	if not ok then return false, err end
	db().applied[patch.id] = { at = (time or os.time)(), name = patch.name, notes = notes }
	return true, notes
end

local function report(patch, ok, result)
	if not ok then
		say("patch " .. patch.id .. " (" .. patch.name .. ") FAILED, left unapplied: " .. tostring(result))
		return false
	end
	local skips = countSkips(result)
	local skipped = skips > 0 and ("; " .. skips .. " skipped, see /cs status") or ""
	say("applied patch " .. patch.id .. " (" .. patch.name .. ")" .. skipped .. ".")
	return patch.needsReload
end

-- Applies every patch not yet in ConfigSyncDB.applied, in list order. Returns how many applied.
function ns.runPending()
	local applied, reload = 0, false
	for _, patch in ipairs(ns.patches or {}) do
		if not db().applied[patch.id] then
			local ok, result = ns.apply(patch)
			if ok then applied = applied + 1 end
			if report(patch, ok, result) then reload = true end
		end
	end
	if reload then say("Type /reload once more to finish applying.") end
	return applied
end

-- Forgets patch `id` and applies it again. Returns true when it applied.
function ns.reapply(id)
	local patch = findPatch(id)
	if not patch then
		say("no patch with id " .. tostring(id) .. ".")
		return false
	end
	db().applied[id] = nil
	local ok, result = ns.apply(patch)
	if report(patch, ok, result) then say("Type /reload once more to finish applying.") end
	return ok
end

function ns.status()
	local fmt = date or os.date
	for _, patch in ipairs(ns.patches or {}) do
		local rec = db().applied[patch.id]
		if rec then
			say("#" .. patch.id .. " applied " .. fmt("%Y-%m-%d %H:%M", rec.at) .. ": " .. patch.name)
			for _, note in ipairs(rec.notes or {}) do say("    " .. note) end
		else
			say("#" .. patch.id .. " pending: " .. patch.name)
		end
	end
end

function ns.slash(msg)
	local cmd, arg = (msg or ""):match("^%s*(%S*)%s*(.-)%s*$")
	cmd = cmd:lower()
	if cmd == "status" then
		ns.status()
	elseif cmd == "run" then
		if ns.runPending() == 0 then say("nothing pending.") end
	elseif cmd == "reapply" and tonumber(arg) then
		ns.reapply(tonumber(arg))
	elseif cmd == "details" then
		ns.detailsSlash(arg:lower())
	else
		say("/cs status | /cs run | /cs reapply <id> | /cs details [on|off]")
	end
end

-- ---------------------------------------------------------------------------------------------------------------
-- TrinketManager default bar position (every login)
-- ---------------------------------------------------------------------------------------------------------------

local TM_POS = { point = "BOTTOM", relativePoint = "BOTTOM", x = 424, y = 48 }

-- Gives every TrinketManager character record that has a uiLayout but no saved bar position the default one.
-- A position the player dragged (one with a .point) is never touched. Returns true when it seeded any record.
function ns.seedTrinketManagerPositions()
	local tmdb = TrinketManagerDB
	if type(tmdb) ~= "table" or type(tmdb.characters) ~= "table" then return false end
	local seeded = false
	for _, d in pairs(tmdb.characters) do
		if type(d) == "table" and type(d.uiLayout) == "table" then
			local pos = d.uiLayout.position
			if type(pos) ~= "table" or pos.point == nil then
				d.uiLayout.position = { point = TM_POS.point, relativePoint = TM_POS.relativePoint, x = TM_POS.x, y = TM_POS.y }
				seeded = true
			end
		end
	end
	return seeded
end

local function moveTrinketManagerBar()
	local bar = TrinketManagerBar
	if not bar then return end
	bar:ClearAllPoints()
	bar:SetPoint(TM_POS.point, UIParent, TM_POS.relativePoint, TM_POS.x, TM_POS.y)
end

local regenFrame

-- Seeds missing positions and, when it seeded one, moves the live bar there. In combat the bar is protected, so
-- the move waits for PLAYER_REGEN_ENABLED. Returns "moved", "deferred", or nil when nothing moved.
function ns.placeTrinketManagerBar()
	if not ns.seedTrinketManagerPositions() or not TrinketManagerBar then return nil end
	if InCombatLockdown and InCombatLockdown() then
		if not regenFrame then
			regenFrame = CreateFrame("Frame")
			regenFrame:SetScript("OnEvent", function(self)
				self:UnregisterEvent("PLAYER_REGEN_ENABLED")
				moveTrinketManagerBar()
			end)
		end
		regenFrame:RegisterEvent("PLAYER_REGEN_ENABLED")
		return "deferred"
	end
	moveTrinketManagerBar()
	return "moved"
end

-- ---------------------------------------------------------------------------------------------------------------
-- CheapUpgrades Paladin FLB spec map (every login)
-- ---------------------------------------------------------------------------------------------------------------

-- CheapUpgrades rebuilds FLBLink.SPEC in memory on every load, mapping Paladin RET to FLB's "retribution" weights.
-- Points it at FLB's "shockadin" weights instead, then clears the FLB cache and refreshes. Returns true when it
-- changed the map; false when CheapUpgrades is not loaded or the map already says "shockadin".
function ns.remapCheapUpgradesPaladin()
	local cu = CheapUpgrades
	if type(cu) ~= "table" or type(cu.FLBLink) ~= "table" or type(cu.FLBLink.SPEC) ~= "table" then return false end
	local paladin = cu.FLBLink.SPEC.PALADIN
	if type(paladin) ~= "table" or paladin.RET == "shockadin" then return false end
	paladin.RET = "shockadin"
	if type(cu.FLBLink.Clear) == "function" then cu.FLBLink.Clear() end
	if type(cu.Refresh) == "function" then pcall(cu.Refresh, cu, "flb") end
	return true
end

-- ---------------------------------------------------------------------------------------------------------------
-- Details! window 1 placement (every login, display size change and UI scale change)
-- ---------------------------------------------------------------------------------------------------------------

-- Details! saves window 1 as fixed offsets from UIParent and never re-reads them when the display or the UI scale
-- changes, so after moving between a 4K screen, a 1080p screen and a Steam Deck it sits under the ElvUI minimap.
-- This puts its bottom right corner DETAILS_MINIMAP_GAP left of the minimap (clear of the buttons on the minimap's
-- left edge), level with the minimap's bottom, and narrows it to the room right of the right-hand bars. When that
-- room is under DETAILS_MIN_W it stacks the window above those bars instead, clear of the Zygor viewer. All edges
-- are compared in effective (screen) units, since the frames involved can have different scales.
local DETAILS_MINIMAP_GAP = 38 -- UIParent units
local DETAILS_GAP = 8 -- UIParent units
local DETAILS_MIN_W = 160 -- Details! window units
local DETAILS_OBSTACLES = { "TrinketManagerBar", "ElvAB_4", "ElvAB_5", "ElvAB_9", "ElvAB_10" }

local detailsPending = false

local function shownFrame(name)
	local f = _G[name]
	if type(f) == "table" and f.IsShown and f:IsShown() and f:GetLeft() and f:GetBottom() then return f end
end

-- For the shown obstacles that start left of `right` and overlap the band [bottom, top] (effective units): the
-- rightmost right edge and the highest top. Both nil when no obstacle is in the band.
local function obstaclesIn(bottom, top, right)
	local edge, highest
	for _, name in ipairs(DETAILS_OBSTACLES) do
		local o = shownFrame(name)
		if o then
			local s = o:GetEffectiveScale()
			local oBottom, oTop = o:GetBottom() * s, o:GetTop() * s
			if o:GetLeft() * s < right and oBottom < top and oTop > bottom then
				edge = math.max(edge or -math.huge, o:GetRight() * s)
				highest = math.max(highest or -math.huge, oTop)
			end
		end
	end
	return edge, highest
end

-- Width (in the window's units) from the nearest obstacle in the band, or the screen's left edge, to `right`.
local function roomLeftOf(right, bottom, height, us, fs)
	local edge, highest = obstaclesIn(bottom, bottom + height, right)
	local limit = (edge or UIParent:GetLeft() * us) + DETAILS_GAP * us
	return (right - limit) / fs, highest
end

-- Moves Details! window 1 next to the minimap for the current screen and saves it Details!' own way. Returns
-- "placed", "stacked" (the narrow-screen fallback), "deferred" (in combat; runs on PLAYER_REGEN_ENABLED), or nil
-- when it is turned off or a frame it needs is missing.
function ns.placeDetailsWindow()
	local saved = db()
	if saved.dynamicDetails == false then return nil end
	if type(Details) ~= "table" or type(Details.GetWindow) ~= "function" then return nil end
	local win = Details:GetWindow(1)
	local f = type(win) == "table" and win.baseframe or nil
	if not f then return nil end
	if InCombatLockdown and InCombatLockdown() then
		detailsPending = true
		return "deferred"
	end
	local holder = ElvUI_MinimapHolder or Minimap
	if not holder or not holder:GetLeft() or not holder:GetBottom() then return nil end

	-- The width the window had before this ever clamped it, so a narrow screen never shrinks it for good.
	if type(saved.detailsBaseWidth) ~= "number" then saved.detailsBaseWidth = f:GetWidth() end
	local baseWidth = saved.detailsBaseWidth

	local us, hs, fs = UIParent:GetEffectiveScale(), holder:GetEffectiveScale(), f:GetEffectiveScale()
	local minimapLeft = holder:GetLeft() * hs
	local right = minimapLeft - DETAILS_MINIMAP_GAP * us
	local bottom = holder:GetBottom() * hs
	local height = f:GetHeight() * fs
	local avail, highest = roomLeftOf(right, bottom, height, us, fs)
	local width, result
	if avail >= DETAILS_MIN_W then
		width, result = math.min(baseWidth, avail), "placed"
	else
		if highest then bottom = highest + DETAILS_GAP * us end
		local zygor = shownFrame("ZygorGuidesViewerFrame")
		if zygor then
			local zs = zygor:GetEffectiveScale()
			local overlapsBand = zygor:GetBottom() * zs < bottom + height and zygor:GetTop() * zs > bottom
			if overlapsBand and zygor:GetRight() * zs > right - baseWidth * fs then
				right = math.min(right, zygor:GetLeft() * zs - DETAILS_GAP * us)
			end
		end
		avail = roomLeftOf(right, bottom, height, us, fs)
		width, result = math.max(DETAILS_MIN_W, math.min(baseWidth, avail)), "stacked"
	end

	local resized = math.abs(f:GetWidth() - width) > 0.01
	if resized then f:SetWidth(width) end
	f:ClearAllPoints()
	f:SetPoint("BOTTOMRIGHT", UIParent, "BOTTOMRIGHT", (right - UIParent:GetRight() * us) / fs, bottom / fs)
	if resized and win.ReajustaGump then win:ReajustaGump() end
	if win.SaveMainWindowPosition then win:SaveMainWindowPosition() end
	return result
end

-- Runs a placement that combat deferred. Returns its result, or nil when none was waiting.
function ns.flushDetailsWindow()
	if not detailsPending then return nil end
	detailsPending = false
	return ns.placeDetailsWindow()
end

-- /cs details: place it now. /cs details on|off: turn the automatic placement on or off.
function ns.detailsSlash(arg)
	if arg == "off" then
		db().dynamicDetails = false
		detailsPending = false
		say("Details! window placement off. /cs details on turns it back on.")
		return
	end
	if arg == "on" then db().dynamicDetails = true end
	local result = ns.placeDetailsWindow()
	if result == "deferred" then
		say("Details! window will move after combat.")
	elseif result then
		say("Details! window placed next to the minimap" .. (result == "stacked" and ", above the bars." or "."))
	elseif db().dynamicDetails == false then
		say("Details! window placement is off. /cs details on turns it on.")
	else
		say("Details! window 1 or the minimap is not available.")
	end
end

-- ---------------------------------------------------------------------------------------------------------------
-- WoW glue
-- ---------------------------------------------------------------------------------------------------------------

if SlashCmdList then
	SLASH_CONFIGSYNC1, SLASH_CONFIGSYNC2 = "/cs", "/configsync"
	SlashCmdList.CONFIGSYNC = ns.slash
end

local detailsQueued = false

-- A resize or scale change fires several events in a row: place once, 0.1 s after the last of them starts.
local function queueDetailsWindow()
	if not (C_Timer and C_Timer.After) then
		ns.placeDetailsWindow()
		return
	end
	if detailsQueued then return end
	detailsQueued = true
	C_Timer.After(0.1, function()
		detailsQueued = false
		ns.placeDetailsWindow()
	end)
end

local elvScaleHooked = false

-- KeyKit sets the UI scale through ElvUI (E:UIScale, or E:PixelScaleChanged), which calls UIParent:SetScale itself
-- and fires no UI_SCALE_CHANGED, so the Details! window is also placed after either of those. Hooks at most once;
-- a quiet no-op without ElvUI or hooksecurefunc.
function ns.hookElvUIScale()
	if elvScaleHooked then return end
	local E = type(ElvUI) == "table" and ElvUI[1]
	if type(E) ~= "table" or type(hooksecurefunc) ~= "function" then return end
	elvScaleHooked = true
	if type(E.UIScale) == "function" then hooksecurefunc(E, "UIScale", queueDetailsWindow) end
	if type(E.PixelScaleChanged) == "function" then hooksecurefunc(E, "PixelScaleChanged", queueDetailsWindow) end
end

local function onLogin()
	ns.runPending()
	ns.placeTrinketManagerBar()
	ns.remapCheapUpgradesPaladin()
	ns.hookElvUIScale()
	ns.placeDetailsWindow()
end

if CreateFrame then
	local f = CreateFrame("Frame")
	f:RegisterEvent("PLAYER_LOGIN")
	f:RegisterEvent("PLAYER_ENTERING_WORLD")
	f:RegisterEvent("DISPLAY_SIZE_CHANGED")
	f:RegisterEvent("UI_SCALE_CHANGED")
	f:RegisterEvent("PLAYER_REGEN_ENABLED")
	f:SetScript("OnEvent", function(_, event)
		if event == "PLAYER_LOGIN" then
			if not (C_Timer and C_Timer.After) then return onLogin() end
			-- Next frame, so the target addons' own PLAYER_LOGIN handlers have run first. Details! restores its
			-- windows and KeyKit sets the UI scale after that, so the Details! window is placed again at 1, 3 and 5 s.
			C_Timer.After(0, onLogin)
			C_Timer.After(1, ns.placeDetailsWindow)
			C_Timer.After(3, ns.placeDetailsWindow)
			C_Timer.After(5, ns.placeDetailsWindow)
		elseif event == "PLAYER_ENTERING_WORLD" then
			-- Details! can restore its window here, after PLAYER_LOGIN.
			ns.hookElvUIScale()
			queueDetailsWindow()
		elseif event == "PLAYER_REGEN_ENABLED" then
			ns.flushDetailsWindow()
		else
			queueDetailsWindow()
		end
	end)
end

return ns
