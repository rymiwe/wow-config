-- KeyKit 1.31: UI scale from the physical screen height, and Cooldown Manager
-- placement just above the action-bar rows.
-- 1.32: the CDM stack sits above the live tops of the ElvUI player and target
-- frames, their castbars, and the Player Bar / classbar (24 px gutter), and
-- falls back to the 1.31 bar anchor if those tops can't be read. The Blizzard
-- buff-bar viewer is placed just right of the Target frame so it clears the
-- Focus frame and castbar. BuffIconCooldownViewer is left alone unless it
-- overlaps an ElvUI unit-frame mover. No ElvUI frame is moved.
-- 1.36: placement is re-applied whenever a viewer ApplySystemAnchor runs
-- (debounced, not on Blizzard's secure stack), on spec change, on late
-- load of Blizzard_CooldownViewer, and on +0/+2/+5 s retries after
-- PLAYER_ENTERING_WORLD. BuffIcon always stacks on Utility (or Essential).
-- The cat combo-point bar (ClassBarMover) is counted even if the mover
-- frame is hidden, when the classbar is enabled. /kk cdm prints each
-- viewer's anchor. No ElvUI frame is moved. Skip while Edit Mode is open;
-- do nothing in combat (flush on PLAYER_REGEN_ENABLED).
--
-- Scale: 4K-class heights (h >= 2000) keep Ryan's 0.4 couch value; 1080p-class
-- (1000 <= h < 1300) use 0.71; anything else is 768/h, clamped to [0.4, 1.0]
-- and rounded to 2 decimal places. Applied through ElvUI's own UIScale path
-- (autoScale off) so ElvUI does not fight us. Never in combat: deferred to
-- PLAYER_REGEN_ENABLED. /kk scale off|on, on by default. Prints one line
-- only when the scale actually changes.
--
-- Cooldown Manager: Essential is centred, 24 px above the highest readable
-- ElvUI unit-frame / classbar top (fallback: the 1.31 bar-row top). Utility
-- stacks 8 px above Essential (art bleed). BuffIcon always stacks 8 px above
-- Utility (or Essential if Utility is missing). The buff-bar viewer sits
-- just right of the Target frame. ElvUI frames stay put.
local ADDON, ns = ...

ns.SCALE = {
  highMin = 2000, -- 4K-class
  high = 0.4,
  midMin = 1000,
  midMax = 1300, -- 1080p-class is midMin <= h < midMax
  mid = 0.71,
  pixel = 768,
  min = 0.4,
  max = 1.0,
}

-- Conservative Essential/Utility box in UI units, for scripts/check-keykit-anchors.py.
-- Runtime placement uses the live frame size when it has one.
ns.CDM_GUTTER = 24
ns.CDM_BOX_H = 48
ns.CDM_BOX_W = 480
ns.CDM_BLEED = 8
ns.CDM_ICON = { essential = 50, utility = 30, buffIcon = 40 }
ns.CDM_ESSENTIAL_MAX = 10
-- Conservative BuffBarCooldownViewer box (UI units) for check-keykit-anchors.py.
-- Runtime uses the live frame size and a relative SetPoint.
ns.BUFFBAR_BOX_W = 220
ns.BUFFBAR_BOX_H = 56

local BLOCK_BARS = {
  "ElvAB_1", "ElvAB_2", "ElvAB_3", "ElvAB_4",
  "ElvAB_5", "ElvAB_8", "ElvAB_9", "ElvAB_10",
}
local BLOCK_TOP_FALLBACK = 205 -- 3-block upper y 130 + 75 (layout version 9)

local pendingScale, pendingCDM, editHooked, placing, queuedCDM

local function Round2(s)
  return math.floor(s * 100 + 0.5) / 100
end

local function Almost(a, b)
  return math.abs((tonumber(a) or 0) - (tonumber(b) or 0)) < 0.005
end

function ns.TargetScale(h)
  h = tonumber(h) or 0
  if h >= ns.SCALE.highMin then
    return ns.SCALE.high
  end
  if h >= ns.SCALE.midMin and h < ns.SCALE.midMax then
    return ns.SCALE.mid
  end
  if h <= 0 then
    return ns.SCALE.max
  end
  local s = Round2(ns.SCALE.pixel / h)
  if s < ns.SCALE.min then
    return ns.SCALE.min
  end
  if s > ns.SCALE.max then
    return ns.SCALE.max
  end
  return s
end

local function ScaleEnabled()
  return not (KeyKitDB and KeyKitDB.autoScale == false)
end

local function ScaleLabel(w, h)
  if h >= ns.SCALE.highMin then
    return "4K screen"
  end
  if h >= ns.SCALE.midMin and h < ns.SCALE.midMax then
    return "1080p screen"
  end
  return string.format("%dx%d screen", tonumber(w) or 0, tonumber(h) or 0)
end

function ns.ApplyScreenScale()
  if not ScaleEnabled() then
    pendingScale = false
    return
  end
  if not GetPhysicalScreenSize then
    return
  end
  local w, h = GetPhysicalScreenSize()
  local target = ns.TargetScale(h)
  local E = ElvUI and ElvUI[1]
  if not (E and E.global and E.global.general) then
    return
  end
  local already = Almost(E.global.general.UIScale, target) and E.global.general.autoScale == false
  if already then
    pendingScale = false
    return
  end
  if InCombatLockdown() then
    pendingScale = true
    return
  end
  pendingScale = false
  E.global.general.UIScale = target
  E.global.general.autoScale = false
  if E.UIScale then
    E:UIScale()
  elseif E.PixelScaleChanged then
    E:PixelScaleChanged()
  end
  print(string.format("KeyKit: %s, UI scale %s", ScaleLabel(w, h), tostring(target)))
  ns.PlaceCooldownManager()
end

local function ParentFrame()
  return ElvUIParent or UIParent
end

-- Frames whose live top sets the CDM stack height (spec: player, target,
-- their castbars, Player Bar / classbar if present). Movers are tried as
-- well as the unit frames themselves. Hidden frames are skipped.
local CDM_TOP_FRAMES = {
  "ElvUF_Player", "ElvUF_PlayerMover",
  "ElvUF_Target", "ElvUF_TargetMover",
  "ElvUF_PlayerCastbar", "ElvUF_PlayerCastbarMover",
  "ElvUF_TargetCastbar", "ElvUF_TargetCastbarMover",
  "ClassBarMover", "PlayerPowerBarMover",
}


local function ClassBarEnabled()
  local E = ElvUI and ElvUI[1]
  local units = E and E.db and E.db.unitframe and E.db.unitframe.units
  local cb = units and units.player and units.player.classbar
  return cb and cb.enable == true
end

local function FrameTopInParent(frame, parent, allowHidden)
  if not (frame and frame.GetTop) then
    return
  end
  if not allowHidden and frame.IsShown and not frame:IsShown() then
    return
  end
  local top = frame:GetTop()
  if not top then
    return
  end
  local fs = (frame.GetEffectiveScale and frame:GetEffectiveScale()) or 1
  local ps = (parent and parent.GetEffectiveScale and parent:GetEffectiveScale()) or 1
  local pb = 0
  if parent and parent.GetBottom then
    pb = (parent:GetBottom() or 0) * ps
  end
  return (top * fs - pb) / ps
end

local function UnitFramesTop(parent)
  local best
  for i = 1, #CDM_TOP_FRAMES do
    local name = CDM_TOP_FRAMES[i]
    -- Count the cat combo-point bar even when its mover is hidden, if the
    -- classbar is enabled. Leave a hidden PlayerPowerBarMover out.
    local allowHidden = (name == "ClassBarMover" and ClassBarEnabled())
    local y = FrameTopInParent(_G[name], parent, allowHidden)
    if y and (not best or y > best) then
      best = y
    end
  end
  return best
end

local function BlockTop()
  local parent = ParentFrame()
  local parentBottom = 0
  if parent and parent.GetBottom then
    parentBottom = parent:GetBottom() or 0
  end
  local top
  for i = 1, #BLOCK_BARS do
    local f = _G[BLOCK_BARS[i]]
    if f and f.GetTop and (not f.IsShown or f:IsShown()) then
      local t = f:GetTop()
      if t and (not top or t > top) then
        top = t
      end
    end
  end
  if top then
    return top - parentBottom
  end
  return BLOCK_TOP_FALLBACK
end

local function SetAnchor(frame, point, rel, relPoint, x, y)
  if not (frame and frame.ClearAllPoints and frame.SetPoint) then
    return
  end
  frame:ClearAllPoints()
  frame:SetPoint(point, rel, relPoint, x, y)
end

function ns.PlaceBuffBar()
  local buff = _G.BuffBarCooldownViewer
  if not buff then
    return
  end
  local target = _G.ElvUF_Target or _G.ElvUF_TargetMover
  if target and (not target.IsShown or target:IsShown()) then
    SetAnchor(buff, "LEFT", target, "RIGHT", ns.CDM_GUTTER, 0)
    return
  end
  local focus = _G.ElvUF_Focus or _G.ElvUF_FocusMover
  if focus and (not focus.IsShown or focus:IsShown()) then
    SetAnchor(buff, "BOTTOM", focus, "TOP", 0, ns.CDM_GUTTER)
  end
end

function ns.PlaceBuffIcon()
  local icon = _G.BuffIconCooldownViewer
  if not icon then
    return
  end
  local utility = _G.UtilityCooldownViewer
  if utility and (not utility.IsShown or utility:IsShown()) then
    SetAnchor(icon, "BOTTOM", utility, "TOP", 0, ns.CDM_BLEED)
    return
  end
  local essential = _G.EssentialCooldownViewer
  if essential then
    SetAnchor(icon, "BOTTOM", essential, "TOP", 0, ns.CDM_BLEED)
  end
end

-- 1.36 always places BuffIcon; keep the old name so earlier callers still work.
function ns.PlaceBuffIconIfNeeded()
  ns.PlaceBuffIcon()
end

local hookedViewers, cdmLog = {}, {}

local function LogCDM(reason)
  cdmLog[#cdmLog + 1] = { t = (GetTime and GetTime()) or 0, reason = reason or "place" }
  while #cdmLog > 8 do
    table.remove(cdmLog, 1)
  end
end

local function EditModeOpen()
  local f = _G.EditModeManagerFrame
  return f and f.IsShown and f:IsShown()
end

local function HookViewers()
  if not hooksecurefunc then
    return
  end
  local names = {
    EssentialCooldownViewer = "Essential",
    UtilityCooldownViewer = "Utility",
    BuffIconCooldownViewer = "BuffIcon",
    BuffBarCooldownViewer = "BuffBar",
  }
  for global, short in pairs(names) do
    local viewer = _G[global]
    if viewer and not hookedViewers[viewer] then
      local reason = "hook:" .. short
      if viewer.ApplySystemAnchor then
        pcall(hooksecurefunc, viewer, "ApplySystemAnchor", function()
          if ns.QueueCDM then ns.QueueCDM(reason) end
        end)
      elseif viewer.SetPoint then
        pcall(hooksecurefunc, viewer, "SetPoint", function()
          if not placing and ns.QueueCDM then ns.QueueCDM(reason) end
        end)
      end
      hookedViewers[viewer] = true
    end
  end
end

function ns.QueueCDM(reason)
  if InCombatLockdown and InCombatLockdown() then
    pendingCDM = true
    return
  end
  if EditModeOpen() then
    return
  end
  if queuedCDM then
    return
  end
  queuedCDM = true
  local function run()
    queuedCDM = false
    ns.PlaceCooldownManager(reason)
  end
  if C_Timer and C_Timer.After then
    C_Timer.After(0, run)
  else
    run()
  end
end

function ns.PlaceCooldownManager(reason, force)
  HookViewers()
  if InCombatLockdown and InCombatLockdown() then
    pendingCDM = true
    return
  end
  -- Leave the frames alone so Ryan can still drag them in Edit Mode.
  -- OnHide may fire while IsShown is still true, so that path passes force.
  if not force and EditModeOpen() then
    return
  end
  pendingCDM = false
  local essential = _G.EssentialCooldownViewer
  if not essential then
    return
  end
  local parent = ParentFrame()
  if not parent then
    return
  end
  local top = UnitFramesTop(parent)
  if not top then
    top = BlockTop()
  end
  local y = top + ns.CDM_GUTTER
  placing = true
  SetAnchor(essential, "BOTTOM", parent, "BOTTOM", 0, y)
  local utility = _G.UtilityCooldownViewer
  if utility then
    SetAnchor(utility, "BOTTOM", essential, "TOP", 0, ns.CDM_BLEED)
  end
  ns.PlaceBuffBar()
  ns.PlaceBuffIcon()
  placing = false
  LogCDM(reason or "place")
end

function ns.HandleCDMSlash()
  local bits = {}
  for i = 1, #cdmLog do
    bits[#bits + 1] = string.format("%.0f/%s", cdmLog[i].t, cdmLog[i].reason)
  end
  local log = #bits > 0 and table.concat(bits, ",") or "none"
  local names = {
    "EssentialCooldownViewer", "UtilityCooldownViewer",
    "BuffIconCooldownViewer", "BuffBarCooldownViewer",
  }
  for i = 1, #names do
    local name = names[i]
    local f = _G[name]
    if not f then
      print("KeyKit: " .. name .. " missing  log=" .. log)
    else
      local shown = (not f.IsShown or f:IsShown()) and "shown" or "hidden"
      local w = (f.GetWidth and f:GetWidth()) or 0
      local h = (f.GetHeight and f:GetHeight()) or 0
      local p, rel, rp, x, y = f:GetPoint(1)
      local relName = type(rel) == "string" and rel or "?"
      if type(rel) == "table" and rel.GetName then
        relName = rel:GetName() or relName
      end
      local left = f.GetLeft and f:GetLeft()
      local bottom = f.GetBottom and f:GetBottom()
      local right = f.GetRight and f:GetRight()
      local top = f.GetTop and f:GetTop()
      local rect = "rect ?"
      if left and bottom and right and top then
        rect = string.format("rect x[%.1f,%.1f] y[%.1f,%.1f]", left, right, bottom, top)
      end
      print(string.format(
        "KeyKit: %s %s %.1f x %.1f  %s %s %s %s %s  %s  log=%s",
        name, shown, w, h,
        tostring(p), relName, tostring(rp), tostring(x), tostring(y),
        rect, log))
    end
  end
end

function ns.HandleScaleSlash(rest)
  rest = string.lower((rest or ""):match("^%s*(.-)%s*$") or "")
  KeyKitDB = KeyKitDB or {}
  if rest == "off" then
    KeyKitDB.autoScale = false
    print("KeyKit: automatic UI scale off")
    return
  end
  if rest == "on" then
    KeyKitDB.autoScale = true
    print("KeyKit: automatic UI scale on")
    ns.ApplyScreenScale()
    return
  end
  local state = ScaleEnabled() and "on" or "off"
  print("KeyKit: automatic UI scale is " .. state .. " (use /kk scale on|off)")
end

local function HookEditMode()
  if editHooked then
    return
  end
  local f = _G.EditModeManagerFrame
  if not (f and f.HookScript) then
    return
  end
  f:HookScript("OnHide", function()
    ns.PlaceCooldownManager("editmode-hide", true)
  end)
  editHooked = true
end

local watch = CreateFrame("Frame")
watch:RegisterEvent("ADDON_LOADED")
watch:RegisterEvent("PLAYER_LOGIN")
watch:RegisterEvent("PLAYER_REGEN_ENABLED")
watch:RegisterEvent("DISPLAY_SIZE_CHANGED")
watch:RegisterEvent("UI_SCALE_CHANGED")
pcall(watch.RegisterEvent, watch, "EDIT_MODE_LAYOUTS_UPDATED")
pcall(watch.RegisterEvent, watch, "PLAYER_SPECIALIZATION_CHANGED")
pcall(watch.RegisterEvent, watch, "PLAYER_ENTERING_WORLD")

local function ScheduleCDMRetries()
  if not (C_Timer and C_Timer.After) then
    return
  end
  local function retry()
    HookViewers()
    if _G.EssentialCooldownViewer or _G.UtilityCooldownViewer
       or _G.BuffIconCooldownViewer or _G.BuffBarCooldownViewer then
      ns.QueueCDM("retry")
    end
  end
  C_Timer.After(0, retry)
  C_Timer.After(2, retry)
  C_Timer.After(5, retry)
end

watch:SetScript("OnEvent", function(_, event, name)
  if event == "ADDON_LOADED" then
    if name == "Blizzard_CooldownViewer" then
      HookViewers()
      ns.QueueCDM("addon")
      return
    end
    if name ~= ADDON then
      return
    end
    KeyKitDB = KeyKitDB or {}
    if KeyKitDB.autoScale == nil then
      KeyKitDB.autoScale = true
    end
    HookEditMode()
    return
  end
  if event == "PLAYER_LOGIN" then
    ns.ApplyScreenScale()
    ns.PlaceCooldownManager("login")
    HookEditMode()
    if C_Timer and C_Timer.After then
      C_Timer.After(1, function()
        ns.ApplyScreenScale()
        ns.PlaceCooldownManager("login")
        HookEditMode()
      end)
    end
    return
  end
  if event == "PLAYER_ENTERING_WORLD" then
    HookViewers()
    ns.QueueCDM("login")
    ScheduleCDMRetries()
    return
  end
  if event == "PLAYER_SPECIALIZATION_CHANGED" then
    ns.QueueCDM("spec")
    return
  end
  if event == "PLAYER_REGEN_ENABLED" then
    if pendingScale then
      ns.ApplyScreenScale()
    end
    if pendingCDM then
      ns.PlaceCooldownManager("regen")
    end
    return
  end
  if event == "EDIT_MODE_LAYOUTS_UPDATED" then
    ns.QueueCDM("layouts")
    return
  end
  ns.ApplyScreenScale()
end)
