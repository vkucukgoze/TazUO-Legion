# ============================================================================
# _Healer.py - Healer module of Ultimate (driven by _panel_host; ported from legion_healer)
#
# Skill-gated all-scenario healer. No loop, no gump, no waits: the host calls
# the STEPS every tick and every target / cast / bandage / potion goes through
# the arbiter _panel_core (see its header for the engine interface).
#
# Smart spell pick: casts the WEAKEST spell that does the job.
#   Heal : Heal if its estimated heal covers the missing HP, else Greater Heal
#          (emergency always uses the strongest castable heal).
#   Cure : poison level (Lesser..Lethal) is read from the journal (read-only);
#          the weakest cure likely to succeed is cast. Arch Cure when several
#          friendlies nearby are poisoned or Cure keeps failing.
# Spellweaving / Mysticism (each has its own toggle, all skill-gated):
#   Gift of Renewal - heal-over-time (+ poison cure), 60 s memory per target.
#   Healing Stone   - kept in the backpack, used on yourself as instant heal
#                     and poison cure before potions and spells.
#   Cleansing Winds - poisoned AND low (heal + cure in one), and curse removal
#                     when Remove Curse can't be cast.
#
# Steps (priority, lower first):
#   30 self emergency + poison   40 pets      50 self heal
#   80 self curse                90 party / others   110 make a Healing Stone
# ============================================================================
API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
import time
core = globals().get("core")   # the shared _panel_core, injected by _panel_host

NAME = "Healer"

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
CFG = {
    # thresholds (percent of max HP) - saved per character
    "EMERGENCY_PCT": 35,
    "SPELL_PCT":     65,
    "BANDAGE_PCT":   90,
    "FRIEND_PCT":    80,
    "PET_PCT":       75,

    # ranges (tiles)
    "BANDAGE_RANGE":     2,      # real bandage range; the core also refuses beyond 2
    "RES_BANDAGE_RANGE": 2,
    "SPELL_RANGE":       10,

    # items
    "BANDAGE_GRAPHIC":     0x0E21,
    "HEAL_POTION_GRAPHIC": 0x0F0C, "HEAL_POTION_HUE": None,
    "CURE_POTION_GRAPHIC": 0x0F07, "CURE_POTION_HUE": None,

    # spells ("" = disabled)
    # Heal spells, WEAKEST -> STRONGEST. Chivalry: add "Close Wounds".
    "HEAL_SPELLS":     ["Heal", "Greater Heal"],
    "CURE_LESSER":     ["Cleanse by Fire", "Cure"],
    "CURE_GREATER":    ["Arch Cure"],
    "CURSE_SPELL":     "Remove Curse",
    "RESURRECT_SPELL": "Resurrection",

    # ---- Spellweaving / Mysticism ----
    "GOR_SPELL":    "Gift of Renewal",
    "GOR_PCT":      85,
    "GOR_RECAST":   60.0,
    "BUFF_GOR":     ["Gift of Renewal", "Gift Of Renewal"],
    "STONE_SPELL":   "Healing Stone",
    "STONE_GRAPHIC": 0x4078,
    "STONE_DELAY":   2.0,
    "STONE_CAST_MS": 2500,      # spell channel after casting Healing Stone
    "CW_SPELL":     "Cleansing Winds",

    # ---- smart spell selection ----
    "HEAL_COVER":            0.9,
    "ARCH_CURE_MIN_TARGETS": 2,
    "ARCH_CURE_RADIUS":      2,
    "CURE_ESCALATE_AFTER":   2,
    "CURE_MIN_CHANCE":       90,   # percent
    "POISON_MSG_WINDOW":     8.0,  # seconds of journal to look back
    "PLAYER_HP_GUESS":       120,
    "PET_HP_GUESS":          300,

    # ---- who counts as "anyone else" ----
    "OTHERS_NOTORIETY":      ["Innocent", "Ally"],
    "FRIENDS_AS_PARTY":      True,

    # buff names exactly as your buff bar shows them
    "BUFF_POISON": ["Poisoned", "Poison"],
    "BUFF_BLEED":  ["Bleeding", "Bleed"],
    "BUFF_MORTAL": ["Mortal Strike", "MortalStrike"],
    "BUFF_CURSE":  ["Curse"],

    # cooldowns (seconds)
    "POTION_DELAY":  10.5,
    "TICK":          0.25,     # journal cache lifetime
    "GROUP_SCAN":    1.0,      # party / others refresh

    # ---- runtime toggles ----
    "ENABLED":        True,
    "HEAL_SELF":      True,
    "EMERGENCY":      True,
    "CURE":           True,
    "CURSE":          True,
    "USE_BANDAGES":   True,
    "USE_SPELLS":     True,
    "USE_POTIONS":    True,
    "HEAL_PARTY":     True,
    "HEAL_OTHERS":    True,
    "RES_PLAYERS":    True,
    "HEAL_PETS":      True,
    "RES_PETS":       True,
    "SPELLS_ON_PETS": True,
    "SMART_SPELLS":   True,
    "LESSER_TOPUP":   True,
    "POISON_LEVEL":   True,
    "VERBOSE":        True,
    "GIFT_OF_RENEWAL": True,
    "HEALING_STONE":   True,
    "CLEANSING_WINDS": True,
    "AUTO_PETS":       True,   # mirrored to core.pet_cfg["auto"]
}

SPELL_MANA = {
    "Heal": 4, "Cure": 6, "Greater Heal": 11, "Arch Cure": 11,
    "Resurrection": 50,
    "Close Wounds": 10, "Cleanse by Fire": 10, "Remove Curse": 20,
    "Gift of Renewal": 14, "Healing Stone": 4, "Cleansing Winds": 20,
}

# heal ~= skill_value * multiplier + flat
HEAL_ESTIMATE = {
    "Heal":         ("Magery",   0.10, 1),
    "Greater Heal": ("Magery",   0.40, 1),
    "Close Wounds": ("Chivalry", 0.15, 7),
}

# Poison level messages. Index = level: 0 Lesser .. 4 Lethal
POISON_MSGS_SELF = [
    "you feel a bit nauseous",
    "you feel disoriented and nauseous",
    "you begin to feel pain throughout your body",
    "you feel extremely weak and are in severe pain",
    "you are in extreme pain, and require immediate aid",
]
POISON_MSGS_OTHER = [            # text follows the mobile's name
    "looks ill",
    "looks extremely ill",
    "stumbles around in confusion and pain",
    "is wracked with extreme pain",
    "begins to spasm uncontrollably",
]
POISON_NAMES = ["Lesser", "Regular", "Greater", "Deadly", "Lethal"]

# chance% = (10000 + skill*per_point - (level+1)*penalty) / 100
CURE_FORMULA = {
    "Cure":            ("Magery",   75, 3300),
    "Arch Cure":       ("Magery",   75, 1750),
    "Cleanse by Fire": ("Chivalry", 75, 2000),
}

# (CFG key, label) - order = order on screen
TOGGLES = [
    ("HEAL_SELF",      "Heal self"),
    ("EMERGENCY",      "Emergency heal"),
    ("CURE",           "Cure poison"),
    ("CURSE",          "Remove curse"),
    ("USE_BANDAGES",   "Use bandages"),
    ("USE_SPELLS",     "Use spells"),
    ("USE_POTIONS",    "Use potions"),
    ("HEAL_PARTY",     "Heal party"),
    ("HEAL_OTHERS",    "Heal others"),
    ("RES_PLAYERS",    "Res players"),
    ("HEAL_PETS",      "Heal pets"),
    ("RES_PETS",       "Res pets"),
    ("SPELLS_ON_PETS", "Spells on pets"),
    ("SMART_SPELLS",   "Smart spell pick"),
    ("LESSER_TOPUP",   "Lesser heal top-up"),
    ("POISON_LEVEL",   "Cure by poison level"),
    ("VERBOSE",        "Show spell choice"),
    ("GIFT_OF_RENEWAL", "Gift of Renewal"),
    ("HEALING_STONE",   "Healing Stone"),
    ("CLEANSING_WINDS", "Cleansing Winds"),
    ("AUTO_PETS",       "Auto-detect pets"),
]

# short labels for the 2-column tab
SHORT = {
    "HEAL_SELF": "Self", "EMERGENCY": "Emergency", "CURE": "Cure",
    "CURSE": "Curse", "USE_BANDAGES": "Bandages", "USE_SPELLS": "Spells",
    "USE_POTIONS": "Potions", "HEAL_PARTY": "Party", "HEAL_OTHERS": "Others",
    "RES_PLAYERS": "Res players", "HEAL_PETS": "Pets", "RES_PETS": "Res pets",
    "SPELLS_ON_PETS": "Pet spells", "SMART_SPELLS": "Smart pick",
    "LESSER_TOPUP": "Top-up", "POISON_LEVEL": "Poison lvl", "VERBOSE": "Verbose",
    "GIFT_OF_RENEWAL": "GoR", "HEALING_STONE": "Heal stone",
    "CLEANSING_WINDS": "Cl. Winds", "AUTO_PETS": "Auto pets",
}

PCT_KEYS = [
    ("EMERGENCY_PCT", "Emergency"),
    ("SPELL_PCT",     "Spell heal"),
    ("BANDAGE_PCT",   "Bandage"),
    ("FRIEND_PCT",    "Friends"),
    ("PET_PCT",       "Pets"),
]

# ("Skill", min) | [("Skill", min), ...] | None | False
SKILL_REQ = {
    "bandage_self":        ("Healing",    30),
    "bandage_player":      ("Healing",    30),
    "bandage_pet":         ("Veterinary", 30),
    "res_player_bandage":  ("Healing",    80),
    "res_pet_bandage":     ("Veterinary", 80),

    "heal_potion": None,
    "cure_potion": None,

    "spell:Heal":            ("Magery",   10),
    "spell:Greater Heal":    ("Magery",   60),
    "spell:Cure":            ("Magery",   40),
    "spell:Arch Cure":       ("Magery",   60),
    "spell:Resurrection":    ("Magery",   80),
    "spell:Close Wounds":    ("Chivalry", 30),
    "spell:Cleanse by Fire": ("Chivalry", 30),
    "spell:Remove Curse":    ("Chivalry", 30),
    "spell:Gift of Renewal": ("Spellweaving", 20),
    "spell:Healing Stone":   ("Mysticism",    20),
    "spell:Cleansing Winds": ("Mysticism",    58),
}

# persistence keys
TOGGLES_VAR = "LegionHealer_Toggles"      # "HEAL_SELF=1,CURE=0,..."
ENABLED_VAR = "LegionHealer_Enabled"
PCT_VAR     = "LegionHealer_Pct_"         # + key

# state
_gor_cast = {}     # serial -> time Gift of Renewal was last cast on it
_warned = set()
_cure_tries = {}   # serial -> lesser cures cast while still poisoned
_journal = {"t": 0.0, "entries": []}
_groups = {"party": [], "others": [], "t": 0.0}


# --------------------------------------------------------------------------- #
# HELPERS
# --------------------------------------------------------------------------- #
def now():
    return time.time()


def say(msg, hue=66):
    core.say(msg, hue)


def warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        say(msg, 33)


def has_buff(names):
    # Whole-title match: "Poison" must not hit "Poison Immunity",
    # "Curse" must not hit "Curse Weapon".
    return core.buff_active(names)


def me():
    return API.Player


def is_me(m):
    try:
        return m.Serial == API.Player.Serial
    except Exception:
        return False


def pct(m):
    try:
        if m.IsDead:
            return 0
        if not m.HitsMax or m.HitsMax <= 0:
            return 100              # hits not known yet: don't act on it
        return int(m.Hits * 100 / m.HitsMax)
    except Exception:
        return 100


def is_dead(m):
    return bool(getattr(m, "IsDead", False))


def dist(m):
    if is_me(m):
        return 0
    return getattr(m, "Distance", 0)


def poisoned(m):
    if is_me(m) and has_buff(CFG["BUFF_POISON"]):
        return True
    return bool(getattr(m, "IsPoisoned", False) or getattr(m, "Poisoned", False))


def get_mobile(serial):
    return core.mob(serial)


def find_item(graphic, hue=None):
    try:
        if hue is None:
            return API.FindType(graphic, API.Backpack)
        return API.FindType(graphic, API.Backpack, 1337, hue)   # 1337 = any range
    except Exception:
        return None


def _tgt(m):
    return "self" if is_me(m) else int(m.Serial)


def _active():
    return bool(CFG["ENABLED"]) and core.player_can_act()


def _who(m):
    if is_me(m):
        return "self"
    try:
        return str(getattr(m, "Name", "") or hex(m.Serial))
    except Exception:
        return "?"


# --------------------------------------------------------------------------- #
# SKILL CHECKS
# --------------------------------------------------------------------------- #
def skill_value(name):
    v = core.skill_value(name)
    if v is None and core.skills_ready():
        warn_once("skill:" + name, "Could not read skill '%s' - check the name" % name)
    return v


def skill_ok(key):
    req = SKILL_REQ.get(key, None)
    if req is None:
        return True
    if req is False:
        return False
    if isinstance(req, tuple):
        req = [req]
    for name, minimum in req:
        v = skill_value(name)
        if v is None:
            continue
        if v < minimum:
            return False
    return True


REPORT_WAIT_S = 10           # wait this long at most for the skill list
_report = {"done": False, "t0": 0}


def report_startup():
    on, off = [], []
    for k in sorted(SKILL_REQ):
        (on if skill_ok(k) else off).append(k)
    names = []
    for req in SKILL_REQ.values():
        for name, _m in ([req] if isinstance(req, tuple) else (req or [])):
            if name not in names:
                names.append(name)
    vals = []
    for name in names:
        v = core.skill_value(name)
        vals.append("%s %s" % (name, "?" if v is None else ("%.1f" % v)))
    if not core.skills_ready():
        say("Skills not loaded yet - nothing is disabled by skill for now", 43)
    say("Skills read: " + ", ".join(vals), 88)
    say("Enabled: " + (", ".join(on) if on else "none"), 68)
    say("Disabled by skill: " + (", ".join(off) if off else "none"), 43)


def _maybe_report():
    """Report once, when the client has your skills (or after REPORT_WAIT_S)."""
    if _report["done"]:
        return
    if core.skills_ready() or now() - _report["t0"] >= REPORT_WAIT_S:
        _report["done"] = True
        report_startup()
    else:
        core.skill_value("Healing")     # any read > 0 marks the skills as loaded


# --------------------------------------------------------------------------- #
# SMART SPELL SELECTION
# --------------------------------------------------------------------------- #
def my_mana():
    v = getattr(API.Player, "Mana", None)
    return 9999 if v is None else v


def can_cast(spell):
    """Skill high enough and enough mana (ignores the channels)."""
    return bool(spell) and skill_ok("spell:" + spell) and my_mana() >= SPELL_MANA.get(spell, 0)


def castable(spell):
    """Skill + mana AND the spell / cursor channels are free right now."""
    return can_cast(spell) and core.free("spell", "cursor")


def missing_hp(m, is_pet=False):
    try:
        hits, mx = m.Hits, max(1, m.HitsMax)
    except Exception:
        return 9999
    if is_me(m) or mx not in (25, 100):
        return mx - hits
    guess = CFG["PET_HP_GUESS"] if is_pet else CFG["PLAYER_HP_GUESS"]
    return guess * (mx - hits) / float(mx)


def heal_amount(spell):
    est = HEAL_ESTIMATE.get(spell)
    if not est:
        return 0
    skill, mult, flat = est
    v = skill_value(skill) or 0
    return v * mult + flat


def pick_heal(m, is_pet=False, emergency=False, lesser_only=False):
    """Return (spell, reason). Weakest spell that covers the need wins."""
    usable = [sp for sp in CFG["HEAL_SPELLS"] if can_cast(sp)]
    if is_pet:
        # Pets have big HP pools: the lesser heal (first in HEAL_SPELLS) is
        # never worth a cast on them - no top-ups, no smart-pick either.
        if lesser_only:
            return "", "no lesser heal on pets"
        usable = [sp for sp in usable if sp != CFG["HEAL_SPELLS"][0]]
    if not usable:
        return "", "no heal castable (skill/mana)"
    if lesser_only:
        sp = usable[0]
        if sp != CFG["HEAL_SPELLS"][0]:
            return "", "lesser heal not castable"
        return sp, "top-up"
    if emergency or not CFG["SMART_SPELLS"]:
        return usable[-1], "emergency" if emergency else "smart off"
    need = missing_hp(m, is_pet)
    for sp in usable:
        if heal_amount(sp) >= need * CFG["HEAL_COVER"]:
            return sp, "need ~%d, heals ~%d" % (need, heal_amount(sp))
    return usable[-1], "need ~%d, strongest" % need


def _xy_dist(a, b):
    try:
        return max(abs(a.X - b.X), abs(a.Y - b.Y))
    except Exception:
        return 99


def poisoned_near(target):
    """Friendly poisoned mobiles (incl. you) within Arch Cure radius of target."""
    serials = core.pet_serials() + _groups["party"] + _groups["others"]
    mobs = [me()] + [get_mobile(s) for s in serials]
    n = 0
    for m in mobs:
        if m and not is_dead(m) and poisoned(m) and _xy_dist(m, target) <= CFG["ARCH_CURE_RADIUS"]:
            n += 1
    return n


def _recent_journal():
    """Journal entries from the last few seconds, cached briefly. Read-only."""
    if now() - _journal["t"] < CFG["TICK"]:
        return _journal["entries"]
    try:
        ents = list(API.GetJournalEntries(CFG["POISON_MSG_WINDOW"]) or [])
    except Exception as e:
        warn_once("journal", "Journal read failed (%s) - cure by poison level off" % e)
        ents = []
    _journal["t"], _journal["entries"] = now(), ents
    return ents


def poison_level(m):
    """0-4 from the newest matching journal message, or None if unknown."""
    if not CFG["POISON_LEVEL"]:
        return None
    mine = is_me(m)
    name = str(getattr(m, "Name", "") or "").lower()
    if not mine and not name:
        return None
    best_t, level = None, None
    for i, e in enumerate(_recent_journal()):
        text = str(getattr(e, "Text", "") or "").lower()
        if not text:
            continue
        found = None
        if mine:
            for lv, phrase in enumerate(POISON_MSGS_SELF):
                if phrase in text:
                    found = lv
        else:
            for lv, phrase in enumerate(POISON_MSGS_OTHER):
                if (name + " " + phrase) in text:
                    found = lv             # later phrases win ("extremely ill")
        if found is None:
            continue
        t = getattr(e, "Time", None) or i  # newest message wins
        try:
            newer = best_t is None or t >= best_t
        except Exception:
            newer = True
        if newer:
            best_t, level = t, found
    return level


def cure_chance(spell, level):
    f = CURE_FORMULA.get(spell)
    if not f:
        return None
    skill, per_point, penalty = f
    v = skill_value(skill) or 0
    return (10000 + v * per_point - (level + 1) * penalty) / 100.0


def pick_cure(m):
    """Return (spell, reason). Weakest cure that will do the job."""
    lesser = [sp for sp in CFG["CURE_LESSER"] if can_cast(sp)]
    greater = [sp for sp in CFG["CURE_GREATER"] if can_cast(sp)]
    if not CFG["SMART_SPELLS"]:
        allc = lesser + greater
        return (allc[0], "smart off") if allc else ("", "no cure castable")
    if not (lesser or greater):
        return "", "no cure castable"

    near = poisoned_near(m)
    if greater and near >= CFG["ARCH_CURE_MIN_TARGETS"]:
        return greater[0], "%d poisoned nearby" % near

    tries = _cure_tries.get(m.Serial, 0)
    escalate = greater and tries >= CFG["CURE_ESCALATE_AFTER"]

    lvl = poison_level(m)
    if lvl is not None and not escalate:
        lname = POISON_NAMES[lvl]
        best, best_ch = None, -1
        for sp in lesser + greater:               # weakest first
            ch = cure_chance(sp, lvl)
            if ch is None:
                continue
            if ch >= CFG["CURE_MIN_CHANCE"]:
                return sp, "%s poison, ~%d%%" % (lname, min(ch, 100))
            if ch > best_ch:
                best, best_ch = sp, ch
        if best:
            return best, "%s poison, best ~%d%%" % (lname, max(best_ch, 0))

    if escalate:
        return greater[0], "lesser failed %dx" % tries
    if lesser:
        return lesser[0], "level unknown"
    return greater[0], "only greater castable"


def track_poison(m):
    """Forget escalation once a mobile is clean."""
    if m and not poisoned(m):
        _cure_tries.pop(m.Serial, None)


# --------------------------------------------------------------------------- #
# ACTIONS (all through core, none blocks)
# --------------------------------------------------------------------------- #
def bandage_possible(m, key, max_range):
    """Could a bandage be used at all (ignoring the bandage channel)?"""
    return (CFG["USE_BANDAGES"] and skill_ok(key) and dist(m) <= max_range
            and bool(core.find_bandage()))


def bandage(m, key):
    if not (CFG["USE_BANDAGES"] and skill_ok(key)):
        return False
    if not core.in_bandage_range(_tgt(m), min(CFG["BANDAGE_RANGE"], core.BANDAGE_RANGE)):
        return False
    if not core.free("bandage", "cursor") or not core.find_bandage():
        return False
    return core.bandage(_tgt(m), label="Bandage -> %s" % _who(m))


def potion(graphic, hue, key, label="Potion"):
    if not (CFG["USE_POTIONS"] and skill_ok(key)):
        return False
    if not core.free("potion"):
        return False
    item = find_item(graphic, hue)
    if not item:
        return False
    return core.use_item(item.Serial, "potion", int(CFG["POTION_DELAY"] * 1000), label=label)


def cast(spell, m, on_done=None, on_fail=None):
    if not (CFG["USE_SPELLS"] and spell):
        return False
    if not castable(spell):
        return False
    if dist(m) > CFG["SPELL_RANGE"]:
        return False
    return core.cast(spell, _tgt(m), on_done=on_done, on_fail=on_fail,
                     label="%s -> %s" % (spell, _who(m)))


def cast_heal(m, is_pet=False, emergency=False, lesser_only=False):
    """Smart heal on m (self, player or pet). True if the cast was started."""
    sp, why = pick_heal(m, is_pet, emergency, lesser_only)
    if sp and cast(sp, m):
        if CFG["VERBOSE"]:
            say("%s -> %s (%s)" % (sp, _who(m), why), 68)
        return True
    return False


def cure(m):
    """Cure poison on m (self: stone / potion first). True if started."""
    if not CFG["CURE"]:
        return False
    mine = is_me(m)
    if mine and use_healing_stone("cure"):
        return True
    if mine and potion(CFG["CURE_POTION_GRAPHIC"], CFG["CURE_POTION_HUE"], "cure_potion",
                       "Cure potion"):
        say("Cure potion", 68)
        return True
    # Poisoned AND hurt: Cleansing Winds does both in one cast.
    if pct(m) < CFG["SPELL_PCT"] and cleansing_winds(m, "poison + low HP"):
        return True
    sp, why = pick_cure(m)
    if sp:
        serial = m.Serial
        def _counted(sp=sp, serial=serial):
            if sp in CFG["CURE_LESSER"]:
                _cure_tries[serial] = _cure_tries.get(serial, 0) + 1
        if cast(sp, m, on_done=_counted):
            if CFG["VERBOSE"]:
                say("%s -> %s (%s)" % (sp, _who(m), why), 68)
            return True
    # No normal cure castable: Gift of Renewal also cures poison.
    if not sp and gift_of_renewal(m, "poison"):
        return True
    return False


# ---- Spellweaving: Gift of Renewal (heal over time) ----
def has_gor(m):
    if is_me(m) and has_buff(CFG["BUFF_GOR"]):
        return True
    t = _gor_cast.get(m.Serial)
    return t is not None and now() - t < CFG["GOR_RECAST"]


def gift_of_renewal(m, why="", force=False):
    """Cast Gift of Renewal if the target doesn't have it yet (60 s memory).
    Normally only below GOR_PCT; why="poison" uses it as a cure; force=True
    (manual button) skips the toggle and the HP gate."""
    if not force and not CFG["GIFT_OF_RENEWAL"]:
        return False
    if has_gor(m):
        return False
    if not force and why != "poison" and pct(m) >= CFG["GOR_PCT"]:
        return False
    serial = m.Serial
    if cast(CFG["GOR_SPELL"], m, on_fail=lambda: _gor_cast.pop(serial, None)):
        _gor_cast[serial] = now()
        if CFG["VERBOSE"]:
            say("%s -> %s%s" % (CFG["GOR_SPELL"], _who(m),
                                " (%s)" % why if why else ""), 68)
        return True
    return False


# ---- Mysticism: Healing Stone (self only: heals and cures poison) ----
def use_healing_stone(why="heal"):
    """Instant self-heal / cure from the stone in the backpack (if any)."""
    if not CFG["HEALING_STONE"] or not core.free("stone"):
        return False
    stone = find_item(CFG["STONE_GRAPHIC"])
    if not stone:
        return False
    if not core.use_item(stone.Serial, "stone", int(CFG["STONE_DELAY"] * 1000),
                         label="Healing Stone (%s)" % why):
        return False
    if CFG["VERBOSE"]:
        say("Healing Stone used (%s)" % why, 68)
    return True


def maintain_healing_stone():
    """Make a new stone when there is none, but only while safe."""
    if not (CFG["HEALING_STONE"] and CFG["USE_SPELLS"]):
        return False
    p = me()
    if poisoned(p) or pct(p) < CFG["SPELL_PCT"]:
        return False
    sp = CFG["STONE_SPELL"]
    if not castable(sp):
        return False
    if find_item(CFG["STONE_GRAPHIC"]):
        return False
    if core.cast(sp, None, recovery_ms=CFG["STONE_CAST_MS"], label="Healing Stone (create)"):
        if CFG["VERBOSE"]:
            say("Healing Stone created", 68)
        return True
    return False


# ---- Mysticism: Cleansing Winds (heal + cure + curse) ----
def cw_usable():
    return CFG["CLEANSING_WINDS"] and castable(CFG["CW_SPELL"])


def cleansing_winds(m, why="manual"):
    """Cleansing Winds on m. True if the cast was started."""
    if not cw_usable():
        return False
    serial = m.Serial
    if cast(CFG["CW_SPELL"], m, on_done=lambda: _cure_tries.pop(serial, None)):
        if CFG["VERBOSE"]:
            say("%s -> %s (%s)" % (CFG["CW_SPELL"], _who(m), why), 68)
        return True
    return False


# --------------------------------------------------------------------------- #
# GROUPS
# --------------------------------------------------------------------------- #
def party_serials():
    out = []
    try:
        out += list(API.GetPartyMemberSerials() or [])
    except Exception as e:
        warn_once("party", "Party read failed (%s)" % e)
    if CFG["FRIENDS_AS_PARTY"]:
        try:
            out += list(API.GetAllFriends() or [])
        except Exception:
            pass
    mine = API.Player.Serial
    seen, res = set(core.pet_serials()), []
    for s in out:
        if s and s != mine and s not in seen:
            seen.add(s)
            res.append(s)
    return res


def other_serials(exclude):
    """Nearby players (alive or ghost) not already covered."""
    try:
        mobs = API.GetAllMobiles(distance=CFG["SPELL_RANGE"], isHuman=True) or []
    except Exception as e:
        warn_once("others", "Mobile scan failed (%s) - 'Heal others' off" % e)
        return []
    allowed = [n.lower() for n in CFG["OTHERS_NOTORIETY"]]
    mine = API.Player.Serial
    res = []
    for m in mobs:
        s = getattr(m, "Serial", 0)
        if not s or s == mine or s in exclude:
            continue
        noto = str(getattr(m, "Notoriety", "")).lower()
        if any(a in noto for a in allowed):
            res.append(s)
    return res


def refresh_groups(force=False):
    if not force and now() - _groups["t"] < CFG["GROUP_SCAN"]:
        return
    _groups["t"] = now()
    _groups["party"] = party_serials()
    _groups["others"] = other_serials(set(core.pet_serials()) | set(_groups["party"]))


def heal_group(serials, is_pet):
    """Players: res -> cure -> heal -> Gift of Renewal -> bandage (lowest first)."""
    band_key = "bandage_pet" if is_pet else "bandage_player"
    res_key  = "res_pet_bandage" if is_pet else "res_player_bandage"
    res_on   = CFG["RES_PETS"] if is_pet else CFG["RES_PLAYERS"]
    thresh   = CFG["PET_PCT"] if is_pet else CFG["FRIEND_PCT"]
    spells_ok = CFG["SPELLS_ON_PETS"] or not is_pet

    mobs = []
    for s in serials:
        m = get_mobile(s)
        if m and dist(m) <= CFG["SPELL_RANGE"]:
            mobs.append(m)
    if not mobs:
        return False

    if res_on:
        for m in mobs:
            if is_dead(m):
                if dist(m) <= CFG["RES_BANDAGE_RANGE"] and bandage(m, res_key):
                    say("Res bandage: " + str(getattr(m, "Name", "")), 68)
                    return True
                if not is_pet and cast(CFG["RESURRECT_SPELL"], m):
                    return True

    alive = [m for m in mobs if not is_dead(m)]
    for m in alive:
        track_poison(m)

    if CFG["CURE"] and spells_ok:
        for m in alive:
            if poisoned(m) and cure(m):
                return True

    alive.sort(key=pct)
    for m in alive:
        if pct(m) >= thresh:
            continue
        if spells_ok and pct(m) < CFG["SPELL_PCT"] and cast_heal(m, is_pet):
            return True
        if spells_ok and gift_of_renewal(m):
            return True
        if dist(m) <= CFG["BANDAGE_RANGE"] and bandage(m, band_key):
            return True
        if (spells_ok and CFG["LESSER_TOPUP"]
                and not bandage_possible(m, band_key, CFG["BANDAGE_RANGE"])
                and cast_heal(m, is_pet, lesser_only=True)):
            return True
    return False


# --------------------------------------------------------------------------- #
# STEPS
# --------------------------------------------------------------------------- #
def step_self_urgent():
    """Emergency heal (stone / potion / strongest heal), then poison cure."""
    _maybe_report()
    if not _active() or not CFG["HEAL_SELF"]:
        return False
    p = me()
    hp = pct(p)
    mortal = has_buff(CFG["BUFF_MORTAL"])
    track_poison(p)

    if CFG["EMERGENCY"] and hp <= CFG["EMERGENCY_PCT"] and not mortal:
        if use_healing_stone("emergency"):
            return True
        if potion(CFG["HEAL_POTION_GRAPHIC"], CFG["HEAL_POTION_HUE"], "heal_potion",
                  "Heal potion"):
            say("Emergency heal potion", 33)
            return True
        if cast_heal(p, emergency=True):
            return True

    if poisoned(p) and cure(p):
        return True
    return False


def step_pets():
    """Pets: res -> bandage -> Gift of Renewal -> cure -> heal (lowest HP first)."""
    if not _active() or not CFG["HEAL_PETS"]:
        return False
    try:
        pets = [m for m in (core.scan_pets() or []) if dist(m) <= CFG["SPELL_RANGE"]]
    except Exception:
        pets = []
    if not pets:
        return False
    spells_ok = CFG["SPELLS_ON_PETS"]
    thresh = CFG["PET_PCT"]

    # a) resurrect
    if CFG["RES_PETS"]:
        for m in pets:
            if is_dead(m):
                # Pets are only resurrected with a bandage (Veterinary);
                # the Magery Resurrection spell is for players.
                if dist(m) <= CFG["RES_BANDAGE_RANGE"] and bandage(m, "res_pet_bandage"):
                    say("Res bandage: " + core.pet_name(m), 68)
                    return True

    alive = [m for m in pets if not is_dead(m)]
    if not alive:
        return False
    for m in alive:
        track_poison(m)
    alive.sort(key=pct)

    # b) bandage (also cures poison with Veterinary)
    for m in alive:
        if (pct(m) < thresh or poisoned(m)) and dist(m) <= CFG["BANDAGE_RANGE"] \
                and bandage(m, "bandage_pet"):
            return True

    if not spells_ok:
        return False

    # c) Gift of Renewal
    for m in alive:
        if pct(m) < thresh and gift_of_renewal(m):
            return True

    # d) cure
    if CFG["CURE"]:
        for m in alive:
            if poisoned(m) and cure(m):
                return True

    # e) heal
    for m in alive:
        if pct(m) >= thresh:
            continue
        if pct(m) < CFG["SPELL_PCT"] and cast_heal(m, True):
            return True
        if (CFG["LESSER_TOPUP"]
                and not bandage_possible(m, "bandage_pet", CFG["BANDAGE_RANGE"])
                and cast_heal(m, True, lesser_only=True)):
            return True
    return False


def step_self_heal():
    """Bleed bandage, spell heal (stone first), GoR, bandage, lesser top-up."""
    if not _active() or not CFG["HEAL_SELF"]:
        return False
    if has_buff(CFG["BUFF_MORTAL"]):
        return False
    p = me()
    hp = pct(p)

    if has_buff(CFG["BUFF_BLEED"]) and bandage(p, "bandage_self"):
        return True

    if hp < CFG["SPELL_PCT"]:
        if use_healing_stone():
            return True
        if cast_heal(p):
            return True
    if gift_of_renewal(p):
        return True
    if hp < CFG["BANDAGE_PCT"]:
        if bandage(p, "bandage_self"):
            return True
        # No bandage possible at all (none left / skill / disabled)? Top up
        # with the lesser heal only - never the greater one for small damage.
        if (CFG["LESSER_TOPUP"] and not bandage_possible(p, "bandage_self", 99)
                and cast_heal(p, lesser_only=True)):
            return True
    return False


def step_self_curse():
    """Remove Curse, or Cleansing Winds if Remove Curse can't be cast."""
    if not _active() or not CFG["HEAL_SELF"] or not CFG["CURSE"]:
        return False
    if not has_buff(CFG["BUFF_CURSE"]):
        return False
    p = me()
    if cast(CFG["CURSE_SPELL"], p):
        return True
    if not can_cast(CFG["CURSE_SPELL"]) and cleansing_winds(p, "curse"):
        return True
    return False


def step_group():
    """Party (+friends) first, then other nearby players."""
    if not _active():
        return False
    if not (CFG["HEAL_PARTY"] or CFG["HEAL_OTHERS"]):
        return False
    refresh_groups()
    if CFG["HEAL_PARTY"] and heal_group(_groups["party"], False):
        return True
    if CFG["HEAL_OTHERS"] and heal_group(_groups["others"], False):
        return True
    return False


def step_idle_stone():
    """Create a Healing Stone when there is none and it is safe."""
    if not _active():
        return False
    return maintain_healing_stone()


STEPS = [
    (30, "Self: emergency+poison", step_self_urgent),
    (40, "Pets", step_pets),
    (50, "Self: heal", step_self_heal),
    (80, "Self: curse", step_self_curse),
    (90, "Party/others", step_group),
    (110, "Healing Stone", step_idle_stone),
]


# --------------------------------------------------------------------------- #
# SETTINGS
# --------------------------------------------------------------------------- #
_TOGGLE_KEYS = [k for k, _ in TOGGLES]


def _val(key):
    if key == "AUTO_PETS":
        return bool(core.pet_cfg.get("auto", CFG["AUTO_PETS"]))
    return CFG.get(key)


def _save_toggles():
    core.pset(TOGGLES_VAR, ",".join("%s=%d" % (k, 1 if _val(k) else 0) for k in _TOGGLE_KEYS))


def load():
    """Saved toggles, ENABLED and thresholds (per character)."""
    keys = set(_TOGGLE_KEYS)
    saw_auto = False
    for part in str(core.pget(TOGGLES_VAR, "")).split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k in keys:
                CFG[k] = v.strip() == "1"
                if k == "AUTO_PETS":
                    saw_auto = True
    if saw_auto:
        core.pet_cfg["auto"] = CFG["AUTO_PETS"]
    else:
        CFG["AUTO_PETS"] = bool(core.pet_cfg.get("auto", True))
    CFG["ENABLED"] = core.pget_bool(ENABLED_VAR, True)
    for key, _ in PCT_KEYS:
        CFG[key] = _clamp_pct(core.pget_int(PCT_VAR + key, CFG[key]))
    if not core.known_pets:
        try:
            core.load_pets()
        except Exception:
            pass
    _report["t0"] = now()
    _maybe_report()


def on_stop():
    pass


def _clamp_pct(v):
    try:
        v = int(round(float(v) / 5.0)) * 5
    except Exception:
        v = 50
    return max(5, min(100, v))


# --------------------------------------------------------------------------- #
# PUBLIC HELPERS (other engines / host)
# --------------------------------------------------------------------------- #
def get(key):
    return _val(key)


def is_enabled():
    return bool(CFG["ENABLED"])


def set_toggle(key, value):
    value = bool(value)
    if key == "ENABLED":
        CFG["ENABLED"] = value
        core.pset(ENABLED_VAR, "1" if value else "0")
    else:
        CFG[key] = value
        if key == "AUTO_PETS":
            core.pet_cfg["auto"] = value
        if key in _TOGGLE_KEYS:
            _save_toggles()
    core.request_redraw()
    return value


def adjust_pct(key, delta):
    old = CFG.get(key, 50)
    new = _clamp_pct(old + delta)
    CFG[key] = new
    core.pset(PCT_VAR + key, new)
    core.request_redraw()
    return new


def toggle_enabled():
    on = set_toggle("ENABLED", not CFG["ENABLED"])
    say("Healer " + ("ON" if on else "OFF"), 68 if on else 33)


def _flip(key):
    set_toggle(key, not _val(key))


def _add_pet_target():
    """Runs from the host queue (RequestTarget waits for the click)."""
    say("Target a pet to add.", 66)
    try:
        s = API.RequestTarget(10)
    except Exception:
        s = 0
    if not s:
        return
    m = get_mobile(s)
    name = ""
    try:
        name = str(m.Name or "") if m else ""
    except Exception:
        name = ""
    if core.add_pet(s, name):
        say("Pet added: %s (%d)" % (name or hex(int(s)), len(core.pet_serials())), 68)
        try:
            core.scan_pets(True)
        except Exception:
            pass
    else:
        say("Not added (already known or yourself)", 43)
    core.request_redraw()


def clear_pets():
    core.clear_pets()
    say("Pet list cleared", 43)
    core.request_redraw()


_add_pet_cb = core.queue(_add_pet_target)


def _toggle_cb(key):
    return lambda: _flip(key)


def _pct_cb(key, delta):
    return lambda: adjust_pct(key, delta)


ACTIONS = ([("healer_enabled", "Healer", "Healer ON/OFF", toggle_enabled)]
           + [("healer_" + k.lower(), "Healer", label, _toggle_cb(k)) for k, label in TOGGLES]
           + [("healer_add_pet", "Healer", "Add pet (target)", _add_pet_cb),
              ("healer_clear_pets", "Healer", "Clear pets", clear_pets)])

# Main menu: the big global ON/OFF button, and colours for pinned toggles.
MASTER = (is_enabled, toggle_enabled)
DEFAULT_PINS = []
_AID_KEY = dict(("healer_" + k.lower(), k) for k, _l in TOGGLES)


def action_state(aid):
    if aid == "healer_enabled":
        return bool(CFG["ENABLED"])
    k = _AID_KEY.get(aid)
    return bool(_val(k)) if k else None


# --------------------------------------------------------------------------- #
# TAB
# --------------------------------------------------------------------------- #
def build_tab(ui):
    # [Healer: ON] [Add pet] [Clear pets (n)]
    ui.grid([ui.toggle_item("Healer", CFG["ENABLED"], toggle_enabled, "healer_enabled"),
             ("Add pet", _add_pet_cb, None, "healer_add_pet"),
             ("Clear pets (%d)" % len(core.pet_serials()), clear_pets, None,
              "healer_clear_pets")], cols=3)
    ui.heading("Options")
    ui.toggles([(SHORT.get(k, label), bool(_val(k)), _toggle_cb(k), "healer_" + k.lower())
                for k, label in TOGGLES], cols=3)
    ui.heading("Thresholds")
    ui.steppers([(label, "%d%%" % CFG[key], _pct_cb(key, -5), _pct_cb(key, 5))
                 for key, label in PCT_KEYS], cols=2)


def tab_signature():
    return ((bool(CFG["ENABLED"]),)
            + tuple(bool(_val(k)) for k in _TOGGLE_KEYS)
            + tuple(CFG[k] for k, _ in PCT_KEYS)
            + (len(core.pet_serials()),))


def refresh_tab():
    pass
