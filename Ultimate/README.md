# Ultimate: Tamer / Healer / Bard / Melee / Gathering for TazUO

A [TazUO](https://github.com/PlayTazUO/TazUO) Legion script that runs **Tamer**, **Healer**, **Bard** and **Melee** modules together, plus the gathering modules **Lumberjack**, **Mining** and **Fishing** and the crafting trainers **Tailoring**, **Carpentry**, **Blacksmithy** and **Tinkering**. Every task from every module is in one priority list, so they never fight over targets: a heal never clicks the mob you were provoking.

- [Install](#install)
- [Windows](#windows)
- [Work priority](#work-priority)
- [Tamer module](#tamer-module)
- [Healer module](#healer-module)
- [Bard module](#bard-module)
- [Melee module](#melee-module)
- [Gathering](#gathering)
  - [Travel (shared)](#travel-shared)
  - [Gathering setup (shared)](#gathering-setup-shared)
  - [Lumberjack module](#lumberjack-module)
  - [Mining module](#mining-module)
  - [Fishing module](#fishing-module)
- [Crafting](#crafting)
- [Files](#files)
- [Troubleshooting](#troubleshooting)
- [Credits](#credits)

## Install

1. Download this repository (green **Code** button → **Download ZIP**) and unzip it.
2. Copy the files into a folder named **`Ultimate`** inside your TazUO `LegionScripts` folder:
   ```
   TazUO\LegionScripts\Ultimate\Ultimate.py
   TazUO\LegionScripts\Ultimate\_panel_core.py
   TazUO\LegionScripts\Ultimate\_panel_host.py
   TazUO\LegionScripts\Ultimate\_Tamer.py
   TazUO\LegionScripts\Ultimate\_Healer.py
   TazUO\LegionScripts\Ultimate\_Bard.py
   TazUO\LegionScripts\Ultimate\_Melee.py
   TazUO\LegionScripts\Ultimate\_Travel.py
   TazUO\LegionScripts\Ultimate\_Gathering.py
   TazUO\LegionScripts\Ultimate\_Lumberjack.py
   TazUO\LegionScripts\Ultimate\_Mining.py
   TazUO\LegionScripts\Ultimate\_Fishing.py
   TazUO\LegionScripts\Ultimate\_Crafting.py
   TazUO\LegionScripts\Ultimate\_Tailoring.py
   TazUO\LegionScripts\Ultimate\_Carpentry.py
   TazUO\LegionScripts\Ultimate\_Blacksmithy.py
   TazUO\LegionScripts\Ultimate\_Tinkering.py
   TazUO\LegionScripts\Ultimate\_Bowcraft.py
   ```
3. In game, open the Legion script manager and start **Ultimate.py**. It's the only script you'll see. TazUO hides the `_` files, which are its modules.

## Windows

### Master menu ("Ultimate")

- **Tamer / Healer / Bard / Melee ON/OFF:** a module that's OFF has no automation, no hotkeys and no windows.
- **Lumberjack / Mining / Fishing ON/OFF** (in the Gathering group): turning one ON starts it working right away. Only one gatherer runs at a time; starting one stops the others.
- **Tailoring / Carpentry / Blacksmithy / Tinkering ON/OFF** (in the Crafting group): turning one ON opens its window; **Start** in that window begins training.
- **Travel**, **Gathering** and **Crafting** are shared services, not in the menu. They're always on, and their settings appear inside each gatherer's Options.
- **All ON / All OFF.**
- **Scale** from 50% to 200% for every window, plus a status line.
- Which modules are on is saved **per character**, for example Tamer + Healer on your tamer and Bard + Healer on your bard.
- Closing the master menu stops the script.

### Each module

- **Main menu:** a small window with the module's ON/OFF (Healer, Bard, Melee), the buttons *you* pick, an info line and **Options**. Closing it turns that module off.
- **Options:** the full menu, plus:
  - **Main menu** tab: choose which buttons appear on the main menu.
  - **Keys** tab: bind a hotkey to any action.

Window positions, chosen buttons and hotkeys are saved per character.

## Work priority

Every task from all modules is in one list, checked from the top several times a second:

1. Answer the bard's *"What instrument shall you play?"* prompt
2. **Your clicks and hotkeys:** they always win
3. Healer, you: emergency heal → poison cure
4. Melee: trapped pouch when paralyzed
5. Healer, pets: res → bandage → Gift of Renewal → cure → heal
6. Healer, you: heal
7. Melee: Evasion / Confidence
8. Bard: provocation, discordance, peacemaking
9. Melee: attack nearest enemy → Chivalry buffs → weapon specials
10. Tamer: keep-taming retries
11. Healer, you: remove curse
12. Healer: party, then other players
13. Bard: utility items → mastery buffs
14. Idle: Healing Stone upkeep

**Doing several things at once.** The game only lets you do one thing at a time with each of these: the **target cursor**, **spells**, **skills** (Lore, Taming, Provocation, Discordance, Peacemaking), **bandages**, **potions** and the **Healing Stone**.

- A task starts as soon as what it needs is free. Higher tasks are checked first, so they always get it first.
- Tasks that need *different* things run at the same time: a pet bandage heals while the bard provokes, and a self-heal spell can go off as well.

**Your input.**

- A click or hotkey cancels any target the script was about to click, and goes first.
- If the game makes it wait (a spell still casting, the skill timer), automation holds off until it goes.
- It's dropped with a "Busy" message after 8 seconds.

## Tamer module

**Pets**
- Pet list with HP bars, distance and `[DEAD]` / `[PSN]` tags; click a pet to select it
- Followers count; Next / Prev pet
- The main menu shows the selected pet and its HP
- Orders go to **all pets** or the **selected pet** (toggle)

**Commands**
- Come, Follow Me, Guard Me, Stay, Stop, Drop
- Kill (pick), **Kill Nearest** (picks the nearest hostile for you), Follow (pick)
- **Honor before Kill** (on by default): Kill Nearest honors the target first; Kill (pick) gives you a target cursor; what you click gets Honor, then the kill order. Automation pauses while that cursor is open (6 seconds at most)
- Friend, Transfer, Release (needs a second click to confirm)

**Skills**
- Animal Lore on the selected pet, or pick a target
- Tame (pick), Re-Tame Last, **Keep Taming** (retries until tamed, then stops)
- Vet Pet (bandage, or res a dead bonded pet; 2-tile range)
- Greater Heal, Cure, Gift of Renewal, Cleansing Winds on the selected pet (checks skill, mana and range first)
- Combat Training, Mount / Dismount

**Default main menu:** Come, Follow Me, Guard Me, Stay, Kill (pick), Kill Nearest, Vet Pet, Lore Pet, Next Pet.

Automatic pet healing comes from the **Healer** module, so turn it on too.

## Healer module

Heals and cures **you, your pets, your party and other nearby players**.

**Uses**
- Bandages (Healing / Veterinary, 2-tile range, including res bandages)
- Heal and cure potions
- Magery
- Chivalry (Cleanse by Fire, Close Wounds, Remove Curse)
- Spellweaving (Gift of Renewal)
- Mysticism (Cleansing Winds, Healing Stone)

Each one is only used when your skill and mana allow it.

**Options**
- Healer ON/OFF on its main menu
- Every feature can be switched ON/OFF; any of them can go on the main menu or get a hotkey
- HP thresholds for you, your pets and your friends, in 5% steps
- Pets are detected automatically, or added by targeting them

**Good to know**
- Pets are resurrected with bandages only (no Resurrection spell)
- Bandages are never tried on anyone more than 2 tiles away. If a pet walks off before the click, the bandage is cancelled.
- Buff checks match exact titles, so *Poison Immunity* or *Curse Weapon* don't trigger cures

## Bard module

**Auto-Bard** (ON/OFF on its main menu; remembered per character between runs)
- **Provocation:** turns nearby enemies on each other
- **Discordance:** weakens enemies
- **Peacemaking:** Off / Single target / AoE
- Answers the instrument prompt automatically
- Remembers which mobs it already provoked or discorded, and which can't be provoked; one click clears that memory

**Bard buffs**
- Mastery songs from your Book of Masteries (pick the book once)

**Utility**
- Town buff and Bag of Sending upkeep
- Arcane Focus (off by default)
- **Trapped crate** when you're really paralyzed. It checks the buff bar, so casting doesn't count. It can be switched off.

Every toggle can go on the main menu or get a hotkey.

## Melee module

**Auto-Melee** (ON/OFF on its main menu; starts OFF each run)
- Attacks the **nearest enemy** (gray, criminal, enemy, murderer) within 10 tiles
- Never attacks your pets, your friends, or the summons, names and bodies in the ignore lists
- **Honor first:** each new, undamaged target gets the Honor virtue before the first hit (on by default; one setting shared with the Tamer's kill commands)
- **Attack nearest** button for a one-off attack

**Chivalry buffs:** Divine Fury, Consecrate Weapon, Enemy of One (off by default), plus Onslaught

**Special moves**
- Your weapon's special move is picked by weapon type (Double Axe, Bladed Whip, Radiant Scimitar, War Axe, Yumi and more)
- At a set number of enemies (default 5, changeable) it uses the weapon's **area move** (Whirlwind) instead
- Optional Lightning Strike and Momentum Strike

**Defense**
- Evasion below 60% HP, Confidence below 85% (both off by default)
- **Trapped pouch** when you're really paralyzed (checks the buff bar)

Cures and Close Wounds come from the **Healer** module, so turn it on too.

## Gathering

Three gathering modules share two services:

- **Travel** moves you with runebooks and runic atlases.
- **Gathering** handles your pack animal, chests, smelting, chopping, item moves and gain counters.

Nothing in them blocks: travel, moves and conversions run step by step alongside the other modules.

Every gatherer has a **Gains** window. It shows what you've gathered per resource, a **Total**, and **This run** with a per-hour rate. Counts are saved per character; **Reset counts** clears them. Items converted into something else leave the counts (smelted ore, logs cut into boards, chopped fish), so nothing is counted twice. Items you unload or move onto the pack animal stay counted.

### Travel (shared)

Shown inside each gatherer's Options:

- **Method:** Recall (spell), Charges, Gate Travel or Sacred Journey
- **Home:** a runebook / atlas slot (**Set**, then pick the slot). The gatherers travel home and back **by books only**; there is no Mark / rune-back logic.
- **Go Home** and **Cancel Trip** buttons
- **Btns:** runebook button layout (*offset* or *classic*) if your shard's runebook gump differs

Runebooks have 16 slots, runic atlases 48 (with page flipping). Before casting, it checks you can (mana, regs or charges).

### Gathering setup (shared)

Shown inside each gatherer's Options, with only the rows that module needs:

- **Pack animal**, **Fire beetle**, **Fish chopper**, **Fish box**
- **Chests at home**, one per kind: Wood, Metal, Ore, Gems, Fish, Other, Default (anything without its own chest) and **Tools** (where tools are restocked from). Unloading sends each item to the chest for its kind.
- **Pet weight limit:** when the pack animal is this heavy, it counts as full
- **Mount/Dismount** and **Cancel Jobs** buttons

### Lumberjack module

**Loop:** travel to the next route spot → pick one of the 4 nearest trees with wood → walk next to it → chop until it's empty → next tree. No trees left → next route spot.

- **Route:** add runebooks / atlases in order (**Add Route Book**); the route position is saved
- **Tree memory:** emptied trees are skipped for the respawn time (default 20 min), even after a restart. **Skip 4x3 area** remembers the whole 4×3 block that shares one wood bank. **Forget Trees** clears it.
- **When heavy:** logs → boards (optional), then boards and logs onto the pack animal (ridden by default so it comes along on recall). Pack animal full → home: everything goes into the chests, then on to the next route spot.
- **Options:** Logs → boards, Travel first, Player alert (warns when a player or invulnerable is near), Scan radius, Tree respawn time
- 12 failures in a row on one tree stop the module, so no tree is skipped silently
- **Buttons:** Go Home Now, Next Spot, Forget Trees

### Mining module

**Loop:** travel to the next route spot → mine at your feet (the shovel / pickaxe targets **you**) until the spot is empty → next spot.

- **Route:** runebooks (16 runes) / runic atlases (48) in order, as Lumberjack
- **Tools:** shovels and pickaxes, both facings. No Tinkering needed: tools come from the **Tools chest** at home.
  - **Tools from chest: keep N** (1–10): each home trip tops your backpack up to N
  - **Spare tools** (needs Tinkering, leave it off without the skill): crafts a pickaxe / tinker kit when only one is left
- **Weight limit** (0 = your max weight): at this weight Mining smelts, and if you're still at it after smelting, unloads (pack animal / home).
- **Smelting** on the fire beetle (or a forge next to you): whole stacks at once. A failed smelt leaves some ore behind, so it keeps smelting until no smeltable ore is left (small ore needs 2 or more).
- **After every smelt** the ingots go onto the pack animal. Still heavy → granite and gems too. Pack animal full → home.
- **Ore always stays in your backpack:** it's never unloaded or put on the pack animal.
- **Pets:** nothing is ridden. Bonded pets travel with you: it says **"All follow me"** before every travel spell. If you're mounted at a spot, you're taken off (no mining while riding).
- **Before every teleport** to a new spot it checks:
  1. Too heavy → smelt, move items onto the pack animal, or go home
  2. Pack animal nearly full → home
  3. Fewer than 2 tools → home for the Tools chest
  
  A home trip lands straight on the next spot.
- **Home trip:** books only. Unloads ingots, granite and gems from you and the pack animal into their chests and takes tools. If you still have **no** tool after that, it stays home and stops with the reason (Tools chest empty, out of reach, or not set) instead of travelling back for nothing.
- **Empty spot:** "There is no metal here to mine", "There are no harvestable resources nearby" and similar messages move it to the next spot
- **Buttons:** Go Home Now, Next Spot, Smelt Now

### Fishing module

**Loop:** the 9-spot grid of water around you (6 tiles apart) → cast at each water spot until "the fish don't seem to be biting here" → next spot. End of the grid → store fish → scan again. No water left → next route spot (optional), or stop.

- **Catch handling** between casts:
  - **Drop footwear**
  - **Store special fish** in the fish box
  - **Chop fish** with the fish chopper
  - Store / chop once you're above a set % of your weight (default 30%)
  - **Big fish:** heavier than *store over N stones* are stored, the rest chopped
  - **Shout big fish**
- A store / chop / drop that fails (no fish box, out of reach) is retried after a minute; special fish are never chopped meanwhile
- **Route (optional):** *Use route when no water*, with its runebooks / atlases
- Counts fish, special fish, steaks, footwear and fishing loot (MIBs, nets, maps, pearls, scales)
- **Buttons:** Store Fish Now, Chop Fish Now

## Crafting

Four skill trainers: **Tailoring**, **Carpentry**, **Blacksmithy** and **Tinkering**. They share the **Crafting** service.

**One at a time.** **Start** turns every other Ultimate module OFF, the other crafters too. While a trainer runs, nothing else in Ultimate does; the windows still work. Turn your other modules back on when you're done.

**One window each.** Each trainer has a single window with everything in it:

- Status, skill / target with a progress bar, the item being made and when it changes next
- Stats: time, rate per hour, ETA, gains, crafts, fail %, material used, per 1.0 skill, still needed, in your pack, taken from the box, smelted / cut back, items made, lifetime totals
- **Start / Stop**, **Plan** (prints the item plan in the journal), **Reset** (session stats)
- **Settings** (typed, then **Apply**): Target skill, Restock to, Keep tools, plus each trainer's own (below)
- Toggles: **Hide** (uses Hiding at the start), **Make tools**, plus each trainer's own
- Containers: its material box, and the shared **Ingot box**

At the target it stops and shows **Done**; the window stays open, so you can raise the target and Start again. Closing the window turns the module OFF.

**Item choice.** Every trainer has a short fixed item list (`CANDIDATES` at the top of its file), picked from the uoalive wiki for fewest materials per skill gain, with the crafting-menu buttons written in. The menu is never scanned, because pressing the wrong button got the client disconnected on UOAlive. For your skill the trainer makes the cheapest item on its list, and **Plan** prints the path. An item without a button yet (`None`) is skipped. An item that comes out as something else stops the run and names what it made, so its button can be fixed. Buttons: category N (counted from the top) is `1 + 20 × (N − 1)`; item M in that category's list is `2 + 20 × (M − 1)`.

**Tools.** *Keep tools* N (default 2; Tinkering 3). Below N, with **Make tools** ON, a tool is made with Tinkering when your Tinkering is at least 10 above the tool's minimum: sewing kit 20, saw / dovetail saw 40, tongs 45, smith's hammer 50, tinker's tools 20, fletcher's tools 40 (its button and minimum are unverified: check in game). This needs tinker's tools and iron ingots. The last tinker's tool is never used up: a new one is made first. With no tool left and none made, the trainer stops and says why.

**Ingot box (shared).** One resource box for every trainer: its gump button 100 withdraws 100 iron ingots. It supplies ingots for tools, and it's the material box of Blacksmithy and Tinkering.

| Trainer | Material | Own settings |
|---|---|---|
| Tailoring | Cloth from the **Cloth box** (a container with cloth / bolts, or a resource box: type its withdraw button in **Box btn**) | **Cut** items back into cloth with scissors (bolts are cut too). Checks your real success rate and switches to the model that fits. |
| Carpentry | Plain boards from the **Board box** (container or resource box + **Box btn**) | Min / Max success %. Everything made is trashed. |
| Blacksmithy | Iron ingots from the Ingot box | Min / Max success %, **Smelt** items back (trashed if smelting fails). Stand at an anvil and a forge. |
| Bowcraft | Plain boards from the **Board box** (same as Carpentry) | Min / Max success %. Items are picked from the wiki list by fewest boards per gain: Kindling / Shaft (1 board) to 30, then the bows (7 - 20 boards) to 120. Only plain-board items are used (no logs, feathers or gems). **Tools:** fletcher's tools are made with Tinkering when **Make tools** is on (or bought from a bowyer). Guided menu scan: click the categories when asked (**Rescan** to redo). Everything made is trashed. |
| Tinkering | Iron ingots from the Ingot box | Min / Max success %. **No menu scan:** five iron-only items with fixed buttons: Scissors to 45, Tongs to 65, Lockpick to ~93, Ring to ~113, Wind Chimes to 120 (picked by fewest ingots per gain). An item that comes out as something else stops the run. **Keep picks** in the **Lockpick box** (when you get heavy) or trash them; everything else is trashed. |

**Walking (house setup).** Boxes are expected to be loaded around you (in your house). On **Start** the trainer walks next to its main container, the Ingot box for Blacksmithy / Tinkering and the Cloth / Board box for Tailoring / Carpentry, and crafts there. When it needs another box (the Ingot box for tools, the Trash barrel, the Lockpick box), it walks there and comes back. A box that can't be reached in about 25 seconds stops the run. For Blacksmithy, the anvil and forge must be next to the Ingot box.

**Trash barrel (shared).** Pick it with **Set** on the *Trash barrel* row; the trainer walks to it to drop what isn't smelted or cut. With none set (**X**), a trash barrel (0x0E77) within 5 tiles is used. Settings, learned buttons and lifetime totals are saved per character; the first run takes over the settings of the old standalone trainers.

## Files

| File | What it is |
|---|---|
| `Ultimate.py` | The script you start. Loads the modules below. |
| `_panel_host.py` | The main loop, the master menu and every module's windows, hotkeys and saved layout. |
| `_panel_core.py` | Does every target, spell, skill, bandage and potion, so modules never overlap. Also pets, persistence and Honor before a fight (shared by all roles). |
| `_Tamer.py` | Tamer module. |
| `_Healer.py` | Healer module. |
| `_Bard.py` | Bard module. |
| `_Melee.py` | Melee module. |
| `_Travel.py` | Travel service: runebooks, runic atlases, runes, Home and saved spots. |
| `_Gathering.py` | Gathering service: item lists, pack animal, chests, moves, smelting / chopping, home trips, routes, gain counters. |
| `_Lumberjack.py` | Lumberjack module. |
| `_Mining.py` | Mining module. |
| `_Fishing.py` | Fishing module. |
| `_Crafting.py` | Crafting service: the trainer engine (crafting gump, menu scan, item choice, restock, tools made with Tinkering, the window). |
| `_Tailoring.py` | Tailoring trainer. |
| `_Carpentry.py` | Carpentry trainer. |
| `_Blacksmithy.py` | Blacksmithy trainer. |
| `_Tinkering.py` | Tinkering trainer. |

Tunable values (ranges, timings, item graphics, buff names) are constants at the top of each module.

## Troubleshooting

- **"Ultimate is already running"**: only one copy can run. Stop the other one in the script manager.
- **"Ultimate modules could not be loaded"**: the `_` files must be in the same folder as `Ultimate.py`, and that folder should be named `Ultimate`.
- **Don't run older standalone healer or bard scripts at the same time.** They don't know about Ultimate's priority list and will fight it over targets.
- **A gatherer stops with "turn the Travel module ON" or "Home ... book":** set **Home** to a runebook / atlas slot in the gatherer's Options (Travel section).
- **Mining stops at home with "Tools chest gave no pickaxe / shovel":** refill the Tools chest (or set it), then restart.
- **Mining is gone from the master menu** (or another module is): a module that fails to load is left out. The reason is in the system journal.
- **Other errors:** the message appears in the system journal. Please include it in your bug report.

## Credits

The Healer, Bard and Melee modules are ported from the `legion_healer.py`, `ultimate_bard_tazuo.py` and `Chiv_Melee_Attack_Script.py` Legion scripts. The Lumberjack, Mining and Fishing modules are rewrites of the Razor Enhanced scripts `Full Auto Lumberjacking.py`, `Full Auto Mining With Firebeetle.py` and `Grid Fisher v2.py`.
<!-- Add the original authors and links here. -->
