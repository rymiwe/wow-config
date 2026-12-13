# NextUp: what to do next after a /reload

Advice only. Nothing here clicks, casts, targets, accepts or completes a quest, moves an item, or touches the
auction house. `scripts/test-next-up-deny.py` greps every NextUp file for those names and for network, process
and WTF-write use, and it runs in the pre-commit hook.

Built so far: stages 0 to 2 (the hand-off probe, the parsers, the ranker), the in-game window, the addon's own character
snapshot (see "The snapshot" below), and an optional watcher (see "Auto-regenerate" below).

## The snapshot (2026-12-13)

The NextUp addon records the character itself into `NextUpDB.snapshot`, in its own saved file
`WTF/Account/<ACCOUNT>/SavedVariables/NextUp.lua`. Everything below reads that file with `--nextup-sv`. AI Quest Helper's save
is no longer read; Zygor and Questie do the questing, so NextUp no longer suggests quest turn-ins or the next zone.

- What it holds: `time`, `player` (name, realm, level, class, race, zone, subzone, money, xp, xpMax), `bags` (one entry per
  item id with the stack total; worn items are in it too, marked `equipped`), `gear` (worn slot, id, name, stats text such as
  `+14 Intellect`, durability) and `quests` (id, title, level, zone, objectives with `done`). The bank is not read.
- When: at once on `PLAYER_ENTERING_WORLD`, and 1.5 s after the last of a burst of `BAG_UPDATE_DELAYED`, `PLAYER_LEVEL_UP`,
  `PLAYER_MONEY`, `PLAYER_EQUIPMENT_CHANGED`, `QUEST_LOG_UPDATE` or `ZONE_CHANGED_NEW_AREA`. It never listens to
  `PLAYER_LOGOUT`, and it stops capturing on `PLAYER_LEAVING_WORLD`, because by then the character data is unloaded.
- Never empty over good: a read with no name (or "Unknown"), level 0, or nothing in the bags and nothing worn writes nothing,
  so the last good snapshot stays. For the same character, an empty bag read keeps the old bags, nothing worn keeps the old
  gear, and an empty quest log keeps the old quests until the game has sent `QUEST_LOG_UPDATE`.
- Advice only: it reads the game's state and stores it. It calls no game action.
- The game writes the file on `/reload` and logout. A new file in the addon needs a full game restart, not `/reload`.
- Tests: `scripts/test-next-up-snapshot.py` runs the capture in plain `lua` against a mocked game
  (`scripts/fixtures/next-up/snapshot/harness.lua`), then ranks from the file it saved.

## Stage 2: the ranker

```
tools/next-up --gearsnap GearSnap.lua --nextup-sv NextUp.lua --zygor-sv ZygorGuidesViewerForever.lua \
    --zygor-guides ZygorLevelingHordeCLASSIC.lua --fdj ForeverDungeonJournal.lua --character NAME \
    [--pawn-lua "E:/Program Files/World of Warcraft/_forever_/Interface/AddOns/Pawn/ClassicHawsJon.lua" \
     --prices AppData.lua --items-cache DIR --item-csv Item.csv] \
    [--now UNIX] [--top 5] --out text|json
```

It reads saved files and prints the top rows in fixed class order (P0 fix now, P3 shop, P4 dungeon, P5 bags), then
what it left out and what it did not evaluate. The rank numbers run 1, 2, 3 with no gap; the class labels keep their
old numbers, so P1 (quest turn-ins) and P2 (next zone), dropped on 2026-12-13, leave no row and no gap. Every constant
(value weights, the solo set, the budget reserve) is in `tools/next-up-data/constants.json`; they are guesses until the
output has been compared with what you actually do. `--nextup-sv` is required: it is the character snapshot and the log
of rows the window marked done.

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
python3 tools/owned-tooltip-cache --gearsnap GearSnap.lua --nextup-sv NextUp.lua --character NAME \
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

Windows and empty saves (fix 5, 2026-12-09): the temp items-caches that `--owned-cache` and the worn-gear stats
build are plain file copies, never symlinks (Windows refuses symlinks without a privilege). An empty GearSnap save (no
worn or set item), which the game writes before the character is loaded, or a NextUp.lua with no snapshot yet, is not
advised from: next-up uses the last non-empty save instead (`--fallback-gearsnap` and `--fallback-nextup-sv`, else the
game's own `<file>.bak`) and says so with the age of the save used, or, with none, exits 2 with the reason. The addon
itself never replaces a good snapshot with an empty one. A ForeverDB row that has healing (41) or spell damage (42) numbers takes its spell stats from them, so a
healing-only bonus is no longer counted as spell power; real spell power (45) and a cached Wowhead tooltip are unchanged.

Ranking changes (fix 6, 2026-12-09; its zone rows were dropped with P2 on 2026-12-13):
- Auction picks per spec. Two rows: `Ret auction picks` (the Pawn scale, as in fix 4) and `Holy auction picks` (the Holy
  weights in `tools/ah-upgrades-weights/zygor-holy.json`, `--holy-weights` to change them, the `Holy` saved set via the
  `holy_set` constant). Each is scored against the best item you own for that spec in that slot (worn, bags, that spec's
  saved set), shows each pick's price and gain over that baseline, and its own total. An item in both lists is named in
  the second list as also in the first and counted once in the combined spend. Both lists draw on the same gold budget.
- Dungeons. All dungeons in your level range (from the Forever data) are compared on the quests you have for them, and the
  gear their drops give for either spec (the larger of Ret and Holy). One incomplete quest alone is not a reason to pick
  a dungeon. A dungeon gets its own `Run <name>` row only when its value is at least `dungeon.clear_min_value` and its
  score is at least `dungeon.clear_ratio` times the runner-up's; otherwise one row `Dungeons in range: A, B, C` has a
  one-line note each (up to `dungeon.list_max`; a quest more than `dungeon_quest_max_levels_above`, 3, levels above you does not count for its dungeon), and with no quest or upgrade anywhere there is no dungeon row. Without
  gear inputs there is nothing to compare, so no dungeon row. Not known: dungeon quests you could still pick up (the
  Forever data does not link quests to dungeons); `not_evaluated` says so.

Auction upgrade floor (2026-12-12): an auction pick gets a line only when it is a real upgrade. Its gain must be at least
`ah_min_gain` (5.0) Pawn points and, over a worn item that scores above zero, at least `ah_min_gain_pct` (0.10, so 10%) of
that item's score. An empty or zero-score slot has only the `ah_min_gain` floor. The floor applies before the one-pick-per-slot
rule, so a weak pick does not block a real one in the same slot. `ah_top_picks` (3) is now a cap, not a target: a list shows
only the picks that clear the floor, and a spec with none gets no auction row. The old `Caveat: small gains` is gone, since
small gains no longer reach the list. Both numbers live in `tools/next-up-data/constants.json`; `tools/ah-upgrades` passes
each pick's baseline score (`baseline`) through for the percent check.

Dungeon level rule (fix 7, 2026-12-09): no lower level bound, so a low dungeon (for example Scarlet Monastery) is a candidate
on its upgrades alone. The upper bound depends on the spec: Holy (healer) allows dungeons whose minimum level is up to your
level + 4, Ret up to +1 (`dungeon_upper` in the constants). Only drops with required level <= your level + 1 are counted; a
dungeon whose upgrades all need a higher level gets no gear credit. The why line keeps the Holy/Ret split and says which role
the dungeon is suggested for: "heal it" (Holy) or "run it as Ret". The required level comes from the tooltip cache
(`Requires Level`); an item with no known required level counts as equippable.

Required-level folder (fix 7b, 2026-12-10): the drop rule always runs. next-up reads the tooltip files from `--req-cache DIR`,
else the `NEXTUP_REQ_CACHE` environment variable, else `~/.cache/next-up/req-tooltips` (your profile folder on Windows; outside the
repository, nothing is committed). Fill it by hand with `python3 tools/owned-tooltip-cache --dungeon-loot` (one public GET per
missing boss loot item; `--dry-run` lists them first). With no tooltip files there, the rule is skipped and a `Note:` line says
so; a folder that lacks some drops gets a `Note:` with the count. A drop with no required level counts as equippable.

In-game window (fix 5): `python3 scripts/next-up-handoff.py write --addon-dir <...>/NextUp --note reload -- <the next-up
arguments>` runs the ranker once and writes the ranked rows (class, title, where, why, notice), the notes and the save time
into `NextUpData.lua` (schema 2 in fix 5, schema 3 since fix 8); a refused run writes the reason and no rows. After `/reload` the addon shows them in a
text window (`/nextup` shows or hides it, Escape closes it). By hand it is still manual; the optional watcher below does it after every good save.

One-click rows that hide when done (fix 8, 2026-12-10): the handoff now writes schema 3, where each row also carries `key`, `act`
(what a click does), `done` (when the row is finished), `lines` (one clickable line per auction pick) and `extra`. Each row with an
action shows a small hint saying what one plain left-click does; any other button or a held Shift, Ctrl or Alt does nothing.
- Auction pick: with the auction house open, fills the search box and starts the search by item name (Auctionator's search if it is
  installed, else the Blizzard search bar, else the old browse box); with it closed, prints "open the auction house first". It
  never bids, buys out or posts; `scripts/test-next-up-deny.py` bans every such name.
- Dungeon rows: track the quest; a dungeon with no quest in the log opens the map at its entrance.
- A row hides without a reload when its item is in your bags or worn, or its quest is turned in or gone from the log. Game events only hide rows and write `NextUpDB.done` (the addon's own SavedVariables, `NextUp.lua` under
  `WTF/Account/<ACCOUNT>/SavedVariables/`); they never act. Nothing runs on a timer. A logged entry hides a row only if it was
  logged after the save the advice is based on, so older entries do not hide new advice.
- Next run: `next-up --nextup-sv <path to that NextUp.lua>` reads the log and leaves out what is already done. The same file holds
  the snapshot, so it is required.
- Needs a full game restart, not `/reload`: the addon gained a file (`NextUpCore.lua`) and a SavedVariable (`NextUpDB`).

Bag cleanup (fix 9, 2026-12-12): one more row class, **P5 bags**, last in order. It names what in your bags can go to a vendor,
the auction house, the bank or a turn-in, from the NextUp snapshot's bags and quest log, the GearSnap sets, completed quests and
worn gear, the TSM prices, and the guide text (read in memory only). No network, nothing written. The row keeps its place in the top
list when --top cuts the others. It shows only when it frees at least `bags.min_slots` (3) slots or `bags.min_ah_c` (1g) of auction
items; otherwise there is no row. Example row (the window shows one line per bucket; advice only, nothing is sold or moved):

    5  [P5] Free about 16 bag slots (2g 89s 9c more if you auction)
      - Vendor or toss (4 slots, 34s 65c from vendors): Silk Cloth x20 (30s, vendor beats AH), Mana Potion x2 (2s 40c, outdated mana potion), ...
      - Sell on the auction house (3 slots, about 2g 89s 9c): Blue Pearl x9 (14s 98c each), Moonberry Juice x19 (4s 88c each), Frost Oil (61s 55c)
      - Bank for later (6 slots): Amulet of Spirits (Maraudon quest: The Pariah's Instructions), ...
      - Turn in at the library (3 slots): A Web of Lies: Debunking Myths and Legends, Demons and You, Geomancy: The Stone-Cold Truth

Rules (every number is in `bags` in the constants; a constants file without that section turns the row off). An item is named only when a
rule says what to do with it; everything else stays, including an item with no tooltip file (counted in a `Note:`).
- Never named: anything worn, anything in any GearSnap saved set (Holy, Retribution, any name), the Hearthstone, a class reagent
  (`class_reagents`), an item an active quest uses (a guide link, or an objective with its name), current-tier food, drink and
  potions, and gear that is in no set (the gear rows judge that).
- Vendor or toss: a Quest Item whose every guide-linked quest is done and none is active; grey items; a potion
  `potion_outdated_levels` below you when a better one of its kind is in the bags; a trade good whose vendor price is at least its TSM
  minimum buyout.
- Sell on the AH: a tradeable item (not bound, not a quest item, not gear) worth `ah_min_total_c` or more as a stack whose TSM price beats
  the vendor price by `ah_ratio`; a lone listing more than `ah_outlier_ratio` times the recent market value is priced at the market value;
  food, drink and potions only beyond `keep_consumable_count`.
- Bank or turn in: a quest item whose every active quest is for a dungeon you are not at (or at the entrance of); a spare bag (needs 4
  known equipped bags); library books.
- Needs: Wowhead Forever tooltip files for the bag items (sell price, Quest Item, Max Stack, required level). They are read from
  `--bag-cache`, else `NEXTUP_BAG_CACHE`, else `~/.cache/next-up/bag-tooltips`, then --owned-cache, --items-cache and the required-level
  folder. Fill the first by hand (one public GET per missing item; the NextUp code itself opens no connection):

      python3 tools/owned-tooltip-cache --bag-items --nextup-sv NextUp.lua [--items-cache DIR] [--dry-run]

  The item-to-quest links come from `--zygor-guides` ("collect/use/get/bank Name##id" lines); without it nothing is called a completed-quest
  leftover or a dungeon quest item. Not known: a quest item the guide does not link (for example a one-off quest item) stays in the
  bags, and the window cannot tell when a line is done (it changes on the next run).

Gear baseline (fix 1, 2026-12-09): gear gains (auction picks, dungeon and quest gains) are scored against the best
item the target spec (`solo_set`, Retribution) can use in that slot, taken from the worn items, the bags and that
spec's saved equipment set (`tools/next_up_baseline.py`). GearSnap stores saved sets as plain item ids, so a
random-suffix item loses its suffix there; the NextUp snapshot's bag list keeps the full name, and when that name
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

## Auto-regenerate (watcher)

`scripts/next-up-watch.py` polls `GearSnap.lua` and `NextUp.lua` in the account's SavedVariables and regenerates
`NextUpData.lua` through the same hand-off code, so the list is fresh after a `/reload` (the game writes the files on
`/reload` and logout; the addon reads the new data file on the next `/reload`).

- Debounce: waits until neither file has changed for 5 s (`--settle`), because the game writes them one after another.
- Cooldown: at most one run per 600 s (`--cooldown`, 10 minutes). A save inside the cooldown is not dropped: it runs once, with the
  newest save, when the cooldown ends. A string of rapid `/reload`s makes one run, not many.
- Empty saves are skipped: a GearSnap logout save is written after the character is unloaded, so it reads empty, and a NextUp.lua
  with no snapshot means the addon has not captured one yet. Neither starts a cooldown, and the old data file stays.
- Atomic: the file is written to a temp file in the same folder, fsynced, then `os.replace`d. A refused run (no usable save) keeps the old file.
- Reads only the saved files and the offline caches under `--cache-dir` (default `~/.cache/next-up`: `req-tooltips`, `items-cache`,
  `owned-cache`, `Item.csv`; a missing one is left out and the ranker says so in a `Note:`). Nothing is fetched; nothing under WTF is written.
- Log: `<cache-dir>/watch.log` (rotates at 256 KB).
- Options after `--` go to `tools/next-up` last, for example `-- --character Wesso`.

```
python scripts/next-up-watch.py --once --dry-run     what would it write now (writes nothing)
python scripts/next-up-watch.py --once               regenerate now, ignoring settle and cooldown
python scripts/next-up-watch.py                      run until stopped
.\scripts\install-next-up-watch-task.ps1 [-Account NAME]  Windows: hidden scheduled task at logon (-Uninstall removes it; -Account when WTF/Account has more than one folder)
```

Tests: `scripts/test-next-up-watch.py` (fake clock: debounce, cooldown, empty skip, retry; real files: empty check, paths, atomic write).
