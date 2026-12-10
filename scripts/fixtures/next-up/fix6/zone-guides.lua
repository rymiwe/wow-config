-- Synthetic guide text for the NextUp fix 6 zone tests. Invented zones, quests and coordinates.
local GuidesViewer=GuidesViewer
if not GuidesViewer then return end
GuidesViewer.GuideMenuTier = "TST"
GuidesViewer:RegisterGuide("Leveling Guides\\Nearvale (40-44)",{
},[[
step
talk Giver 3001##12001
accept Nearvale Quest 3001##3001 |goto Nearvale 10.0,36.0
step
talk Giver 3002##12002
accept Nearvale Quest 3002##3002 |goto Nearvale 10.0,37.0
step
talk Giver 3003##12003
accept Nearvale Quest 3003##3003 |goto Nearvale 10.0,38.0
step
talk Giver 3004##12004
accept Nearvale Quest 3004##3004 |goto Nearvale 10.0,39.0
step
talk Giver 3005##12005
accept Nearvale Quest 3005##3005 |goto Nearvale 10.0,40.0
step
talk Giver 3006##12006
accept Nearvale Quest 3006##3006 |goto Nearvale 10.0,41.0
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Farreach (40-44)",{
},[[
step
talk Giver 3101##12101
accept Farreach Quest 3101##3101 |goto Farreach 10.0,46.0
step
talk Giver 3102##12102
accept Farreach Quest 3102##3102 |goto Farreach 10.0,47.0
step
talk Giver 3103##12103
accept Farreach Quest 3103##3103 |goto Farreach 10.0,48.0
step
talk Giver 3104##12104
accept Farreach Quest 3104##3104 |goto Farreach 10.0,49.0
step
talk Giver 3105##12105
accept Farreach Quest 3105##3105 |goto Farreach 10.0,50.0
step
talk Giver 3106##12106
accept Farreach Quest 3106##3106 |goto Farreach 10.0,51.0
step
talk Receiver 3401##9501
turnin Old Letter##3401 |goto Farreach 5.0,5.0
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Crumbvale (40-44)",{
},[[
step
talk Receiver 3301##9501
turnin Crumb Letter One##3301 |goto Crumbvale 5.0,5.0
step
talk Receiver 3302##9502
turnin Crumb Letter Two##3302 |goto Crumbvale 5.0,5.0
step
talk Receiver 3303##9503
turnin Crumb Letter Three##3303 |goto Crumbvale 5.0,5.0
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Lowlands (20-24)",{
},[[
step
talk Giver 3201##12201
accept Lowlands Quest 3201##3201 |goto Lowlands 10.0,56.0
step
talk Giver 3202##12202
accept Lowlands Quest 3202##3202 |goto Lowlands 10.0,57.0
step
talk Giver 3203##12203
accept Lowlands Quest 3203##3203 |goto Lowlands 10.0,58.0
step
talk Giver 3204##12204
accept Lowlands Quest 3204##3204 |goto Lowlands 10.0,59.0
step
talk Giver 3205##12205
accept Lowlands Quest 3205##3205 |goto Lowlands 10.0,60.0
step
talk Giver 3206##12206
accept Lowlands Quest 3206##3206 |goto Lowlands 10.0,61.0
step
talk Giver 3207##12207
accept Lowlands Quest 3207##3207 |goto Lowlands 10.0,62.0
step
talk Giver 3208##12208
accept Lowlands Quest 3208##3208 |goto Lowlands 10.0,63.0
step
talk Giver 3209##12209
accept Lowlands Quest 3209##3209 |goto Lowlands 10.0,64.0
]])
GuidesViewer:RegisterGuide("Leveling Guides\\Highpeak (50-52)",{
},[[
step
talk Giver 3501##12501
accept Highpeak Quest 3501##3501 |goto Highpeak 10.0,86.0
step
talk Giver 3502##12502
accept Highpeak Quest 3502##3502 |goto Highpeak 10.0,87.0
step
talk Giver 3503##12503
accept Highpeak Quest 3503##3503 |goto Highpeak 10.0,88.0
step
talk Giver 3504##12504
accept Highpeak Quest 3504##3504 |goto Highpeak 10.0,89.0
step
talk Giver 3505##12505
accept Highpeak Quest 3505##3505 |goto Highpeak 10.0,90.0
step
talk Giver 3506##12506
accept Highpeak Quest 3506##3506 |goto Highpeak 10.0,91.0
step
talk Giver 3507##12507
accept Highpeak Quest 3507##3507 |goto Highpeak 10.0,92.0
step
talk Giver 3508##12508
accept Highpeak Quest 3508##3508 |goto Highpeak 10.0,93.0
step
talk Giver 3509##12509
accept Highpeak Quest 3509##3509 |goto Highpeak 10.0,94.0
]])
