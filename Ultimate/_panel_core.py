# ============================================================================
# _panel_core.py - shared action arbiter for the Legion panel scripts
#
# Only this module targets, casts, uses skills, bandages or uses potions.
# Modules (_Healer / _Bard / _Tamer) call it instead of
# the API directly, so two features can never fight over the target cursor.
#
# CHANNELS - each has a "busy until" time; actions only claim what they need,
# so things that don't conflict run at the same time:
#   cursor  - from starting an action until its target(s) were clicked
#   spell   - casting + recovery
#   skill   - the server's shared skill timer (Lore, Taming, Provo, Disco, Peace)
#   bandage - a bandage is healing (ends early on the journal "finish" line)
#   potion  - potion cooldown
#   stone   - Healing Stone use delay
#   move    - an item drag/drop or equip is in flight (Gathering item moves)
# Nothing here blocks: begin() starts an action and returns; tick() clicks the
# target when the cursor appears.
#
# ONE LOOP: Ultimate.py runs every module (Tamer, Healer, Bard) in a single
# loop, so this one copy of the core sees all of them. The steps of all modules
# are one list sorted by priority; each pass starts every step whose channels
# are free, top to bottom, so a more urgent step always gets a free channel
# first and steps on different channels still run at the same time.
#
# MODULE INTERFACE (what _panel_host expects from _Tamer / _Healer / _Bard):
#   NAME = "Healer"                       module / window title
#   load()                                read saved settings (called once)
#   STEPS = [(priority, label, fn)]       fn() -> True if it started something
#   ACTIONS = [(id, group, label, cb)]    buttons/hotkeys; cb must be quick,
#                                         heavy work goes through core.queue(fn)
#   build_tab(ui)                         draw the full menu (see _panel_host.Ui)
#   tab_signature()                       tuple; full menu is rebuilt when it changes
#   refresh_tab()                         optional cheap live update
#   MASTER = (get_fn, toggle_fn)          optional global ON/OFF of the module
#   DEFAULT_PINS = [action ids]           buttons on its main menu by default
#   action_state(aid)                     optional: True/False/"arm" colours a button
#   main_info()                           optional one-line text for its main menu
#   on_start() / on_stop()                optional: module turned ON / OFF (or script stops)
#   core.services[name] = {...}           optional: functions other modules may call
#                                         (core.service("travel") -> Travel's functions)
# ============================================================================

API = globals().get("API")   # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
import time
import re

# ----------------------------- tunables -------------------------------------
TARGET_TIMEOUT_MS   = 4000      # give up on a target cursor after this
SPELL_RECOVERY_MS   = 1600      # spell channel after the target was clicked
BANDAGE_MAX_MS      = 12000     # bandage channel if no "finish" line is seen
BANDAGE_MIN_MS      = 1000
BANDAGE_RANGE       = 2         # tiles; no bandage is tried on anyone farther away
CURSOR_GRACE_MS     = 100       # wait this long after a cursor appears before clicking
PET_SCAN_RANGE      = 18
PET_SCAN_MS         = 2000

BANDAGE_ID          = 0x0E21

BANDAGE_END_MSGS = [
    "finish applying", "barely help", "did not stay close", "unable to resurrect",
    "are able to resurrect", "not damaged", "cannot be resurrected",
    "bandages have been", "heal that", "owner must be", "you have cured",
    "you have been cured", "you have healed", "you heal what little",
    "that being is not damaged", "you are able to resurrect",
]

HUE_INFO, HUE_OK, HUE_WARN, HUE_ERR = 88, 68, 52, 33

# ----------------------------- state ----------------------------------------
CHANNELS = ("cursor", "spell", "skill", "bandage", "potion", "stone", "move")
CH = dict((c, 0) for c in CHANNELS)    # channel -> busy until (ms)
_bandage = {"since": 0}         # when the current bandage was applied
_pending = {"p": None}          # the action waiting for its target cursor
_queue = []                     # user actions (clicks / hotkeys) for the host
# While the host runs one of your queued actions, _user["on"] is True: the
# action ignores automation's channel timers and cancels automation's pending
# target, so your input never waits behind a heal or a bard skill. Only a real
# server limit (a spell still being cast, the shared skill timer) makes it wait,
# and then for at most USER_WAIT_MS before it is tried anyway.
_user = {"on": False, "retry": False, "force": False}
USER_WAIT_MS    = 3000
USER_GIVE_UP_MS = 8000
prompt_hooks = []               # fn() -> True if it answered the open cursor
status = {"text": "Ready"}
_skill_cache = {}
_redraw = {"want": True}
# Modules that offer functions to other modules register them here, e.g.
# services["travel"] = {"go": ..., "busy": ...} (see _Travel.py).
services = {}
# Gump serials of Ultimate's own windows. Scripts that look for a server gump
# by its text must skip these: a button reply to one of them reaches the
# server as a reply to a gump it never sent, and the server drops the client.
own_gumps = set()


def gump_serial(g):
    """A gump's serial (0 if unknown)."""
    for obj in (g, getattr(g, "Gump", None)):
        try:
            v = getattr(obj, "ServerSerial", None) if obj is not None else None
            if v:
                return int(v)
        except:
            pass
    return 0


def server_gump_ids():
    """Ids of the gumps the server sent that are open now (never Ultimate's
    own windows or other script-made gumps)."""
    ids = []
    try:
        for g in API.GetAllGumps() or []:
            if getattr(g, "IsFromServer", True) is False:
                continue
            v = gump_serial(g)
            if v and v not in own_gumps and v not in ids:
                ids.append(v)
    except:
        pass
    return ids


_BUTTON_RE = re.compile(r"\{\s*(?:button|buttontileart)\s+([^}]*)\}", re.I)


def gump_buttons(gid):
    """Button ids of an open server gump, read from the layout the server sent
    ({ button x y up down type page id }). None if the layout can't be read."""
    try:
        g = API.GetGump(int(gid))
    except:
        g = None
    if g is None:
        return None
    text = None
    for obj in (g, getattr(g, "Gump", None)):
        try:
            text = getattr(obj, "PacketGumpText", None) if obj is not None else None
        except:
            text = None
        if text:
            break
    if not text:
        return None
    ids = set()
    for m in _BUTTON_RE.finditer(str(text)):
        parts = m.group(1).split()
        if len(parts) >= 7:
            try:
                ids.add(int(parts[6]))
            except:
                pass
    return ids or None           # no buttons found: treat the layout as unreadable


def reply_gump(button, gid):
    """API.ReplyGump, but only with a button the gump really has: ServUO-based
    shards disconnect a client that answers a gump with a button it doesn't
    have ("socket error"). 0 (close) is always fine. When the layout can't be
    read the reply is sent as before. Returns True if it was sent."""
    button = int(button)
    if button != 0:
        ids = gump_buttons(gid)
        if ids is not None and button not in ids:
            return False
    try:
        API.ReplyGump(button, int(gid))
        return True
    except:
        return False


def service(name):
    """A module's shared functions (dict), or None if that module isn't loaded."""
    return services.get(name)


def request_redraw():
    """Ask the host to rebuild the gump on its next pass."""
    _redraw["want"] = True


def now_ms():
    return int(time.time() * 1000)


# ----------------------------- messages / persistence -----------------------
def say(msg, hue=HUE_INFO):
    status["text"] = msg
    try:
        API.SysMsg(str(msg), hue)
    except:
        pass


def head(msg, hue=HUE_INFO):
    status["text"] = msg
    try:
        API.HeadMsg(str(msg), API.Player.Serial, hue)
    except:
        say(msg, hue)


def set_status(msg):
    status["text"] = str(msg)


def pget(key, default=""):
    try:
        v = API.GetPersistentVar(key, "", API.PersistentVar.Char)
        return default if v in (None, "") else v
    except:
        return default


def pset(key, val):
    try:
        API.SavePersistentVar(key, str(val), API.PersistentVar.Char)
    except:
        pass


def pget_bool(key, default=False):
    v = pget(key, "")
    if v == "":
        return default
    return str(v).strip().lower() in ("1", "true", "on", "yes")


def pget_int(key, default=0):
    try:
        return int(float(pget(key, default)))
    except:
        return default


def queue(fn, *args):
    """Return a callback that queues fn(*args) for the host loop."""
    def _cb():
        _queue.append({"fn": lambda: fn(*args), "t": 0})
    return _cb


def run_now(fn, *args):
    _queue.append({"fn": lambda: fn(*args), "t": 0})


def retrying():
    """True inside a user action that hit a real server limit and will be
    tried again next tick (callers skip their 'Busy' message)."""
    return _user["on"] and _user["retry"]


# ----------------------------- player / mobiles -----------------------------
def me():
    return API.Player


def mob(serial):
    if not serial:
        return None
    try:
        m = API.FindMobile(int(serial))
        if m is None or m.IsDestroyed:
            return None
        return m
    except:
        return None


def hp_pct(m):
    """0-100, or -1 when the client doesn't know the hits yet."""
    try:
        if m.IsDead:
            return 0
        if m.HitsMax and m.HitsMax > 0:
            return int(round(100.0 * m.Hits / m.HitsMax))
    except:
        pass
    return -1


def player_can_act():
    try:
        p = API.Player
        return not p.IsDead
    except:
        return False


def buff_titles():
    """Lower-cased titles of your active buffs, or None if the list can't be read."""
    try:
        return [str(getattr(b, "Title", "") or "").strip().lower()
                for b in (API.ActiveBuffs() or [])]
    except:
        return None


def buff_active(names):
    """True if a buff whose WHOLE title is one of names is active.
    API.BuffExists matches part of a title ("Poison" is found in "Poison
    Immunity", "Curse" in "Curse Weapon"), so it is only a fallback."""
    titles = buff_titles()
    if titles is None:
        for n in names:
            try:
                if API.BuffExists(n):
                    return True
            except:
                pass
        return False
    want = set(str(n).strip().lower() for n in names)
    return any(t in want for t in titles)


def is_casting():
    try:
        return bool(API.Player.IsCasting)
    except:
        return False


# ----------------------------- skills ---------------------------------------
SKILL_TTL_MS = 3000
_skills = {"ready": False}      # True once any skill has read above 0


def skills_ready():
    """The client has your skill list. Until then every skill reads 0."""
    return _skills["ready"]


def skill_value(name):
    """Skill value (110.0 = 110), or None when unknown. A 0 read before any
    skill has read above 0 means the skill list hasn't arrived yet: unknown."""
    c = _skill_cache.get(name)
    if c and now_ms() - c[0] < SKILL_TTL_MS:
        return c[1]
    val = None
    try:
        s = API.GetSkill(name)
        if s is not None:
            v = getattr(s, "Value", None)
            if v is None:
                v = getattr(s, "Base", None)
            if v is not None:
                val = float(v)
    except:
        val = None
    if val is not None and val > 0:
        _skills["ready"] = True
    elif val is not None and not _skills["ready"]:
        return None                 # not loaded yet: don't cache, read again next time
    _skill_cache[name] = (now_ms(), val)
    return val


def skill_at_least(name, minimum):
    """Unknown skill value counts as allowed (same as legion_healer)."""
    v = skill_value(name)
    return v is None or v >= minimum


# ----------------------------- journal --------------------------------------
def journal_since(texts, since_ms):
    """True if any journal line (lower-cased) since since_ms contains a text.
    Read-only, so several features can watch the journal without clearing it."""
    secs = max(0.3, (now_ms() - since_ms) / 1000.0 + 0.2)
    try:
        entries = API.GetJournalEntries(secs) or []
    except:
        return False
    for e in entries:
        try:
            t = (e.Text or "").lower()
        except:
            continue
        for x in texts:
            if x in t:
                return True
    return False


def journal_text_since(since_ms):
    secs = max(0.3, (now_ms() - since_ms) / 1000.0 + 0.2)
    try:
        return [(e.Text or "") for e in (API.GetJournalEntries(secs) or [])]
    except:
        return []


# ----------------------------- channels -------------------------------------
def free(*chs):
    """All named channels free. 'cursor' also needs no open cursor at all."""
    n = now_ms()
    if _user["on"]:
        # Your action: automation's holds don't count (begin() clears the
        # pending target). Only the server's shared skill timer is respected.
        if "skill" in chs and n < CH.get("skill", 0) and not _user["force"]:
            return False
        return True
    for c in chs:
        if n < CH.get(c, 0):
            return False
        if c == "cursor" and (_pending["p"] is not None or has_target()):
            return False
    return True


def hold(ch, ms):
    CH[ch] = max(CH.get(ch, 0), now_ms() + int(ms))


def hold_reset(ch, ms):
    CH[ch] = now_ms() + int(ms)


def release(ch):
    CH[ch] = 0


def busy_text():
    n = now_ms()
    on = [c for c in CHANNELS if CH.get(c, 0) > n]
    if _pending["p"] is not None and "cursor" not in on:
        on.append("cursor")
    return ",".join(on) if on else "idle"


def has_target():
    try:
        return bool(API.HasTarget())
    except:
        return False


def cancel_target():
    try:
        if API.HasTarget():
            API.CancelTarget()
    except:
        pass


# ----------------------------- the arbiter ----------------------------------
def begin(label, start, targets=None, holds=None, timeout_ms=TARGET_TIMEOUT_MS,
          on_done=None, on_fail=None, need=("cursor",), check=None):
    """Start an action without waiting.
       start()    - the API call that starts it (CastSpell / UseSkill / UseObject)
       targets    - list of serials to click in order ("self" = TargetSelf,
                    a tuple (x, y, z[, graphic]) = a location / static);
                    empty -> no cursor expected
       holds      - {"spell": ms, ...} channels claimed right away
       need       - channels that must be free (cursor is added if targets)
       check      - check(target) -> False cancels instead of clicking that target
    Returns True if it was started."""
    targets = list(targets or [])
    need = list(need or [])
    if targets and "cursor" not in need:
        need.append("cursor")
    if not free(*need):
        if _user["on"]:
            _user["retry"] = True
        return False
    if _user["on"] and "cursor" in need:
        _make_way()
    if targets:
        hold("cursor", timeout_ms)          # claim it before the cursor can appear
    try:
        start()
    except Exception as e:
        say("%s failed: %s" % (label, e), HUE_ERR)
        if targets:
            release("cursor")
        return False
    for ch, ms in (holds or {}).items():
        hold(ch, ms)
    if targets:
        _pending["p"] = {"label": label, "targets": targets, "deadline": now_ms() + timeout_ms,
                         "on_done": on_done, "on_fail": on_fail, "check": check}
    else:
        set_status(label)
        if on_done:
            try:
                on_done()
            except:
                pass
    return True


def _make_way():
    """Your action needs the cursor: drop whatever is waiting for it."""
    if _pending["p"] is not None:
        _finish(False)              # cancels the open target, frees its channels
    elif has_target():
        cancel_target()             # e.g. an earlier pick cursor you left open
    release("cursor")


def _finish(ok):
    p = _pending["p"]
    _pending["p"] = None
    release("cursor")
    cb = p["on_done"] if ok else p["on_fail"]
    if not ok:
        cancel_target()
    if cb:
        try:
            cb()
        except:
            pass


def tick():
    """Call every loop: answers prompts, clicks pending targets, frees bandage."""
    # Bandage channel ends early when the journal says it finished.
    if now_ms() < CH["bandage"]:
        since = _bandage["since"]
        if since and now_ms() - since >= BANDAGE_MIN_MS and \
                journal_since(BANDAGE_END_MSGS, since):
            release("bandage")

    p = _pending["p"]
    if has_target():
        # e.g. the bard's "What instrument shall you play?" cursor
        for h in prompt_hooks:
            try:
                if h():
                    if p is not None:          # the real target cursor comes next
                        p["deadline"] = now_ms() + TARGET_TIMEOUT_MS
                        p["seen"] = 0
                        hold("cursor", TARGET_TIMEOUT_MS)
                    return
            except:
                pass

    if p is None:
        return
    if has_target():
        # Give a prompt's journal line one tick to arrive before clicking, so a
        # prompt cursor is never answered with the action's target.
        if not p.get("seen"):
            p["seen"] = now_ms()
            return
        if now_ms() - p["seen"] < CURSOR_GRACE_MS:
            return
        p["seen"] = 0
        t = p["targets"].pop(0)
        chk = p.get("check")
        if chk is not None:
            try:
                ok_t = chk(t)
            except:
                ok_t = False
            if not ok_t:
                set_status("%s: out of range - cancelled" % p["label"])
                _finish(False)          # cancels the cursor, nothing is clicked
                return
        try:
            if t == "self":
                API.TargetSelf()
            elif isinstance(t, tuple):          # a location: (x, y, z) or (x, y, z, graphic)
                if len(t) > 3 and t[3] is not None:
                    API.Target(int(t[0]), int(t[1]), int(t[2]), int(t[3]))
                else:
                    API.Target(int(t[0]), int(t[1]), int(t[2]))
            else:
                API.Target(int(t))
        except:
            pass
        if not p["targets"]:
            set_status(p["label"])
            _finish(True)
        else:
            p["deadline"] = now_ms() + TARGET_TIMEOUT_MS     # wait for the next cursor
            hold("cursor", TARGET_TIMEOUT_MS)
        return
    if now_ms() >= p["deadline"]:
        _finish(False)


def pending_label():
    p = _pending["p"]
    return p["label"] if p else ""


# ----------------------------- Honor (virtue) -------------------------------
# Shared by every role that starts fights (Melee, Tamer, later casters):
# honor a new, undamaged target, then attack / send pets / cast.
# One setting for all modules, saved per character.
HONOR_KEY      = "Ultimate:HonorFirst"
HONOR_WAIT_MS  = 2000       # cursor busy this long -> go ahead without Honor
HONOR_PICK_MS  = 6000       # time you get to click a target (the loop waits meanwhile)
_honor = {"on": None, "done": set(), "wait": {}}


def honor_enabled():
    if _honor["on"] is None:
        _honor["on"] = str(pget(HONOR_KEY, "1")) == "1"
    return _honor["on"]


def toggle_honor():
    _honor["on"] = not honor_enabled()
    pset(HONOR_KEY, "1" if _honor["on"] else "0")
    head("Honor first: %s" % ("ON" if _honor["on"] else "OFF"),
         HUE_OK if _honor["on"] else HUE_WARN)
    request_redraw()


def _honor_mark(serial):
    if len(_honor["done"]) > 300:
        _honor["done"].clear()
    _honor["done"].add(int(serial))
    _honor["wait"].pop(int(serial), None)


def honored(serial):
    return int(serial) in _honor["done"]


def honor_first(target, then, wait_ms=HONOR_WAIT_MS):
    """Honor a target before you act on it.
    target - mobile or serial; then(serial) is called after Honor's click
             (also when Honor could not be clicked once started).
    Returns True  - Honor started (then() follows) or waiting for the cursor:
                    don't act on the target yet.
            False - act now: Honor is off, already done, the target is
                    damaged, or the cursor stayed busy for wait_ms."""
    if not honor_enabled():
        return False
    try:
        serial = int(target) if isinstance(target, int) else int(target.Serial)
    except:
        return False
    if serial in _honor["done"]:
        return False
    m = mob(serial)
    if m is None or 0 <= hp_pct(m) < 100:       # Honor only works on an undamaged target
        _honor_mark(serial)
        return False
    n = now_ms()
    deadline = _honor["wait"].setdefault(serial, n + wait_ms)
    done = lambda: then(serial)
    if begin("Honor", lambda: API.Virtue("honor"), [serial], on_done=done, on_fail=done,
             check=lambda t: mob(t) is not None):
        _honor_mark(serial)
        try:
            API.HeadMsg("Honor!", serial, 1153)
        except:
            pass
        return True
    if n < deadline:
        return True
    _honor_mark(serial)
    return False


def honor_pick(then, label="Honor"):
    """You pick the target with the client's own cursor (so we know what you
    clicked), it gets Honor, then then(serial) runs. Esc / timeout: nothing.
    Honor's own cursor can't be used for this: the client doesn't record what
    you click with it. The loop waits while the cursor is open (at most
    HONOR_PICK_MS). Returns True (handled)."""
    if _user["on"]:
        _make_way()
    set_status("%s: pick a target" % label)
    head("%s: pick a target" % label, HUE_INFO)
    try:
        t = int(API.RequestTarget(HONOR_PICK_MS / 1000.0) or 0)
    except:
        t = 0
    if not t or mob(t) is None:
        set_status("%s: cancelled" % label)
        return True
    if not honor_first(t, then, 0):     # Honor off / already honored / damaged
        try:
            then(t)
        except Exception as e:
            say("%s: %s" % (label, e), HUE_ERR)
    return True


# ----------------------------- common actions -------------------------------
def _target_list(serial):
    if serial is None:
        return []
    return ["self" if serial == "self" else serial]


def cast(spell, serial=None, recovery_ms=SPELL_RECOVERY_MS, on_done=None, on_fail=None,
         label=None):
    """Cast a spell; serial None = no target, "self" = TargetSelf."""
    if is_casting():
        if _user["on"]:
            _user["retry"] = True   # wait for the current cast, then yours
        return False
    def _start():
        API.CastSpell(spell)
    tl = _target_list(serial)
    # The spell channel covers the cast time too (the cursor only appears after it).
    return begin(label or spell, _start, tl,
                 holds={"spell": TARGET_TIMEOUT_MS if tl else recovery_ms},
                 need=("spell", "cursor") if tl else ("spell",),
                 on_done=_chain(lambda: hold_reset("spell", recovery_ms), on_done),
                 on_fail=_chain(lambda: release("spell"), on_fail))


def _chain(a, b):
    def _f():
        if a:
            a()
        if b:
            b()
    return _f


def use_skill(skill, serial=None, skill_ms=1000, on_done=None, on_fail=None, label=None):
    """Use a skill. skill_ms = how long the shared skill timer is blocked."""
    def _start():
        API.UseSkill(skill)
    tl = _target_list(serial)
    return begin(label or skill, _start, tl, holds={"skill": skill_ms},
                 need=("skill", "cursor") if tl else ("skill",),
                 on_done=on_done, on_fail=on_fail)


def use_item(serial, channel=None, ms=0, target=None, label="Use item", on_done=None,
             on_fail=None, check=None):
    def _start():
        API.UseObject(int(serial))
    tl = _target_list(target)
    need = [channel] if channel else []
    if tl:
        need.append("cursor")
    return begin(label, _start, tl, holds={channel: ms} if channel else None,
                 need=tuple(need), on_done=on_done, on_fail=on_fail, check=check)


def find_bandage():
    try:
        b = API.FindType(BANDAGE_ID, API.Backpack)
        if b:
            return b.Serial
    except:
        pass
    return 0


def in_bandage_range(serial, max_range=None):
    """You (always) or a mobile within bandage range; unknown/gone = False."""
    if serial == "self":
        return True
    try:
        if int(serial) == int(API.Player.Serial):
            return True
    except:
        pass
    m = mob(serial)
    if m is None:
        return False
    try:
        return int(m.Distance) <= (BANDAGE_RANGE if max_range is None else max_range)
    except:
        return False


def bandage(serial, label=None, max_ms=BANDAGE_MAX_MS):
    """Apply a bandage to serial ("self" for yourself). Non-blocking.
    Never tried on anyone out of bandage range (checked now and again right
    before the target click)."""
    if not in_bandage_range(serial):
        if _user["on"]:
            head("Too far for a bandage (max %d tiles)" % BANDAGE_RANGE, HUE_WARN)
        return False
    b = find_bandage()
    if not b:
        return False
    def _done():
        _bandage["since"] = now_ms()
        hold_reset("bandage", max_ms)
    ok = use_item(b, "bandage", max_ms, target=serial,
                  label=label or "Bandage", on_done=_done,
                  on_fail=lambda: release("bandage"), check=in_bandage_range)
    if ok:
        _bandage["since"] = now_ms()
    return ok


# ----------------------------- pets (shared list) ---------------------------
KEY_KNOWN = "TamerPanel:KnownPets"      # "serial=name;serial=name"
KEY_HEALER_PETS = "LegionHealer_Pets"   # legion_healer's old list "serial,serial"
known_pets = {}                          # serial -> name
_pet_scan = {"t": 0, "list": []}
pet_cfg = {"auto": True}


def load_pets():
    known_pets.clear()
    for part in pget(KEY_KNOWN, "").split(";"):
        if "=" in part:
            s, name = part.split("=", 1)
            try:
                known_pets[int(s)] = name
            except:
                pass
    for part in pget(KEY_HEALER_PETS, "").split(","):
        try:
            s = int(part.strip())
            if s and s not in known_pets:
                known_pets[s] = ""
        except:
            pass


def save_pets():
    parts = ["%d=%s" % (s, str(n).replace(";", " ").replace("=", " "))
             for s, n in known_pets.items()]
    pset(KEY_KNOWN, ";".join(parts))
    pset(KEY_HEALER_PETS, ",".join(str(s) for s in known_pets))


def add_pet(serial, name=""):
    serial = int(serial)
    try:
        if serial == API.Player.Serial:
            return False
    except:
        pass
    if serial in known_pets and (not name or known_pets[serial] == name):
        return False
    known_pets[serial] = name or known_pets.get(serial, "")
    save_pets()
    return True


def clear_pets():
    known_pets.clear()
    save_pets()
    _pet_scan["t"] = 0


def pet_name(m):
    try:
        if m.Name:
            return m.Name
    except:
        pass
    return known_pets.get(getattr(m, "Serial", 0), "") or "?"


def scan_pets(force=False):
    """Your pets in range (alive and dead), nearest first. Cached ~2 s."""
    if not force and now_ms() - _pet_scan["t"] < PET_SCAN_MS:
        return _pet_scan["list"]
    _pet_scan["t"] = now_ms()
    try:
        my = API.Player.Serial
    except:
        return _pet_scan["list"]
    found, changed = {}, False
    if pet_cfg["auto"]:
        try:
            for m in API.GetAllMobiles(distance=PET_SCAN_RANGE) or []:
                try:
                    if m.Serial != my and m.IsRenamable:
                        found[m.Serial] = m
                        if m.Name and known_pets.get(m.Serial) != m.Name:
                            known_pets[m.Serial] = m.Name
                            changed = True
                except:
                    pass
        except:
            pass
    for s in list(known_pets.keys()):
        if s in found:
            continue
        m = mob(s)
        if m is None:
            continue
        try:
            if m.IsDead or m.IsRenamable:
                if m.Distance <= PET_SCAN_RANGE:
                    found[s] = m
            elif pet_cfg["auto"]:
                del known_pets[s]          # alive but not ours any more
                changed = True
        except:
            pass
    if changed:
        save_pets()
    pets = list(found.values())
    try:
        pets.sort(key=lambda m: m.Distance)
    except:
        pass
    _pet_scan["list"] = pets
    return pets


def pet_serials():
    return list(known_pets.keys())
