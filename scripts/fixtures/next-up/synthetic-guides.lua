-- Synthetic guide text in the same shape as an addon guide file. Invented quests, NPCs and coordinates.
local GuidesViewer=GuidesViewer
if not GuidesViewer then return end
GuidesViewer.GuideMenuTier = "TST"
GuidesViewer:RegisterGuide("Leveling Guides\\Greenvale (40-41)",{
image=IMAGESDIR.."Greenvale",
next="Leveling Guides\\Stonemarch (41-42)",
},[[
step
talk Mira Teststone##9001
accept Greeting from Mira##2002 |goto Greenvale 41.10,52.20
step
talk Old Keeper##9002
turnin Lost Lantern##2003 |goto Greenvale/0 60.50,33.25
accept A Brighter Lamp##2005 |goto Greenvale 60.50,33.25 |only if itemcount(1) > 0
|only if haveq(2003) or completedq(2003)
step
kill 8 Pale Wolf##9100 |goto Greenvale 55.0,40.0
collect 3 Wolf Pelt##9101 |q 2006/1
step
talk Postmaster Orrin##9004
turnin Letter to Nowhere##2007
step
talk Warden Pell##9005
|tip Stands near the gate.
turnin Keep Cleansing##2004 |goto Hollow Keep 30.00,40.00
stickystop "Wolf_Pelts"
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Stonemarch (41-42)",{
next="Leveling Guides\\Frostreach (30-31)",
},[[
step
talk Smith Torvin##9003
|tip He is behind the forge.
turnin Ore for the Smith##2001
goto Stonemarch 22.40,71.60
accept A Brighter Lamp##2005 |goto Stonemarch 22.40,71.60
step
talk Smith Torvin##9003
turnin A Brighter Lamp##2005 |goto Stonemarch 22.40,71.60
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Frostreach (30-31)",{
},[[
step
talk Hunter Vask##9006
accept Pelts for Vask##2008 |goto Frostreach/0 10.5,20.5
step
talk Hunter Vask##9006
turnin Pelts for Vask##2008 |goto Frostreach 10.5,20.5
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Broken Guide (1-2)",{
},[[
