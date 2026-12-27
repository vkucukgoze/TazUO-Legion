import API
import time

"""
Caster Training (LegionScript port)
Based on RazorEnhanced script by Dorana.
Source: https://github.com/dorana/RazorEnhancedScripts

Features:
- Supports Magery, Necromancy, Chivalry, Mysticism, Spellweaving, Bushido, and Ninjitsu.
- Auto-selects spells based on current skill level.
- Heals and meditates as needed during training.
- Optional weapon prompts for Chivalry/Spellweaving training ranges.
- Bushido: Confidence, Counter Attack, Evasion, then Momentum Strike.
- Ninjitsu: Mirror Image, Shadowjump, then Focus Attack / Death Strike.
- Trains at home first: every school does the steps that need no creature, then
  Shadowjump (outside, no creature needed), and weapon hits on creatures last.

Updates:
2026-12-26
- Added Bushido and Ninjitsu (ranges from the UOAlive wiki).

2026-02-07
- Auto-targets self for all spells that produce a target cursor.
- Auto-targets self for healing spells.
- Increased target wait timeout to 5 seconds to catch slower cursors (e.g., Lightning).

Setup:
1) Open the gump and enter target skill caps for the schools you want to train.
2) Press Start; the script will loop spells until each cap is reached.
3) If prompted, target a weapon in your backpack for Chivalry/Spellweaving.
4) Keep reagents, mana, and bandages available for smooth training.
5) Bushido starts at 25 and Ninjitsu at 20: train to there with an NPC first.
6) Momentum Strike, Focus Attack and Death Strike only gain on hits: stand next to a
   creature and target it when asked. Momentum Strike needs a second enemy beside you.
7) Mirror Image: be dismounted with a free follower slot; the script says
   "<your name> Release" after each cast. Shadowjump (Hiding 80+ and
   Stealth 30+): stand in the open, not in a house.
"""

# Gump constants.
GUMP_ID = 1239862396  # Reserved id (informational; not used by CreateGump).
GUMP_X = 500  # Gump X position (first open; afterwards the window remembers where you put it).
GUMP_Y = 500  # Gump Y position.
# style "A Midnight", compact: solid background, 12-unit text = 18px at 100%,
# per-window scale (-/+ top right, saved per character).
BG, C_BORDER, C_ROW, C_INPUT = "#0F1216", "#2C3542", "#1A1F26", "#080A0D"
C_TITLE, C_TEXT, C_HEAD, C_DIM, C_GOOD, C_WARN = \
    "#FFFFFF", "#F2F4F7", "#5AB0FF", "#AEB9C7", "#6FD39A", "#F0B050"
C_BTN, C_BTN_BORDER, C_BTN_TEXT = "#2B3440", "#46566B", "#FFFFFF"
C_ON, C_OFF, C_ARM = "#2E8B57", "#8B2E2E", "#B8741A"
C_BAR_BG, C_BAR_FG = "#2A2F36", "#3FA9F5"
SCALE_MIN, SCALE_MAX, SCALE_STEP = 60, 160, 10
KEY_SCALE = "CasterTrainer:Scale"
KEY_POS = "CasterTrainer:Pos"
W = 350
PAD = 8
GAP = 4
BASE = 18.0 / 12.0    # 100% = 18px text
UI = {"g": None, "scale": 100, "pos": (GUMP_X, GUMP_Y), "rebuild": False,
      "mode": None, "next_pos": 0.0, "rows": {}, "keep_typed": False}

# Spell schools supported by this trainer.
SPELL_SCHOOLS = [
    "Magery",
    "Necromancy",
    "Chivalry",
    "Mysticism",
    "Spellweaving",
    "Bushido",
    "Ninjitsu",
]

# Runtime state containers.
SPELL_CAPS = {name: 0 for name in SPELL_SCHOOLS}  # Target caps per school.
CAST_HOLDER = {}  # Spell rotations per school.
RUNNING = False  # Training loop state.
PLAYER = None  # Player reference.
TARGET_WEAPON = None  # Weapon for Chivalry/Spellweaving training.
TEXT_INPUTS = {}  # Gump text boxes per school.
CONTROL_GUMP = None  # Current gump reference.
STATUS_LABELS = []  # Active status labels for tracking progress.

# Bushido / Ninjitsu settings and state.
WEAPON_SCHOOLS = ("Bushido", "Ninjitsu")
# Training goes through these places in order, for all schools together.
PLACES = ["Training at home",
          "Next: Shadowjump. Stand outside, in the open",
          "Next: weapon hits. Go to creatures you can fight"]
JUMP_MIN_HIDING = 80.0   # Shadowjump instead of Focus Attack from these skills on
JUMP_MIN_STEALTH = 30.0
SKILL_COOLDOWN = 10.25   # server skill timer in seconds
CLONE_APPEARS = 2.2      # seconds from casting Mirror Image until the clone stands there
STALL_SECONDS = 20 * 60  # no gain for this long: go on to the next step if it's usable
STEALTH_OK = ["You begin to move quietly", "Now counting stealth steps"]
JUMP_DIRS = [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (-1, -1), (1, -1)]
SAY_NEXT = {}            # message -> time it may be shown again
MOVE = {"place": 0, "value": None, "gain_t": 0.0, "stalled": [],
        "full": 0, "skill_ready": 0.0, "stealth": False, "dir": JUMP_DIRS[0], "blocked": 0,
        "foe": 0, "foe_body": None, "attacked": 0, "attack_next": 0.0}


# Get a skill's current value.
def _get_skill_value(name):
    skill = API.GetSkill(name)
    if not skill or skill.Value is None:
        return 0.0
    return float(skill.Value)


# Determine if a weapon is needed for Chivalry training.
def _needs_weapon_for_chivalry():
    return SPELL_CAPS["Chivalry"] > 0 and _get_skill_value("Chivalry") < 45


# Determine if a weapon is needed for Spellweaving training.
def _needs_weapon_for_spellweaving():
    return SPELL_CAPS["Spellweaving"] > 20 and _get_skill_value("Spellweaving") < 44


# Prompt the user to target a weapon in the backpack.
def _prompt_weapon():
    API.SysMsg("Target the weapon to train with (worn or in your backpack).")
    serial = API.RequestTarget(30)
    if not serial:
        return None
    return API.FindItem(serial)


# Equip a training weapon when required for the school.
def _equip_weapon_if_needed(school):
    global TARGET_WEAPON
    if school not in ("Chivalry", "Spellweaving"):
        return
    if school == "Chivalry" and _get_skill_value("Chivalry") >= 45:
        return
    if school == "Spellweaving" and _get_skill_value("Spellweaving") >= 44:
        return
    if TARGET_WEAPON:
        API.EquipItem(TARGET_WEAPON.Serial)
        _wait(0.5)


# Build the per-school spell rotation list.
def _setup_spells():
    if SPELL_CAPS["Magery"] > 0:
        CAST_HOLDER["Magery"] = [
            {"skill": 45, "spell": "Fireball", "wait": 4000},
            {"skill": 55, "spell": "Lightning", "wait": 4000},
            {"skill": 65, "spell": "Paralyze", "wait": 4000},
            {"skill": 75, "spell": "Reveal", "wait": 4000},
            {"skill": 90, "spell": "Flame Strike", "wait": 4000},
            {"skill": 120, "spell": "Earthquake", "wait": 5000},
        ]
    if SPELL_CAPS["Mysticism"] > 0:
        CAST_HOLDER["Mysticism"] = [
            {"skill": 60, "spell": "Stone Form", "wait": 4000},
            {"skill": 80, "spell": "Cleansing Winds", "wait": 4000},
            {"skill": 95, "spell": "Hail Storm", "wait": 4000},
            {"skill": 120, "spell": "Nether Cyclone", "wait": 4000},
        ]
    if SPELL_CAPS["Necromancy"] > 0:
        CAST_HOLDER["Necromancy"] = [
            {"skill": 50, "spell": "Pain Spike", "wait": 4000},
            {"skill": 70, "spell": "Horrific Beast", "wait": 4000, "buff": "Horrific Beast"},
            {"skill": 90, "spell": "Wither", "wait": 4000},
            {"skill": 95, "spell": "Lich Form", "wait": 4000, "buff": "Lich Form"},
            {"skill": 120, "spell": "Vampiric Embrace", "wait": 4000},
        ]
    if SPELL_CAPS["Chivalry"] > 0:
        CAST_HOLDER["Chivalry"] = [
            {"skill": 45, "spell": "Consecrate Weapon", "wait": 4000},
            {"skill": 60, "spell": "Divine Fury", "wait": 4000},
            {"skill": 70, "spell": "Enemy of One", "wait": 4000},
            {"skill": 90, "spell": "Holy Light", "wait": 4000},
            {"skill": 120, "spell": "Noble Sacrifice", "wait": 4000},
        ]
    if SPELL_CAPS["Spellweaving"] > 0:
        CAST_HOLDER["Spellweaving"] = [
            {"skill": 20, "spell": "Arcane Circle", "wait": 4000},
            {"skill": 33, "spell": "Immolating Weapon", "wait": 9000},
            {"skill": 52, "spell": "Reaper Form", "wait": 4000, "buff": "Reaper Form"},
            {"skill": 74, "spell": "Essence of Wind", "wait": 4000},
            {"skill": 90, "spell": "Wildfire", "wait": 3000},
            {"skill": 120, "spell": "Word of Death", "wait": 4000},
        ]
    # Bushido / Ninjitsu: "min" is the skill the move needs, "do" performs it,
    # "place" is where it can be trained (see PLACES). Steps that need no creature
    # come first and run until they stop gaining, even past the wiki's range.
    if SPELL_CAPS["Bushido"] > 0:
        CAST_HOLDER["Bushido"] = [
            {"skill": 60, "min": 25, "place": 0, "spell": "Confidence", "mana": 10, "wait": 2500,
             "do": _do_stance},
            {"skill": 75, "min": 40, "place": 0, "spell": "Counter Attack", "mana": 5, "wait": 2500,
             "weapon": True, "do": _do_stance},
            {"skill": 120, "min": 60, "place": 0, "spell": "Evasion", "mana": 10, "wait": 20500,
             "weapon": True, "do": _do_stance},      # wiki: to 105; 20 second server cooldown
            {"skill": 120, "min": 70, "place": 2, "spell": "Momentum Strike", "mana": 10,
             "do": _do_hit},
        ]
    if SPELL_CAPS["Ninjitsu"] > 0:
        CAST_HOLDER["Ninjitsu"] = [
            {"skill": 120, "min": 20, "place": 0, "spell": "Mirror Image", "mana": 10, "wait": 4000,
             "do": _do_mirror_image},                # wiki: to 60
            {"skill": 120, "min": 50, "place": 1, "spell": "Shadowjump", "mana": 15, "wait": 1500,
             "do": _do_shadowjump},                  # wiki: to 85; needs Hiding and Stealth
            {"skill": 85, "min": 30, "place": 2, "spell": "Focus Attack", "mana": 10,
             "no_shield": True, "do": _do_hit},
            {"skill": 120, "min": 85, "place": 2, "spell": "Death Strike", "mana": 30, "do": _do_hit},
        ]


# Ensure sufficient mana via Meditation when needed.
def _check_mana(need=30):
    if API.Player.Mana >= need:
        return
    while not API.StopRequested and API.Player.Mana < API.Player.ManaMax:
        if API.BuffExists("Meditation"):
            _wait(1.0)
        else:
            API.UseSkill("Meditation")
            _wait(3.0)


# Heal the player using available magic or bandages.
def _heal_if_needed(limit=30):
    if API.Player.Hits >= limit:
        return
    while (not API.StopRequested and API.Player.Hits < API.Player.HitsMax
           and not API.Player.IsDead):
        magery = _get_skill_value("Magery")
        if magery >= 50:
            _check_mana()
            API.CastSpell("Greater Heal")
            _target_self_if_needed()
            _wait(4.0)
            continue
        if magery >= 30:
            _check_mana()
            API.CastSpell("Heal")
            _target_self_if_needed()
            _wait(4.0)
            continue
        chiv = _get_skill_value("Chivalry")
        if chiv >= 30:
            _check_mana()
            API.CastSpell("Close Wounds")
            _target_self_if_needed()
            _wait(4.0)
            continue
        spirit = _get_skill_value("Spirit Speak")
        if spirit >= 30:
            API.UseSkill("Spirit Speak")
            _wait(7.0)
            continue
        weaving = _get_skill_value("Spellweaving")
        if weaving >= 24 and not API.BuffExists("Gift of Renewal"):
            API.CastSpell("Gift of Renewal")
            _target_self_if_needed()
            _wait(7.0)
            continue
        bandage = API.FindType(0x0E21, API.Backpack)
        if bandage:
            API.UseObject(bandage.Serial)
            if API.WaitForTarget("any", 2):
                API.TargetSelf()
            _wait(7.0)
            continue
        _wait(2.0)


# Cast a spell by name.
def _target_self_if_needed(timeout=5.0):
    if API.WaitForTarget("any", timeout):
        API.TargetSelf()


def _cast_spell(spell_name):
    API.CastSpell(spell_name)
    _target_self_if_needed()


# ---- Bushido and Ninjitsu ----
# Weapon schools: their steps are functions ("do"), because stances, clones,
# jumps and weapon moves each need something different to gain.
def _say(text, every=15.0):
    now = time.time()
    if now < SAY_NEXT.get(text, 0.0):
        return
    SAY_NEXT[text] = now + every
    API.SysMsg("Caster Trainer: " + text, 33)
    try:
        API.HeadMsg(text, int(API.Player.Serial), 33)
    except Exception:
        pass


# Shadowjump needs working Stealth; without it Ninjitsu 60-85 uses Focus Attack.
def _can_shadowjump():
    return (_get_skill_value("Hiding") >= JUMP_MIN_HIDING
            and _get_skill_value("Stealth") >= JUMP_MIN_STEALTH)


# True when a chosen cap reaches a step that needs a weapon in hand.
def _needs_weapon_for_moves():
    if SPELL_CAPS["Bushido"] > 60 and _get_skill_value("Bushido") < SPELL_CAPS["Bushido"]:
        return True
    cap = SPELL_CAPS["Ninjitsu"]
    if cap <= 60 or _get_skill_value("Ninjitsu") >= cap:
        return False
    return cap > 85 or not _can_shadowjump()


# Items in both hands (weapon, shield, spellbook).
def _held():
    items = []
    for layer in ("OneHanded", "TwoHanded"):
        item = API.FindLayer(layer)
        if item:
            items.append(item)
    return items


# Put the training weapon back in hand (casting and Meditation unequip it).
def _weapon_ready():
    global TARGET_WEAPON
    if not TARGET_WEAPON:
        held = _held()
        if not held:
            _say("Equip a weapon to train with")
            MOVE["gain_t"] = time.time()      # waiting for you is not a stall
            _wait(1.0)
            return False
        TARGET_WEAPON = held[0]
    serial = int(TARGET_WEAPON.Serial)

    def worn():
        return any(int(i.Serial) == serial for i in _held())

    if worn():
        return True
    if API.FindLayer("OneHanded"):
        API.ClearRightHand()
        _wait(0.8)
    API.EquipItem(serial)
    _wait(0.8)
    if worn():
        return True
    if API.FindLayer("TwoHanded"):      # a two-handed weapon needs this hand too
        API.ClearLeftHand()
        _wait(0.8)
        API.EquipItem(serial)
        _wait(0.8)
    if worn():
        return True
    _say("Can't equip the training weapon")
    MOVE["gain_t"] = time.time()      # waiting for you is not a stall
    _wait(2.0)
    return False


# Confidence / Counter Attack / Evasion: gain on cast, no target cursor.
def _do_stance(step):
    _check_mana(step["mana"])
    if step.get("weapon") and not _weapon_ready():
        return
    API.CastSpell(step["spell"])
    _wait(step["wait"] / 1000.0)


# Mirror Image: one clone per cast, each clone holds a follower slot until it fades.
# So every cast is followed by "<your name> Release", which frees the slot at once.
def _do_mirror_image(step):
    if API.Player.IsMounted:
        _say("Dismount to cast Mirror Image")
        MOVE["gain_t"] = time.time()      # waiting for you is not a stall
        _wait(1.0)
        return
    if API.BuffExists("Horrific Beast"):        # blocks Mirror Image; casting again leaves it
        _check_mana()
        API.CastSpell("Horrific Beast")
        _wait(4.0)
        return
    _check_mana(step["mana"])
    API.ClearJournal()
    ready = time.time() + step["wait"] / 1000.0
    API.CastSpell(step["spell"])
    _wait(CLONE_APPEARS)
    # The client's follower count doesn't follow the clones: trust the server's message.
    if API.InJournal("too many followers"):
        MOVE["full"] += 1
        if MOVE["full"] >= 3:               # releasing didn't help: real pets hold the slots
            _say("No free follower slot: stable a pet")
            MOVE["gain_t"] = time.time()    # waiting for you is not a stall
        ready = 0.0                         # nothing was cast, so no recovery to wait for
    else:
        MOVE["full"] = 0
    API.Msg("%s Release" % str(API.Player.Name).strip())
    _wait(max(0.5, ready - time.time()))


# Use Hiding or Stealth once the shared skill timer allows it.
def _use_timed_skill(name):
    _wait(max(0.0, MOVE["skill_ready"] - time.time()))
    API.UseSkill(name)
    MOVE["skill_ready"] = time.time() + SKILL_COOLDOWN
    _wait(1.0)


# Shadowjump: hide, stealth, then hop back and forth. The server makes a Stealth
# check on arrival, so the hops go on without the skill timer until one fails.
def _do_shadowjump(step):
    if not API.Player.IsHidden:
        MOVE["stealth"] = False
        _use_timed_skill("Hiding")
        return
    if not MOVE["stealth"]:
        API.ClearJournal()
        _use_timed_skill("Stealth")
        MOVE["stealth"] = bool(API.Player.IsHidden) and API.InJournalAny(STEALTH_OK)
        if API.InJournal("wearing this much armor"):
            _say("Too much armor for Stealth")
        return
    if API.Player.Mana < step["mana"]:
        _check_mana(step["mana"])
        MOVE["skill_ready"] = time.time() + SKILL_COOLDOWN      # Meditation used the timer
        return
    API.ClearJournal()
    API.CastSpell(step["spell"])
    if not API.WaitForTarget("any", 3):
        MOVE["stealth"] = not API.InJournal("must be in stealth mode")
        _wait(0.5)
        return
    x, y = int(API.Player.X), int(API.Player.Y)
    dx, dy = MOVE["dir"]
    API.TargetRel(dx, dy)
    _wait(step["wait"] / 1000.0)
    if (int(API.Player.X), int(API.Player.Y)) != (x, y):
        MOVE["dir"] = (-dx, -dy)
        MOVE["blocked"] = 0
    elif API.InJournal("Cannot teleport to that spot"):
        MOVE["blocked"] += 1
        MOVE["dir"] = JUMP_DIRS[MOVE["blocked"] % len(JUMP_DIRS)]
        if MOVE["blocked"] >= len(JUMP_DIRS):
            _say("No free tile to jump to: stand in the open, not in a house")
            MOVE["gain_t"] = time.time()


def _is_foe(mob):
    return bool(mob) and not mob.IsDead and int(mob.Serial) != int(API.Player.Serial)


# The creature to hit: the one the player picked, then others of the same kind next
# to you. Anything else is asked for; people and pets are never picked by the script.
def _get_foe():
    if MOVE["foe"]:
        mob = API.FindMobile(MOVE["foe"])
        if _is_foe(mob):
            return mob
        MOVE["foe"] = 0
        noto = [API.Notoriety.Gray, API.Notoriety.Criminal,
                API.Notoriety.Enemy, API.Notoriety.Murderer]
        for mob in API.NearestMobiles(noto, 2) or []:
            if (_is_foe(mob) and mob.Graphic == MOVE["foe_body"] and not mob.IsHuman
                    and not mob.IsRenamable and not API.IsFriend(mob.Serial)):
                MOVE["foe"] = int(mob.Serial)
                return mob
    _say("Target the creature to hit", 5.0)
    serial = API.RequestTarget(30)
    mob = API.FindMobile(serial) if serial else None
    if not _is_foe(mob):
        _wait(3.0)
        return None
    MOVE["foe"] = int(mob.Serial)
    MOVE["foe_body"] = mob.Graphic
    return mob


# Weapon moves only gain on a hit: keep swinging and keep the move armed.
def _do_hit(step):
    name = step["spell"]
    if not _weapon_ready():
        return
    if step.get("no_shield") and len(_held()) > 1:
        _say("Take off your shield for " + name)
        _wait(1.0)
        return
    foe = _get_foe()
    if not foe:
        return
    if foe.Distance > 1:
        _say("Stand next to your target")
        _wait(0.5)
        return
    now = time.time()
    if MOVE["attacked"] != MOVE["foe"] or now >= MOVE["attack_next"]:
        MOVE["attacked"] = MOVE["foe"]
        MOVE["attack_next"] = now + 5.0
        API.Attack(MOVE["foe"])
    if API.InJournal("no valid targets to attack", True):
        _say("Momentum Strike needs a second enemy next to you")
    # Casting an armed move again would switch it off, so only cast when it's off.
    if API.IsSpellActive(name) or API.Player.Mana < min(step["mana"], API.Player.ManaMax):
        _wait(0.25)
        return
    API.CastSpell(name)
    end = time.time() + 1.5
    while not API.StopRequested and time.time() < end and not API.IsSpellActive(name):
        _wait(0.1)


# One action of Bushido / Ninjitsu training. The first usable step in the list wins.
# False = nothing more to do for this school in this pass (see PLACES).
def _train_step(school, steps, skill_val, place):
    if API.Player.IsDead:
        _say("You died: %s training stopped" % school, 0.0)
        return False
    if skill_val < steps[0]["min"]:
        if place == 0:
            _say("%s needs %d first: train it with an NPC" % (school, steps[0]["min"]), 0.0)
        return False
    now = time.time()
    if skill_val != MOVE["value"]:
        MOVE["value"] = skill_val
        MOVE["gain_t"] = now
    usable = [s for s in steps if s["min"] <= skill_val < s["skill"]
              and s["spell"] not in MOVE["stalled"]
              and (s["spell"] != "Shadowjump" or _can_shadowjump())]
    if len(usable) > 1 and now - MOVE["gain_t"] >= STALL_SECONDS:
        MOVE["stalled"].append(usable[0]["spell"])
        MOVE["gain_t"] = now
        _say("No gain from %s: moving on" % usable[0]["spell"], 0.0)
        usable.pop(0)
    if not usable:
        return False
    step = usable[0]
    if step["place"] > place:
        return False
    if step["place"] > MOVE["place"]:
        MOVE["place"] = step["place"]
        _say(PLACES[step["place"]], 0.0)
    _heal_if_needed(max(30, int(API.Player.HitsMax * 0.5)))
    step["do"](step)
    return True


# Train a specific school until the target cap is reached.
def _train_skill(school, place=0):
    skill_cap = SPELL_CAPS[school]
    skill_val = _get_skill_value(school)
    if skill_val >= skill_cap:
        return
    cast_list = CAST_HOLDER.get(school, [])
    max_tier_skill = max((s["skill"] for s in cast_list), default=skill_cap)
    MOVE.update({"value": None, "full": 0})
    while not API.StopRequested and skill_val <= skill_cap:
        _pump()
        skill_cap = SPELL_CAPS[school]
        effective_cap = min(skill_cap, max_tier_skill)
        skill_val = _get_skill_value(school)
        if skill_val >= skill_cap:
            break

        if school in WEAPON_SCHOOLS:
            _update_gump()
            if not _train_step(school, cast_list, skill_val, place):
                break
            continue

        _heal_if_needed()
        _update_gump()
        _check_mana()

        casted = False
        for spell in cast_list:
            if skill_val < spell["skill"] and skill_val < effective_cap:
                if "buff" in spell and spell["buff"] and API.BuffExists(spell["buff"]):
                    _wait(2.0)
                    casted = True
                    break
                _cast_spell(spell["spell"])
                _wait(spell["wait"] / 1000.0)
                _update_gump()
                casted = True
                break
        if not casted:
            _wait(0.25)
            break
    if school in WEAPON_SCHOOLS and API.Player.InWarMode:
        API.SetWarMode(False)


# Start button callback: read caps and begin training.
def _on_start():
    global RUNNING
    for name, tb in TEXT_INPUTS.items():
        try:
            SPELL_CAPS[name] = int(tb.Text.strip()) if tb.Text else 0
        except ValueError:
            SPELL_CAPS[name] = 0
    UI["rebuild"] = True    # _pump() redraws; never dispose a window inside its own click
    if any(v > 0 for v in SPELL_CAPS.values()):
        RUNNING = True


# ---- window (style "A Midnight", compact) ----
# Layout is written in units; S() turns units into pixels at the window scale
# (12-unit text = 18px at 100%).
def S(v):
    return int(round(v * int(UI["scale"]) / 100.0 * BASE))


def _pget(key, default):
    try:
        v = API.GetPersistentVar(key, "", API.PersistentVar.Char)
        return default if v in (None, "") else v
    except Exception:
        return default


def _pset(key, val):
    try:
        API.SavePersistentVar(key, str(val), API.PersistentVar.Char)
    except Exception:
        pass


def _load_ui():
    try:
        s = int(float(_pget(KEY_SCALE, "100")))
    except Exception:
        s = 100
    s = SCALE_MIN + int(round((s - SCALE_MIN) / float(SCALE_STEP))) * SCALE_STEP
    UI["scale"] = max(SCALE_MIN, min(SCALE_MAX, s))
    p = _pget(KEY_POS, "")
    if "," in p:
        try:
            x, y = p.split(",", 1)
            UI["pos"] = (int(x), int(y))
        except Exception:
            pass


def _fill(g, x, y, w, h, color):
    b = API.Gumps.CreateGumpColorBox(1.0, color)
    b.SetRect(S(x), S(y), S(w), S(h))
    g.Add(b)
    return b


def _label(g, text, x, y, size=12, color=C_TEXT, w=None, align="left"):
    if w is None:
        c = API.Gumps.CreateGumpTTFLabel(str(text) or " ", S(size), color)
        c.SetPos(S(x), S(y))
    else:
        c = API.Gumps.CreateGumpTTFLabel(str(text) or " ", S(size), color,
                                         aligned=align, maxWidth=S(w))
        c.SetRect(S(x), S(y), S(w), S(size + 4))
    try:
        c.SetAcceptMouseInput(False)
    except Exception:
        pass
    g.Add(c)
    return c


def _button(g, text, x, y, w, h, cb, color=None):
    _fill(g, x, y, w, h, C_BTN_BORDER)
    face = _fill(g, x + 0.6, y + 0.6, w - 1.2, h - 1.2, color or C_BTN)
    _label(g, text, x, y + (h - 12) / 2.0 - 1.5, 12, C_BTN_TEXT, w, "center")
    API.Gumps.AddControlOnClick(face, cb)
    return face


def _box(g, text, x, y, w, h=20):
    _fill(g, x, y, w, h, C_INPUT)
    t = API.Gumps.CreateGumpTextBox(str(text), S(w), S(h), False, S(12))
    t.SetPos(S(x + 3), S(y + 1))
    g.Add(t)
    return t


def _change_scale(step):
    new = max(SCALE_MIN, min(SCALE_MAX, int(UI["scale"]) + step * SCALE_STEP))
    if new == int(UI["scale"]):
        return
    UI["scale"] = new
    _pset(KEY_SCALE, new)
    UI["keep_typed"] = True
    UI["rebuild"] = True    # _pump() rebuilds; never dispose a window inside its own click


def _window_open():
    g = CONTROL_GUMP
    try:
        return g is not None and not g.IsDisposed
    except Exception:
        return False


def _save_pos():
    if _window_open():
        try:
            p = (int(CONTROL_GUMP.GetX()), int(CONTROL_GUMP.GetY()))
            if p != UI["pos"]:
                UI["pos"] = p
                _pset(KEY_POS, "%d,%d" % p)
        except Exception:
            pass


# Render or refresh the gump UI.
# While training the window is built once and its values are refreshed in place;
# it is rebuilt only when the view changes, the scale changes or it was closed.
def _update_gump(force=False):
    global CONTROL_GUMP, TEXT_INPUTS, STATUS_LABELS
    to_train = [k for k, v in SPELL_CAPS.items() if v > 0]
    mode = ("train",) + tuple(to_train) if to_train else ("setup",)
    if not force and to_train and UI["mode"] == mode and _window_open():
        for school, (label, bar) in UI["rows"].items():
            current_skill = _get_skill_value(school)
            cap = SPELL_CAPS[school]
            try:
                label.SetText(f"{current_skill:.1f} / {cap}")
                bar.SetProgress(int(current_skill * 10), max(1, int(cap * 10)))
            except Exception:
                pass
        return

    typed = {}
    keep_typed = UI["keep_typed"]
    UI["keep_typed"] = False
    if keep_typed and UI["mode"] == ("setup",) and mode == ("setup",):
        for name, tb in TEXT_INPUTS.items():     # keep what was typed across a rescale
            try:
                typed[name] = tb.Text
            except Exception:
                pass
    _save_pos()
    if CONTROL_GUMP:
        try:
            if not CONTROL_GUMP.IsDisposed:
                CONTROL_GUMP.Dispose()
        except Exception:
            pass
        CONTROL_GUMP = None
    TEXT_INPUTS = {}
    STATUS_LABELS = []
    UI["rows"] = {}

    G = API.Gumps
    g = G.CreateGump(True, True, True)
    edge = G.CreateGumpColorBox(1.0, C_BORDER)
    g.Add(edge)
    bg = G.CreateGumpColorBox(1.0, BG)
    g.Add(bg)
    inner = W - 2 * PAD
    half = (inner - GAP) / 2.0

    y = PAD
    _label(g, "Caster Trainer", PAD, y, 15, C_TITLE)
    _label(g, "by Dorana", PAD + 124, y + 4, 11, C_DIM)
    # scale control, top right:  [-] 100% [+]
    _button(g, "-", W - PAD - 84, y, 22, 20, lambda: _change_scale(-1))
    _label(g, "%d%%" % int(UI["scale"]), W - PAD - 60, y + 2, 11, C_DIM, 36, "center")
    _button(g, "+", W - PAD - 22, y, 22, 20, lambda: _change_scale(1))
    y += 24

    if to_train:
        _label(g, "Training", PAD, y, 12, C_HEAD)
        y += 17
        for school in to_train:
            current_skill = _get_skill_value(school)
            cap = SPELL_CAPS[school]
            _fill(g, PAD, y, inner, 20, C_ROW)
            _label(g, school, PAD + 4, y + 3, 12, C_DIM, 86)
            bar = G.CreateGumpSimpleProgressBar(S(inner - 180), max(4, S(5)), C_BAR_BG, C_BAR_FG,
                                                int(current_skill * 10), max(1, int(cap * 10)))
            bar.SetPos(S(PAD + 94), S(y + 7.5))
            g.Add(bar)
            label = _label(g, f"{current_skill:.1f} / {cap}", PAD + 4, y + 3, 12, C_TEXT,
                           inner - 8, "right")
            STATUS_LABELS.append(label)
            UI["rows"][school] = (label, bar)
            y += 22
    else:
        _label(g, "Train to (blank = skip)", PAD, y, 12, C_HEAD)
        y += 17
        bxw = 38
        for n, school in enumerate(SPELL_SCHOOLS):
            x = PAD + (n % 2) * (half + GAP)
            _fill(g, x, y, half - bxw - 2, 20, C_ROW)
            _label(g, school, x + 4, y + 3, 12, C_DIM, half - bxw - 10)
            _label(g, f"{_get_skill_value(school):.1f}", x + 4, y + 3, 12, C_TEXT,
                   half - bxw - 10, "right")
            text = typed.get(school, "" if SPELL_CAPS[school] <= 0 else str(SPELL_CAPS[school]))
            tb = _box(g, text, x + half - bxw, y, bxw, 20)
            tb.NumbersOnly = True
            TEXT_INPUTS[school] = tb
            if n % 2 == 1:
                y += 22
        # Start takes the free last slot of the grid
        _button(g, "Start", PAD + half + GAP, y, half, 20, _on_start, C_ON)
        y += 20

    y += PAD
    edge.SetRect(0, 0, S(W), S(y))
    bg.SetRect(1, 1, S(W) - 2, S(y) - 2)
    g.SetRect(int(UI["pos"][0]), int(UI["pos"][1]), S(W), S(y))   # screen position is not scaled
    G.AddGump(g)
    CONTROL_GUMP = g
    UI["mode"] = mode


# Keep the window responsive: run button callbacks and pending redraws.
def _pump():
    try:
        API.ProcessCallbacks()
    except Exception:
        pass
    if UI["rebuild"]:
        UI["rebuild"] = False
        _update_gump(force=True)
    if time.time() >= UI["next_pos"]:
        UI["next_pos"] = time.time() + 1.0
        _save_pos()


# Pause that keeps clicks responsive (replaces plain API.Pause during long waits).
def _wait(seconds):
    end = time.time() + seconds
    while not API.StopRequested:
        _pump()
        left = end - time.time()
        if left <= 0:
            return
        API.Pause(min(0.05, left))


# Main loop for the script.
def _run():
    global PLAYER, TARGET_WEAPON, RUNNING
    _load_ui()
    _update_gump()
    PLAYER = API.Player

    while not RUNNING and not API.StopRequested:
        _wait(0.5)
    _update_gump()

    _setup_spells()

    if (_needs_weapon_for_chivalry() or _needs_weapon_for_spellweaving()
            or _needs_weapon_for_moves()):
        TARGET_WEAPON = _prompt_weapon()

    for place in range(len(PLACES)):
        for school in CAST_HOLDER.keys():
            if place and school not in WEAPON_SCHOOLS:
                continue            # these are done at home, in the first pass
            _equip_weapon_if_needed(school)
            _train_skill(school, place)
            _update_gump()


_run()
