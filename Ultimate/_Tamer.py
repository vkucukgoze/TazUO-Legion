# ============================================================================
# _Tamer.py - Tamer module of Ultimate (driven by _panel_host)
#
# Pet list (click to select), orders to ALL or the selected pet, every pet
# command, Animal Lore / Taming (pick, re-tame, keep taming), Veterinary,
# manual pet spells, Combat Training, Mount. Automatic pet healing is done by
# the Healer module (turn it on in the Ultimate master menu).
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
core = globals().get("core")   # the shared _panel_core, injected by _panel_host

NAME = "Tamer"

MAX_PET_ROWS     = 6
HOSTILE_RANGE    = 12
MAGE_RANGE       = 10
VET_RANGE        = 2
TAME_MAX_MS      = 25000
TAME_RETRY_MS    = 2000
RELEASE_ARM_MS   = 3000
LORE_SKILL_MS    = 1000

K = "TamerPanel:"
KEY_SEL, KEY_SCOPE, KEY_LAST_TAME = K + "Selected", K + "Scope", K + "LastTame"

TAME_DONE_MSGS = ["accept you as master", "looks tame already", "cannot be tamed",
                  "no chance of taming", "can't tame that", "else tamed",
                  "too many followers", "too many pets"]
TAME_FAIL_MSGS = ["fail to tame", "too far away", "angered", "can't see"]

st = {"selected": 0, "scope_all": True, "last_tame": 0, "keep_taming": False,
      "release_armed_at": 0, "tame_started": 0, "tame_next": 0}
_w = {"pets": []}        # [(serial, label, bar)] for live refresh



# ----------------------------- pets -----------------------------------------
def _selected():
    return core.mob(st["selected"])


def _need_selected(what):
    m = _selected()
    if m is None:
        core.head("Select a pet first (%s)" % what, core.HUE_WARN)
    return m


def select_pet(serial):
    st["selected"] = int(serial)
    core.pset(KEY_SEL, st["selected"])
    m = core.mob(serial)
    if m is not None:
        core.head("Selected: %s" % core.pet_name(m), core.HUE_OK)
    core.request_redraw()


def cycle_pet(d=1):
    pets = core.scan_pets()[:MAX_PET_ROWS]
    if not pets:
        core.head("No pets nearby", core.HUE_WARN)
        return
    serials = [m.Serial for m in pets]
    i = serials.index(st["selected"]) if st["selected"] in serials else -1
    select_pet(serials[(i + d) % len(serials)])


def toggle_scope():
    st["scope_all"] = not st["scope_all"]
    core.pset(KEY_SCOPE, "1" if st["scope_all"] else "0")
    core.request_redraw()


# ----------------------------- commands -------------------------------------
def _prefix():
    if st["scope_all"]:
        return "all"
    m = _selected()
    if m is None:
        core.head("No selected pet - ordering ALL", core.HUE_WARN)
        return "all"
    return core.pet_name(m)


def say_cmd(verb):
    text = "%s %s" % (_prefix(), verb)
    API.Msg(text)
    core.set_status(text)


def cmd_pick(verb):
    say_cmd(verb)        # the server gives you the cursor - you click


def _nearest_hostile():
    noto = [API.Notoriety.Gray, API.Notoriety.Criminal,
            API.Notoriety.Enemy, API.Notoriety.Murderer]
    try:
        mobs = API.GetAllMobiles(distance=HOSTILE_RANGE, notoriety=noto, hasLineOfSight=True) or []
    except:
        mobs = []
    my = API.Player.Serial
    for m in mobs:
        try:
            if m.Serial == my or m.IsDead or m.IsRenamable or m.Serial in core.known_pets:
                continue
            if API.IsFriend(m.Serial):
                continue
            return m
        except:
            pass
    return None


def _send_kill(serial):
    """'<pet|all> kill' and click the target."""
    m = core.mob(serial)
    if m is None:
        core.head("Target is gone", core.HUE_WARN)
        return
    text = "%s kill" % _prefix()
    if not core.begin("Kill: %s" % (m.Name or "target"), lambda: API.Msg(text), [serial]):
        _busy_msg()


def _kill_after_honor(serial):
    core.run_now(_send_kill, serial)    # your action: runs next tick, ahead of automation


def cmd_kill_nearest():
    m = _nearest_hostile()
    if m is None:
        core.head("No hostile in range", core.HUE_WARN)
        return
    # Honor first (core setting); the kill order follows Honor's click.
    if core.honor_first(m, _kill_after_honor, 0):
        return
    _send_kill(int(m.Serial))


def cmd_kill_pick():
    """Honor ON: you pick the target with Honor's cursor, then the pets get
    the kill order on it. Honor OFF: the server's kill cursor as before."""
    if not core.honor_enabled():
        cmd_pick("kill")
        return
    if not core.honor_pick(_kill_after_honor, "Kill"):
        _busy_msg()


def cmd_named(verb):
    m = _need_selected(verb)
    if m is not None:
        API.Msg("%s %s" % (core.pet_name(m), verb))
        core.set_status("%s: pick a player" % verb)


def cmd_release():
    n = core.now_ms()
    if n - st["release_armed_at"] > RELEASE_ARM_MS:
        st["release_armed_at"] = n
        core.head("Click Release again to confirm", core.HUE_WARN)
        core.request_redraw()
        return
    st["release_armed_at"] = 0
    core.request_redraw()
    say_cmd("release")


# ----------------------------- skills ---------------------------------------
def _busy_msg():
    if core.retrying():
        return          # the host tries it again in a moment
    core.head("Busy (%s) - try again" % core.busy_text(), core.HUE_WARN)


def lore_pet():
    m = _need_selected("lore")
    if m is not None and not core.use_skill("Animal Lore", m.Serial, LORE_SKILL_MS):
        _busy_msg()


def lore_pick():
    if not core.use_skill("Animal Lore", None, LORE_SKILL_MS):     # cursor left to you
        _busy_msg()


def _start_tame(serial):
    def _done():
        st["tame_started"] = core.now_ms()
    ok = core.use_skill("Animal Taming", serial, TAME_MAX_MS, on_done=_done,
                        on_fail=lambda: core.release("skill"),
                        label="Taming %s" % (getattr(core.mob(serial), "Name", "") or "creature"))
    if not ok:
        _busy_msg()
    return ok


def tame_pick():
    core.head("Target the creature to tame", core.HUE_INFO)
    serial = API.RequestTarget(15)
    if not serial:
        return
    st["last_tame"] = int(serial)
    core.pset(KEY_LAST_TAME, st["last_tame"])
    # Its own queue entry, so waiting for the skill timer never asks you to
    # pick the creature again.
    core.run_now(_start_tame, int(serial))


def retame():
    if not st["last_tame"] or core.mob(st["last_tame"]) is None:
        core.head("No last tame target in range", core.HUE_WARN)
        return
    _start_tame(st["last_tame"])


def toggle_keep_taming():
    if not st["keep_taming"] and not st["last_tame"]:
        core.head("Use Tame (pick) first", core.HUE_WARN)
        return
    st["keep_taming"] = not st["keep_taming"]
    core.request_redraw()


def vet_pet():
    m = _need_selected("vet")
    if m is None:
        return
    if not core.in_bandage_range(m.Serial, VET_RANGE):
        core.head("%s is too far for a bandage" % core.pet_name(m), core.HUE_WARN)
    elif not core.find_bandage():
        core.head("No bandages!", core.HUE_ERR)
    elif not core.bandage(m.Serial, ("Rez " if m.IsDead else "Vet ") + core.pet_name(m)):
        _busy_msg()


SPELL_REQ = {"Greater Heal": ("Magery", 60, 11), "Cure": ("Magery", 40, 6),
             "Gift of Renewal": ("Spellweaving", 20, 14), "Cleansing Winds": ("Mysticism", 58, 20)}


def cast_on_pet(spell):
    m = _need_selected(spell)
    if m is None:
        return
    req = SPELL_REQ.get(spell)
    if req and not core.skill_at_least(req[0], req[1]):
        core.head("%s needs %s %d" % (spell, req[0], req[1]), core.HUE_WARN)
        return
    if req and API.Player.Mana < req[2]:
        core.head("Not enough mana for %s" % spell, core.HUE_WARN)
        return
    if m.Distance > MAGE_RANGE:
        core.head("%s out of range" % core.pet_name(m), core.HUE_WARN)
        return
    ok = core.cast(spell, m.Serial, label="%s -> %s" % (spell, core.pet_name(m)))
    if not ok:
        _busy_msg()


def combat_training():
    m = _selected()
    if not core.cast("Combat Training", m.Serial if m is not None else None):
        _busy_msg()


def mount():
    try:
        if API.Player.IsMounted:
            API.Dismount()
            return
    except:
        pass
    m = _need_selected("mount")
    if m is not None:
        API.Mount(m.Serial)


# ----------------------------- step -----------------------------------------
def step_keep_taming():
    if not st["tame_started"] and not st["keep_taming"]:
        return False
    n = core.now_ms()
    if st["tame_started"]:
        if core.journal_since(TAME_DONE_MSGS, st["tame_started"]):
            st["tame_started"] = 0
            core.release("skill")
            if st["keep_taming"]:
                st["keep_taming"] = False
                core.request_redraw()
            core.head("Taming finished", core.HUE_OK)
            return False
        if core.journal_since(TAME_FAIL_MSGS, st["tame_started"]) or \
                n - st["tame_started"] >= TAME_MAX_MS:
            st["tame_started"] = 0
            core.release("skill")
            st["tame_next"] = n + TAME_RETRY_MS
        else:
            return False
    if not st["keep_taming"] or n < st["tame_next"] or not core.free("skill", "cursor"):
        return False
    m = core.mob(st["last_tame"])
    if m is None or m.IsDead or m.IsRenamable:
        st["keep_taming"] = False
        core.head("Already yours!" if (m is not None and m.IsRenamable) else
                  "Tame target gone - Keep Tame off", core.HUE_WARN)
        core.request_redraw()
        return False
    st["tame_next"] = n + TAME_RETRY_MS
    return _start_tame(m.Serial)


STEPS = [(70, "Tamer: keep taming", step_keep_taming)]

Q = core.queue
ACTIONS = [
    ("come",        "Commands", "Come",          Q(say_cmd, "come")),
    ("follow_me",   "Commands", "Follow Me",     Q(say_cmd, "follow me")),
    ("guard_me",    "Commands", "Guard Me",      Q(say_cmd, "guard me")),
    ("stay",        "Commands", "Stay",          Q(say_cmd, "stay")),
    ("stop",        "Commands", "Stop",          Q(say_cmd, "stop")),
    ("drop",        "Commands", "Drop",          Q(say_cmd, "drop")),
    ("kill_pick",   "Commands", "Kill (pick)",   Q(cmd_kill_pick)),
    ("kill_near",   "Commands", "Kill Nearest",  Q(cmd_kill_nearest)),
    ("follow_pick", "Commands", "Follow (pick)", Q(cmd_pick, "follow")),
    ("friend",      "Commands", "Friend",        Q(cmd_named, "friend")),
    ("transfer",    "Commands", "Transfer",      Q(cmd_named, "transfer")),
    ("release",     "Commands", "Release",       Q(cmd_release)),

    ("lore_pet",    "Skills",   "Lore Pet",      Q(lore_pet)),
    ("lore_pick",   "Skills",   "Lore (pick)",   Q(lore_pick)),
    ("tame_pick",   "Skills",   "Tame (pick)",   Q(tame_pick)),
    ("retame",      "Skills",   "Re-Tame Last",  Q(retame)),
    ("vet",         "Skills",   "Vet Pet",       Q(vet_pet)),
    ("gheal",       "Skills",   "Greater Heal",  Q(cast_on_pet, "Greater Heal")),
    ("cure",        "Skills",   "Cure Pet",      Q(cast_on_pet, "Cure")),
    ("gor",         "Skills",   "Gift Renewal",  Q(cast_on_pet, "Gift of Renewal")),
    ("cw",          "Skills",   "Cleansing Wnd", Q(cast_on_pet, "Cleansing Winds")),
    ("combat_trn",  "Skills",   "Combat Train",  Q(combat_training)),
    ("mount",       "Skills",   "Mount/Dismt",   Q(mount)),
    ("keep_tame",   "Skills",   "Keep Tame",     toggle_keep_taming),

    ("next_pet",    "Other",    "Next Pet",      lambda: cycle_pet(1)),
    ("prev_pet",    "Other",    "Prev Pet",      lambda: cycle_pet(-1)),
    ("scope",       "Other",    "Orders All/Sel", toggle_scope),
    ("honor",       "Other",    "Honor first",   core.toggle_honor),
]
_ACT = dict((a[0], a) for a in ACTIONS)


# ----------------------------- tab ------------------------------------------
def load():
    st["selected"] = core.pget_int(KEY_SEL, 0)
    st["scope_all"] = core.pget_bool(KEY_SCOPE, True)
    st["last_tame"] = core.pget_int(KEY_LAST_TAME, 0)


def on_stop():
    st["keep_taming"] = False
    if st["tame_started"]:
        st["tame_started"] = 0
        core.release("skill")       # the skill timer is shared with the Bard module


def main_info():
    """One line for the main menu: who your orders and pet buttons go to."""
    m = _selected()
    if m is None:
        pet = "Pet: (none selected)"
    else:
        pct = core.hp_pct(m)
        pet = "Pet: %s %s" % (core.pet_name(m)[:12], "?" if pct < 0 else "%d%%" % pct)
    return pet + ("  [ALL]" if st["scope_all"] else "")


def _armed():
    return st["release_armed_at"] > 0 and core.now_ms() - st["release_armed_at"] <= RELEASE_ARM_MS


def tab_signature():
    if st["release_armed_at"] and not _armed():
        st["release_armed_at"] = 0
    return (tuple(m.Serial for m in core.scan_pets()[:MAX_PET_ROWS]), st["selected"],
            st["scope_all"], st["keep_taming"], _armed(), core.honor_enabled())


def action_state(aid):
    """For the main menu: True/False colours a pinned button, None = plain."""
    if aid == "keep_tame":
        return st["keep_taming"]
    if aid == "scope":
        return not st["scope_all"]
    if aid == "honor":
        return core.honor_enabled()
    if aid == "release" and _armed():
        return "arm"
    return None


DEFAULT_PINS = ["come", "follow_me", "guard_me", "stay", "kill_pick", "kill_near",
                "vet", "lore_pet", "next_pet"]


def _grid(ui, group, skip=(), extra=()):
    items = []
    for aid, g, text, cb in ACTIONS:
        if g != group or aid in skip:
            continue
        rgb = None
        if aid == "release" and _armed():
            text, rgb = "CONFIRM?", ui.ARM
        items.append((text, cb, rgb, aid))
    ui.grid(items + list(extra), cols=3)


def build_tab(ui):
    pets = core.scan_pets()[:MAX_PET_ROWS]
    _w["pets"] = []
    _w["foll"] = ui.label("Followers -/-", ui.PAD, ui.y, 12, ui.C_DIM, ui.W - 2 * ui.PAD, "right")
    ui.heading("Pets  (click to select)")
    if not pets:
        ui.text_row("No pets nearby")
    for m in pets:
        sel = m.Serial == st["selected"]
        row = ui.box(ui.PAD, ui.y, ui.W - 2 * ui.PAD, 20, ui.C_SEL if sel else ui.C_ROW)
        lbl = ui.label(core.pet_name(m)[:16], ui.PAD + 4, ui.y + 3, 12)
        bar = ui.progress(ui.W - ui.PAD - 84, ui.y + 7, 80, 6)
        cb = (lambda s=m.Serial: select_pet(s))
        for c in (row, lbl, bar):
            ui.click(c, cb)
        _w["pets"].append((m.Serial, lbl, bar))
        ui.y += 22
    ui.y += 2

    sel = _selected()
    scope = "Orders to: ALL PETS" if st["scope_all"] else \
        "Orders to: %s" % (core.pet_name(sel) if sel else "(none)")
    ui.grid([(scope, toggle_scope, None if st["scope_all"] else ui.ON, "scope"),
             ui.toggle_item("Honor before Kill", core.honor_enabled(), core.toggle_honor,
                            "honor")], cols=2)

    ui.heading("Commands")
    _grid(ui, "Commands")
    ui.heading("Skills")
    _grid(ui, "Skills", skip=("keep_tame",),
          extra=[ui.toggle_item("Keep Tame", st["keep_taming"], toggle_keep_taming, "keep_tame")])
    ui.text_row("Auto pet healing: Healer module")
    refresh_tab()


def refresh_tab():
    try:
        p = API.Player
        _w["foll"].SetText("Followers %d/%d" % (p.Followers, p.FollowersMax))
    except:
        pass
    for serial, lbl, bar in _w["pets"]:
        m = core.mob(serial)
        if m is None:
            continue
        pct = core.hp_pct(m)
        tag = " [DEAD]" if m.IsDead else (" [PSN]" if m.IsPoisoned else "")
        hp = "?" if pct < 0 else "%d%%" % pct
        try:
            lbl.SetText("%s  %s  %dt%s" % (core.pet_name(m)[:16], hp, m.Distance, tag))
            bar.SetProgress(max(pct, 0), 100)
        except:
            pass
