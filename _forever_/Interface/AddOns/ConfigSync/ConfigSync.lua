-- ConfigSync: applies the numbered patches in Patches.lua to other addons' settings, each at most once per account.
-- A patch is a list of steps. A step is a function that changes one addon's live SavedVariables (or calls a WoW
-- API) and returns a short note; a note starting with "skip" means the step had nothing to act on. The runner
-- records a patch in ConfigSyncDB.applied only when every step ran without error, so a later manual change in
-- game is never overwritten. On every login it also gives TrinketManager characters with no saved bar position a
-- default one (see placeTrinketManagerBar) and points CheapUpgrades' Paladin RET spec at FLB's shockadin weights
-- (see remapCheapUpgradesPaladin). Everything above the "WoW glue" section runs under plain `lua` for the tests.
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
	else
		say("/cs status | /cs run | /cs reapply <id>")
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
-- WoW glue
-- ---------------------------------------------------------------------------------------------------------------

if SlashCmdList then
	SLASH_CONFIGSYNC1, SLASH_CONFIGSYNC2 = "/cs", "/configsync"
	SlashCmdList.CONFIGSYNC = ns.slash
end

local function onLogin()
	ns.runPending()
	ns.placeTrinketManagerBar()
	ns.remapCheapUpgradesPaladin()
end

if CreateFrame then
	local f = CreateFrame("Frame")
	f:RegisterEvent("PLAYER_LOGIN")
	f:SetScript("OnEvent", function()
		-- Next frame, so the target addons' own PLAYER_LOGIN handlers have run first.
		if C_Timer and C_Timer.After then C_Timer.After(0, onLogin) else onLogin() end
	end)
end

return ns
