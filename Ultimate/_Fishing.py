# ============================================================================
# _Fishing.py - Fishing module of Ultimate (Gathering)
# Rewrite of _RazorScripts\Grid Fisher v2.py on top of:
#   Gathering module - pole, water grid, footwear, fish storage / chopping rules
#   Travel module    - optional route of fishing spots (runebook / atlas)
#
# Loop: the 9-spot grid around you (6 tiles apart) -> cast at each water spot
# until "the fish don't seem to be biting here" -> next spot; end of the grid
# -> store fish -> rescan. No water left: next route spot, or stop.
# Between casts: footwear dropped, special / big fish stored (fish box),
# the rest chopped (chopper) - rules in Gathering's FISH_RULES. Big fish:
# heavier than the "Big fish: store over N" limit -> stored, else chopped.
# Fishing loot (MIBs, nets, maps, pearls, scales) and fish are counted.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

NAME = "Fishing"
K = "Fishing:"

CAST_WAIT_MS = 9000
RETRY_MS = 750
MAX_TRIES = 3
NOT_REACHABLE = ["cannot be seen", "need to be closer", "too far away", "can't fish there",
                 "you cannot fish"]
NOT_BITING = ["seem to be biting here"]
BIG_FISH_SHOUT = "Check out the size of that BIG FISH!"

L = None
R = None
st = {"spots": [], "idx": 0, "spot_t": 0, "cast_t": 0, "tries": 0, "cycle": 0,
      "shouted": set(), "travel_fails": 0}
opt = {"store": True, "chop": True, "shoes": True, "shout": True, "ratio": 30,
       "use_route": False, "big_min": 200}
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
    st["cycle"] = 0
    st["travel_fails"] = 0
    _apply_rules()
    tracker["t"].snapshot()
    gains["g"].session()
    R.go("prep")
    R.say("started", core.HUE_OK)
    core.request_redraw()


def stop(why=None):
    if R is None or not R.running:
        return
    R.running = False
    try:
        API.TrackingArrow(-1, -1)
    except:
        pass
    R.say(why or "stopped", core.HUE_WARN if why else core.HUE_INFO)
    core.request_redraw()


def toggle():
    stop() if R.running else start()


def is_running():
    return R is not None and R.running


def set_opt(k, v):
    opt[k] = v
    core.pset(K + k, ("1" if v else "0") if isinstance(v, bool) else v)
    _apply_rules()
    core.request_redraw()


def _set_big_min(v):
    """Typed big fish limit: heavier big fish are stored, the rest chopped."""
    v = max(0, min(5000, int(v)))
    set_opt("big_min", v)
    core.head("Big fish over %d stones will be stored" % v, core.HUE_OK)


def _apply_rules():
    if L is not None:
        L.FISH_RULES["store"] = opt["store"]
        L.FISH_RULES["chop"] = opt["chop"]
        L.FISH_RULES["big_fish_min"] = opt["big_min"]


# ----------------------------- catch handling -------------------------------
def _over(ratio_pct):
    p = API.Player
    return p.Weight > p.WeightMax * ratio_pct / 100.0


def _shout_big():
    if not opt["shout"]:
        return
    for it in L.backpack_items():
        if int(it.Graphic) in L.FISH and int(it.Serial) not in st["shouted"] and \
                L.big_fish_over(it):
            st["shouted"].add(int(it.Serial))
            API.Msg(BIG_FISH_SHOUT)


PAUSE_AFTER_FAIL_MS = 60000
_blocked = {"store": 0, "chop": 0, "shoes": 0}


def _block(what):
    def _f(why=None):
        _blocked[what] = L.now() + PAUSE_AFTER_FAIL_MS     # retried in a minute
    return _f


def _block_if_idle(what, key):
    """on_done: a job that did nothing must not be queued again right away."""
    def _f(res=None):
        if not res or not res.get(key):
            _block(what)()
    return _f


def _chop_count():
    return sum(max(1, int(i.Amount or 1)) for i in L.backpack_items(True)
               if L.fish_action(i) == "chop")


def _allowed(what):
    return opt[what] and L.now() >= _blocked[what]


def process_catch(force=False):
    """Queues the jobs needed now. True if any was queued.
    A job that fails (no fish box / chopper, box out of reach) is not tried
    again for a minute; special fish are never chopped meanwhile."""
    queued = False
    items = L.backpack_items()
    if _allowed("shoes") and any(int(i.Graphic) in L.FOOTWEAR for i in items):
        L.drop_footwear(on_done=_block_if_idle("shoes", "moved"))
        queued = True
    if _allowed("store") and (force or _over(opt["ratio"])) and \
            any(L.fish_action(i) == "store" for i in items):
        if L.store_fish(force, on_done=_block_if_idle("store", "moved"), on_fail=_block("store")):
            queued = True
        else:
            _block("store")()
    if _allowed("chop") and _over(opt["ratio"]) and any(L.fish_action(i) == "chop" for i in items):
        _shout_big()
        before = _chop_count()

        def chopped(res=None):
            if _chop_count() >= before:     # the server chopped nothing
                _block("chop")()

        tracker["t"].update()            # count the last catch before it is chopped
        L.chop_fish(on_done=chopped, on_fail=_block("chop"), on_each=tracker["t"].consumer())
        queued = True
    return queued


# ----------------------------- stages ---------------------------------------
def s_prep():
    if L.is_mounted():
        L.dismount()
        return R.go("prep", 1300)
    r = L.equip([L.FISHING_POLE])
    if r is None:
        return stop("no fishing pole")
    if not r:
        return R.go("prep", 300)
    R.go("grid")


def s_grid():
    spots = L.water_spots()
    if not spots:
        try:
            API.TrackingArrow(-1, -1)
        except:
            pass
        if opt["use_route"] and route["r"].current() is not None:
            R.say("no water left - next spot")
            route["r"].advance()
            return R.go("travel")
        return stop("no water locations left - move and start again")
    st["cycle"] += 1
    st["spots"], st["idx"] = spots, 0
    R.say("cycle %d: %d water spots" % (st["cycle"], len(spots)))
    R.go("spot")


def s_spot():
    if st["idx"] >= len(st["spots"]):
        process_catch(True)
        return R.go("grid", 300)
    x, y, z, g = st["spots"][st["idx"]]
    try:
        API.TrackingArrow(x, y)
    except:
        pass
    st["spot_t"] = L.now()
    st["tries"] = 0
    R.go("cast")


def _next_spot(msg=None):
    if msg:
        R.say(msg)
    st["idx"] += 1
    R.go("spot")


def s_cast():
    if process_catch():
        return                              # jobs first; we come back here
    pole = L.in_hand([L.FISHING_POLE])
    if pole is None:
        return R.go("prep")

    def no_cursor():
        st["tries"] += 1
        if st["tries"] >= MAX_TRIES:
            _next_spot("pole did not activate - skipping spot")
        else:
            R.go("cast", RETRY_MS)

    x, y, z, g = st["spots"][st["idx"]]
    if core.use_item(int(pole.Serial), target=(x, y, z, g), label="Fishing", on_fail=no_cursor):
        st["cast_t"] = L.now()
        R.go("fishing", 300)


def s_fishing():
    n = L.now()
    if core.journal_since(NOT_REACHABLE, st["cast_t"]):
        return _next_spot("spot cannot be reached - skipped")
    if core.journal_since(NOT_BITING, st["spot_t"]):
        tracker["t"].update()
        return _next_spot("spot fished out")
    if n - st["cast_t"] >= CAST_WAIT_MS:
        tracker["t"].update()
        return R.go("cast")
    R.go("fishing", 500)


def s_travel():
    rt = route["r"]
    cur = rt.current()
    t = T()
    if cur is None or t is None or not t["ready"]():
        return stop("no route / Travel module OFF")
    ok_now, why = t["can_travel"](t["method"]())
    if not ok_now:
        R.say("%s - waiting" % why)
        return R.go("travel", 2000)

    def ok():
        st["travel_fails"] = 0
        R.go("prep", 500)

    def bad(why):
        st["travel_fails"] += 1
        if st["travel_fails"] >= 3:
            stop("travel keeps failing: %s" % why)
        else:
            rt.advance()
            R.go("travel", 2000)

    if t["go"](cur[0], cur[1], None, ok, bad):
        R.go("waiting")
    else:
        R.go("travel", 1500)


def s_waiting():
    pass


STAGES = {"prep": s_prep, "grid": s_grid, "spot": s_spot, "cast": s_cast,
          "fishing": s_fishing, "travel": s_travel, "waiting": s_waiting}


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
STEPS = [(120, "Fishing", step)]
MASTER = (is_running, toggle)


def _gain_key(it):
    g = int(it.Graphic)
    if g in L.FISH_LOOT:
        return L.FISH_LOOT[g].replace(" ", "_")
    if g in L.FISH_COMMON and (not hasattr(it, "Serial") or L.is_basic_fish(it)):
        return "fish"                   # (no Serial: a chopped stack - only plain fish are chopped)
    if g in L.FISH:
        return "special_fish"           # the rarer fish graphics (stored by the rules)
    if g == L.FISH_STEAK:
        return "fish_steaks"
    if g in L.FOOTWEAR:
        return "footwear"
    return None


# ----------------------------- gains window ---------------------------------
SIDE_TITLE = "Fishing gains"
SIDE_BUTTON = "Gains"
gains = {"g": None}
_upd = {"t": 0}


def _gains_sections():
    catch = [("Fish", "fish"), ("Special fish", "special_fish"), ("Fish steaks", "fish_steaks"),
             ("Footwear", "footwear")]
    loot = [(v.title(), v.replace(" ", "_")) for v in L.FISH_LOOT.values()]
    return [("Catch", None, catch), ("Loot", None, loot)]


def reset_gains():
    tracker["t"].reset()
    gains["g"].session()
    core.request_redraw()


def side_signature():
    return gains["g"].signature()


def build_side(ui):
    gains["g"].draw(ui, reset_gains)


def refresh_side():
    if R.running and L.now() - _upd["t"] > 1500:   # catch steaks from chopping jobs too
        _upd["t"] = L.now()
        tracker["t"].update()
    gains["g"].refresh()


Q = core.queue
ACTIONS = [
    ("fi_run",   "Fishing", "Fishing ON/OFF", toggle),
    ("fi_store", "Fishing", "Store Fish Now", Q(lambda: L.store_fish(True))),
    ("fi_chop",  "Fishing", "Chop Fish Now",  Q(lambda: L.chop_fish(on_each=tracker["t"].consumer()))),
    ("fi_next",  "Fishing", "Next Spot",      Q(lambda: (route["r"].advance(), R.go("travel"))
                                                    if R.running and opt["use_route"] else None)),
    ("fi_route", "Fishing", "Add Route Book", Q(lambda: L.route_add(route["r"], 16))),
]
DEFAULT_PINS = ["fi_store", "fi_chop"]


def load():
    global L, R
    L = core.service("gathering")
    if L is None:
        raise Exception("load the Gathering module first")
    R = L.Runner(NAME)
    for k in ("store", "chop", "shoes", "shout", "use_route"):
        opt[k] = core.pget_bool(K + k, opt[k])
    opt["ratio"] = core.pget_int(K + "ratio", 30)
    opt["big_min"] = core.pget_int(K + "big_min", 200)
    route["r"] = L.Route(K + "Route")
    tracker["t"] = L.Tracker(K + "Gains", _gain_key)
    gains["g"] = L.GainsTable(tracker["t"], _gains_sections())
    L.register_gatherer(NAME, stop)


def on_start():
    start()             # turning the module ON in the master menu starts fishing


def on_stop():
    stop()


def main_info():
    if R is None:
        return ""
    return "%s | %s" % ("RUN" if R.running else "off", R.msg)


def tab_signature():
    t = T()
    return (tuple(map(tuple, route["r"].books)), tuple(sorted(opt.items())), R.running,
            L.setup_signature(),
            t["setup_signature"]() if t else None)


def build_tab(ui):
    ui.heading("Catch handling")
    ui.toggles([("Store special fish", opt["store"], lambda: set_opt("store", not opt["store"])),
                ("Chop fish", opt["chop"], lambda: set_opt("chop", not opt["chop"])),
                ("Drop footwear", opt["shoes"], lambda: set_opt("shoes", not opt["shoes"])),
                ("Shout big fish", opt["shout"], lambda: set_opt("shout", not opt["shout"]))],
               cols=2)
    ui.stepper("Store / chop above %d%% weight" % opt["ratio"],
               lambda: set_opt("ratio", max(10, opt["ratio"] - 10)),
               lambda: set_opt("ratio", min(90, opt["ratio"] + 10)))
    ui.number_field("Big fish: store over (st)", opt["big_min"], _set_big_min)
    L.draw_setup(ui, rows=("chopper", "fish_store"), roles=(), pet_limit=False)
    ui.heading("Route (optional fishing spots)")
    ui.toggles([("Use route when no water", opt["use_route"],
                 lambda: set_opt("use_route", not opt["use_route"]))], cols=1)
    if opt["use_route"]:
        route["r"].draw(ui, Q(lambda: L.route_add(route["r"], 16)))
        ui.text_row(route["r"].text())
        t = T()
        if t:
            t["draw_setup"](ui)
    ui.grid([(a[2], a[3], None, a[0]) for a in ACTIONS if a[0] in ("fi_store", "fi_chop")], cols=2)
    _w["status"] = ui.text_row("")
    refresh_tab()


def refresh_tab():
    try:
        _w["status"].SetText(("%s: %s" % (R.stage, R.msg))[:44])
    except:
        pass
