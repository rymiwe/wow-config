# NextUp: what to do next after a /reload

Advice only. Nothing here clicks, casts, targets, accepts or completes a quest, moves an item, or touches the
auction house. `scripts/test-next-up-deny.py` greps every NextUp file for those names and for network, process
and WTF-write use, and it runs in the pre-commit hook.

Built so far: stages 0 to 2 (the hand-off probe, the parsers, the ranker). There is no watcher, no scheduled
task and no panel yet.

## Stage 2: the ranker

```
tools/next-up --gearsnap GearSnap.lua --aiqh AIQuestHelper.lua --zygor-sv ZygorGuidesViewerForever.lua \
    --zygor-guides ZygorLevelingHordeCLASSIC.lua --fdj ForeverDungeonJournal.lua --character NAME \
    [--pawn-lua "E:/Program Files/World of Warcraft/_forever_/Interface/AddOns/Pawn/ClassicHawsJon.lua" \
     --prices AppData.lua --items-cache DIR --item-csv Item.csv] \
    [--now UNIX] [--top 5] --out text|json
```

It reads saved files and prints the top rows in fixed class order (P0 fix now, P1 turn-ins, P2 next cluster, P3
shop, P4 dungeon), then what it left out and what it did not evaluate. Every constant (travel minutes, value
weights, row caps, the solo set, the budget reserve) is in `tools/next-up-data/constants.json`; they are guesses
until the output has been compared with what you actually do.

Ret scale (fix 3, 2026-12-09): `--pawn-lua` scores the Paladin Retribution gear with Pawn's Forever HawsJon Ret scale,
read at run time from Pawn's `ClassicHawsJon.lua` (`tools/pawn_scale.py`; the file is read, never copied into the repo).
`--weights tools/ah-upgrades-weights/zygor-ret.json` still works for the old Zygor Ret scale (and Holy stays on its
Zygor weights); give one of the two. Pawn has no armor-type rule, so cloth, leather and mail are no longer excluded
past level 40 the way the Zygor profile excluded them.

Gear baseline (fix 1, 2026-12-09): gear gains (auction picks, dungeon and quest gains) are scored against the best
item the target spec (`solo_set`, Retribution) can use in that slot, taken from the worn items, the bags and that
spec's saved equipment set (`tools/next_up_baseline.py`). GearSnap stores saved sets as plain item ids, so a
random-suffix item loses its suffix there; the AI Quest Helper bag list keeps the full name, and when that name
equals the tooltip title of a cached suffix variant (`<id>_b<bonus>.json`) the variant is used. If the saved set's
item for a slot has no stats in the caches, that slot is left as saved and a note says so. The two-hand rule is
kept: a two-hander never gets an off-hand added to its baseline. The P0 "equip your set" row still compares what is
worn with the saved sets.

The guide addon's guide text is read from the installed addon at run time, in memory only. It is never copied,
saved, committed or shipped, and the test fixtures under `scripts/fixtures/next-up/` are invented guides.

## Stage 0: the file hand-off probe and the reload-lag measurement

The `NextUp` addon only records when its data file was loaded. The data file, `NextUpData.lua`, is generated
per machine and git-ignored (the checkpoint commits `_forever_/Interface/AddOns`, so a tracked data file would land
in this public repo). WoW only reads a file listed in a toc when the client starts, so the stub must exist before
the first launch:

1. `python3 scripts/next-up-handoff.py stub --addon-dir <WoW>/_forever_/Interface/AddOns/NextUp` (creates it once).
2. Start the game once (a new addon folder needs a full restart). `/reload` should print one `NextUp: data seq=...` line.
3. `python3 scripts/next-up-handoff.py write --addon-dir <...>` rewrites the file atomically; `/reload` picks it up.
4. Lag: run `python3 scripts/next-up-handoff.py measure --addon-dir <...> --probe-sv <WTF>/Account/<ACCOUNT>/SavedVariables/NextUp.lua --log <outside the repo>/lag.jsonl` (the game names that file after the addon folder)
   (foreground, stops after `--timeout` seconds or `--max-writes` saves), `/reload` twice in game, then
   `python3 scripts/next-up-handoff.py analyze --log ... --probe-sv ...` says per reload whether the rewrite landed in
   the same reload or one reload later.
