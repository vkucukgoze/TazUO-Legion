# Ultimate: Tamer / Healer / Bard for TazUO

A [TazUO](https://github.com/PlayTazUO/TazUO) Legion script that runs **Tamer**, **Healer**, **Bard** and **Melee** modules together. Every task from all four modules is in one priority list, so they never fight over targets: a heal never clicks the mob you were provoking.

- [Install](#install)
- [Windows](#windows)
- [Work priority](#work-priority)
- [Tamer module](#tamer-module)
- [Healer module](#healer-module)
- [Bard module](#bard-module)
- [Melee module](#melee-module)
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
   ```
3. In game, open the Legion script manager and start **Ultimate.py**. It's the only script you'll see. TazUO hides the `_` files, which are its modules.

## Windows

### Master menu ("Ultimate")

- **Tamer / Healer / Bard / Melee ON/OFF:** a module that's OFF has no automation, no hotkeys and no windows.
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

Tunable values (ranges, timings, item graphics, buff names) are constants at the top of each module.

## Troubleshooting

- **"Ultimate is already running"**: only one copy can run. Stop the other one in the script manager.
- **"Ultimate modules could not be loaded"**: the `_` files must be in the same folder as `Ultimate.py`, and that folder should be named `Ultimate`.
- **Don't run older standalone healer or bard scripts at the same time.** They don't know about Ultimate's priority list and will fight it over targets.
- **Other errors:** the message appears in the system journal. Please include it in your bug report.

## Credits

The Healer, Bard and Melee modules are ported from the `legion_healer.py`, `ultimate_bard_tazuo.py` and `Chiv_Melee_Attack_Script.py` Legion scripts.
<!-- Add the original authors and links here. -->
