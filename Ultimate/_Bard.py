# ============================================================================
# _Bard.py - Bard module of Ultimate (driven by _panel_host; ported from ultimate_bard_tazuo.py)
# original by schaffa/syenite
#
# Auto-Bard (provocation / discordance / peacemaking), Bard Buffs (Book of
# Masteries songs), instrument prompt answering, utility checks (town buff,
# arcane focus, bag of sending, trapped crate) and the overhead cooldown ticker.
#
# Nothing here blocks: every skill / song / item use goes through _panel_core
# (core.begin / core.use_skill / core.cast / core.use_item). Results that the
# original read from the journal after a pause are now polled from the journal
# (read-only, core.journal_since) on the following steps.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
import time
import math
import re
core = globals().get("core")   # the shared _panel_core, injected by _panel_host

NAME = "Bard"

# ----------------------------- Tunables -------------------------------------
# Bard Buffs tunables
BUFF_RECHECK_BOOK_MS  = 10000
BUFF_RECAST_MIN_MS    = 2200
BUFF_MIN_SOFT_MS      = 7000
BUFF_AFTER_CAST_MS    = 1200
SONG_RECOVERY_MS      = 2200      # spell channel held after starting a song
BOOK_PROPS_RETRY_MS   = 1000
BOOK_PROPS_TRIES      = 6         # tooltip not loaded yet -> retry before giving up

# Auto-bard tunables
COOLDOWN_SHORT_SEC    = 1.5
COOLDOWN_DISCO_SEC    = 7
COOLDOWN_PROVO_SEC    = 10
COOLDOWN_PEACE_SEC    = 5
MAX_DISCORDED         = 20
FILTER_RANGE          = 16
RESULT_WAIT_MS        = 1200      # how long to watch the journal for a skill result

# Bard target exclusions
# Any mobile whose name matches this list will be ignored by targeted bard skills.
# Keep these names exact, but capitalization does not matter.
BARD_EXCLUDED_MOB_NAMES = [
    "Ravenna the Castle Enticer",
    "Sinistress The Gate Temptress",
    "Abyssia The Temptress Of Ruins",
]

# Utility checks
# USE_TOWN_BUFF / USE_BAG_OF_SENDING / USE_TRAPPED_CRATE are only first-run
# defaults: each is switched on the Bard tab (or by hotkey) and the choice is
# saved per character.
USE_TOWN_BUFF         = True
TOWN_BUFF_NAME        = "Trade Deal"   # partial, case-insensitive buff title match
USE_ARCANE_FOCUS      = False
USE_BAG_OF_SENDING    = True
USE_TRAPPED_CRATE     = True
TRAPPED_CRATE_ID      = 0x0E7E
TRAPPED_CRATE_COOLDOWN_MS = 1500
BOS_WEIGHT_PCT        = 0.95
BOS_LOW_CHARGES       = 4
TOWN_CHECK_MS         = 4000
ARCANE_CHECK_MS       = 4000
BOS_CHECK_MS          = 10000
BOS_USE_THROTTLE_MS   = 1500
GOLD_ID               = 0x0EED
ARCANE_FOCUS_ID       = 0x3155

# Instruments
INSTRUMENT_REFRESH_MS       = 15000   # rescan the backpack for instruments
INSTRUMENT_REFRESH_EMPTY_MS = 2000    # ...faster while nothing was found yet
INSTRUMENT_BAD_MS           = 30000   # skip an instrument that was "too far away"
INSTRUMENT_PROMPT_GUARD_MS  = 500     # ignore the same prompt line after answering

# Overhead countdown
COUNTDOWN_HUE         = 65
COUNTDOWN_MAX_SEC     = 3

HUE_INFO, HUE_OK, HUE_WARN, HUE_ERR = 88, 68, 52, 33

# ----------------------------- Persistent keys (same as the old script) -----
KEY_INIT_V2            = "BardAssistant:Unified:InitV2"
KEY_MASTER_ENABLED     = "BardAssistant:Unified:MasterEnabled"
KEY_BUFFS_ENABLED      = "BardAssistant:BardBuffs:Enabled"
KEY_BOOK_SERIAL        = "BardAssistant:BardBuffs:BookSerial"
KEY_USE_PROVO          = "BardAssistant:AutoBard:UseProvo"
KEY_USE_DISCO          = "BardAssistant:AutoBard:UseDisco"
KEY_PEACE_MODE         = "BardAssistant:AutoBard:PeaceMode"  # "OFF"|"SINGLE"|"AOE"
KEY_TOGGLE_HOTKEY      = "BardAssistant:Hotkey:Toggle"

# ----------------------------- State ----------------------------------------
# Auto-Bard master: saved per character, restored on the next run (OFF on first run).
CFG = {"master": False, "buffs": False, "provo": True, "disco": True,
       "peace": "SINGLE", "book": 0, "crate": USE_TRAPPED_CRATE,
       "town": USE_TOWN_BUFF, "bos": USE_BAG_OF_SENDING}

KEY_USE_CRATE          = "BardAssistant:Utility:TrappedCrate"
KEY_USE_TOWN_BUFF      = "BardAssistant:Utility:TownBuff"
KEY_USE_BOS            = "BardAssistant:Utility:BagOfSending"
CRATE_WARN_MS          = 60000      # "No trapped crate!" at most once a minute
_crate = {"warned": 0}

MIGRATE_HOTKEYS = {}

_ui = {"status": None, "last_text": ""}
_info = {"last": ""}


# ----------------------------- Helpers --------------------------------------
def _ticks():
    return core.now_ms()


def _player_serial():
    try:
        return int(API.Player.Serial)
    except:
        return 0


def _head(msg, hue=HUE_INFO):
    try:
        API.HeadMsg(str(msg), _player_serial(), hue)
    except:
        try:
            API.SysMsg(str(msg), hue)
        except:
            pass


def _b(v):
    return "1" if v else "0"


def _last(text):
    _info["last"] = str(text)


def _props_lines(serial):
    """Tooltip lines without waiting (OPL is requested if missing)."""
    try:
        txt = API.ItemNameAndProps(int(serial), False) or ""
    except:
        txt = ""
    return [l for l in txt.replace("\r", "").split("\n") if l.strip()]


def _request_opl(serials):
    try:
        if serials:
            API.RequestOPLData(list(serials))
    except:
        pass


def _buff_up(name):
    try:
        return bool(API.BuffExists(name))
    except:
        return False


# Small replacement for RE's Timer.Create / Timer.Check
_timers = {}


def _timer_create(name, ms):
    _timers[name] = _ticks() + int(ms)


def _timer_running(name):
    return _ticks() < _timers.get(name, 0)


def _can_act():
    return CFG["master"] and core.player_can_act()


# ----------------------------- Config / persistence -------------------------
def _norm_peace(v):
    try:
        t = str(v).strip().upper()
        if t in ("OFF", "SINGLE", "AOE"):
            return t
    except:
        pass
    return "OFF"


def _set_peace_mode(mode):
    CFG["peace"] = _norm_peace(mode)
    core.pset(KEY_PEACE_MODE, CFG["peace"])


def _save_book(serial):
    CFG["book"] = int(serial or 0)
    core.pset(KEY_BOOK_SERIAL, str(CFG["book"]) if CFG["book"] > 0 else "")


def load():
    CFG["master"] = core.pget_bool(KEY_MASTER_ENABLED, False)
    CFG["buffs"] = core.pget_bool(KEY_BUFFS_ENABLED, False)
    CFG["provo"] = core.pget_bool(KEY_USE_PROVO, True)
    CFG["disco"] = core.pget_bool(KEY_USE_DISCO, True)
    CFG["peace"] = _norm_peace(core.pget(KEY_PEACE_MODE, "OFF"))
    CFG["crate"] = core.pget_bool(KEY_USE_CRATE, USE_TRAPPED_CRATE)
    CFG["town"] = core.pget_bool(KEY_USE_TOWN_BUFF, USE_TOWN_BUFF)
    CFG["bos"] = core.pget_bool(KEY_USE_BOS, USE_BAG_OF_SENDING)
    b = core.pget_int(KEY_BOOK_SERIAL, 0)
    CFG["book"] = b if b > 0 else 0

    # One-time migration: Provo + Disco + Peace(SINGLE) start ON by default
    if not core.pget_bool(KEY_INIT_V2, False):
        CFG["provo"] = True
        CFG["disco"] = True
        CFG["peace"] = "SINGLE"
        core.pset(KEY_USE_PROVO, "1")
        core.pset(KEY_USE_DISCO, "1")
        core.pset(KEY_PEACE_MODE, "SINGLE")
        core.pset(KEY_INIT_V2, "1")

    MIGRATE_HOTKEYS.clear()
    hk = str(core.pget(KEY_TOGGLE_HOTKEY, "") or "").strip()
    if hk and hk.upper() not in ("NONE", "ASK"):
        MIGRATE_HOTKEYS["bard_master"] = hk

    _instr["since"] = _ticks()
    if _instrument_hook not in core.prompt_hooks:
        core.prompt_hooks.append(_instrument_hook)


def on_start():
    """Module turned back ON in the master menu: answer instrument prompts again."""
    if _instrument_hook not in core.prompt_hooks:
        core.prompt_hooks.append(_instrument_hook)


def on_stop():
    try:
        while _instrument_hook in core.prompt_hooks:
            core.prompt_hooks.remove(_instrument_hook)
    except:
        pass
    _ui["status"] = None


# =============================================================================
# TARGET FILTERS
# =============================================================================
boss_names = ["virtuebane", "anon", "juo'nar", "ozymandias", "shanty"]
MONSTERS_TO_PROVOKE = {'a frost drake': 1, 'a greater dragon': 1, 'a polar bear': 2}

DONT_KILL_LIST = ["Trainee","a bear","a black bear","a brown bear","a cat",
                  "a chickadee","a crane","a crow","a crossbill","a cuckoo",
                  "a deer","a dire wolf","a dog","a finch","a gaman",
                  "a great hart","a grey wolf","a hawk","a helcat","a hind",
                  "a horse","a jack rabbit","a kingfisher","a lapwing","a llama",
                  "a magpie","a mountain goat","a nightingale","a nuthatch","a pack horse",
                  "a pack llama","a pelagia","a plover","a plower","a raven",
                  "a ridable llama","a sea serpent","a sheep","a sparrow","a starling",
                  "a swallow","a swift","a tern","a timber wolf","a towhee",
                  "a thrush","a walrus","a warbler","a woodpecker","alumit",
                  "atman","kill this","krewlty","a dolphin"]
SUMMONS_TO_IGNORE = ["a reaper","a rising colossus","a nature's fury","a blade spirit"]
HEALERS_TO_IGNORE = ["healer","priest of mondain"]


def to_lower_set(items):
    return {i.lower() for i in items}


DONT_KILL_LOWER = to_lower_set(DONT_KILL_LIST)
SUMMONS_LOWER   = to_lower_set(SUMMONS_TO_IGNORE)
HEALERS_LOWER   = to_lower_set(HEALERS_TO_IGNORE)
BARD_EXCLUDED_MOB_NAMES_LOWER = to_lower_set(BARD_EXCLUDED_MOB_NAMES)


def _hostile_notoriety():
    # Built at call time: the host swaps the API object after import.
    N = API.Notoriety
    return [N.Gray, N.Criminal, N.Enemy, N.Murderer]


def _ser(x):
    try:
        return int(x.Serial)
    except:
        return int(x)


def _is_own_or_friend(m):
    """Own pets (core.known_pets / renamable), friends and the player himself."""
    try:
        s = int(m.Serial)
    except:
        return True
    if s == _player_serial() or s in core.known_pets:
        return True
    try:
        if API.IsFriend(s):
            return True
    except:
        pass
    try:
        if m.IsRenamable:
            return True
    except:
        pass
    return False


def get_enemies(range_limit, los=True):
    """Hostile (gray/criminal/enemy/murderer), alive, not friends/pets, not ignored."""
    try:
        mobs = API.GetAllMobiles(distance=range_limit, notoriety=_hostile_notoriety(),
                                 isGhost=False, isFriend=False,
                                 hasLineOfSight=(True if los else None))
    except:
        return []
    out = []
    for m in (mobs or []):
        try:
            if m.IsDead:
                continue
        except:
            pass
        try:
            if API.OnIgnoreList(m.Serial):
                continue
        except:
            pass
        if _is_own_or_friend(m):
            continue
        out.append(m)
    return out


def _mobile_name_lower(mobile):
    try:
        return (mobile.Name or "").strip().lower()
    except:
        return ""


def _mobile_name(mobile):
    try:
        return (mobile.Name or "?").strip()
    except:
        return "?"


def _is_bard_excluded_mob(mobile):
    nm = _mobile_name_lower(mobile)
    return bool(nm and nm in BARD_EXCLUDED_MOB_NAMES_LOWER)


def _is_red(m):
    try:
        return m.Notoriety == API.Notoriety.Murderer
    except:
        return False


def _skip_common(m):
    """Shared exclusion rules for targeted bard skills."""
    nm = _mobile_name_lower(m)
    if _is_bard_excluded_mob(m): return True
    if (nm in DONT_KILL_LOWER or nm in SUMMONS_LOWER) and _is_red(m): return True
    if any(h in nm for h in HEALERS_LOWER): return True
    if _is_own_or_friend(m): return True
    return False


def get_distance(a, b):
    try:
        dx = int(a.X) - int(b.X)
        dy = int(a.Y) - int(b.Y)
        return int(math.floor(math.hypot(dx, dy)))
    except:
        return 999


def get_distance_to_player(m):
    try:
        return int(m.Distance)
    except:
        return get_distance(API.Player, m)


def _serial_exists(s):
    try:
        return API.FindMobile(int(s)) is not None
    except:
        return False


def _get_hp(mob):
    try:
        return int(mob.Hits or 0)
    except:
        return 0


# Paragon lookups hit the tooltip cache; memoize per serial for a few seconds.
_paragon_cache = {}
PARAGON_CACHE_MS = 5000


def is_paragon(target):
    try:
        ser = int(target.Serial)
    except:
        return False
    now = _ticks()
    hit = _paragon_cache.get(ser)
    if hit and now - hit[1] < PARAGON_CACHE_MS:
        return hit[0]
    result = False
    if "paragon" in _mobile_name_lower(target):
        result = True
    else:
        try:
            if "paragon" in (target.NameAndProps(False, 1) or "").lower():
                result = True
        except:
            pass
    _paragon_cache[ser] = (result, now)
    if len(_paragon_cache) > 300:
        for k in [k for k, v in _paragon_cache.items() if now - v[1] >= PARAGON_CACHE_MS]:
            _paragon_cache.pop(k, None)
    return result


# =============================================================================
# INSTRUMENTS (recursive + Exceptional-first) and the instrument prompt hook
# =============================================================================
SLAYER_FAMILY_KEYWORDS = {
    "reptile":   ["reptile", "dragon"],
    "dragon":    ["dragon", "reptile"],
    "demon":     ["demon", "daemon"],
    "elemental": ["elemental"],
    "repond":    ["repond"],
    "silver":    ["silver", "undead"],
    "dinosaur":  ["dinosaur"],
    "fey":       ["fey", "fae"],
    "arachnid":  ["arachnid", "spider"],
}


def _parse_uses_remaining(props):
    for p in props:
        if "uses remaining" in p.lower():
            num = re.sub(r"\D", "", p)
            if num:
                try: return int(num)
                except: return None
            return None
    return None


def _is_exceptional(props):
    return "exceptional" in "\n".join([p.lower() for p in props])


def _slayer_lines(props):
    return [p for p in props if "slayer" in p.lower()]


def _instrument_matches_family(props, family_key):
    if not family_key:
        return False
    kws = SLAYER_FAMILY_KEYWORDS.get(family_key, [family_key])
    for line in _slayer_lines(props):
        ll = line.lower()
        for kw in kws:
            if kw in ll:
                return True
    return False


def _is_slayer_instrument(props):
    return bool(_slayer_lines(props))


_instr = {"t": 0, "list": [], "since": 0, "last_ser": 0, "last_t": 0,
          "bad": {}, "warn_t": 0}


def _get_instrument_candidates_sorted(force=False):
    """All items with 'uses remaining' anywhere in the backpack, Exceptional first,
    then most uses. Cached; tooltips are read without waiting."""
    now = _ticks()
    interval = INSTRUMENT_REFRESH_MS if _instr["list"] else INSTRUMENT_REFRESH_EMPTY_MS
    if not force and now - _instr["t"] < interval:
        return _instr["list"]
    _instr["t"] = now
    items = []
    try:
        root = API.Backpack
        if root:
            items = API.ItemsInContainer(root, True) or []
    except:
        items = []
    serials = []
    for itm in items:
        try:
            serials.append(int(itm.Serial))
        except:
            pass
    _request_opl(serials)

    cands = []  # (exc_flag, uses, serial, props)
    for ser in serials:
        props = _props_lines(ser)
        uses = _parse_uses_remaining(props)
        if uses is None or uses <= 0:
            continue
        exc = 1 if _is_exceptional(props) else 0
        cands.append((exc, uses, ser, props))
    cands.sort(key=lambda t: (t[0], t[1]), reverse=True)
    _instr["list"] = cands
    return cands


def _find_best_instrument_serial(exclude=()):
    now = _ticks()
    for _exc, _uses, ser, _props in _get_instrument_candidates_sorted():
        if ser in exclude:
            continue
        if now < _instr["bad"].get(ser, 0):
            continue
        try:
            if not API.FindItem(ser):
                continue
        except:
            continue
        return ser
    return None


def _instrument_hook():
    """core.prompt_hooks entry: answer 'What instrument shall you play?'.
    Returns True only if it saw a new prompt line and targeted an instrument."""
    n = _ticks()
    if n < _instr["since"]:
        return False
    if not core.journal_since(["what instrument shall you play"], _instr["since"]):
        return False

    # The previous answer was rejected as too far away -> skip that one a while.
    if _instr["last_ser"] and core.journal_since(["too far away"], _instr["last_t"]):
        _instr["bad"][_instr["last_ser"]] = n + INSTRUMENT_BAD_MS
        _instr["last_ser"] = 0

    ser = _find_best_instrument_serial()
    if not ser:
        ser = None
        cands = _get_instrument_candidates_sorted(force=True)
        if cands:
            ser = _find_best_instrument_serial()
    # Either way this prompt line is handled; don't look at it again.
    _instr["since"] = n + INSTRUMENT_PROMPT_GUARD_MS
    if not ser:
        if n - _instr["warn_t"] > 3000:
            _instr["warn_t"] = n
            _head("No instrument found (searching nested bags).", HUE_ERR)
        return False
    try:
        API.Target(int(ser))
    except:
        return False
    _instr["last_ser"] = ser
    _instr["last_t"] = n
    _last("Picked instrument")
    return True


# =============================================================================
# COOLDOWN + OVERHEAD COUNTDOWN
# =============================================================================
_cd = {"next": 0, "prev": 999}


def _cooldown_ms(sec):
    return int(float(sec) * 1000.0)


def _set_cooldown(sec):
    _cd["next"] = _ticks() + _cooldown_ms(sec)
    _cd["prev"] = 999


def _countdown_tick():
    if not CFG["master"]:
        return
    remaining_ms = _cd["next"] - _ticks()
    if remaining_ms < -1000:
        return
    remaining = int(math.ceil(remaining_ms / 1000.0))
    if -1 < remaining <= COUNTDOWN_MAX_SEC and remaining < _cd["prev"]:
        _head(str(remaining), COUNTDOWN_HUE)
        _cd["prev"] = remaining


# =============================================================================
# SKILL RESULT WATCH (replaces the old "pause 500 ms then read the journal")
# =============================================================================
_await = {"kind": None, "data": None, "started": 0, "since": 0, "deadline": 0}


def _await_begin(kind, data):
    _await.update({"kind": kind, "data": data, "started": _ticks(), "since": 0, "deadline": 0})


def _await_targeted():
    """on_done / on_fail of the skill: start watching the journal for the result."""
    n = _ticks()
    _await["since"] = n
    _await["deadline"] = n + RESULT_WAIT_MS


def _apply_cd(sec):
    _set_cooldown(sec)
    # The shared skill timer follows the bard cooldown the original used.
    core.hold_reset("skill", _cooldown_ms(sec))


def _active_provo_fail_cd_sec():
    if _buff_up("Peaceful Focus") or _buff_up("Resilience") or _buff_up("Perseverance"):
        return 9
    if _buff_up("Inspire") or _buff_up("Invigorate"):
        return 8
    return COOLDOWN_PROVO_SEC


def _poll_result():
    kind = _await["kind"]
    if not kind:
        return
    n = _ticks()
    if not _await["since"]:
        # still waiting for the core to click the targets
        if n - _await["started"] > 15000:
            _await["kind"] = None
        return
    since = _await["since"]

    def j(*texts):
        return core.journal_since(list(texts), since)

    timed_out = n >= _await["deadline"]
    data = _await["data"]
    if kind == "provo":
        s1, s2, n1, n2 = data
        if j("start a fight", "your music succeeds"):
            _apply_cd(COOLDOWN_PROVO_SEC)
            provoked_monsters.add(tuple(sorted((s1, s2))))
            _last("Provoked %s -> %s" % (n1, n2))
        elif j("music fails to incite", "but fail", "failed"):
            _apply_cd(_active_provo_fail_cd_sec())
            _last("Provo failed")
        elif j("you must wait"):
            _apply_cd(COOLDOWN_SHORT_SEC)
        elif j("too loyal to their master to be provoked"):
            unprovocable_serials.add(s1)
            unprovocable_serials.add(s2)
            _apply_cd(COOLDOWN_SHORT_SEC)
            _last("Unprovocable: %s / %s" % (n1, n2))
        elif j("no chance of provoking those creatures", "can't incite that"):
            unprovocable_serials.add(s1)
            _apply_cd(COOLDOWN_SHORT_SEC)
            _last("Unprovocable: %s" % n1)
        elif timed_out:
            _apply_cd(_active_provo_fail_cd_sec())
        else:
            return
    elif kind == "disco":
        ser, nm = data
        if j("play jarring music"):
            discorded_serials.add(ser)
            _apply_cd(COOLDOWN_DISCO_SEC)
            _last("Discorded %s" % nm)
        elif j("no effect on that", "already in discord"):
            discorded_serials.add(ser)
            _apply_cd(COOLDOWN_SHORT_SEC)
        elif j("failed to discord", "but fail", "you must wait"):
            _apply_cd(COOLDOWN_DISCO_SEC)
            _last("Disco failed")
        elif timed_out:
            _apply_cd(COOLDOWN_SHORT_SEC)
        else:
            return
    _await["kind"] = None


# =============================================================================
# AUTO-BARD OFFENSE
# =============================================================================
discorded_serials = set()
provoked_monsters = set()
unprovocable_serials = set()


def _pair_key(a, b):
    return tuple(sorted((_ser(a), _ser(b))))


def is_pair_already_used(a, b):
    try:
        return _pair_key(a, b) in provoked_monsters
    except:
        return False


def _target_sort_key(m):
    # Lower wins. Paragons are promoted as anchors; first provo target stays non-paragon.
    nm = _mobile_name_lower(m)
    paragon_bonus = -10 if is_paragon(m) else 0
    return (paragon_bonus, MONSTERS_TO_PROVOKE.get(nm, 5), -_get_hp(m), get_distance_to_player(m))


def _choose_anchor(enemies):
    if not enemies:
        return None
    pri = sorted(enemies, key=_target_sort_key)
    return pri[0] if pri else None


def clean_provoked_monsters():
    global provoked_monsters
    provoked_monsters = {pair for pair in list(provoked_monsters)
                         if _serial_exists(pair[0]) and _serial_exists(pair[1])}


def is_provoked(monster):
    try:
        ser = int(monster.Serial)
    except:
        return False
    return any(ser in pair for pair in provoked_monsters)


def are_in_range(m1, m2):
    return (get_distance_to_player(m1) <= FILTER_RANGE and
            get_distance_to_player(m2) <= FILTER_RANGE and
            get_distance(m1, m2) <= FILTER_RANGE)


def provoke(mon1, mon2, anchor=None):
    """Start Provocation on mon1 -> mon2. True if the skill was started."""
    s1, s2 = _ser(mon1), _ser(mon2)
    if not _serial_exists(s1) or not _serial_exists(s2):
        _set_cooldown(COOLDOWN_SHORT_SEC)
        return False
    n1, n2 = _mobile_name(mon1), _mobile_name(mon2)

    def _start():
        API.UseSkill("Provocation")

    ok = core.begin(("Provoke %s -> %s" % (n1, n2))[:44], _start, [s1, s2],
                    holds={"skill": _cooldown_ms(COOLDOWN_PROVO_SEC)},
                    need=("skill", "cursor"),
                    on_done=_await_targeted, on_fail=_await_targeted)
    if ok:
        _await_begin("provo", (s1, s2, n1, n2))
        _set_cooldown(COOLDOWN_PROVO_SEC)       # provisional; the result adjusts it
        _last("Provoke %s -> %s" % (n1, n2))
    return ok


def provocation_step():
    enemies = get_enemies(FILTER_RANGE)
    if not enemies: return False

    filtered = []
    for e in enemies:
        nm = _mobile_name_lower(e)
        if _skip_common(e): continue
        if any(bn in nm for bn in boss_names): continue
        if _ser(e) in unprovocable_serials: continue
        filtered.append(e)
    if len(filtered) < 2: return False

    sorted_targets = sorted(filtered, key=_target_sort_key)
    clean_provoked_monsters()

    if len(sorted_targets) == 2 and is_pair_already_used(sorted_targets[0], sorted_targets[1]):
        return False

    paragon_targets = [m for m in sorted_targets if is_paragon(m)]
    non_paragon_targets = [m for m in sorted_targets if not is_paragon(m)]

    # Paragon present: use it as anchor/second target (paragon-first is rejected).
    if paragon_targets and non_paragon_targets:
        anchor = _choose_anchor(paragon_targets)
        if anchor:
            for partner in non_paragon_targets:
                if is_provoked(partner): continue
                if is_pair_already_used(partner, anchor): continue
                if not are_in_range(partner, anchor): continue
                return provoke(partner, anchor, anchor=anchor)

    if paragon_targets and not non_paragon_targets:
        return False

    anchor = _choose_anchor(non_paragon_targets)
    if anchor:
        for partner in non_paragon_targets:
            if _ser(partner) == _ser(anchor): continue
            if is_provoked(partner): continue
            if is_pair_already_used(partner, anchor): continue
            if not are_in_range(partner, anchor): continue
            return provoke(partner, anchor, anchor=anchor)

    unprovoked = [m for m in non_paragon_targets if not is_provoked(m)]
    if not unprovoked: return False

    for m1 in unprovoked:
        for m2 in non_paragon_targets:
            if _ser(m1) == _ser(m2) or is_provoked(m2): continue
            if not are_in_range(m1, m2) or is_pair_already_used(m1, m2): continue
            return provoke(m1, m2, anchor=None)
    return False


def find_discord_target():
    enemies = get_enemies(14)
    if not enemies: return None
    sorted_enemies = sorted(enemies, key=lambda x: (MONSTERS_TO_PROVOKE.get(_mobile_name_lower(x), 5),
                                                    get_distance_to_player(x)))
    for t in sorted_enemies:
        if _skip_common(t): continue
        if _ser(t) not in discorded_serials:
            return t
    return None


def discord_step(mobile):
    if not mobile: return False
    ser = _ser(mobile)
    if ser in discorded_serials: return False
    if len(discorded_serials) >= MAX_DISCORDED:
        discorded_serials.clear()
    nm = _mobile_name(mobile)
    ok = core.use_skill("Discordance", ser, skill_ms=_cooldown_ms(COOLDOWN_DISCO_SEC),
                        on_done=_await_targeted, on_fail=_await_targeted,
                        label=("Discord %s" % nm)[:44])
    if ok:
        _await_begin("disco", (ser, nm))
        _set_cooldown(COOLDOWN_DISCO_SEC)       # provisional; the result adjusts it
        _last("Discord %s" % nm)
    return ok


def peace_aoe_step():
    ok = core.use_skill("Peacemaking", "self", skill_ms=_cooldown_ms(COOLDOWN_PEACE_SEC),
                        label="Peace (AoE)")
    if ok:
        _set_cooldown(COOLDOWN_PEACE_SEC)
        _last("Peace AoE")
    return ok


def peace_single_step():
    enemies = get_enemies(16)
    if not enemies: return False
    candidates = [m for m in enemies if not _skip_common(m)]
    if not candidates: return False

    target = sorted(candidates, key=get_distance_to_player)[0]
    nm = _mobile_name(target)
    ok = core.use_skill("Peacemaking", _ser(target), skill_ms=_cooldown_ms(COOLDOWN_PEACE_SEC),
                        label=("Peace %s" % nm)[:44])
    if ok:
        _set_cooldown(COOLDOWN_PEACE_SEC)
        _last("Peace %s" % nm)
    return ok


def step_offense():
    _poll_result()
    _countdown_tick()
    if not _can_act():
        return False
    if _await["kind"]:
        return False
    if core.is_casting() or _ticks() < _buff["casting_until"]:
        return False
    if not core.free("skill", "cursor"):
        return False
    if _ticks() < _cd["next"]:
        return False
    # keep the instrument list warm so the prompt hook can answer at once
    _get_instrument_candidates_sorted()

    if CFG["provo"] and provocation_step():
        return True

    if CFG["disco"]:
        t = find_discord_target()
        if t and discord_step(t):
            return True

    if CFG["peace"] == "AOE":
        return peace_aoe_step()
    if CFG["peace"] == "SINGLE":
        return peace_single_step()
    return False


# =============================================================================
# BARD BUFFS (Book of Masteries songs)
# =============================================================================
PROV_SONGS  = ("Inspire", "Invigorate")
PEACE_SONGS = ("Resilience", "Perseverance")


class MasteryInfo(object):
    NONE = "NONE"; PROV = "PROVOCATION"; PEACE = "PEACEMAKING"


_buff = {"last_cast_at": {}, "soft_until": {}, "last_scan": 0,
         "mastery": MasteryInfo.NONE, "s1": None, "s2": None,
         "announced": False, "tries": 0, "try_t": 0, "casting_until": 0,
         "prompting": False}


def _which_mastery_from_props(props):
    s = "\n".join([p.lower() for p in props])
    if "provocation mastery" in s: return MasteryInfo.PROV
    if "peacemaking mastery" in s: return MasteryInfo.PEACE
    return MasteryInfo.NONE


def _reset_mastery():
    _buff["mastery"] = MasteryInfo.NONE
    _buff["s1"] = _buff["s2"] = None
    _buff["announced"] = False
    _buff["tries"] = 0
    _buff["last_scan"] = 0


def _pick_book():
    """Queued (host loop): ask for the Book of Masteries. Blocks on RequestTarget
    like any queued user action."""
    _buff["prompting"] = True
    try:
        _head("Bard Buffs: target your Book of Masteries...", HUE_INFO)
        try:
            ser = int(API.RequestTarget(30) or 0)
        except:
            ser = 0
        itm = None
        if ser > 0:
            try:
                itm = API.FindItem(ser)
            except:
                itm = None
        if not itm:
            if not CFG["book"] and CFG["buffs"]:
                CFG["buffs"] = False
                core.pset(KEY_BUFFS_ENABLED, "0")
                _head("Bard Buffs: no book selected; disabling.", HUE_ERR)
            else:
                _head("Bard Buffs: book not changed.", HUE_WARN)
            return
        _save_book(ser)
        _reset_mastery()
        _request_opl([ser])
        _head("Bard Buffs: book set.", HUE_OK)
    finally:
        _buff["prompting"] = False
        core.request_redraw()


def _disable_buffs(msg):
    _head(msg, HUE_ERR)
    CFG["buffs"] = False
    core.pset(KEY_BUFFS_ENABLED, "0")
    core.request_redraw()


def _note_song_cast(song):
    now = _ticks()
    _buff["last_cast_at"][song] = now
    _buff["soft_until"][song] = now + BUFF_MIN_SOFT_MS


def _should_recast_song(song):
    now = _ticks()
    if now - _buff["last_cast_at"].get(song, 0) < BUFF_RECAST_MIN_MS: return False
    if now < _buff["soft_until"].get(song, 0): return False
    return not _buff_up(song)


def _attempt_song(song):
    if _buff_up(song):
        _buff["soft_until"][song] = _ticks() + BUFF_MIN_SOFT_MS
        return False
    ok = core.cast(song, None, recovery_ms=SONG_RECOVERY_MS, label="Song: " + song)
    if ok:
        _note_song_cast(song)
        _buff["casting_until"] = _ticks() + BUFF_AFTER_CAST_MS
        _last("Song: " + song)
    return ok


def _scan_book(book_serial):
    """Detect which mastery the book holds. True when known; may disable buffs."""
    now = _ticks()
    if now - _buff["last_scan"] < BUFF_RECHECK_BOOK_MS and _buff["mastery"] != MasteryInfo.NONE:
        return True
    if now - _buff["try_t"] < BOOK_PROPS_RETRY_MS:
        return _buff["mastery"] != MasteryInfo.NONE
    _buff["try_t"] = now
    _request_opl([book_serial])
    detected = _which_mastery_from_props(_props_lines(book_serial))
    if detected == MasteryInfo.NONE:
        _buff["tries"] += 1
        if _buff["mastery"] != MasteryInfo.NONE and _buff["tries"] < BOOK_PROPS_TRIES:
            return True                 # keep the last known songs while re-reading
        if _buff["tries"] >= BOOK_PROPS_TRIES:
            _reset_mastery()
            _disable_buffs("Bard Buffs: mastery not recognized on targeted book. Disabling.")
        return False
    _buff["tries"] = 0
    if detected == MasteryInfo.PROV:
        _buff["mastery"], _buff["s1"], _buff["s2"] = MasteryInfo.PROV, PROV_SONGS[0], PROV_SONGS[1]
    else:
        _buff["mastery"], _buff["s1"], _buff["s2"] = MasteryInfo.PEACE, PEACE_SONGS[0], PEACE_SONGS[1]
    _buff["last_scan"] = now
    if not _buff["announced"]:
        _head("Bard Buffs: " + ("Provocation" if _buff["mastery"] == MasteryInfo.PROV
                                else "Peacemaking"), HUE_INFO)
        _buff["announced"] = True
        core.request_redraw()
    return True


def step_buffs():
    _countdown_tick()
    if not _can_act() or not CFG["buffs"]:
        return False
    if _buff["prompting"]:
        return False
    if core.is_casting() or not core.free("spell", "cursor"):
        return False

    book = CFG["book"]
    if not book:
        _buff["prompting"] = True
        core.run_now(_pick_book)
        return False
    try:
        found = API.FindItem(int(book))
    except:
        found = None
    if not found:
        _disable_buffs("Bard Buffs: mastery book missing; disabling.")
        return False

    if not _scan_book(book):
        return False

    try:
        if _buff["s1"] and _should_recast_song(_buff["s1"]): return _attempt_song(_buff["s1"])
        if _buff["s2"] and _should_recast_song(_buff["s2"]): return _attempt_song(_buff["s2"])
    except:
        pass
    return False


# =============================================================================
# UTILITY CHECKS - Town Buff / Arcane Focus / Bag of Sending / Trapped Crate
# =============================================================================
def _find_backpack_item_by_name(name_lower, recursive=False):
    try:
        for itm in (API.ItemsInContainer(API.Backpack, recursive) or []):
            if (itm.Name or "").strip().lower() == name_lower:
                return itm
    except:
        pass
    return None


def _parse_charges(serial):
    _request_opl([serial])
    for line in _props_lines(serial):
        if "charges" in line.lower():
            num = re.sub(r"\D", "", line)
            if num:
                try: return int(num)
                except: pass
    return None


PARALYZE_BUFF_WORDS = ["paraly"]     # buff titles like "Paralyze", "Paralyzed"


def _paralyze_buff():
    """Title of an active paralyze buff, or "" when you aren't paralyzed."""
    try:
        for b in API.ActiveBuffs() or []:
            title = str(getattr(b, "Title", "") or "")
            if any(w in title.lower() for w in PARALYZE_BUFF_WORDS):
                return title
    except:
        pass
    return "Paralyze" if _buff_up("Paralyze") else ""


def utility_trappedcrate_step():
    if not CFG["crate"]:
        return False
    # Only a real paralyze counts: the client's IsParalyzed flag is also set
    # while you cast a spell, so it is not used. Look at the buff bar instead.
    buff = _paralyze_buff()
    if not buff:
        return False
    if _timer_running("trappedcrate"):
        return False

    crate = None
    try:
        crate = API.FindType(TRAPPED_CRATE_ID, API.Backpack)
    except:
        pass
    _timer_create("trappedcrate", TRAPPED_CRATE_COOLDOWN_MS)
    if not crate:
        n = _ticks()
        if n - _crate["warned"] >= CRATE_WARN_MS:
            _crate["warned"] = n
            why = "buff: %s" % buff
            _head("No trapped crate! (%s)" % why, HUE_ERR)
            core.say("No trapped crate in backpack (%s). Turn 'Trapped crate' off on "
                     "the Bard tab if you don't carry one." % why, HUE_WARN)
        return False
    _head("Use trapped crate!", HUE_WARN)
    ok = core.use_item(int(crate.Serial), label="Trapped crate")
    if ok:
        _last("Used trapped crate")
    return ok


def utility_townbuff_step():
    if not CFG["town"]:
        return False
    if not _timer_running("towncheck"):
        if not _buff_up(TOWN_BUFF_NAME):
            _head("NO Town Bonus!", HUE_ERR)
            _timer_create("towncheck", TOWN_CHECK_MS)
    return False


def utility_arcanefocus_step():
    if not USE_ARCANE_FOCUS:
        return False
    if not _timer_running("arcanecheck"):
        try:
            focus = API.FindType(ARCANE_FOCUS_ID, API.Backpack)
        except:
            focus = None
        if not focus:
            _head("NO ARCANE FOCUS!", HUE_WARN)
            _timer_create("arcanecheck", ARCANE_CHECK_MS)
    return False


def utility_bagofsending_step():
    if not CFG["bos"]:
        return False
    acted = False

    try:
        p = API.Player
        if p.WeightMax and p.Weight >= p.WeightMax * BOS_WEIGHT_PCT \
                and not _timer_running("bosuse") \
                and not core.is_casting() and core.free("cursor"):
            bos = _find_backpack_item_by_name("a bag of sending", recursive=True)
            gold = API.FindType(GOLD_ID, API.Backpack)
            if bos and gold:
                _timer_create("bosuse", BOS_USE_THROTTLE_MS)
                if core.use_item(int(bos.Serial), target=int(gold.Serial),
                                 label="Bag of Sending"):
                    _head("Overweight! Sending gold to bank.", HUE_WARN)
                    _last("Sent gold to bank")
                    acted = True
    except:
        pass

    if not _timer_running("bagofsending"):
        bos = _find_backpack_item_by_name("a bag of sending", recursive=False)
        if not bos:
            _head("NO Bag of Sending!", HUE_ERR)
        else:
            charges = _parse_charges(bos.Serial)
            if charges is not None and charges < BOS_LOW_CHARGES:
                _head("Bag of Sending %i charges left!" % charges, HUE_WARN)
        _timer_create("bagofsending", BOS_CHECK_MS)

    return acted


def step_utility():
    _countdown_tick()
    if not _can_act():
        return False
    acted = False
    # Anti-paralyze runs before passive warnings.
    if utility_trappedcrate_step():
        acted = True
    utility_townbuff_step()
    utility_arcanefocus_step()
    if not acted and utility_bagofsending_step():
        acted = True
    return acted


STEPS = [
    (60, "Bard: provo/disco/peace", step_offense),
    (100, "Bard: utility", step_utility),
    (101, "Bard: buffs", step_buffs),
]


# =============================================================================
# ACTIONS (buttons / hotkeys) - quick flips only
# =============================================================================
def _toggle_master():
    CFG["master"] = not CFG["master"]
    core.pset(KEY_MASTER_ENABLED, _b(CFG["master"]))
    if CFG["master"]:
        _head("Auto-Bard: ON", HUE_OK)
    else:
        _head("Auto-Bard: OFF", HUE_WARN)
    core.request_redraw()


def _toggle_buffs():
    CFG["buffs"] = not CFG["buffs"]
    core.pset(KEY_BUFFS_ENABLED, _b(CFG["buffs"]))
    if CFG["buffs"]:
        _head("Bard Buffs: ON", HUE_OK)
        if not CFG["book"] and not _buff["prompting"]:
            _buff["prompting"] = True
            core.run_now(_pick_book)
    else:
        _head("Bard Buffs: OFF", HUE_WARN)
    core.request_redraw()


def _toggle_provo():
    CFG["provo"] = not CFG["provo"]
    core.pset(KEY_USE_PROVO, _b(CFG["provo"]))
    core.request_redraw()


def _toggle_disco():
    CFG["disco"] = not CFG["disco"]
    core.pset(KEY_USE_DISCO, _b(CFG["disco"]))
    core.request_redraw()


def _toggle_crate():
    CFG["crate"] = not CFG["crate"]
    core.pset(KEY_USE_CRATE, _b(CFG["crate"]))
    _crate["warned"] = 0
    _head("Trapped crate: %s" % ("ON" if CFG["crate"] else "OFF"),
          HUE_OK if CFG["crate"] else HUE_WARN)
    core.request_redraw()


def _toggle_town():
    CFG["town"] = not CFG["town"]
    core.pset(KEY_USE_TOWN_BUFF, _b(CFG["town"]))
    _timers.pop("towncheck", None)          # warn again right away when turned ON
    _head("Town buff check: %s" % ("ON" if CFG["town"] else "OFF"),
          HUE_OK if CFG["town"] else HUE_WARN)
    core.request_redraw()


def _toggle_bos():
    CFG["bos"] = not CFG["bos"]
    core.pset(KEY_USE_BOS, _b(CFG["bos"]))
    _timers.pop("bagofsending", None)
    _timers.pop("bosuse", None)
    _head("Bag of Sending: %s" % ("ON" if CFG["bos"] else "OFF"),
          HUE_OK if CFG["bos"] else HUE_WARN)
    core.request_redraw()


def _peace_single():
    _set_peace_mode("OFF" if CFG["peace"] == "SINGLE" else "SINGLE")
    core.request_redraw()


def _peace_aoe():
    _set_peace_mode("OFF" if CFG["peace"] == "AOE" else "AOE")
    core.request_redraw()


def _peace_off():
    _set_peace_mode("OFF")
    core.request_redraw()


def _clear_bard_memory():
    """Forget provoked pairs / discorded / unprovocable mobs (fresh fight)."""
    provoked_monsters.clear()
    discorded_serials.clear()
    unprovocable_serials.clear()
    _instr["bad"].clear()
    _instr["t"] = 0
    _head("Bard: target memory cleared", HUE_INFO)
    core.request_redraw()


ACTIONS = [
    ("bard_master",       "Bard", "Auto-Bard ON/OFF",     _toggle_master),
    ("bard_buffs",        "Bard", "Bard Buffs ON/OFF",    _toggle_buffs),
    ("bard_provo",        "Bard", "Provocation ON/OFF",   _toggle_provo),
    ("bard_disco",        "Bard", "Discordance ON/OFF",   _toggle_disco),
    ("bard_peace_off",    "Bard", "Peace mode OFF",       _peace_off),
    ("bard_peace_single", "Bard", "Peace SINGLE on/off",  _peace_single),
    ("bard_peace_aoe",    "Bard", "Peace AoE on/off",     _peace_aoe),
    ("bard_pick_book",    "Bard", "Pick Mastery book",    core.queue(_pick_book)),
    ("bard_clear_memory", "Bard", "Clear bard targets",   _clear_bard_memory),
    ("bard_crate",        "Bard", "Trapped crate ON/OFF", _toggle_crate),
    ("bard_town",         "Bard", "Town buff check ON/OFF", _toggle_town),
    ("bard_bos",          "Bard", "Bag of Sending ON/OFF", _toggle_bos),
]

# Main menu: the big global ON/OFF button, and colours for pinned toggles.
MASTER = (lambda: CFG["master"], _toggle_master)
DEFAULT_PINS = []


def action_state(aid):
    return {"bard_master": CFG["master"], "bard_buffs": CFG["buffs"],
            "bard_provo": CFG["provo"], "bard_disco": CFG["disco"],
            "bard_peace_off": CFG["peace"] == "OFF",
            "bard_peace_single": CFG["peace"] == "SINGLE",
            "bard_peace_aoe": CFG["peace"] == "AOE",
            "bard_crate": CFG["crate"],
            "bard_town": CFG["town"], "bard_bos": CFG["bos"]}.get(aid)


# =============================================================================
# TAB
# =============================================================================
def _status_text():
    rem = (_cd["next"] - _ticks()) / 1000.0
    head = ("CD %.1fs" % rem) if rem > 0 else "Ready"
    if not CFG["master"]:
        head = "Auto-Bard off"
    last = _info["last"]
    return ("%s | %s" % (head, last) if last else head)[:44]


def _book_text():
    if not CFG["book"]:
        return "Book: not set"
    m = _buff["mastery"]
    kind = {MasteryInfo.PROV: "Provocation", MasteryInfo.PEACE: "Peacemaking"}.get(m, "?")
    return "Book: 0x%X (%s)" % (CFG["book"], kind)


def build_tab(ui):
    on = CFG["master"]
    full_w = ui.W - 2 * ui.PAD
    ui.button("Auto-Bard: ON" if on else "Auto-Bard: OFF", ui.PAD, ui.y, full_w, 26,
              _toggle_master, ui.ON if on else ui.OFF, "bard_master")
    ui.y += 26 + ui.GAP + 4

    def tog(label, val, cb, aid):
        # configured ON but Auto-Bard OFF -> amber "hold" like the old gump
        rgb = (ui.ON if on else ui.ARM) if val else ui.OFF
        return ("%s: %s" % (label, "ON" if val else "OFF"), cb, rgb, aid)

    ui.heading("Auto-Bard")
    ui.grid([tog("Buffs", CFG["buffs"], _toggle_buffs, "bard_buffs"),
             tog("Provo", CFG["provo"], _toggle_provo, "bard_provo"),
             tog("Disco", CFG["disco"], _toggle_disco, "bard_disco")], cols=3)

    ui.heading("Peacemaking")
    mode = CFG["peace"]

    def pm(m):
        return (ui.ON if on else ui.ARM) if mode == m and m != "OFF" else \
               (ui.ON if mode == m else None)

    ui.grid([("Off", _peace_off, pm("OFF"), "bard_peace_off"),
             ("Single", _peace_single, pm("SINGLE"), "bard_peace_single"),
             ("AoE", _peace_aoe, pm("AOE"), "bard_peace_aoe")], cols=3)

    ui.heading("Mastery book")
    ui.text_row(_book_text(), ui.C_TEXT if CFG["book"] else ui.C_DIM)
    ui.grid([("Pick Mastery book", core.queue(_pick_book), None, "bard_pick_book"),
             ("Clear targets", _clear_bard_memory, None, "bard_clear_memory")], cols=2)

    ui.heading("Utility")
    def util(label, val, cb, aid):
        return ("%s: %s" % (label, "ON" if val else "OFF"), cb,
                ui.ON if val else ui.OFF, aid)

    ui.grid([util("Town buff check", CFG["town"], _toggle_town, "bard_town"),
             util("Bag of Sending", CFG["bos"], _toggle_bos, "bard_bos"),
             util("Trapped crate", CFG["crate"], _toggle_crate, "bard_crate")], cols=1)

    txt = _status_text()
    _ui["status"] = ui.text_row(txt)
    _ui["last_text"] = txt


def refresh_tab():
    _countdown_tick()
    lbl = _ui["status"]
    if lbl is None:
        return
    txt = _status_text()
    if txt != _ui["last_text"]:
        try:
            lbl.SetText(txt)
            _ui["last_text"] = txt
        except:
            pass


def tab_signature():
    return (CFG["master"], CFG["buffs"], CFG["provo"], CFG["disco"], CFG["peace"],
            CFG["book"], _buff["mastery"], CFG["crate"], CFG["town"], CFG["bos"])
