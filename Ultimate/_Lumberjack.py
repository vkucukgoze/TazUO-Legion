# ============================================================================
# _Lumberjack.py - Lumberjacking module of Ultimate (Gathering)
# Rewrite of _RazorScripts\Full Auto Lumberjacking.py on top of:
#   Travel module   - runebook / atlas route spots and the trip home
#   Gathering module- axe, logs -> boards, pack animal, unloading, tree memory
#
# Loop: travel to the next route spot -> pick one of the 4 nearest trees that
# is not depleted (saved 20 min memory of the 4x3 wood area, kept across
# restarts) and at least 4 tiles away from you -> walk next to it -> chop with
# the axe targeting yourself (as Mining) until "not enough wood" -> next tree. When heavy: logs -> boards, boards/logs onto the
# pack animal; pack animal full -> home trip (Travel Home, everything to the
# chests) -> next route spot.
# 12 failures in a row on one tree stop the module (as the original did, so
# no tree is skipped silently).
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

NAME = "Lumberjack"
K = "Lumberjack:"

NEXT_TREE_MIN = 4               # next tree is at least this many tiles away
CHOP_TIMEOUT_MS = 10000
CHOP_DELAY_MS = 1000
MAX_FAILS = 12
WALK_TIMEOUT_MS = 15000
SIDE_TIMEOUT_MS = 8000

CHOP_OK = ["you chop some", "you put some"]
CHOP_DEPLETED = ["not enough wood here", "no harvestable resources"]   # "There are no harvestable resources nearby." (as Mining)
CHOP_FAR = ["that is too far away", "cannot be seen"]
CHOP_FAIL = ["fail to produce any useable wood"]

L = None            # Gathering library (core.service("gathering"))
R = None            # Runner
st = {"ride": {}, "tree": None, "unreach": set(), "fails": 0, "chop_t": 0, "walk_t": 0, "sides": [],
      "travel_fails": 0}
opt = {"boards": True, "first_tp": True, "alert": False, "radius": 30, "cooldown_min": 20,
       "area": True}
WOOD_BANK = (4, 3)      # RunUO/ServUO: trees in one 4x3 tile block share their wood
mem = {"m": None}
route = {"r": None}
tracker = {"t": None}
_w = {"status": None}


def T():
    return core.service("travel")


# ----------------------------- control --------------------------------------
def start():
    if L is None:
        core.head("Gathering module missing", core.HUE_ERR)
        return
    L.claim(NAME)
    R.running = True
    st["unreach"] = set()
    st["fails"] = 0
    st["walk_t"] = 0
    st["ride"] = {}
    tracker["t"].snapshot()
    gains["g"].session()
    if opt["first_tp"] and not route["r"].total():
        # No route yet: ask for the runebook / atlas now (runs before the next step)
        core.queue(lambda: L.route_add(route["r"], 16))()
        R.go("need_route")
    else:
        R.go("equip")
    R.say("started", core.HUE_OK)
    core.request_redraw()


def s_need_route():
    if not route["r"].total():
        return stop("no route - target a runebook / atlas (Options: Add book/atlas)")
    R.go("equip")


def stop(why=None):
    if R is None or not R.running:
        return
    R.running = False
    try:
        API.CancelPathfinding()
    except:
        pass
    R.say(why or "stopped", core.HUE_WARN if why else core.HUE_INFO)
    core.request_redraw()


def toggle():
    if R.running:
        stop()
    else:
        start()


def is_running():
    return R is not None and R.running


def set_opt(k, v):
    opt[k] = v
    core.pset(K + k, ("1" if v else "0") if isinstance(v, bool) else v)
    if k == "cooldown_min":
        mem["m"].cooldown = v * 60000
    if k == "area":
        _make_mem()
    core.request_redraw()


def _make_mem():
    """Emptied trees, saved with the time: skipped for the cooldown even after a
    restart. Area mode remembers the whole 4x3 block the wood is shared in."""
    if opt["area"]:
        mem["m"] = L.SpotMemory(K + "TreeBanks", opt["cooldown_min"] * 60000, WOOD_BANK)
    else:
        mem["m"] = L.SpotMemory(K + "Trees", opt["cooldown_min"] * 60000)


def force_home():
    if not R.running:
        start()
    R.go("home")


def next_spot():
    route["r"].advance()
    if R.running:
        R.go("travel")


# ----------------------------- stages ---------------------------------------
def s_equip():
    r = L.equip(L.AXES)
    if r is None:
        return stop("no axe")
    if not r:
        return R.go("equip", 300)
    pw = L.pet_weight()
    if pw is not None and pw >= L.cfg["pet_limit"]:
        R.say("pack animal full - going home")
        return R.go("home")
    if not L.ride_ready(st["ride"]):
        R.say("mounting the pack animal")
        return R.go("equip", 400)
    R.go("travel" if opt["first_tp"] else "scan")


def s_remount():
    """After loading the pack animal: ride it again, then back to the tree."""
    if not L.ride_ready(st["ride"]):
        return R.go("remount", 400)
    R.go("walk")


def s_travel():
    if not L.ride_ready(st["ride"]):        # ride it, or it stays behind on recall
        R.say("mounting the pack animal")
        return R.go("travel", 400)
    rt = route["r"]
    cur = rt.current()
    if cur is None:
        R.say("no route - working here")
        return R.go("scan")
    t = T()
    if t is None or not t["ready"]():
        return stop("turn the Travel module ON")

    def ok():
        st["travel_fails"] = 0
        st["unreach"] = set()
        R.go("scan", 500)

    def bad(why):
        st["travel_fails"] += 1
        if st["travel_fails"] >= max(3, rt.total()):
            stop("travel keeps failing: %s" % why)
        else:
            rt.advance()
            R.go("travel", 2000)

    ok_now, why = t["can_travel"](t["method"]())
    if not ok_now:
        R.say("%s - waiting" % why)
        return R.go("travel", 2000)
    if t["go"](cur[0], cur[1], None, lambda: ok(), bad):
        R.go("travelling")
    else:
        R.go("travel", 1500)


def s_travelling():
    pass                                    # Travel callbacks move us on


def _safety():
    if not opt["alert"]:
        return
    try:
        me = API.Player.Serial
        for m in API.GetAllMobiles(distance=18, isHuman=True, isFriend=False) or []:
            if m.Serial != me:
                core.head("Player near: %s" % m.Name, core.HUE_WARN)
                break
        inv = API.NearestMobiles([API.Notoriety.Invulnerable], 18) or []
        if inv:
            core.head("Invulnerable near: %s" % inv[0].Name, core.HUE_WARN)
    except:
        pass


def s_scan():
    _safety()
    m = mem["m"]
    m.prune()
    found = L.scan_statics(L.TREES, opt["radius"])
    trees = [t for t in found
             if not m.cooling(t[0], t[1]) and (t[0], t[1]) not in st["unreach"]]
    # the next tree is at least NEXT_TREE_MIN tiles from where you stand now
    p = API.Player
    far = [t for t in trees if max(abs(t[0] - p.X), abs(t[1] - p.Y)) >= NEXT_TREE_MIN]
    skipped = len(found) - len(far)
    if not far:
        if found and not trees:
            soon = min(m.left_min(t[0], t[1]) for t in found)
            R.say("all %d trees here are empty (first back in %d min)" % (len(found), soon))
        elif trees:
            R.say("no tree %d+ tiles away" % NEXT_TREE_MIN)
        if route["r"].current() is None:
            return stop("no trees left here")
        R.say("no trees left - next spot")
        route["r"].advance()
        return R.go("travel")
    import random
    st["tree"] = random.choice(far[:4])
    st["fails"] = 0
    st["far"] = 0
    st["sides"] = []
    st["walk_t"] = 0
    R.say("tree at %d,%d (%d ok, %d empty/too close skipped)" %
          (st["tree"][0], st["tree"][1], len(far), skipped))
    R.go("walk")


def _near_tree():
    t, p = st["tree"], API.Player
    return t is not None and abs(t[0] - p.X) <= 1 and abs(t[1] - p.Y) <= 1


def s_walk():
    t = st["tree"]
    if _near_tree():
        try:
            API.CancelPathfinding()
        except:
            pass
        return R.go("chop")
    n = L.now()
    if not st["walk_t"]:
        st["walk_t"] = n
        st["sides"] = [(t[0], t[1] + 1), (t[0] + 1, t[1]), (t[0] - 1, t[1]), (t[0], t[1] - 1)]
        st["side_t"] = n
        try:
            API.Pathfind(t[0], t[1], distance=1)
        except:
            pass
        return R.go("walk", 300)
    if n - st["side_t"] > (WALK_TIMEOUT_MS if len(st["sides"]) == 4 else SIDE_TIMEOUT_MS):
        if not st["sides"]:
            st["walk_t"] = 0
            st["unreach"].add((t[0], t[1]))
            R.say("can't reach tree - skipped")
            return R.go("scan")
        x, y = st["sides"].pop(0)
        st["side_t"] = n
        try:
            API.Pathfind(x, y, distance=0)
        except:
            pass
    R.go("walk", 300)


def s_chop():
    st["walk_t"] = 0
    if L.heavy():
        return R.go("unload")
    r = L.equip(L.AXES)
    if r is None:
        return stop("no axe")
    if not r:
        return R.go("chop", 300)
    axe = L.in_hand(L.AXES)
    t = st["tree"]
    n = L.now()

    def failed():                       # no target cursor came
        st["fails"] += 1
        if st["fails"] >= MAX_FAILS:
            _too_many()
        else:
            R.go("chop", CHOP_DELAY_MS)

    # Like Mining: the axe targets yourself (you stand next to the tree; the shard
    # chops from where you are, no tile target).
    if core.use_item(int(axe.Serial), target="self", label="Chop", on_fail=failed):
        st["chop_t"] = n
        R.go("chop_wait", 200)


def _too_many():
    stop("%d failures on tree %d,%d - it was NOT marked depleted" %
         (MAX_FAILS, st["tree"][0], st["tree"][1]))


def s_chop_wait():
    since = st["chop_t"]
    n = L.now()
    if core.journal_since(CHOP_DEPLETED, since):
        mem["m"].mark(st["tree"][0], st["tree"][1])
        tracker["t"].update()
        R.say("tree depleted")
        return R.go("scan", 300)
    if core.journal_since(CHOP_OK, since):
        st["fails"] = 0
        tracker["t"].update()
        return R.go("chop", CHOP_DELAY_MS)
    if core.journal_since(CHOP_FAR, since):
        st["far"] = st.get("far", 0) + 1
        if st["far"] >= 3:              # next to it but no line of sight: skip the tree
            st["unreach"].add((st["tree"][0], st["tree"][1]))
            R.say("tree can't be reached - skipped")
            return R.go("scan")
        if _near_tree():
            return R.go("chop", CHOP_DELAY_MS)
        return R.go("walk")
    if core.journal_since(CHOP_FAIL, since) or n - since >= CHOP_TIMEOUT_MS:
        st["fails"] += 1
        if st["fails"] >= MAX_FAILS:
            return _too_many()
        return R.go("chop", CHOP_DELAY_MS)
    R.go("chop_wait", 100)


def s_unload():
    if opt["boards"] and L.count(API.Backpack, [L.LOG]):
        tracker["t"].update()            # count the last logs before they are cut
        # logs used go down; the boards are counted before they move to the pack animal
        L.convert_logs(on_each=tracker["t"].consumer(),
                       on_done=lambda r: tracker["t"].update())
    if L.pet_mobile() is None and not L.is_mounted():
        R.say("no pack animal - going home")
        return R.go("home")

    def done(res):
        tracker["t"].snapshot()
        if res.get("full") or L.heavy():
            R.go("home")
        else:
            R.go("remount")

    L.transfer("player", "pet", "light_wood", on_done=done,
               on_fail=lambda why: R.go("home"))
    R.go("waiting")


def s_home():
    def done(res=None):
        tracker["t"].snapshot()
        route["r"].advance()            # as the original: next rune after a deposit
        R.go("travel", 500)

    home, why = L.home_book()           # books only: Travel's Home must be a book slot
    if home is None:
        return stop(why)
    # back=None: the next route spot is reached through the route book (travel stage)
    L.home_trip(home=home, back=None, sources=("pet", "player"), what="resources",
                on_done=done, on_fail=lambda why: stop("home trip failed: %s" % why))
    R.go("waiting")


def s_waiting():
    pass


STAGES = {"need_route": s_need_route, "equip": s_equip, "remount": s_remount, "travel": s_travel, "travelling": s_travelling, "scan": s_scan,
          "walk": s_walk, "chop": s_chop, "chop_wait": s_chop_wait, "unload": s_unload,
          "home": s_home, "waiting": s_waiting}


def step():
    if R is None or not R.ready():
        return False
    fn = STAGES.get(R.stage)
    if fn is None:
        return False
    fn()
    return True


# ============================================================================
# module interface
# ============================================================================
STEPS = [(120, "Lumberjack", step)]
MASTER = (is_running, toggle)


def _wood_key(it):
    g = int(it.Graphic)
    if g == L.LOG:
        return "log_" + L.WOOD_BY_HUE.get(int(it.Hue), "other")
    if g == L.BOARD:
        return "board_" + L.WOOD_BY_HUE.get(int(it.Hue), "other")
    if g in L.LUMBER_EXTRA:
        return L.LUMBER_EXTRA[g].replace(" ", "_")
    return None


Q = core.queue
ACTIONS = [
    ("lj_run",   "Lumberjack", "Lumberjack ON/OFF", toggle),
    ("lj_home",  "Lumberjack", "Go Home Now",       Q(force_home)),
    ("lj_next",  "Lumberjack", "Next Spot",         Q(next_spot)),
    ("lj_route", "Lumberjack", "Add Route Book",    Q(lambda: L.route_add(route["r"], 16))),
    ("lj_forget", "Lumberjack", "Forget Trees",     lambda: (mem["m"].clear(), core.request_redraw())),
    ("lj_boards", "Lumberjack", "Logs->Boards",     lambda: set_opt("boards", not opt["boards"])),
]
DEFAULT_PINS = ["lj_home", "lj_next"]


def load():
    global L, R
    L = core.service("gathering")
    if L is None:
        raise Exception("load the Gathering module first")
    R = L.Runner(NAME)
    opt["boards"] = core.pget_bool(K + "boards", True)
    opt["first_tp"] = core.pget_bool(K + "first_tp", True)
    opt["alert"] = core.pget_bool(K + "alert", False)
    opt["radius"] = core.pget_int(K + "radius", 30)
    opt["cooldown_min"] = max(20, core.pget_int(K + "cooldown_min", 20))
    opt["area"] = core.pget_bool(K + "area", True)
    _make_mem()
    route["r"] = L.Route(K + "Route")
    tracker["t"] = L.Tracker(K + "Gains", _wood_key)
    gains["g"] = L.GainsTable(tracker["t"], _gains_sections())
    L.register_gatherer(NAME, stop)


def on_start():
    start()             # turning the module ON in the master menu starts chopping


def on_stop():
    stop()


def main_info():
    if R is None:
        return ""
    return "%s | %s" % ("RUN" if R.running else "off", R.msg)


def action_state(aid):
    if aid == "lj_boards":
        return opt["boards"]
    return None


def tab_signature():
    t = T()
    return (tuple(map(tuple, route["r"].books)), tuple(sorted(opt.items())), R.running,
            L.setup_signature(),
            t["setup_signature"]() if t else None)


def build_tab(ui):
    ui.heading("Route (lumber spots, in order)")
    route["r"].draw(ui, Q(lambda: L.route_add(route["r"], 16)))
    ui.text_row(route["r"].text())
    ui.heading("Options")
    ui.toggles([("Logs -> boards", opt["boards"], lambda: set_opt("boards", not opt["boards"])),
                ("Travel first", opt["first_tp"], lambda: set_opt("first_tp", not opt["first_tp"])),
                ("Player alert", opt["alert"], lambda: set_opt("alert", not opt["alert"])),
                ("Skip 4x3 area", opt["area"], lambda: set_opt("area", not opt["area"]))], cols=2)
    ui.steppers([("Radius", "%d" % opt["radius"],
                  lambda: set_opt("radius", max(5, opt["radius"] - 5)),
                  lambda: set_opt("radius", min(40, opt["radius"] + 5))),
                 ("Respawn", "%dm" % opt["cooldown_min"],
                  lambda: set_opt("cooldown_min", max(20, opt["cooldown_min"] - 5)),
                  lambda: set_opt("cooldown_min", opt["cooldown_min"] + 5))], cols=2)
    ui.grid([(a[2].replace(" ON/OFF", ""), a[3], None, a[0]) for a in ACTIONS
             if a[0] in ("lj_home", "lj_next", "lj_forget")], cols=3)
    t = T()
    if t:
        t["draw_setup"](ui)
    L.draw_setup(ui, rows=("pet",), roles=("wood", "other", "default"))
    _w["status"] = ui.text_row("")
    refresh_tab()


# ----------------------------- gains window ---------------------------------
SIDE_TITLE = "Lumberjack gains"
SIDE_BUTTON = "Gains"
gains = {"g": None}
_upd = {"t": 0}


def _gains_sections():
    woods = [(n.title(), ["log_" + n, "board_" + n]) for n, _ in L.WOODS]
    woods.append(("Other", ["log_other", "board_other"]))
    extras = [(v.title(), v.replace(" ", "_")) for v in L.LUMBER_EXTRA.values()]
    return [("Wood", ["Logs", "Boards"], woods), ("Extras", None, extras)]


def reset_gains():
    tracker["t"].reset()
    gains["g"].session()
    core.request_redraw()


def side_signature():
    return gains["g"].signature()


def build_side(ui):
    gains["g"].draw(ui, reset_gains)


def refresh_side():
    if R.running and L.now() - _upd["t"] > 1500:   # catch boards made by jobs too
        _upd["t"] = L.now()
        tracker["t"].update()
    gains["g"].refresh()


def refresh_tab():
    try:
        _w["status"].SetText(("%s: %s | %d empty" % (R.stage, R.msg, len(mem["m"].d)))[:44])
    except:
        pass
