-- NextUpCore: what NextUp shows, what counts as done, and what a click does. No game API is read here:
-- everything the game knows comes in through the `env` table that NextUp.lua passes to NextUpCore.new, so the logic
-- runs under plain Lua in tests (scripts/test-next-up-fix8-lua.py, scripts/fixtures/next-up/fix8/harness.lua).
--
-- Rows come from NextUpData.rows (written by scripts/next-up-handoff.py, schema 3):
--   { rank, cls, title, where, why, notice, key, extra,
--     act  = { kind = "dungeon", quests = {ids}, zone, label } -- track the quest, else open the map at the entrance
--     done = { quests = {ids} },
--     lines = { { key, text, act = { kind = "auction", item, name }, done = { item } } } }  -- one clickable line each
--
-- env (all functions; a missing one means the game has no such thing):
--   now(), print(msg), done_table() -> the NextUpDB.done table, since() -> time the advice is based on,
--   item_state(id) -> "worn" | "in your bags" | nil,   quest_in_log(id) -> bool,
--   quest_state(id) -> "turned in" | "gone from the log" | nil,   track_quest(id) -> bool,
--   open_map(zone) -> bool, ah_open() -> bool, ah_search(name) -> "searched" | "filled" | nil.
--
-- Rules this file keeps (Ash: "one press, one cast"): an action runs only from NextUpCore.click, which the window
-- calls from a plain left-click; refresh() only hides rows and writes the log; nothing here starts a timer; and the
-- only auction house call is ah_search, which fills the search box and starts the search; nothing is bought, bid on
-- or posted.

-- luacheck: globals NextUpCore
local Core = {}
NextUpCore = Core

local methods = {}
local meta = { __index = methods }

local function norm(s)
  return (tostring(s or ""):lower():gsub("[^%w]", ""))
end
Core.norm = norm

local function list(t)
  return type(t) == "table" and t or {}
end

function Core.new(env)
  return setmetatable({ env = env, rows = {}, data = {} }, meta)
end

-- ---------------------------------------------------------------- the rows
local function entry_of(raw, row_key)
  return { raw = raw, key = raw.key or row_key, act = raw.act, done = raw.done, hidden = false }
end

function methods:load(data)
  self.data = type(data) == "table" and data or {}
  self.rows = {}
  for i, raw in ipairs(list(self.data.rows)) do
    local e = entry_of(raw, "row:" .. tostring(raw.rank or i))
    e.lines = {}
    for j, l in ipairs(list(raw.lines)) do
      e.lines[j] = entry_of(l, e.key .. "#" .. j)
      e.lines[j].text = l.text
    end
    self.rows[i] = e
  end
end

-- ---------------------------------------------------------------- done
local function mark(self, e, key, reason)
  local db = self.env.done_table()
  local since = self.env.since()
  local old = db[key]
  if not old or (old.t or 0) < since then
    db[key] = { t = self.env.now(), reason = reason, row = e.key }
  end
end

local function logged_after_save(self, key)
  local old = self.env.done_table()[key]
  return old ~= nil and (old.t or 0) >= self.env.since()
end

-- evaluates a done spec against the game; returns done, { { key, reason }, ... } for each part the game says is done
function methods:evaluate(spec)
  local env = self.env
  local hits = {}
  if type(spec) ~= "table" then
    return false, hits
  end
  if spec.item then
    local key = "item:" .. tostring(spec.item)
    local state = env.item_state(spec.item)
    if state then
      hits[#hits + 1] = { key, state }
    elseif logged_after_save(self, key) then
      hits[#hits + 1] = { key, "logged" }
    end
    return #hits > 0, hits
  end
  if spec.quests then
    local all = #list(spec.quests) > 0
    for _, id in ipairs(spec.quests) do
      local key = "quest:" .. tostring(id)
      local state = env.quest_state(id)
      if state then
        hits[#hits + 1] = { key, state }
      elseif logged_after_save(self, key) then
        hits[#hits + 1] = { key, "logged" }
      else
        all = false
      end
    end
    return all, hits
  end
  return false, hits
end

local function settle(self, e)
  if e.hidden then
    return false
  end
  local done, hits = self:evaluate(e.done)
  local changed = false
  for _, h in ipairs(hits) do
    if h[2] ~= "logged" then
      mark(self, e, h[1], h[2])
    end
  end
  if done then
    e.hidden = true
    changed = true
  end
  return changed
end

-- Called from game events only: hides what is done and logs it. Returns true when something changed.
function methods:refresh()
  local changed = false
  for _, e in ipairs(self.rows) do
    if settle(self, e) then
      changed = true
    end
    local shown = 0
    for _, l in ipairs(e.lines) do
      if settle(self, l) then
        changed = true
      end
      if not l.hidden then
        shown = shown + 1
      end
    end
    if #e.lines > 0 and shown == 0 and not e.hidden then
      e.hidden = true
      changed = true
    end
  end
  return changed
end

-- ---------------------------------------------------------------- what to show
function methods:hint(e)
  local act = e.act
  if not act then
    return "no click action"
  end
  local kind = act.kind
  if kind == "auction" then
    return "left-click: search the auction house"
  elseif kind == "dungeon" then
    for _, id in ipairs(list(act.quests)) do
      if self.env.quest_in_log(id) then
        return "left-click: track the quest"
      end
    end
    if act.zone then
      return "left-click: open the map at the entrance"
    end
  end
  return "no click action"
end

-- the rows still shown, each with its hint and its still-shown lines
function methods:visible()
  local out = {}
  for _, e in ipairs(self.rows) do
    if not e.hidden then
      local v = { entry = e, raw = e.raw, hint = self:hint(e), clickable = e.act ~= nil, lines = {} }
      for _, l in ipairs(e.lines) do
        if not l.hidden then
          v.lines[#v.lines + 1] = { entry = l, text = l.text, hint = self:hint(l), clickable = l.act ~= nil }
        end
      end
      out[#out + 1] = v
    end
  end
  return out
end

-- ---------------------------------------------------------------- clicks
local actions = {}

local function track_all(self, act)
  local tracked = 0
  for _, id in ipairs(list(act.quests)) do
    if self.env.quest_in_log(id) and self.env.track_quest(id) then
      tracked = tracked + 1
    end
  end
  return tracked
end

local function open_map_at(self, zone, label)
  local env = self.env
  if env.open_map and env.open_map(zone) then
    env.print("NextUp: opened the map at " .. zone .. " (" .. label .. ")")
  else
    env.print("NextUp: " .. label .. " is in " .. zone .. " (could not open the map)")
  end
end

function actions.dungeon(self, act)
  local label = act.label or "the dungeon"
  if track_all(self, act) > 0 then
    self.env.print("NextUp: tracking the quest for " .. label)
  elseif act.zone then
    open_map_at(self, act.zone, label .. " entrance")
  else
    self.env.print("NextUp: " .. label .. " (no quest in your log and no entrance zone known)")
  end
end

function actions.auction(self, act)
  local env = self.env
  if not (env.ah_open and env.ah_open()) then
    env.print("NextUp: open the auction house first")
    return
  end
  local how = env.ah_search and env.ah_search(act.name)
  if how == "searched" then
    env.print("NextUp: searching the auction house for " .. tostring(act.name) .. " (nothing is bought for you)")
  elseif how == "filled" then
    env.print("NextUp: put " .. tostring(act.name) .. " in the search box; press Search yourself")
  else
    env.print("NextUp: could not find a search box in this auction house window")
  end
end

-- One plain left-click acts; any other button or any modifier key does nothing. Returns true when an action ran.
function methods:click(e, button, modifier_down)
  if button ~= "LeftButton" or modifier_down then
    return false
  end
  local act = e and e.act
  local run = act and actions[act.kind]
  if not run then
    return false
  end
  run(self, act)
  return true
end

return Core
