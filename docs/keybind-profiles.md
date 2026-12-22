# Keybind profiles

These are Ryan's paladin keyboards for WoW: Forever, one profile per level step, from level 1 to 60. Each step adds the spells you learn at that level and moves a few keys around. Apply the step that matches your level in the game with KeyKit (below).

The level 50 step is the full level-60 layout:

- **Number keys:** 1 Seal of the Crusader, 2 Judgement, 3 Seal of Righteousness, 4 Hammer of Wrath, 5 Holy Strike, 6 Attack
- **Letter keys:** Q Consecration, E Exorcism, R Holy Wrath, T Blessing of Protection, Z Hammer of Justice, X Purify, C Lay on Hands, V Flash of Light
- **Shift:** F Holy Light, T Divine Protection, E Cleanse, G Divine Shield, 4 Divine Intervention
- **Alt, auras:** Q Devotion, E Retribution, R Concentration, F Shadow Resistance, T Frost Resistance, G Fire Resistance
- **Alt, blessings and other:** Z Might, C Wisdom, V Kings, X Righteous Fury, H Hearthstone

Seal of Justice and Seal of Fury get pushed off the keys as you level; by level 36 neither has a key.

Colors on the KeyKit keyboard:

| Color | Meaning |
|-------|---------|
| Gold | Rotation (the buttons you press most in a fight) |
| Coral | Crowd control and interrupts |
| Blue | Defensives |
| Green | Heals and dispels |
| Purple | Buffs (seals, blessings, auras) |
| Slate | Movement |
| Teal | Utility (bags, Hearthstone) |

## Why there is no PullCall map here

PullCall publishes first-login key layouts, including Forever paladin pages we looked at while researching:

- [Forever Paladin, level 10](https://pullcall.com/forever/key-bindings/paladin/10)
- [Forever Paladin, level 60 Retribution](https://pullcall.com/forever/key-bindings/paladin/60/retribution)

We did **not** copy those maps into this repo.

PullCall's [Terms of Service](https://pullcall.com/legal/terms) (version 1.1, effective 29 October 2026) say the Service — including the website — belongs to PullCall, and the terms give you only a personal, non-transferable right to use it: “They do not give you any other rights in the Service.” The [Acceptable Use Policy](https://pullcall.com/legal/aup) also says not to scrape the Service. [robots.txt](https://pullcall.com/robots.txt) allows crawlers to fetch `/forever/` and `/classic/`, but that is not a license to republish the layouts.

If you want to compare, open the PullCall pages above in a browser.

## What's in a profile

Each layout is a JSON file in `profiles/keybinds/`. Ryan's keys for every class and spec are generated into `profiles/keybinds/forever/` from `profiles/source/forever-keymaps.yaml` (see below). The shape is small on purpose:

```json
{
  "id": "forever-paladin-retribution-10",
  "class": "paladin",
  "level": 10,
  "spec": null,
  "source": { "name": "wow-config", "url": "https://github.com/rymiwe/wow-config", "credit": "Ryan Weiss" },
  "binds": [
    { "key": "1", "mod": null, "action": "Seal of the Crusader", "role": "buff" },
    { "key": "F", "mod": "shift", "action": "Holy Light", "role": "heal" },
    { "key": "H", "mod": "alt", "action": "Hearthstone", "role": "utility", "item": "Hearthstone" }
  ]
}
```

- `id`, `class`, `level`, `spec`, and `source` (with `url` and `credit`) describe the profile
- Each bind is `{ key, mod, action, role }`
- `action` is a spell name or a binding name (`Autorun`, `Strafe Left`, `Bags`)
- `mod` is `null`, `"shift"`, `"alt"`, or `"ctrl"`
- `role` is one of: `rotation`, `cc`, `defensive`, `heal`, `buff`, `movement`, `utility`
- Optional extras: `badge` (a small tag like `TBC`) and `notes` at the profile level
- For KeyKit: `summary` (one line for the list), `levels` (a band like `"1-60"`), a per-bind `command` (a WoW binding name such as `ACTIONBUTTON1`) when the action is not a spell, and a per-bind `item` (an item name such as `Hearthstone`) for items

To redraw the pictures after you edit a profile (Pillow required):

```bash
python3 scripts/render-keybinds.py --all
python3 scripts/render-keybinds.py profiles/keybinds/forever/forever-paladin-retribution-50.json -o /tmp/preview.png
```

## Applying a profile in the game: KeyKit

KeyKit is a small addon for **WoW: Forever** (its TOC also lists Classic Era and Anniversary, but the installers only copy it into Forever). It shows every profile in this folder on a keyboard, and sets the keys only when you press **Apply**.

**In the game:**

1. Install or update with `install-forever.bat` (Windows) or `install.sh --flavor _forever_` (Mac, Linux, Steam Deck). With WoW running, type `/reload` afterward, or restart WoW.
2. Type `/keykit`. A window opens with your class's profiles on the left, grouped by spec (Holy, Protection, Retribution, and so on). The step for your level is green and says **< your level**. Tick **Show all classes** to see every class.
3. Click a profile. The keyboard on the right shows what each key does. Use **Plain keys / Shift / Alt / Ctrl** to see each layer, including the mouse buttons. Keys marked *(look only)* are shown for reference and never set (OPie rings, cursor dispels).
4. **Clear these bars first** is ticked unless you untick it. Apply then empties every button on each bar the profile uses before it places the profile, so old spells don't linger. Bars the profile doesn't use are left alone. KeyKit remembers the tick.
   **Fill empty keys with placeholders**, just below, is off on a new account (KeyKit 1.20); otherwise KeyKit keeps whatever you last ticked. (1.20 also switched it off once on accounts that still had the old default; 1.21 no longer does.) With it ticked, after Apply, every button on those bars that a key fires but the profile leaves empty gets a blank-looking macro named `KK_pad`, so the bars show which buttons your keys use. A spell the character has not learned yet leaves a placeholder on its key. KeyKit treats `KK_pad` as empty: Clear removes it and Apply places over it. It is one account-wide macro; if the account's macro slots are full, the status line says so and Apply carries on without placeholders. With it unticked, Apply takes every `KK_pad` off every KeyKit bar, so one Apply clears an earlier Apply's placeholders. Empty buttons are hidden on every bar KeyKit sets up (Shift, Plain, Alt and Ctrl blocks and the utility row). A hidden button keeps its place, so a key's icon stays where that key is on the keyboard.
5. Leave **Only this character** unticked to save for every character on the account. Tick it to save for this character only. It starts ticked on Hunter, Mage, Paladin, Priest, Shaman and Warlock, and on any character already saving its own bindings. Those six classes put Shift and Ctrl keys on bars the other classes don't have, so `install.sh` or an Apply on a Druid, Rogue or Warrior would reset them in the account bindings.
6. Press **Apply**. First it rebinds the keys on each bar the profile uses to the wow-config layout (so Q fires its template button, not whatever the account has now). It also unbinds other keys that still fire those bars, such as mouse buttons 3 to 5, unless the profile binds them. The status line says "Rebound N keys to the keyboard layout", and Undo restores the old keys. Then each spell, item, or macro goes onto the action bar button its key fires, so the bar shows what the key does. A key that fires no bar button is bound straight to the spell instead. The chat window lists any spell the character has not learned yet; those keys are skipped.
   Each key has its own bar button. Hunter, Mage, Paladin, Priest, Shaman and Warlock (no forms or stances) get full copies of the plain layer for Shift and Ctrl, so every Shift and Ctrl combo of the 17 keys (` 1 2 3 4 5 / Q E R T / F G Z X C V B) has a button:

   | Keys | ElvUI bars | Pages |
   |---|---|---|
   | Plain | the two centre bars | 1, 3 |
   | Alt | the two bars on the right | 4, 5 |
   | Shift | bars 2 and 8, laid out like plain bars 1 and 3 | 2, 8 |
   | Ctrl | bars 9 and 10, laid out like plain bars 1 and 3 | 9, 10 |

   Druid, Rogue and Warrior use pages 7 to 10 for forms and stances, so they keep a compact Shift bar:

   | Keys | ElvUI bar | Page |
   |---|---|---|
   | Shift | bar 2, 12 buttons laid out like the plain keys (1 2 4 5 / Q E R T / F G Z X) | 2 |
   | Ctrl | no bar, bound straight to the spell | none |

   Their other Shift keys (Shift-`, Shift-3, Shift-C, Shift-V) still fire the plain key's button, and Shift-B opens the bags. On the six formless classes Shift-B fires its own button on bar 8 instead.

   KeyKit turns on bar 2 (and bars 8, 9 and 10 for the formless classes, off for the rest) in ElvUI when you log in and when you press Apply, out of combat. A formless class's blocks copy the plain bars' look (6 buttons per row, 36 px, 3 px apart, 83 px between the two bars): the blocks sit side by side in one centered row, Shift, Plain, Alt, then Ctrl when the class shows it. Without Ctrl (Paladin, Shaman, and any formless class whose applied profile has no Ctrl binds) the three blocks sit at Shift -255, Plain 0, Alt 255, with 24 px horizontal gutters between blocks (vertical gutters stay 12 px), and the aura/stance bar sits to the right of Alt at 510. With Ctrl the four blocks are centered the same way as in 1.21 (-351, -117, 117, 351) and the stance bar sits over Ctrl. Nothing sits over the unit frames. KeyKit sets each bar's position once per layout (KeyKit 1.26 places the three-block row and stance once more, wherever they were), so drag the bars where you like (`/moveui`) and KeyKit leaves them. Switching to a class with forms turns bars 8 to 10 off and moves bar 2 to its compact spot once. Press Apply on that character to drop the old Shift and Ctrl bindings. Undo restores keys and bar buttons, not whether a bar is on.

   **UI scale follows the screen, and the Cooldown Manager sits above the bars (KeyKit 1.31).** On login (and when the display size or UI scale changes) KeyKit sets ElvUI's UI scale from the physical screen height: 0.4 on a 4K-class screen (height 2000 or more, the office Ark), 0.71 on a 1080p-class screen (height 1000 up to 1300, 768/1080), otherwise 768/height clamped to 0.4–1.0 and rounded to two decimals. It uses ElvUI's own scale call and turns ElvUI autoScale off so the two do not fight, never in combat. `/kk scale off` (or `on`) is the switch; it is on by default. When the scale changes, chat prints one line such as `KeyKit: 1080p screen, UI scale 0.71`. The Blizzard Cooldown Manager Essential viewer (and Utility, if present) is centred just above the highest of the ElvUI player and target frames, their castbars, and the Player Bar / classbar, with the same 24 px gutter as the blocks (if those frames cannot be read, it falls back to the top bar row). The buff-bar viewer sits just to the right of the Target frame so it is clear of the Focus frame and Focus castbar. The player frame, other ElvUI movers, and the bar coordinates are left alone. Placement is re-applied after a scale change and when Edit Mode closes.

**Optional Optimal profiles for Druid, Mage and Warlock (KeyKit 1.33).** `/kk` lists five new opt-in profiles: Druid Feral / Balance / Restoration Optimal, Mage Arcane Optimal, and Warlock Affliction Optimal. Nothing changes until you Apply one. A Druid on one of those profiles pages bar 1 by form (`[bonusbar:1,stealth] 8; [bonusbar:1] 7; [bonusbar:3] 9;`, prowl first), fills pages 7/8/9 from the YAML (the prowl page copies cat until Ravage at 32 and Pounce at 36), and moves the 6-button utility half from ElvUI bar 7 (the cat page) to bar 14. Form-class Shift-`, Shift-3, Shift-C, Shift-V and Shift-B bind straight to the spell. Z is a per-character smart-mount macro (`KK_ZDRUID` / `KK_ZMAGE` / `KK_ZLOCK`); Mage Shift-` is mouseover Polymorph, Warlock Shift-` is mouseover Fear, and Warlock \` is Spell Lock (Felhunter). `/kk zsafe on` switches those bodies to a conditional-free fallback; `/kk mount <name>` sets the mount if KeyKit cannot find one. Existing profiles, Paladin, and Wesso are unchanged.

**Druid Optimal Ctrl-Space forms ring and unlearned reserved keys (KeyKit 1.34).** Applying Feral, Balance, or Restoration Optimal creates or refreshes a custom OPie ring named KeyKit Druid Forms, bound to Ctrl-Space for that character only, holding the forms you know in this order: Bear or Dire Bear, Cat, Travel, Aquatic, then Moonkin. Pressing the current form leaves it (one press, one cast). Undo, or applying a profile that is not one of those three, removes the ring and its hotkey. Paladin Ctrl-Space rings, Wesso, and older Druid profiles are unchanged; Shift-Z / Shift-C / Shift-V / Shift-B stay on the profile. A key an Optimal profile reserves for a spell you have not learned yet is cleared (character bindings) instead of falling through to the old bar bind, and is bound to the spell when you learn it (out of combat; SPELLS_CHANGED is throttled).

**Placeholders on Druid Optimal form pages (KeyKit 1.35).** With "Fill empty keys with placeholders" ticked, the cat, prowl, and bear pages (slots 73–84, 85–96, 97–108) get the same KK_pad key-label placeholders as the other bars. Empty slots only: a real form spell is never overwritten. Learning the spell replaces the pad; Undo lifts them. Other classes and older Druid profiles are unchanged.

**Cooldown Manager placement that sticks (KeyKit 1.36).** KeyKit re-applies the Essential / Utility / BuffIcon / BuffBar anchors whenever Blizzard's Edit Mode does (ApplySystemAnchor hook, spec change, late load of Blizzard_CooldownViewer, retries at +0/+2/+5 s). BuffIcon always sits on Utility (or Essential). The Druid cat combo-point bar is counted even if its mover is hidden. `/kk cdm` prints each frame's anchor. ElvUI bars, movers, and unit frames are not moved. Skips while Edit Mode is open; does nothing in combat.

**Druid Optimal poison keys (KeyKit 1.37).** Feral, Balance and Restoration Optimal put Cure Poison on Mouse 5 and Shift E from level 14, as a friend-mouseover macro (`[@mouseover,help,nodead][@player]`), the same targeting as Paladin Mouse 5 Purify. At 26 both keys upgrade to Abolish Poison. Shift E is a temporary keyboard backup for stations without a side button. Unlearned spells are queued and bind when learned, as in 1.34. Next release: Mouse 4 / Ctrl-Space rings and Mouse 5 for Mage and Warlock, Alt-C / Alt-J rings, the Warlock Ctrl pet layer and Ctrl-G demons ring, and Alt-R "oh no" items.

**Paladin Mouse 5 Purify (KeyKit 1.38).** Mouse 5 uses the Purify mouseover macro unless this character knows Cleanse (spell 4987). A later profile row that lists Cleanse no longer switches Mouse 5 to the Cleanse macro. Apply recreates `KK_M5Purify` and `KK_M5Cleanse` if either macro is missing, and prints in chat if binding Mouse 5 or saving bindings fails.

**Auto-apply (KeyKit 1.42).** KeyKit can put on the right profile by itself. It reads the active talent group's points: the tab with the most points picks the family ("Holy" picks Holy Optimal when that family exists, else plain Holy; a spec without an Optimal family gets its plain profile), and your level picks the row. It checks on login (3 s after the first loading screen), on a zone change or reload, 2 s after a talent swap or respec settles, 0.5 s after a level-up or learning a spell, and once combat ends if the check came during a fight. It never runs in combat or while you are dragging something. When the keys or bar buttons change it prints one line, such as `KeyKit: Ret Optimal 46 applied.`; when they do not, it prints nothing. It does nothing with no talent points, a tie for most points, or a tab that names no family, unless an Apply picked the family (below). It is per character: on by default for a character whose applied profile is an Optimal one, off otherwise. Tick "Auto-apply spec and level" in `/kk`, or type `/kk auto on` or `/kk auto off`. `/kk auto` shows the state and the row it would apply. Pressing Apply on a different family than the talents pick (plain Holy, or one of your own profiles) makes that family stick for this talent group; auto-apply then only moves its level row. Applying the family the talents pick drops that choice again, and `/kk auto reset` drops all of them. Undo after an auto-apply puts the old keys back and keeps them until the target changes (another talent group, level row or family), or until you press Apply or turn auto-apply on again. A hand-placed mount, Mouse 5 (Cleanse once you know it) and the Druid form pages work the same as with Apply. Auto-apply only sets your own keybinds and bar buttons; it never casts or targets.

**Protection Optimal paladin (KeyKit 1.43).** A Protection Optimal family joins Holy and Retribution Optimal: the same shared keys, plus 2 Holy Shield (from 42), Shift-Q Swift Judgement (from 37) and Shift-R Templar's Bulwark (from 34), with 1 Hammer of the Righteous from 40 as on Holy Optimal. Seal of Fury, the tank taunt seal, stays on the Mouse 4 seal ring. Auto-apply now picks Protection Optimal for a Protection tab. Apply skips a talent the character has not learned, so the key stays empty until then.

**Optimal profiles for every class and spec (KeyKit 1.45).** Nineteen new opt-in families: Warrior Arms, Fury and Protection; Priest Discipline, Holy and Shadow; Mage Fire and Frost; Warlock Demonology and Destruction; Hunter Beast Mastery, Marksmanship and Survival; Rogue Assassination, Combat and Subtlety; Shaman Elemental, Enhancement and Restoration. With the eight from earlier releases, every class and spec now has an Optimal family, and auto-apply picks it for that talent tab. Nothing changes on a character until you Apply one (or turn auto-apply on). The layouts share one grammar. Main spammers sit on Q (ring finger) and E/R/F/T/G (index finger); Shift is the bigger or slower sibling of the same key (Flash Heal F, Greater Heal Shift-F; Fireball Q, Pyroblast Shift-Q; Thunder Clap T, Demoralizing Shout Shift-T); Alt holds long cooldowns, buffs and Hearthstone. \` is the quick interrupt (Pummel or Shield Bash, Kick, Counterspell, Earth Shock, Spell Lock), Shift-\` the bigger crowd control (Intimidating Shout, Psychic Scream, Sap, Polymorph or Fear on mouseover, Freezing Trap), and Alt-\` the riskier one (Shackle Undead, Blind, Howl of Terror). Z is a per-character mount macro from level 40 (`KK_ZWAR`, `KK_ZPRIEST`, `KK_ZHUNTER`, `KK_ZROGUE`, `KK_ZSHAMAN`, plus the existing `KK_ZMAGE` and `KK_ZLOCK`; a Warlock gets Summon Dreadsteed or Felsteed first). Shift-Z is the travel sibling: Ghost Wolf, Aspect of the Cheetah, Sprint. Mouse 5 is the mouseover dispel where the class has one: Dispel Magic (Priest), Remove Lesser Curse (Fire and Frost Mage) and Cure Poison (Shaman), cast on a friendly mouseover or yourself. Priest C is Cure Disease, then Abolish Disease at 32, and Shaman C and X are Cure Disease and Purge, all on mouseover. Every spell and learn level comes from the standard Forever profiles of that class (or from Arcane and Affliction Optimal for the mage and warlock extras). Talent actives that no profile lists yet, such as Mortal Strike or Bloodthirst, are left off; Apply skips any spell the character does not know. Warrior and Rogue Shift-\` (and Warrior Shift-C and Shift-V) bind straight to the spell, as Druid's do, because those keys share the plain key's bar button.

**Paladin Z mount (KeyKit 1.46).** Retribution and Protection Optimal put Mount on plain Z from level 40, like the other Optimal families. Z is a per-character macro, `KK_ZPAL`, that casts Summon Charger, else Summon Warhorse, else the first mount in your Mount Journal; `/kk mount <name>` overrides it and `/kk zsafe on` gives the conditional-free body. Each Dual Spec talent group has its own bars, so applying Protection Optimal on the second group fills its Z too. Holy Optimal is unchanged. "Clear these bars first" now also keeps a class mount you dragged from the Spellbook (Summon Warhorse, Summon Charger, Summon Felsteed, Summon Dreadsteed), not only Mount Journal mounts.


   **Racials go on Alt-4 and Alt-5.** No class's profile uses those two keys, so on Apply KeyKit adds your race's active racials there, combat racial first (War Stomp, Stoneform, Blood Fury and the like on Alt-4). It finds them by name in your spellbook, so each character gets its own race's. A Horde Skyborne gets Skysight on Alt-4 and Walk on Air on Alt-5. The keyboard preview shows them too.

   **Bar 1 stays on page 1 in every form.** ElvUI normally swaps bar 1 to another page in bear form, cat form, stealth, a warrior stance or shadowform, which hid the profile's spells (bear form showed the game's own bear page instead). KeyKit turns that swap off for your class at login and on Apply, so a key casts the same spell in every form. The stance bar sits centered above the Plain and Alt blocks on Druid, Rogue and Warrior, clear of the Alt bar. Bar positions are shared by every character on the account. When a character logs in and finds bar 2 or the stance bar sitting exactly where the other kind of class keeps it (for example bar 2 at the bottom left after a Druid played), KeyKit moves it back to this character's spot, out of combat. A bar you dragged anywhere else stays put. The pet bar shows only while a pet is out.

   Mouse keys and Alt-H (Hearthstone) don't get a bar button. KeyKit binds them straight to the spell or item, so they work but don't show on a bar. If a later level leaves one of those keys empty, Apply sets it back to its wow-config binding.
7. Changed your mind? Press **Undo**. It puts back the keys and every bar button the last Apply changed, cleared, or filled with a placeholder, even after a `/reload`.
8. When you level up, open `/keykit` again and apply the green step, or let auto-apply do it (KeyKit 1.42, above). Each step includes everything from the steps before it.

KeyKit will not apply, clear bars, or undo in combat; it tells you to wait until the fight is over.

Default profiles still leave talent spells off the keys; put them on an empty key yourself if you want them. The opt-in Holy Optimal paladin profile puts Holy Shock, Divine Favor, Light's Vigil, and Hammer of the Righteous on keys, and Apply skips any spell the character does not know. Oath of Light is on the Paladin unit-menu ring (Mouse 4 or Ctrl-Space over a friend; the same self-cast fallback as a blessing) and is shown only when the spell is known; Shift-2 is empty. Holy Optimal is a separate `/kk` header next to Holy, Protection, and Retribution: Alt for Lay on Hands / Divine Intervention / Redemption, and no Ctrl binds. Since KeyKit 1.22 no seal is on a Holy Optimal key (G and Shift-Q are empty; every seal is on M4), Holy Light is on Shift-F, Divine Favor on Shift-R, and Hammer of Wrath on 4.

**"Main Hand 0.0" bar across the action bars?** That is WoW: Forever's own swing timer (the Blizzard_SwingTimer UI; ElvUI only restyles it). Its on/off setting is saved per account, not in `Config.wtf`, so the kit cannot ship it. Type `/console showSwingTimer 0` once to hide it.

**Apply did nothing, or the status line shows an error?** KeyKit now prints any error in the window and in chat. Send a screenshot of it.

**Import and export.** **Export** writes your current keys on this board as text. **Import...** takes the same text and adds it to the list as your own profile (saved on this computer only). **Delete** removes one of your own profiles. The format is one line each:

```
# KeyKit 1
name = My hunter
class = hunter
levels = 10-30
note = Pet attack on Q
url = https://example.com/where-i-found-it
1 = spell Arcane Shot
ALT-1 = spell Serpent Sting
W = cmd TOGGLEAUTORUN
BUTTON4 = macro PetAttack
F = click SomeButton:LeftButton
```

Keys use WoW's names: `ALT-`, `CTRL-`, `SHIFT-` prefixes, and `BUTTON3` to `BUTTON5` for the mouse. Only `name` and one key line are required.

**Changing Ryan's keys.** Edit `profiles/source/forever-keymaps.yaml` (each class and spec lists only what changes at each level; `null` clears a key; `at_60` is the full layout at 60), then regenerate:

```bash
python3 scripts/gen-keykit-profiles.py          # YAML -> profiles/keybinds/forever/*.json -> KeyKit/Profiles.lua
python3 scripts/gen-keykit-profiles.py --check  # fails if anything is out of date, or a spec's steps don't add up to its at_60
```

Never edit the generated files in `profiles/keybinds/forever/` by hand. **Adding a profile for everyone** else works the same way: add a JSON file to `profiles/keybinds/` and run the generator.

The YAML (`profiles/source/forever-keymaps.yaml`) is the source for Ryan's Forever keys. Never edit `Profiles.lua` by hand. Plain-English actions such as `Autorun`, `Strafe Left`, and `Bags` become WoW binding commands. Anything with a parenthesis, such as `Blessings (OPie)`, is look-only. Everything else is treated as a spell name.

**Look-only OPie mouse keys (injected at render time, not in the YAML):** Paladin profiles show `Mouse 4` = `Seals (OPie)` and `Mouse 5` = `Purify (mouseover)` (or `Cleanse (mouseover)` once that profile has Cleanse on a key). Since KeyKit 1.24, Mouse 4 over a friendly unit (world or unit frame, including yourself) opens the blessing unit menu; Mouse 4 over anything else (nothing, an enemy, a hard target of any kind) opens the seal ring — the same in and out of combat, with no `[harm]`/`[noharm]` show conditions and no combat branching. The seven seals (Righteousness, Command, Crusader, Fury, Justice, Light, Wisdom) are skipped by OPie when unknown, as before. Auras stay on Blizzard's stance/aura bar and are not in any KeyKit ring. Righteous Fury is a plain bar button on Holy Optimal (Alt-X, action bar 5 button 9 / slot 57, from the level it is learned, 10) and on Alt-X in the other Paladin specs. Since KeyKit 1.29, Paladin Mouse 5 is no longer a Blessings OPie ring (M4 over a friend still opens blessings). Judgement is on Q; quick action is an optional `/opie` setting that is off by default. Since KeyKit 1.28, Ctrl-Space opens the same Paladin context as Mouse 4 (seals, or blessings over a friend). The old combined `PaladinTargetRing` from 1.13 stays gone. Plain Space still jumps; Shift-Space and Alt-Space are untouched. `CTRL-SPACE` and `CTRL-BUTTON3` stay on the template/stale-clear protected keys so Apply never steals them. There is no Ctrl-M3 ring any more. Not shown on the keyboard preview. Every class shows `Shift Mouse 3` = `Junk drawer (OPie)`. Those labels are preview-only; KeyKit Apply never binds them. Middle mouse (`BUTTON3`) stays `TOGGLEPINGLISTENER` (pings) and is never cleared or rebound. `BUTTON4`, `BUTTON5`, and `SHIFT-BUTTON3` are protected on the template and stale-clear path, but a profile's own M4/M5 binds still apply.

Each profile also carries a generated `junk` list: every spell name in that class's YAML minus the spells on that profile's keys (skipping Attack, Hearthstone, pet commands, and look-only labels). Since KeyKit 1.22 the OPie junk drawer on `SHIFT-BUTTON3` is built in game instead: every spell the character knows (spellbook, plus any `junk` name it knows) that is on no key of the applied (or level-matched) profile, in no action bar slot, and in no other KeyKit ring (for a Paladin: the seven seals, Oath of Light, and the Blessings and Greater Blessings of Might, Wisdom and Kings). The six auras and Righteous Fury are also kept out of the junk drawer (1.24): auras live on Blizzard's aura bar, and Righteous Fury is on a bar button. Purify and Divine Protection stay out once Cleanse or Divine Shield is on a key. KeyKit rebuilds it after login, Apply, learning a spell, a talent change, or a bar change (half a second later, and only out of combat). The ring is OPie's external kind, so it isn't saved in OPie's settings and `/opie` can't edit it.

**Middle mouse and modifiers (KeyKit 1.14):** plain Mouse 3 is still Blizzard's ping (tap to ping, hold for the ping wheel). Shift-Mouse 3 opens the junk drawer. While Shift, Ctrl, Alt or Meta is held, KeyKit's ping guard (`PingGuard.lua`) temporarily override-binds bare `BUTTON3` to a do-nothing secure button through a secure state driver, so the ping wheel doesn't open on top of the ring. It works in combat, isn't a saved keybind (Apply and Undo never touch it), and changes no CVars. On a Paladin, Ctrl-Space opens the same context ring as Mouse 4 (KeyKit 1.28). The ping guard still blocks the ping wheel while Ctrl (or another modifier) is held, so Shift-M3 keeps working and plain M3 stays ping. A leftover `/opie` bind on `CTRL-BUTTON3` (or on the old `PaladinTargetRing`) may still be sitting there until it is cleared or the client is fully restarted.

**Mouse 4 over a unit (KeyKit 1.19, updated 1.24, Paladin):** with a friendly unit under the cursor (in the world or on a unit frame, including the player frame), Mouse 4 opens the OPie "Unit menu" ring (blessings) instead of the seal ring. Opening it focuses that unit (same side effect as Mouse 5). Over a friend or yourself it shows the six blessings cast on that focus (on you if the focus is dead). One slice does one thing. (1.19's Pings slice is gone since KeyKit 1.22; ping with plain middle mouse.) Over an enemy, over nothing, or over a neutral, Mouse 4 is the seal ring — hovering an enemy no longer sets focus. This is OPie's own conditional binding on the unit menu (`[@mouseover,exists,help] !BUTTON4`), ranked above the seal ring's plain `BUTTON4`, so OPie holds Mouse 4 on whichever ring opened until you let go. Middle mouse is plain Blizzard ping again; the 1.18 middle-mouse unit menu is gone. Other classes keep their own Mouse 4.

**Rings at the cursor, Mouse 4/5 over ElvUI unit frames (KeyKit 1.23):** KeyKit's rings (the Paladin Mouse 4 seal ring, Mouse 5 blessing ring, and unit-menu ring, and the Shift-M3 junk drawer) open where the cursor is instead of in the middle of the screen. KeyKit asks OPie for this per ring after login; a ring that already has its own "open at mouse" choice in `/opie` keeps it, and no global OPie option changes. ElvUI unit frames (player, target, party, raid and the rest, including frames ElvUI makes later) let Mouse 4 and Mouse 5 pass through the frame (`SetPassThroughButtons`), so that Mouse 4 over a party frame can reach the same binding as Mouse 4 over that character in the world. Whether the game then fires the binding is checked in game, not here. Left, right and middle clicks on the frames are unchanged. Frames are never moved. This is set only out of combat; a frame made during a fight gets it when the fight ends. Frames Clique manages are left alone.

**Seals-only M4, auras off the rings (KeyKit 1.24):** see the Mouse 4 rule above. No new modifier is added. The player frame is not moved. After a `/reload`, Apply the matching Holy Optimal step so Righteous Fury lands on Alt-X / bar 5 button 9. A leftover `/opie` bind on the old PaladinTargetRing or on `CTRL-BUTTON3` may need clearing. `/reload` out of combat is enough for the 1.28 Ctrl-Space default rings themselves (and to upgrade a saved 1.27 hotkey when OPie's `v` bump applies).

**Mouse 5 Purify/Cleanse (KeyKit 1.29, Paladin):** Mouse 5 no longer opens the Blessings OPie ring (`PaladinBlessings` is removed). After you Apply a Paladin profile, Mouse 5 is a plain macro (`KK_M5Purify` or `KK_M5Cleanse`): `/cast [@mouseover,help,nodead][@player] Purify`, or Cleanse once that profile already has Cleanse on a key (the same upgrade Holy Optimal uses on C at 42; Holy C and Protection/Retribution Shift-E also gain Cleanse at 42). One cast per press. A helpful living mouseover is the target; a hostile, dead, or empty mouseover falls through to you. The preview label is look-only (parentheses); Apply binds the macro itself. `BUTTON5` stays on the template/stale-clear protected keys so bars cannot unbind it. Other classes keep their own Mouse 5. `/reload` drops the default Blessings ring, but the first 1.29 bind needs Apply (KeyKit does not change bindings on login). A leftover `/opie` bind on Mouse 5 may still open the old ring until it is cleared or the client is fully restarted.

**Talent swaps** (`talent-swaps` in the YAML): when the character knows `known` (for example Seal of Command), KeyKit preview and Apply put it on the key that held `takes_slot_of` (Seal of Righteousness). The displaced spell goes to the junk drawer unless a ring already holds it (every seal is on M4, so on a Paladin it doesn't). Do not edit `changes` / `at_60` for these.

**Visible bars (couch trim):** Plain (bars 1+3), Shift (2+8), and Alt (4+5) stay. The Ctrl block (9+10) is on only when the class profile has Ctrl binds (Mage yes; Paladin and Shaman no). The utility row (6+7) stays on until Ash confirms those slots are empty. Form-class compact bar2 is unchanged.

**Chat tabs (couch trim):** on each login and `/reload`, KeyKit docks the **Loot / Trade** chat window (found by name: `Loot / Trade`, `Loot` or `Trade`) as a tab on the left chat and hides the ElvUI right chat panel. Since KeyKit 1.15 it first closes spare chat windows: the unused, unnamed slots the game labels "Chat 6" to "Chat 10", and Voice, but only when they have no message groups or channels. General, the combat log, Loot / Trade and any window you named yourself are left alone, and KeyKit never creates or resets a chat window. KeyKit 1.10 to 1.14 docked every chat slot, which added the extra "Chat N" and Voice tabs; 1.15 closes them on the next login and they stay closed. If a character has no Loot / Trade window, KeyKit prints one line in chat and changes nothing.

**Zygor viewer (couch trim):** KeyKit places the Zygor viewer once per character just above the ElvUI minimap (bottom-right corner of the viewer on the minimap's top-right, grows upward), saved in Zygor's own position setting. After that KeyKit never moves it, so drag it wherever you like (unlock it in Zygor first). `/kk zygor` snaps it back above the minimap. This replaces the old every-login anchor from earlier 1.x builds, which pinned the viewer and blocked dragging. Since KeyKit 1.13, Zygor's quest-item buttons (the action bar with use-item / trash buttons) stay on the viewer's left side with top edges aligned, and follow the viewer when it moves, grows, or flips; in combat the move waits until combat ends. Dragging the bar itself does not stick — it snaps back next to the viewer.

**Anchor lint:** `scripts/check-keykit-anchors.py` (run from `scripts/keykit-check.sh`) fails if a KeyKit `BAR_SETUP` / `STANCE_AT` / `PET_AT` string is not `POINT,ElvUIParent,POINT,x,y` with an edge `POINT`, or if a tracked Forever ElvUI mover for those bars, stance, pet, minimap, or chat uses a non-edge point or a bad parent. Unit-frame movers are ignored.

Profiles from other sites carry a **source link only**. Never copy their maps in (see the PullCall section above).

### Copying everything between characters

KeyKit only sets keys. To copy bars, macros, and keybinds together, use **Myslot**. It exports everything as a pasteable string. The current addon (v6.3.0, 8 November 2026) lists WoW: Forever and its TOC includes interface **16001**. Command is `/myslot`.

- [Myslot on GitHub](https://github.com/tg123/myslot)
- [Myslot on WowAce](https://www.wowace.com/projects/myslot) (Forever is listed on the recent-files row for v6.3.0)
- [myslot.net](https://www.myslot.net/) for storing and sharing the export strings

This repo does not install Myslot for you. If you add it, get it from one of the official pages above, then fully exit and relaunch WoW so the addon loads.
