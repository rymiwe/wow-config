-- Mocked-game harness for NextUpSnapshot.lua (run by scripts/test-next-up-snapshot.py with plain `lua`).
-- usage: lua harness.lua <NextUp addon folder> <file to write NextUpDB into, as the game would save it>
-- Prints key=value lines; the Python test asserts them and parses the written file. Nothing here talks to a game.
-- It stands in for the game, so it sets and reads game globals on purpose.
-- luacheck: ignore 111 113
local ADDON, OUT = arg[1], arg[2]
local NOW = 1796860000

local out = {}
local function emit(k, v) out[#out + 1] = k .. "=" .. tostring(v) end

-- ------------------------------------------ the world
local W, timers, frames, calls

local function link(id, name) return "|cff1eff00|Hitem:" .. id .. "::::::::42:::::|h[" .. name .. "]|h|r" end

local function loaded_world()
  return {
    name = "Testy", realm = "Test Realm", level = 42, class = "PALADIN", race = "Scourge", zone = "The Fenlands",
    subzone = "Test Road", money = 123583, xp = 16805, xpMax = 101000,
    bags = {
      [0] = { [1] = { 6948, 1, "Hearthstone" }, [2] = { 1710, 4, "Greater Healing Potion" } },
      [1] = { [3] = { 1710, 2, "Greater Healing Potion" }, [5] = { 14821, 1, "Symbolic Breastplate" } },
    },
    worn = { [1] = { 8201, "Big Hat" }, [5] = { 8200, "Big Robe" }, [16] = { 279886, "Test Sword" } },
    dur = { [1] = { 50, 50 }, [5] = { 12, 85 } },
    stats = {
      [8201] = { ITEM_MOD_INTELLECT_SHORT = 14 },
      [8200] = { RESISTANCE0_NAME = 117 },
      [279886] = { ITEM_MOD_SPELL_POWER_SHORT = 48, ITEM_MOD_STAMINA_SHORT = 5, EMPTY_SOCKET_RED = 1 },
    },
    log = {
      { title = "Stonemarch", isHeader = true },
      { title = "Ore for the Smith", level = 41, questID = 2001 },
      { title = "Hollow Keep", isHeader = true },
      { title = "Keep Cleansing", level = 40, questID = 2004 },
      { title = "A hidden one", level = 40, questID = 2999, isHidden = true },
    },
    objectives = {
      [2001] = { { text = "6/6 Iron Nugget", finished = true } },
      [2004] = { { text = "7/10 Pale Shard", finished = false } },
    },
  }
end

local function unloaded_world()
  local w = loaded_world()
  w.name, w.level, w.bags, w.worn, w.log = "Unknown", 0, {}, {}, {}
  return w
end

-- ------------------------------------------ game API mocks
ITEM_MOD_INTELLECT_SHORT, ITEM_MOD_SPELL_POWER_SHORT, ITEM_MOD_STAMINA_SHORT = "Intellect", "Spell Power", "Stamina"
RESISTANCE0_NAME, EMPTY_SOCKET_RED, UNKNOWNOBJECT, NUM_BAG_SLOTS = "Armor", "Red Socket", "Unknown", 4
function time() return NOW end
function UnitName() return W.name end
function UnitLevel() return W.level end
function UnitClass() return "Paladin", W.class end
function UnitRace() return "Undead", W.race end
function UnitXP() return W.xp end
function UnitXPMax() return W.xpMax end
function GetRealmName() return W.realm end
function GetMoney() return W.money end
function GetRealZoneText() return W.zone end
function GetSubZoneText() return W.subzone end
function GetInventoryItemLink(_, slot) local e = W.worn[slot]; return e and link(e[1], e[2]) or nil end
function GetInventoryItemDurability(slot) local d = W.dur[slot]; if d then return d[1], d[2] end end
function GetItemInfo() return nil end
C_Item = { GetItemStats = function(l) return W.stats[tonumber(l:match("item:(%d+)"))] end }
C_Container = {
  GetContainerNumSlots = function(bag) return W.bags[bag] and 16 or 0 end,
  GetContainerItemInfo = function(bag, slot)
    local e = (W.bags[bag] or {})[slot]
    if e then return { itemID = e[1], stackCount = e[2], hyperlink = link(e[1], e[3]) } end
  end,
}
C_QuestLog = {
  GetNumQuestLogEntries = function() return #W.log, #W.log end,
  GetInfo = function(i) return W.log[i] end,
  GetQuestObjectives = function(id) return W.objectives[id] end,
}
C_Timer = { After = function(delay, fn) timers[#timers + 1] = { delay = delay, fn = fn } end }

-- anything that acts in the game: if the snapshot ever reaches one, the test fails
for _, n in ipairs({ "UseContainerItem", "PickupContainerItem", "EquipItemByName", "AcceptQuest", "AbandonQuest",
                     "SendChatMessage", "ReloadUI" }) do
  _G[n] = function() calls[#calls + 1] = "FORBIDDEN:" .. n end
end

local frame_mt = { __index = function() return function() end end }
function CreateFrame(kind)
  local f = { kind = kind, events = {}, scripts = {} }
  frames[#frames + 1] = f
  function f:RegisterEvent(e) self.events[e] = true end
  function f:SetScript(k, fn) self.scripts[k] = fn end
  return setmetatable(f, frame_mt)
end

local function boot(db)
  frames, timers, calls = {}, {}, {}
  NextUpDB = db
  NextUpSnapshot = nil
  dofile(ADDON .. "/NextUpSnapshot.lua")
end

local function fire(event, ...)
  for _, f in ipairs(frames) do
    if f.events[event] and f.scripts.OnEvent then f.scripts.OnEvent(f, event, ...) end
  end
end

local function run_timers()
  local due = timers
  timers = {}
  for _, t in ipairs(due) do t.fn() end
  return #due
end

-- a deep copy as text, to tell whether a table changed
local function dump(v)
  if type(v) ~= "table" then return tostring(v) end
  local keys = {}
  for k in pairs(v) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  local parts = {}
  for _, k in ipairs(keys) do parts[#parts + 1] = tostring(k) .. "=" .. dump(v[k]) end
  return "{" .. table.concat(parts, ",") .. "}"
end

local function snap() return type(NextUpDB) == "table" and NextUpDB.snapshot or nil end
local function bag(id)
  for _, b in ipairs((snap() or {}).bags or {}) do if b.id == id then return b end end
end

-- ------------------------------------------ h1: what it listens to
W = loaded_world()
boot(nil)
local f = frames[1]
local want = { "PLAYER_ENTERING_WORLD", "BAG_UPDATE_DELAYED", "PLAYER_LEVEL_UP", "PLAYER_MONEY",
               "PLAYER_EQUIPMENT_CHANGED", "QUEST_LOG_UPDATE", "ZONE_CHANGED_NEW_AREA" }
local all = #frames == 1
for _, e in ipairs(want) do all = all and f.events[e] == true end
emit("h1_spec_events", all)
emit("h1_no_logout_event", f.events.PLAYER_LOGOUT == nil)
local scripts = {}
for k in pairs(f.scripts) do scripts[#scripts + 1] = k end
emit("h1_scripts", table.concat(scripts, ","))

-- ------------------------------------------ h2: entering the world captures at once
fire("PLAYER_ENTERING_WORLD", true, false)
local s = snap()
emit("h2_captured_without_timer", s ~= nil)
emit("h2_player", s and table.concat({ s.player.name, s.player.realm, s.player.level, s.player.class, s.player.money,
                                       s.player.zone }, "|") or "none")
emit("h2_time", s and s.time)
emit("h2_potions_stacked", (bag(1710) or {}).count)
emit("h2_worn_in_bag_list", bag(8201) and bag(8201).equipped == true and bag(6948).equipped == nil)
local gear = {}
for _, g in ipairs(s and s.gear or {}) do
  gear[#gear + 1] = g.slot .. ":" .. g.id .. ":" .. g.stats .. ":" .. tostring(g.dur) .. "/" .. tostring(g.durMax)
end
emit("h2_gear", table.concat(gear, ";"))
local quests = {}
for _, q in ipairs(s and s.quests or {}) do
  quests[#quests + 1] = q.id .. "@" .. tostring(q.zone) .. ":" .. #q.objectives
end
emit("h2_quests", table.concat(quests, ";"))
emit("h2_debounce_armed", #timers == 1 and timers[1].delay)

-- ------------------------------------------ h3: a burst of events is one capture, after the delay
run_timers()
W.money = 999
fire("PLAYER_MONEY"); fire("BAG_UPDATE_DELAYED"); fire("PLAYER_MONEY"); fire("ZONE_CHANGED_NEW_AREA")
emit("h3_one_timer_for_burst", #timers)
emit("h3_not_yet", snap().player.money)
run_timers()
emit("h3_after_delay", snap().player.money)
fire("PLAYER_LEVEL_UP")
emit("h3_next_burst_rearms", #timers)
run_timers()

-- ------------------------------------------ h4: an unloaded character never replaces a snapshot
local before = dump(snap())
W = unloaded_world()
fire("PLAYER_MONEY"); run_timers()
fire("PLAYER_ENTERING_WORLD"); run_timers()
emit("h4_unknown_name_kept", dump(snap()) == before)
W = loaded_world(); W.level = 0
fire("BAG_UPDATE_DELAYED"); run_timers()
emit("h4_level_zero_kept", dump(snap()) == before)
W = loaded_world(); W.bags, W.worn = {}, {}
fire("PLAYER_EQUIPMENT_CHANGED"); run_timers()
emit("h4_nothing_loaded_kept_bags", bag(14821) ~= nil and bag(8201) ~= nil and #snap().gear == 3)

-- ------------------------------------------ h5: parts not loaded yet keep the last good part
W = loaded_world(); W.bags = {}; W.money = 5
fire("BAG_UPDATE_DELAYED"); run_timers()
emit("h5_money_fresh", snap().player.money)
emit("h5_empty_bags_kept", bag(14821) ~= nil and bag(6948) ~= nil and bag(1710).count == 6)
W = loaded_world(); W.worn = {}
fire("PLAYER_EQUIPMENT_CHANGED"); run_timers()
emit("h5_empty_worn_kept", #snap().gear == 3 and bag(8201) ~= nil and bag(8201).equipped == true)

-- ------------------------------------------ h6: an empty quest log before QUEST_LOG_UPDATE is not trusted
W = loaded_world()
boot({ snapshot = snap() })
W.log = {}
fire("PLAYER_ENTERING_WORLD"); run_timers()
emit("h6_empty_log_at_login_kept", #snap().quests == 2)
fire("QUEST_LOG_UPDATE"); run_timers()
emit("h6_empty_log_after_update_saved", #snap().quests == 0)

-- ------------------------------------------ h7: leaving the world and logging out write nothing
W = loaded_world()
boot({ snapshot = snap(), done = { ["item:1"] = { t = 1, reason = "x" } } })
fire("PLAYER_ENTERING_WORLD"); run_timers()
before = dump(snap())
fire("PLAYER_MONEY")
fire("PLAYER_LEAVING_WORLD")
W = unloaded_world(); W.name, W.level, W.bags = "Testy", 42, {}   -- half unloaded: worn items gone, log gone
fire("PLAYER_LOGOUT")
emit("h7_pending_timer_after_leaving", #timers)
run_timers()
emit("h7_leaving_world_kept", dump(snap()) == before)
emit("h7_done_untouched", NextUpDB.done["item:1"] ~= nil)

-- ------------------------------------------ h8: another character that has not loaded keeps the old one
W = loaded_world(); W.name, W.bags, W.worn = "Alty", {}, {}
fire("PLAYER_ENTERING_WORLD"); run_timers()
emit("h8_other_character_unloaded_kept", snap().player.name)
W = loaded_world(); W.name = "Alty"
fire("BAG_UPDATE_DELAYED"); run_timers()
emit("h8_other_character_loaded_saved", snap().player.name)

-- ------------------------------------------ h9: no game action anywhere
emit("h9_forbidden", #calls == 0 and "none" or table.concat(calls, ";"))

-- ------------------------------------------ the file the game would save, for Python
W = loaded_world()
boot({ done = { ["quest:2001"] = { t = NOW - 30, reason = "turned in", row = "dungeon:Hollow Keep" } } })
fire("PLAYER_ENTERING_WORLD"); fire("QUEST_LOG_UPDATE"); run_timers()
local function lua_value(v, ind)
  if type(v) == "string" then
    return '"' .. v:gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("\n", "\\n") .. '"'
  elseif type(v) ~= "table" then
    return tostring(v)
  end
  local keys = {}
  for k in pairs(v) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b)
    if type(a) == type(b) then return a < b end
    return type(a) == "number"
  end)
  local lines = { "{" }
  for _, k in ipairs(keys) do
    local key = type(k) == "number" and "" or ('["' .. k .. '"] = ')
    lines[#lines + 1] = ind .. key .. lua_value(v[k], ind) .. ","
  end
  lines[#lines + 1] = ind .. "}"
  return table.concat(lines, "\n")
end
local fh = assert(io.open(OUT, "w"))
fh:write("NextUpDB = ", lua_value(NextUpDB, ""), "\n")
fh:close()
emit("written", OUT)

io.write(table.concat(out, "\n"), "\n")
