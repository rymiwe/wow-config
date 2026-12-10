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

Owned-item tooltips (fix 4, 2026-12-09): an owned item (worn, bags, saved set) that has no file in `--items-cache`
and only a ForeverDB row leaves its slot's baseline unknown in the AH view. Run this by hand to fetch the public
Wowhead Forever tooltip of each such gear item into a folder outside the repository (same JSON shape as the
endpoint returns; a file already there is left alone; a failed fetch is reported, exit 1):

```
python3 tools/owned-tooltip-cache --gearsnap GearSnap.lua --aiqh AIQuestHelper.lua --character NAME \
    --item-csv Item.csv --items-cache DIR --out OWNED_CACHE_DIR [--dry-run]
```

then pass `--owned-cache OWNED_CACHE_DIR` to next-up. It only fills files the item cache lacks. The NextUp code
itself opens no network connection; only this separate step does.

Ret scale default (fix 4, 2026-12-09): when neither `--pawn-lua` nor `--weights` is given and gear inputs
(`--prices` or `--items-cache`) are, next-up looks for Pawn's `ClassicHawsJon.lua` under the game folder
(`<game>/_forever_/Interface/AddOns/Pawn/` and `<game>/Interface/AddOns/Pawn/`). The game folder is `--game-dir`,
else `NEXTUP_GAME_DIR`, else the folders above this script and the saved-variables files. Found: Ret uses Pawn's
Forever Ret scale. Not found: Ret falls back to `tools/ah-upgrades-weights/zygor-ret.json`. Either way a
`Note: Ret scale: ...` line says which. Runs with no gear inputs at all get no gear numbers, as before.

Windows and empty saves (fix 5, 2026-12-09): the temp items-caches that `--owned-cache` and the AI Quest Helper gear text
build are plain file copies, never symlinks (Windows refuses symlinks without a privilege). An empty GearSnap or AI
Quest Helper save (no worn or set item; nothing worn, no bags, money 0 and XP 0), which the game writes before the
character is loaded, is not advised from: next-up uses the last non-empty save instead (`--fallback-gearsnap` and
`--fallback-aiqh`, else the game's own `<file>.bak`) and says so with the age of the save used, or, with none, exits 2
with the reason. A ForeverDB row that has healing (41) or spell damage (42) numbers takes its spell stats from them, so a
healing-only bonus is no longer counted as spell power; real spell power (45) and a cached Wowhead tooltip are unchanged.

In-game window (fix 5): `python3 scripts/next-up-handoff.py write --addon-dir <...>/NextUp --note reload -- <the next-up
arguments>` runs the ranker once and writes the ranked rows (class, title, where, why, notice), the notes and the save time
into `NextUpData.lua` (schema 2); a refused run writes the reason and no rows. After `/reload` the addon shows them in a
text window (`/nextup` shows or hides it, Escape closes it). Still manual: no scheduled task, watcher or background job.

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
