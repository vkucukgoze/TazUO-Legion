# ============================================================================
# _Melee.py - Melee module of Ultimate (driven by _panel_host;
#             ported from Chiv_Melee_Attack_Script.py)
#
# Auto-Melee (master ON/OFF, starts OFF each run):
#   * attacks the nearest enemy (gray, criminal, enemy, murderer), never your
#     pets, friends or the summons / names / bodies in the ignore lists
#   * Honor (virtue) on each new, undamaged target before the first attack
#   * keeps Enemy of One, Divine Fury, Consecrate Weapon up, uses Onslaught
#   * weapon special move by weapon type: the area move at N+ enemies, otherwise
#     the single-target move; optional Lightning Strike / Momentum Strike
#   * Evasion / Confidence when hurt
#   * trapped pouch when you are really paralyzed (checks the buff bar)
# Close Wounds, Cleanse by Fire and Remove Curse are done by the Healer module.
#
# All spell casts go through the core (spell channel), so they never collide
# with the Healer's casts. Priorities (one order with the other modules):
#   32 paralyze pouch | 55 Evasion / Confidence | 65 attack + buffs + specials
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
core = globals().get("core")   # the shared _panel_core, injected by _panel_host

NAME = "Melee"

# ----------------------------- tunables -------------------------------------
ENEMY_RANGE        = 10
AOE_COUNT_DEFAULT  = 5          # area special at this many enemies (changeable in Options)
ATTACK_REPEAT_MS   = 1500       # re-send Attack on the same target this often
WEAPON_CHECK_MS    = 2000       # look for a weapon swap this often
ABILITY_GAP_MS     = 600        # don't toggle a special again before the client shows it
ONSLAUGHT_CD_S     = 6.5
BUFF_RECOVERY_MS   = 600        # spell channel after a Chivalry buff
MOVE_RECOVERY_MS   = 300        # spell channel after a Bushido / mastery move
TRAPPED_POUCH_ID   = 0x0E79
POUCH_COOLDOWN_MS  = 1500
POUCH_WARN_MS      = 60000
PARALYZE_WORDS     = ["paraly"] # buff titles like "Paralyze", "Paralyzed"

# Weapon graphic -> special moves (primary / secondary = single target, aoe = area)
WEAPON_TRAITS = {
    0x0F4B: {"name": "Double Axe", "primary": "Double Strike", "aoe": "Whirlwind"},
    0x0F61: {"name": "Longsword", "primary": "Armor Ignore"},
    0xA28B: {"name": "Bladed Whip", "primary": "Bleed Attack", "aoe": "Whirlwind"},
    0x26BD: {"name": "Bladed Staff", "primary": "Armor Ignore"},
    0x0F5E: {"name": "Broadsword", "secondary": "Armor Ignore"},
    0x2D33: {"name": "Radiant Scimitar", "secondary": "Bladeweave", "aoe": "Whirlwind"},
    0xA289: {"name": "Barbed Whip", "primary": "Concussion Blow", "aoe": "Whirlwind"},
    0x143D: {"name": "Hammerpick", "primary": "Armor Ignore"},
    0x1439: {"name": "War Axe", "primary": "Armor Ignore"},
    0x48C0: {"name": "Gargish War Hammer", "primary": "Whirlwind"},
    0x13F8: {"name": "Gnarled Staff", "secondary": "Force of Nature"},
    0x48BC: {"name": "Gargish Kryss", "primary": "Armor Ignore"},
    0x0907: {"name": "Shortblade", "primary": "Armor Ignore"},
    0x08FE: {"name": "Bloodblade", "secondary": "Paralyzing Blow"},
    0x26C2: {"name": "Composite Bow", "primary": "Armor Ignore"},
    0x090A: {"name": "Soul Glaive", "primary": "Armor Ignore"},
    0x26C3: {"name": "Repeating Crossbow", "primary": "Double Strike"},
    0x27A5: {"name": "Yumi", "secondary": "Double Shot"},
}

# Never attacked (lower-case names / body graphics)
SUMMONS_TO_IGNORE = ["a reaper", "a rising colossus", "a nature's fury", "a blade spirit"]
MOBS_TO_IGNORE    = []
IDS_TO_IGNORE     = [0x00CB, 0x00CF]

# (key, label, default)
TOGGLES = [
    ("use_eoo",             "Enemy of One",     False),
    ("use_df",              "Divine Fury",      True),
    ("use_cw",              "Consecrate Wpn",   True),
    ("use_onslaught",       "Onslaught",        True),
    ("use_specials",        "Weapon specials",  True),
    ("use_lightningstrike", "Lightning Strike", False),
    ("use_momentumstrike",  "Momentum Strike",  False),
    ("use_evasion",         "Evasion",          False),
    ("use_confidence",      "Confidence",       False),
    ("use_pouch",           "Trapped pouch",    True),
    ("use_messages",        "Overhead msgs",    True),
]
_TOGGLE_KEYS = [t[0] for t in TOGGLES]

KEY_TOGGLES = "Melee:Toggles"       # "use_df=1,use_cw=0,..."
KEY_AOE     = "Melee:AoeCount"

# Auto-Melee always starts OFF (it attacks on its own, so you switch it on).
CFG = {"master": False, "aoe_count": AOE_COUNT_DEFAULT}
for _k, _l, _d in TOGGLES:
    CFG[_k] = _d

st = {"target": 0, "attack_t": 0, "weapon_t": 0, "onslaught_until": 0,
      "ability_t": 0, "pouch_t": 0, "pouch_warned": 0, "nearby": 0}
weapon = {"graphic": -1, "name": "No weapon", "primary": None, "secondary": None, "aoe": None}


# ----------------------------- helpers --------------------------------------
def _now():
    return core.now_ms()


def _b(v):
    return "1" if v else "0"


def _me():
    try:
        return int(API.Player.Serial)
    except:
        return 0


def _msg(text, serial, hue=946):
    if not CFG["use_messages"]:
        return
    try:
        API.HeadMsg(str(text), int(serial), hue)
    except:
        pass


def _buff(name):
    try:
        return bool(API.BuffExists(name))
    except:
        return False


def _mana():
    try:
        return int(API.Player.Mana)
    except:
        return 0


def _cost(base):
    """Mana cost after Lower Mana Cost."""
    try:
        lmc = float(API.Player.LowerManaCost or 0) / 100.0
    except:
        lmc = 0.0
    return base - base * lmc


def _hp_frac():
    try:
        p = API.Player
        return float(p.Hits) / max(1, p.HitsMax)
    except:
        return 1.0


def _gcd():
    try:
        return bool(API.IsGlobalCooldownActive())
    except:
        return False


def _ability_active(which):
    try:
        if which == "primary":
            return bool(API.PrimaryAbilityActive())
        return bool(API.SecondaryAbilityActive())
    except:
        return False


def _cooldown_bar(seconds, text, hue):
    try:
        API.CreateCooldownBar(seconds, text, hue)
    except:
        pass


# ----------------------------- weapon ---------------------------------------
def detect_weapon(force=False):
    n = _now()
    if not force and n - st["weapon_t"] < WEAPON_CHECK_MS:
        return
    st["weapon_t"] = n
    w = None
    for layer in ("OneHanded", "TwoHanded"):
        try:
            w = API.FindLayer(layer)
        except:
            w = None
        if w:
            break
    g = int(w.Graphic) if w else None
    if g == weapon["graphic"]:
        return
    traits = WEAPON_TRAITS.get(g, {}) if g is not None else {}
    weapon.update({"graphic": g,
                   "name": traits.get("name", "Unknown weapon" if g is not None else "No weapon"),
                   "primary": traits.get("primary"), "secondary": traits.get("secondary"),
                   "aoe": traits.get("aoe")})
    core.request_redraw()
    if g is None:
        _msg("No weapon equipped!", _me(), 33)
    elif traits:
        moves = " / ".join(x for x in (traits.get("primary"), traits.get("secondary"),
                                       traits.get("aoe")) if x)
        _msg("Using %s (%s)" % (traits["name"], moves), _me())
    else:
        _msg("Weapon equipped, but unknown type", _me())


def _weapon_text():
    moves = [x for x in (weapon["primary"], weapon["secondary"]) if x]
    s = weapon["name"]
    if moves:
        s += ": " + "/".join(moves)
    if weapon["aoe"]:
        s += ", AoE " + weapon["aoe"]
    return s


# ----------------------------- enemies --------------------------------------
def _valid(m):
    try:
        if m.IsDead or m.IsRenamable or int(m.Serial) in core.known_pets:
            return False
        try:
            if API.IsFriend(m.Serial):
                return False
        except:
            pass
        name = (m.Name or "").lower()
        if name in SUMMONS_TO_IGNORE or name in MOBS_TO_IGNORE:
            return False
        if m.Graphic in IDS_TO_IGNORE:
            return False
        return True
    except:
        return False


def enemies():
    """Valid enemies in range, nearest first."""
    noto = [API.Notoriety.Gray, API.Notoriety.Criminal,
            API.Notoriety.Enemy, API.Notoriety.Murderer]
    try:
        mobs = API.NearestMobiles(noto, ENEMY_RANGE) or []
    except:
        mobs = []
    return [m for m in mobs if _valid(m)]


def _honor_first(m, wait_ms=None):
    """Honor (core, shared setting) a new target before attacking it.
    True while Honor is under way: don't attack or cast yet."""
    then = lambda s: _attack(s, force=True)
    if wait_ms is None:
        return core.honor_first(m, then)
    return core.honor_first(m, then, wait_ms)


def _attack(m, force=False):
    serial = m if isinstance(m, int) else int(m.Serial)
    n = _now()
    new = serial != st["target"]
    if new or force or n - st["attack_t"] >= ATTACK_REPEAT_MS:
        st["target"] = serial
        st["attack_t"] = n
        try:
            API.Attack(serial)
        except:
            pass
        if new or force:
            _msg("▼", serial, 62)


def attack_nearest():
    """Button / hotkey (queued): attack the nearest enemy now."""
    foes = enemies()
    if not foes:
        core.head("No enemy in range", core.HUE_WARN)
        return
    if _honor_first(foes[0], wait_ms=0):    # your click: never wait
        core.set_status("Honor: %s" % (foes[0].Name or "enemy"))
        return                          # Honor's target click starts the attack
    _attack(foes[0], force=True)
    core.set_status("Attack: %s" % (foes[0].Name or "enemy"))


# ----------------------------- STEPS ----------------------------------------
def _paralyzed():
    try:
        for b in API.ActiveBuffs() or []:
            title = str(getattr(b, "Title", "") or "").lower()
            if any(w in title for w in PARALYZE_WORDS):
                return True
    except:
        pass
    return False


def step_paralyze():
    """32: really paralyzed (buff bar) -> use a trapped pouch."""
    if not CFG["master"] or not CFG["use_pouch"] or not _paralyzed():
        return False
    n = _now()
    if n - st["pouch_t"] < POUCH_COOLDOWN_MS:
        return False
    st["pouch_t"] = n
    pouch = None
    try:
        pouch = API.FindType(TRAPPED_POUCH_ID, API.Backpack)
    except:
        pouch = None
    if not pouch:
        if n - st["pouch_warned"] >= POUCH_WARN_MS:
            st["pouch_warned"] = n
            core.head("No trapped pouch!", core.HUE_ERR)
        return False
    return core.use_item(int(pouch.Serial), label="Trapped pouch")


def step_defense():
    """55: Evasion when below 60% HP, Confidence when below 85%."""
    if not CFG["master"] or _gcd():
        return False
    if _buff("Evasion") or _buff("Confidence"):
        return False
    hp = _hp_frac()
    if CFG["use_evasion"] and hp < 0.6 and _mana() >= _cost(10):
        if core.cast("Evasion", None, recovery_ms=MOVE_RECOVERY_MS, label="Evasion"):
            _cooldown_bar(20, "Evasion", 65)
            return True
    if CFG["use_confidence"] and hp < 0.85 and _mana() >= _cost(10):
        if core.cast("Confidence", None, recovery_ms=MOVE_RECOVERY_MS, label="Confidence"):
            return True
    return False


def _toggle_special(which, move, target):
    """Arm a weapon special (no channel needed)."""
    n = _now()
    if n - st["ability_t"] < ABILITY_GAP_MS or _ability_active(which):
        return False
    if _mana() < _cost(30):
        return False
    st["ability_t"] = n
    try:
        API.ToggleAbility(which)
    except:
        return False
    _msg("%s!" % move, target)
    return True


def step_offense():
    """65: attack the nearest enemy, keep buffs up, use specials."""
    if not CFG["master"]:
        return False
    detect_weapon()
    foes = enemies()
    st["nearby"] = len(foes)
    if not foes:
        st["target"] = 0
        return False
    target = foes[0]
    if _honor_first(target):
        return True                     # Honor's cursor is up: no casts until it's clicked
    _attack(target)
    if _gcd():
        return False
    tser = int(target.Serial)
    n = _now()

    # buffs (spell channel, one per pass)
    if CFG["use_eoo"] and not _buff("Enemy Of One") and _mana() >= 12:
        if core.cast("Enemy of One", None, recovery_ms=BUFF_RECOVERY_MS):
            return True
    if CFG["use_df"] and not _buff("Divine Fury") and _mana() >= 8:
        if core.cast("Divine Fury", None, recovery_ms=BUFF_RECOVERY_MS):
            return True
    if CFG["use_cw"] and not _buff("Consecrate") and _mana() >= 6:
        if core.cast("Consecrate Weapon", None, recovery_ms=BUFF_RECOVERY_MS):
            return True
    if CFG["use_onslaught"] and n >= st["onslaught_until"] and not _ability_active("primary") \
            and _hp_frac() >= 0.5 and _mana() >= _cost(20):
        if core.cast("Onslaught", None, recovery_ms=MOVE_RECOVERY_MS):
            st["onslaught_until"] = n + int(ONSLAUGHT_CD_S * 1000)
            _cooldown_bar(ONSLAUGHT_CD_S, "Onslaught", 38)
            return True

    # crowd: area special (or Momentum Strike)
    if len(foes) >= CFG["aoe_count"]:
        if CFG["use_specials"] and weapon["aoe"]:
            return _toggle_special("secondary", weapon["aoe"], tser)
        if CFG["use_momentumstrike"] and not _buff("Momentum Strike") and _mana() >= _cost(10):
            if core.cast("Momentum Strike", None, recovery_ms=MOVE_RECOVERY_MS):
                _msg("Momentum Strike", tser)
                return True
        return False

    # single target: primary move (or the secondary one if the weapon only has that)
    acted = False
    if CFG["use_specials"]:
        if weapon["primary"]:
            acted = _toggle_special("primary", weapon["primary"], tser)
        elif weapon["secondary"]:
            acted = _toggle_special("secondary", weapon["secondary"], tser)
    if CFG["use_lightningstrike"] and not _buff("Lightning Strike") and _mana() >= _cost(10):
        if core.cast("Lightning Strike", None, recovery_ms=MOVE_RECOVERY_MS):
            return True
    return acted


STEPS = [
    (32, "Melee: paralyze pouch", step_paralyze),
    (55, "Melee: Evasion/Confidence", step_defense),
    (65, "Melee: attack + buffs + specials", step_offense),
]


# ----------------------------- persistence ----------------------------------
def _save_toggles():
    core.pset(KEY_TOGGLES, ",".join("%s=%s" % (k, _b(CFG[k])) for k in _TOGGLE_KEYS))


def load():
    for part in str(core.pget(KEY_TOGGLES, "")).split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k in _TOGGLE_KEYS:
                CFG[k] = v.strip() == "1"
    CFG["aoe_count"] = max(2, min(10, core.pget_int(KEY_AOE, AOE_COUNT_DEFAULT)))
    CFG["master"] = False
    detect_weapon(force=True)


def on_stop():
    st["target"] = 0


# ----------------------------- actions --------------------------------------
def _toggle_master():
    CFG["master"] = not CFG["master"]
    if CFG["master"]:
        detect_weapon(force=True)
        core.head("Auto-Melee: ON", core.HUE_OK)
    else:
        st["target"] = 0
        core.head("Auto-Melee: OFF", core.HUE_WARN)
    core.request_redraw()


def _flip(key):
    CFG[key] = not CFG[key]
    _save_toggles()
    core.request_redraw()


def _toggle_cb(key):
    return lambda: _flip(key)


def _aoe(d):
    CFG["aoe_count"] = max(2, min(10, CFG["aoe_count"] + d))
    core.pset(KEY_AOE, CFG["aoe_count"])
    core.request_redraw()


ACTIONS = ([("melee_master", "Melee", "Auto-Melee ON/OFF", _toggle_master),
            ("melee_attack", "Melee", "Attack nearest", core.queue(attack_nearest)),
            ("melee_honor", "Melee", "Honor first", core.toggle_honor)]
           + [("melee_" + k[4:], "Melee", label, _toggle_cb(k)) for k, label, _d in TOGGLES])

# Main menu: the big global ON/OFF button, and colours for pinned toggles.
MASTER = (lambda: CFG["master"], _toggle_master)
DEFAULT_PINS = ["melee_attack"]
_AID_KEY = dict(("melee_" + k[4:], k) for k in _TOGGLE_KEYS)


def action_state(aid):
    if aid == "melee_master":
        return CFG["master"]
    if aid == "melee_honor":
        return core.honor_enabled()
    k = _AID_KEY.get(aid)
    return CFG[k] if k else None


def main_info():
    m = core.mob(st["target"]) if st["target"] else None
    if m is None:
        return "Weapon: %s" % weapon["name"]
    pct = core.hp_pct(m)
    return "Target: %s %s (%d near)" % ((m.Name or "?")[:12], "?" if pct < 0 else "%d%%" % pct,
                                        st["nearby"])


# ----------------------------- tab ------------------------------------------
def build_tab(ui):
    ui.grid([ui.toggle_item("Auto-Melee", CFG["master"], _toggle_master, "melee_master"),
             ("Attack nearest", core.queue(attack_nearest), None, "melee_attack")], cols=2)
    ui.text_row(_weapon_text()[:44], ui.C_TEXT)
    ui.heading("Buffs")
    ui.toggles([(label, CFG[k], _toggle_cb(k), "melee_" + k[4:])
                for k, label, _d in TOGGLES[0:4]], cols=2)
    ui.heading("Special moves")
    ui.toggles([(label, CFG[k], _toggle_cb(k), "melee_" + k[4:])
                for k, label, _d in TOGGLES[4:7]], cols=2)
    ui.stepper("Area move at %d+ enemies" % CFG["aoe_count"], lambda: _aoe(-1), lambda: _aoe(1))
    ui.heading("Defense / other")
    ui.toggles([(label, CFG[k], _toggle_cb(k), "melee_" + k[4:])
                for k, label, _d in TOGGLES[7:]]
               + [("Honor first", core.honor_enabled(), core.toggle_honor, "melee_honor")], cols=2)
    ui.text_row("Cures / Close Wounds: Healer module")


def tab_signature():
    return (CFG["master"], CFG["aoe_count"], weapon["graphic"], core.honor_enabled()) + \
        tuple(CFG[k] for k in _TOGGLE_KEYS)
