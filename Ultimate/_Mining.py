# ============================================================================
# _Mining.py - Mining module of Ultimate (Gathering)
# Rewrite of _RazorScripts\Full Auto Mining With Firebeetle.py on top of:
#   Travel module    - runebook / atlas route and home trips (books only)
#   Gathering module - pickaxe, smelting on the fire beetle, unloading, gains
#
# Loop: travel to the next route spot (runebooks: 16 runes each, runic atlases:
# 48, as Lumberjack) -> mine at your feet until the spot is empty -> next spot.
# When heavy: smelt ore on the fire beetle (or a forge next to you); still
# heavy -> home trip, books only (as Lumberjack): Travel's Home (a book slot),
# unload ingots / granite / gems (ore always stays in your backpack), then back
# to this route spot through the route book. No Mark.
# Pack animal (optional, with or without the fire beetle): after every smelt
# the ingots go onto it; still heavy -> granite / gems too; home only when it
# is full. Nothing is ridden: bonded pets travel with your spells on foot.
# (Mounted at the spot anyway? You are taken off - no mining while riding.)
# Keeps a spare pickaxe and tinker tools (crafts one when only 1 is left).
# Tools chest (Gathering's "Tools" chest, at home): every home trip tops the
# backpack up to N pickaxes / shovels (and 1 tinker kit when crafting spares);
# running out of tools starts a home trip right away.
# Before every teleport to a new spot: heavy -> smelt / pack animal / home
# first; pack animal nearly full -> home; fewer than 2 tools -> home for the
# Tools chest (a home trip then lands straight on the next spot).
# Ingots, granite and gems gained are counted.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

NAME = "Mining"
K = "Mining:"

SWING_WAIT_MS = 1300            # original: 300 + 500 + 500 ms per swing
PET_MARGIN = 176                # pack animal this close to its limit = full (before travel)
MINE_DONE = ["there is no metal here to mine", "target cannot be seen",
             "you can't mine there", "you cannot mine", "can't mine that",
             "no harvestable resources"]      # "There are no harvestable resources nearby"

# Tinkering (crafting gump buttons from the original script)
CRAFT_TOOLS_CATEGORY = 41
CRAFT_TINKER_TOOLS = 63
CRAFT_PICKAXE = 323
CRAFT_CLOSE = 0
CRAFT_CONFIRM_BTN = 1
CRAFT_WAIT_MS = 1500

L = None
R = None
st = {"swing_t": 0, "craft": None, "craft_gid": 0, "travel_fails": 0, "restock_trip": False,
      "dismounts": 0, "followed": False, "resume": "mine", "tools_tried": False}
opt = {"spares": True, "tool_count": 3, "weight_limit": 0}    # 0 = your max weight
BOOK_SLOTS = 16                 # a runebook added to the route; atlases are detected (48)
route = {"r": None}
tracker = {"t": None}
_w = {"status": None}


def T():
    return core.service("travel")


def _wmax():
    """The weight Mining works up to: your Weight limit setting, or your max
    weight when it is 0 (off) or higher than your max."""
    m = int(API.Player.WeightMax)
    lim = opt["weight_limit"]
    return min(lim, m) if lim > 0 else m


def _heavy():
    """At (or over) the weight limit."""
    return API.Player.Weight >= _wmax()


def _set_weight_limit(v):
    v = max(0, min(5000, int(v)))
    set_opt("weight_limit", v)
    core.head("Mining weight limit: %s" % (v if v else "your max weight"), core.HUE_OK)


# ----------------------------- control --------------------------------------
def start():
    if L is None:
        core.head("Gathering module missing", core.HUE_ERR)
        return
    L.claim(NAME)
    R.running = True
    st["travel_fails"] = 0
    st["restock_trip"] = False
    st["dismounts"] = 0
    st["followed"] = False
    st["resume"] = "mine"
    st["tools_tried"] = False
    if core.has_target() and not core.pending_label():
        core.cancel_target()            # a cursor left open from before blocks mining
    st["craft_gid"] = 0
    tracker["t"].snapshot()
    gains["g"].session()
    if not route["r"].total():
        core.run_now(lambda: L.route_add(route["r"], BOOK_SLOTS))   # ask for the runebook / atlas
        R.go("need_route")
    else:
        R.go("first_smelt")
    R.say("started", core.HUE_OK)
    core.request_redraw()


def s_need_route():
    if not route["r"].total():
        return stop("no route - target a runebook / atlas (Options: Add book/atlas)")
    R.go("first_smelt")


def stop(why=None):
    if R is None or not R.running:
        return
    R.running = False
    R.say(why or "stopped", core.HUE_WARN if why else core.HUE_INFO)
    core.request_redraw()


def toggle():
    stop() if R.running else start()


def is_running():
    return R is not None and R.running


def set_opt(k, v):
    opt[k] = v
    core.pset(K + k, ("1" if v else "0") if isinstance(v, bool) else v)
    core.request_redraw()


def force_home():
    if not R.running:
        start()
    R.go("home")


def next_spot():
    route["r"].advance()
    if R.running:
        R.go("travel")


# ----------------------------- animals --------------------------------------
MINE_RIDING = ["while riding", "while mounted"]     # "You can't mine while riding."
DISMOUNT_TRIES = 3              # then mine anyway (the mounted flag may be wrong)


def _pet():
    """The pack animal, if one is set (and it isn't the fire beetle itself)."""
    p = L.cfg["pet"]
    return p if p and p != L.cfg["fire_beetle"] else 0


# ----------------------------- stages ---------------------------------------
def _is_ore_key(k):
    return k.startswith("ore_")


def _smelt_begin():
    """Before ANY smelt (Mining's, Smelt Now, Gathering's Smelt Ore button):
    note the ore in the pack."""
    t = tracker["t"]
    if not R.running:
        t.snapshot()        # smelting while stopped: what you carry is no gain
    t.hold(_is_ore_key)


def _smelt_end():
    """The smelt settled: ore that is gone leaves the ore counts (the Ore
    number goes down), the ingots made are counted once."""
    tracker["t"].release()


def smelt_counted(on_done=None, on_fail=None):
    """L.smelt - the ore counts are kept right by the on_smelt hooks.
    Returns smelt()'s job id (0 = could not start)."""
    return L.smelt(on_done=on_done, on_fail=on_fail)


def s_first_smelt():
    # through the normal smelt stage (ingots onto the pack animal after), then travel
    st["resume"] = "travel"
    R.go("smelt" if L.count(API.Backpack, L.ORE) else "travel")


def s_travel():
    rt = route["r"]
    cur = rt.current()
    if cur is None:
        R.say("no route - mining here")
        return R.go("mine")
    t = T()
    if t is None or not t["ready"]():
        return stop("turn the Travel module ON")
    ok_now, why = t["can_travel"](t["method"]())
    if not ok_now:
        R.say("%s - waiting" % why)
        return R.go("travel", 2000)

    def ok():
        st["travel_fails"] = 0
        st["dismounts"] = 0
        R.go("mine", 500)

    def bad(why):
        st["travel_fails"] += 1
        if st["travel_fails"] >= max(3, min(10, rt.total())):
            stop("travel keeps failing: %s" % why)
        else:
            rt.advance()
            R.go("travel", 2000)

    st["resume"] = "travel"             # smelting / loading the pet comes back here
    if not st["followed"]:
        nxt = _pre_travel()
        if nxt:
            R.say(nxt[1])
            return R.go(nxt[0], 300)
        # "all follow me" first (its cursor, if the shard shows one, is answered
        # and gone) - then the spell on the next pass
        L.pet_follow()
        st["followed"] = True           # once per trip: a busy cursor never stalls travel
        return R.go("travel", L.FOLLOW_SETTLE_MS)
    st["followed"] = False
    if t["go"](cur[0], cur[1], None, ok, bad):
        R.go("waiting")
    else:
        R.go("travel", 1500)


TRAVEL_MIN_TOOLS = 2            # leave for a new spot with at least this many tools
                                # (or the "keep N" count, if lower)


def _tools_short():
    need = min(TRAVEL_MIN_TOOLS, opt["tool_count"])
    return L.count(API.Backpack, L.MINING_TOOLS) < need


def _pre_travel():
    """Checked before every teleport to a new spot: (stage, message) to do
    first, or None when ready. Heavy -> smelt (then pet / home as usual);
    pack animal nearly full -> home; low on tools -> home for the Tools chest.
    A home trip lands straight on the next spot, so it replaces the teleport."""
    p = API.Player
    if _heavy():
        return "smelt", "heavy - emptying before travel"
    if _pet() and L.pet_mobile() is not None:
        free = L.pet_free()
        if free is not None and free < PET_MARGIN:
            return "home", "pack animal full - home before travel"
    if _tools_chest() and _tools_short():
        if not st["tools_tried"]:
            st["tools_tried"] = True    # one try: an empty Tools chest must not loop trips
            return "home", "low on tools - home for the Tools chest"
    else:
        st["tools_tried"] = False
    return None


CRAFT_BACKOFF_MS = 600000      # a failed craft is not tried again for 10 min
CRAFT_INGOTS = 4


def _can_craft():
    return opt["spares"] and L.now() >= st.get("no_craft_until", 0) and \
        L.find_tool([L.TINKER_TOOLS]) is not None and \
        L.count(API.Backpack, [L.INGOT], hue=0) >= CRAFT_INGOTS


def _craft_failed(msg):
    st["no_craft_until"] = L.now() + CRAFT_BACKOFF_MS
    R.say("%s - no crafting for 10 min" % msg)
    R.go("mine", 300)


def _need_spare():
    if not _can_craft():
        return None
    if L.count(API.Backpack, [L.TINKER_TOOLS]) == 1:
        return [CRAFT_TOOLS_CATEGORY, CRAFT_TINKER_TOOLS]
    if L.count(API.Backpack, L.MINING_TOOLS) == 1:     # last shovel / pickaxe of any kind
        return [CRAFT_TOOLS_CATEGORY, CRAFT_PICKAXE]
    return None


def s_mine():
    st["resume"] = "mine"
    p = API.Player
    if _heavy():
        return R.go("smelt")
    spare = _need_spare()
    if spare:
        _start_craft(spare)
        return R.go("craft_open")
    tool = L.find_tool(L.MINING_TOOLS)
    if tool is None:
        if _can_craft():
            _start_craft([CRAFT_TOOLS_CATEGORY, CRAFT_PICKAXE])
            return R.go("craft_open")
        if _tools_chest() and not st["restock_trip"]:
            st["restock_trip"] = True   # one try: an empty Tools chest must not loop trips
            R.say("out of tools - home for the Tools chest", core.HUE_WARN)
            return R.go("home")
        return stop("no pickaxe / shovel left" +
                    (" (none taken from the Tools chest)" if st["restock_trip"] else ""))
    st["restock_trip"] = False
    if L.is_mounted() and st["dismounts"] < DISMOUNT_TRIES:
        # You can't mine while riding. A few tries only: never wait forever.
        st["dismounts"] += 1
        if L.dismount():
            R.say("getting off to mine")
        return R.go("mine", L.TIMING["mount"])
    # Use the shovel / pickaxe and target yourself: this shard mines at your feet.
    started = core.use_item(int(tool.Serial), target="self", label="Mine")
    if started:
        st["swing_t"] = L.now()
        R.go("mine_wait", SWING_WAIT_MS)


def _start_craft(buttons):
    st["craft"] = {"buttons": list(buttons), "t": L.now(),
                   "counts": (L.count(API.Backpack, [L.TINKER_TOOLS]),
                              L.count(API.Backpack, L.MINING_TOOLS))}


def s_mine_wait():
    tracker["t"].update()
    if core.journal_since(MINE_RIDING, st["swing_t"]):
        if core.has_target():
            core.cancel_target()
        st["dismounts"] += 1
        if st["dismounts"] > DISMOUNT_TRIES * 2:
            return stop("the server says you are riding - get off and restart")
        L.dismount() if L.is_mounted() else API.Dismount()
        return R.go("mine", L.TIMING["mount"])
    if core.journal_since(MINE_DONE, st["swing_t"]):
        R.say("spot empty - next spot")
        route["r"].advance()
        return R.go("travel" if route["r"].current() else "idle_here", 350)
    R.go("mine")


def s_idle_here():
    R.say("spot empty and no route - move and restart")
    stop("spot empty")


def _pet_has_room():
    if not _pet() or L.pet_mobile() is None:
        return False
    free = L.pet_free()
    return free is None or free > 0


def _after_unload():
    """Light enough -> carry on; still heavy -> everything onto the pack
    animal, or home."""
    p = API.Player
    if not _heavy():
        return R.go(st["resume"])
    R.go("load_pet" if _pet() and L.pet_mobile() is not None else "home")


def s_smelt():
    def after(_=None):
        tracker["t"].update()
        if _pet_has_room() and L.count(API.Backpack, [L.INGOT]):
            return R.go("pet_ingots")       # every smelt: the ingots go onto the pack animal
        _after_unload()

    def failed(why=None):
        R.say("can't smelt: %s" % (why or "?"), core.HUE_WARN)
        after()

    if not L.count(API.Backpack, L.ORE):
        return after()
    if smelt_counted(on_done=after, on_fail=failed):
        R.go("waiting")
    # else: no beetle / forge - smelt() already called failed()


def _deposit_ids():
    # Ore is never unloaded: it stays in your backpack to be smelted.
    return [L.INGOT, L.GRANITE] + [g for _, g in L.GEMS]


def _pet_ids():
    # What goes onto the pack animal: never ore (it stays with you to be smelted).
    return _deposit_ids()


def s_pet_ingots():
    """Right after smelting: the ingots from your backpack onto the pack animal."""
    def done(res):
        tracker["t"].snapshot()          # what left the backpack is not a loss
        if res.get("full"):
            R.say("pack animal full")
        _after_unload()

    def bad(why):
        R.say("ingots not moved: %s" % why, core.HUE_WARN)
        tracker["t"].snapshot()
        _after_unload()

    tracker["t"].update()                # count the new ingots before they move
    L.transfer("player", "pet", [L.INGOT], on_done=done, on_fail=bad,
               label="Ingots onto pack animal")
    R.go("waiting")


def s_load_pet():
    """Heavy after smelting: ingots / granite / gems onto the pack animal (ore
    never). Pack animal full, or still heavy (e.g. ore you could not smelt) -> home."""
    pw = L.pet_weight()
    if pw is not None and pw >= L.cfg["pet_limit"]:
        R.say("pack animal full - going home")
        return R.go("home")

    def done(res):
        tracker["t"].snapshot()          # what left the backpack is not a loss
        p = API.Player
        if res.get("full") or _heavy():
            R.say("pack animal full - going home" if res.get("full")
                  else "still heavy - going home")
            R.go("home")
        else:
            R.go(st["resume"], 300)

    tracker["t"].update()                # count what is in the pack before it moves
    L.transfer("player", "pet", _pet_ids(), on_done=done,
               on_fail=lambda why: R.go("home"), label="Loading pack animal")
    R.go("waiting")


def _tools_chest():
    return L.chests.get("tools", 0)


def _restock():
    """What the home trip takes from the Tools chest: pickaxes / shovels up to
    the set count, and one tinker kit when spare tools are crafted."""
    if not _tools_chest():
        return None
    out = [(L.MINING_TOOLS, opt["tool_count"])]
    if opt["spares"]:
        out.append(([L.TINKER_TOOLS], 1))
    return out


def s_home():
    def done(res=None):
        tracker["t"].snapshot()
        st["dismounts"] = 0
        p = API.Player
        if _heavy() and L.count(API.Backpack, L.ORE):
            # Ore stays with you, so another trip would not help: smelting is
            # not working (no fire beetle / forge set or in reach).
            return stop("still too heavy with ore - check the fire beetle, then restart")
        if back is None:
            return stop("home trip done - no route to go back to")
        R.go("mine", 500)               # back at the same spot: keep mining

    def bad(why):
        msg = st.pop("tool_stop", None)
        stop(msg or "home trip failed: %s" % why)

    def tools_check():
        """At home, after the Tools chest: no tool at all -> stay home and stop
        (travelling back could not mine). Fewer than the minimum -> go back
        with a warning (the next pre-travel check does not retry the chest)."""
        n = L.count(API.Backpack, L.MINING_TOOLS)
        if n == 0:
            if not _tools_chest():
                st["tool_stop"] = "no pickaxe / shovel and no Tools chest set - staying home"
            else:
                st["tool_stop"] = "Tools chest gave no pickaxe / shovel (empty or out of reach) - staying home"
            return st["tool_stop"]
        if _tools_chest() and _tools_short():
            core.say("Mining: Tools chest is low - only %d tool(s) taken along" % n, core.HUE_WARN)
        return None

    home, why = L.home_book()
    if home is None:
        return stop(why)
    back = L.route_dest(route["r"])     # this spot's slot in the route book
    sources = ("pet", "player") if _pet() else ("player",)
    L.home_trip(home=home, back=back, sources=sources, what=_deposit_ids(), on_done=done,
                on_fail=bad, label="Mining home trip", restock=_restock(), mount=False,
                follow=True, check=tools_check)
    R.go("waiting")


# ----- crafting a spare tool (non-blocking version of the original) -----
def _tinker_menu():
    """(Crafting service, its tinkering menu). The trainers' menu detection is
    used: UOAlive changes the gump id now and then, so none is saved here."""
    C = core.service("crafting")
    return (C, C.TINKER["g"]) if C is not None else (None, None)


def s_craft_open():
    tools = L.find_tool([L.TINKER_TOOLS])
    if tools is None:
        return R.go("mine")
    C, menu = _tinker_menu()
    if menu is None:
        return _craft_failed("Crafting module missing")
    menu.close()
    st["craft_gid"] = 0
    st["craft"]["marks"] = C.gump_marks()
    API.UseObject(int(tools.Serial))
    st["craft"]["deadline"] = L.now() + 8000
    R.say("crafting a spare tool")
    R.go("craft_gump", 500)


def _craft_gump_now():
    gid = _tinker_menu()[1].find(st["craft"]["marks"])
    if gid:
        st["craft_gid"] = gid
    return gid


def s_craft_gump():
    c = st["craft"]
    gid = _craft_gump_now()
    if not gid:
        if L.now() > c["deadline"]:
            return _craft_failed("tinkering gump did not open")
        return R.go("craft_gump", 200)
    btn = c["buttons"].pop(0)
    if not c["buttons"]:
        c["before"] = L.gump_ids()      # to spot a confirm gump that appears next
    if not core.reply_gump(btn, gid):
        return _craft_failed("the tinkering gump has no button %d" % btn)
    if c["buttons"]:
        c["deadline"] = L.now() + 8000
        return R.go("craft_gump", 600)
    R.go("craft_confirm", 800)


def s_craft_confirm():
    # Some shards open a second gump after picking the item (the original's gumpid2).
    # Only a gump that appeared after the reply is answered.
    before = st["craft"].get("before", [])
    for g in L.gump_ids():
        if g != st["craft_gid"] and g not in before:
            if core.reply_gump(CRAFT_CONFIRM_BTN, g):   # only if it has that button
                break
    R.go("craft_close", CRAFT_WAIT_MS)


def s_craft_close():
    gid = st["craft_gid"]
    if gid and API.HasGump(gid):
        API.ReplyGump(CRAFT_CLOSE, gid)
    c = st["craft"]
    now_counts = (L.count(API.Backpack, [L.TINKER_TOOLS]), L.count(API.Backpack, L.MINING_TOOLS))
    if now_counts == c.get("counts"):
        return _craft_failed("crafting made nothing")
    R.go("mine", 500)


def s_waiting():
    pass


STAGES = {"need_route": s_need_route, "first_smelt": s_first_smelt, "travel": s_travel, "mine": s_mine,
          "mine_wait": s_mine_wait, "idle_here": s_idle_here, "smelt": s_smelt,
          "load_pet": s_load_pet, "pet_ingots": s_pet_ingots, "home": s_home,
          "craft_open": s_craft_open, "craft_gump": s_craft_gump,
          "craft_confirm": s_craft_confirm, "craft_close": s_craft_close, "waiting": s_waiting}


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
STEPS = [(120, "Mining", step)]
MASTER = (is_running, toggle)


def _gain_key(it):
    g = int(it.Graphic)
    if g in L.ORE:
        return "ore_" + L.METAL_BY_HUE.get(int(it.Hue), "other")
    if g == L.INGOT:
        return "ingot_" + L.METAL_BY_HUE.get(int(it.Hue), "other")
    if g == L.GRANITE:
        return "granite_" + L.METAL_BY_HUE.get(int(it.Hue), "other")
    if g in L.GEM_BY_ID:
        return "gem_" + L.GEM_BY_ID[g]
    return None


Q = core.queue
ACTIONS = [
    ("mi_run",   "Mining", "Mining ON/OFF",   toggle),
    ("mi_home",  "Mining", "Go Home Now",     Q(force_home)),
    ("mi_next",  "Mining", "Next Spot",       Q(next_spot)),
    ("mi_smelt", "Mining", "Smelt Now",       Q(lambda: smelt_counted())),
    ("mi_route", "Mining", "Add Route Book",  Q(lambda: L.route_add(route["r"], BOOK_SLOTS))),
]
DEFAULT_PINS = ["mi_home", "mi_next", "mi_smelt"]


def load():
    global L, R
    L = core.service("gathering")
    if L is None:
        raise Exception("load the Gathering module first")
    R = L.Runner(NAME)
    opt["spares"] = core.pget_bool(K + "spares", True)
    opt["tool_count"] = max(1, min(10, core.pget_int(K + "tool_count", 3)))
    opt["weight_limit"] = max(0, core.pget_int(K + "weight_limit", 0))
    route["r"] = L.Route(K + "Route")
    tracker["t"] = L.Tracker(K + "Gains", _gain_key)
    gains["g"] = L.GainsTable(tracker["t"], _gains_sections())
    L.register_gatherer(NAME, stop)
    L.on_smelt(NAME, _smelt_begin, _smelt_end)


def on_start():
    start()             # turning the module ON in the master menu starts mining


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
    ui.heading("Route (mining runebooks / atlases, in order)")
    route["r"].draw(ui, Q(lambda: L.route_add(route["r"], BOOK_SLOTS)))
    ui.text_row(route["r"].text())
    _, why = L.home_book()
    ui.text_row(("Home: %s" % why)[:44] if why else "Home: Travel's Home book; back via route book")
    t = T()
    if t:
        t["draw_setup"](ui)
    L.draw_setup(ui, rows=("fire_beetle", "pet"), roles=("metal", "ore", "gems", "default", "tools"),
                 pet_limit=True, ride_toggle=False)
    ui.heading("Weight")
    ui.number_field("Weight limit (0 = max %d)" % int(API.Player.WeightMax),
                    opt["weight_limit"], _set_weight_limit)
    ui.text_row(("Smelts / unloads at %d stones" % _wmax())[:44])
    # [Spare tools: ON] [Keep tools  n][-][+]
    half = (ui.W - 2 * ui.PAD - ui.GAP) / 2.0
    sp = ui.toggle_item("Spare tools", opt["spares"], lambda: set_opt("spares", not opt["spares"]))
    ui.button(sp[0], ui.PAD, ui.y, half, 22, sp[1], sp[2])
    ui.stepper_at("Keep tools", "%d" % opt["tool_count"],
                  lambda: set_opt("tool_count", max(1, opt["tool_count"] - 1)),
                  lambda: set_opt("tool_count", min(10, opt["tool_count"] + 1)),
                  ui.PAD + half + ui.GAP, half)
    ui.y += 25
    if not _tools_chest():
        ui.text_row("Set the Tools chest (at home) to restock tools")
    ui.grid([(a[2], a[3], None, a[0]) for a in ACTIONS if a[0] in ("mi_home", "mi_next", "mi_smelt")],
            cols=3)
    _w["status"] = ui.text_row("")
    refresh_tab()


# ----------------------------- gains window ---------------------------------
SIDE_TITLE = "Mining gains"
SIDE_BUTTON = "Gains"
gains = {"g": None}
_upd = {"t": 0}


def _gains_sections():
    def title(n):
        return n.replace("_", " ").title()
    metals = [(title(n), ["ore_" + n, "ingot_" + n, "granite_" + n]) for n, _ in L.METALS]
    metals.append(("Other", ["ore_other", "ingot_other", "granite_other"]))
    gems = [(title(n), "gem_" + n) for n, _ in L.GEMS]
    return [("Metal", ["Ore", "Ingots", "Granite"], metals), ("Gems", None, gems)]


def reset_gains():
    tracker["t"].reset()
    gains["g"].session()
    core.request_redraw()


def side_signature():
    return gains["g"].signature()


def build_side(ui):
    gains["g"].draw(ui, reset_gains)


def refresh_side():
    if R.running and L.now() - _upd["t"] > 1500:   # catch ingots from smelting jobs too
        _upd["t"] = L.now()
        tracker["t"].update()
    gains["g"].refresh()


def refresh_tab():
    try:
        _w["status"].SetText(("%s: %s" % (R.stage, R.msg))[:44])
    except:
        pass
