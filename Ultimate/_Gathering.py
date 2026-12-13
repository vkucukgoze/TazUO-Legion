# ============================================================================
# _Gathering.py - shared Gathering library + "Gathering" module of Ultimate
#
# One place for everything the gathering modules (_Lumberjack, _Mining,
# _Fishing) have in common:
#   * item definitions: ores, ingots, granite, gems, logs, boards, lumber
#     extras, fish, fishing loot, footwear, tools, trees, water, mine tiles
#   * calculations: weights (you, pack animal, containers), unit weights,
#     how much fits, counts, gains (Tracker), depleted spots (SpotMemory)
#   * item movement between every pair of: you (backpack), your pack animal,
#     a container (chest / bag / boat hold / bank), the ground - with
#     "route" = each item to the chest for its kind (wood / metal / gems ...)
#   * conversions: logs -> boards, ore -> ingots (fire beetle or forge),
#     chop fish, craft spare tools (tinkering)
#   * home trips through the Travel module: (Mark) -> go home -> unload ->
#     come back -> remount
#   * routes (runebook / atlas slots in order) and the "one gatherer at a time" rule
#
# Nothing blocks: every move / conversion is a JOB, advanced one action per
# loop by this module's STEP. Moves use the core "move" channel, targeting
# goes through core (cursor channel), travel through core.service("travel").
#
# Gathering modules use it as:
#     L = core.service("gathering")
#     L.transfer("player", "pet", "wood", on_done=fn)      # fn(result)
#     L.unload("pet")                                       # each item to its chest
#     L.convert_logs(); L.smelt(); L.chop_fish()
#     L.home_trip(back=dest, sources=("pet", "player"))
#     L.busy(); L.cancel_jobs(); L.player_free(); L.pet_weight()
# This module's own window has the setup (pack animal, chests ...) and
# buttons for every move / conversion by hand.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
core = globals().get("core")   # the shared _panel_core, injected by _panel_host
import time

NAME = "Gathering"
BACKGROUND = True     # no window of its own: always ON; gatherers show draw_setup()
_G = globals()

# ============================================================================
# ITEM DEFINITIONS
# ============================================================================
METALS = [("iron", 0x0000), ("dull_copper", 0x0973), ("shadow_iron", 0x0966),
          ("copper", 0x096D), ("bronze", 0x0972), ("golden", 0x08A5),
          ("agapite", 0x0979), ("verite", 0x089F), ("valorite", 0x08AB)]
METAL_BY_HUE = dict((h, n) for n, h in METALS)

WOODS = [("plain", 0x0000), ("oak", 0x07DA), ("ash", 0x04A7), ("yew", 0x04A8),
         ("heartwood", 0x04A9), ("bloodwood", 0x04AA), ("frostwood", 0x047F)]
WOOD_BY_HUE = dict((h, n) for n, h in WOODS)

ORE = [0x19B9, 0x19B8, 0x19BA, 0x19B7]           # large .. small
SMALL_ORE = 0x19B7                              # needs 2+ to smelt
INGOT = 0x1BF2
GRANITE = 0x1779
SAND = 0x11EA

GEMS = [("citrine", 0x0F15), ("emerald", 0x0F10), ("tourmaline", 0x0F18),
        ("diamond", 0x0F26), ("sapphire", 0x0F11), ("star_sapphire", 0x0F0F),
        ("ruby", 0x0F13), ("amber", 0x0F25), ("amethyst", 0x0F16),
        ("ecru_citrine", 0x3195), ("perfect_emerald", 0x3194), ("turquoise", 0x3193),
        ("blue_diamond", 0x3198), ("dark_sapphire", 0x3192), ("fire_ruby", 0x3197),
        ("crystalline_blackrock", 0x5732), ("blackrock_piece", 0x0F28)]
GEM_BY_ID = dict((g, n) for n, g in GEMS)

LOG = 0x1BDD
BOARD = 0x1BD7
LUMBER_EXTRA = {0x318F: "bark fragment", 0x3199: "brilliant amber", 0x2F5F: "switch",
                0x3190: "parasitic plant", 0x3191: "luminescent fungi"}

FISH_COMMON = [0x09CC, 0x09CD, 0x09CE, 0x09CF]
FISH = FISH_COMMON + [0x0DD6, 0x44C3, 0x44C4, 0x44C5, 0x44C6, 0x4302, 0x4303,
                      0x4306, 0x4307]
FISH_STEAK = 0x097A
SPECIAL_FISH = [  # name, id, hue  (Unverified\Advanced Grid Fishing.py)
    ("amberjack", 0x44C6, 0x0842), ("black seabass", 0x09CE, 0), ("blue grouper", 0x4306, 0x07B3),
    ("bluefish", 0x09CC, 0), ("bonefish", 0x44C3, 0), ("bonito", 0x4303, 0x0562),
    ("cape cod", 0x4306, 0), ("captain snook", 0x44C5, 0x0845), ("cobia", 0x4303, 0x055A),
    ("crag snapper", 0x44C4, 0x0841), ("cutthroat trout", 0x4303, 0x07BD),
    ("darkfish", 0x4307, 0x0497), ("demon trout", 0x4302, 0x05B5), ("drake fish", 0x44C5, 0x0852),
    ("dungeon chub", 0x4306, 0x0474), ("gray snapper", 0x4307, 0), ("grim cisco", 0x44C3, 0),
    ("haddock", 0x09CC, 0), ("infernal tuna", 0x4307, 0x0496), ("lurker fish", 0x09CE, 0),
    ("mahi-mahi", 0x44C6, 0), ("orc bass", 0x09CC, 0), ("red drum", 0x4307, 0x0485),
    ("red grouper", 0x4307, 0), ("red snook", 0x09CD, 0), ("shad", 0x4307, 0x0A99),
    ("snaggletooth bass", 0x09CF, 0), ("tarpon", 0x44C3, 0), ("tormented pike", 0x44C3, 0x0777),
    ("yellowfin tuna", 0x44C4, 0x084D)]
FISH_LOOT = {0xA30C: "message in a bottle", 0x0DCA: "fishing net", 0x14EC: "treasure map",
             0x3196: "white pearl", 0x573A: "scales"}
FOOTWEAR = [0x170B, 0x170C, 0x170D, 0x170E, 0x170F, 0x1710, 0x1711, 0x1712]

# Tools
AXES = [0x0F49, 0x13FB, 0x0F47, 0x1443, 0x0F45, 0x0F4B, 0x0F43]
PICKAXE = 0x0E86
SHOVEL = 0x0F39
PICKAXES = [0x0E86, 0x0E85]                     # both facings
SHOVELS = [0x0F39, 0x0F3A]
MINING_TOOLS = SHOVELS + PICKAXES
TINKER_TOOLS = 0x1EB8
FISHING_POLE = 0x0DC0
CHOPPERS = [0x0EC2, 0x0EC3, 0x13F6, 0x13F7, 0x0EC4, 0x0EC5, 0x0F51, 0x0F52]  # cleaver, butcher/skinning knife, dagger
FORGES = [0x0FB1] + list(range(0x197A, 0x19AA))
HAND_LAYERS = ("TwoHanded", "OneHanded")

# Unit weights in stones (tile data is used first; these are the fallback)
UNIT_WEIGHT = {0x19B9: 12, 0x19B8: 7, 0x19BA: 7, 0x19B7: 2, INGOT: 0.1, GRANITE: 10,
               LOG: 2, BOARD: 1, FISH_STEAK: 0.1, SAND: 1}
for _g in GEM_BY_ID:
    UNIT_WEIGHT[_g] = 0.1
for _g in LUMBER_EXTRA:
    UNIT_WEIGHT[_g] = 1
for _g in FISH:
    UNIT_WEIGHT.setdefault(_g, 1)

# Categories (item ids) and groups of categories
CATEGORIES = {
    "ore": ORE, "ingot": [INGOT], "granite": [GRANITE], "gem": [g for _, g in GEMS],
    "log": [LOG], "board": [BOARD], "lumber_extra": list(LUMBER_EXTRA.keys()),
    "fish": FISH, "fish_steak": [FISH_STEAK], "fish_loot": list(FISH_LOOT.keys()),
    "footwear": FOOTWEAR, "sand": [SAND],
}
GROUPS = {
    "wood": ["log", "board", "lumber_extra"],
    "metal": ["ore", "ingot", "granite", "sand"],
    "gems": ["gem"],
    "fishing": ["fish", "fish_steak", "fish_loot"],
    "resources": ["ore", "ingot", "granite", "sand", "gem", "log", "board", "lumber_extra",
                  "fish", "fish_steak", "fish_loot"],
    "light_wood": ["board", "log"],
}
WHAT_CHOICES = [("resources", "All resources"), ("wood", "Wood"), ("metal", "Metal"),
                ("gems", "Gems"), ("fishing", "Fishing"), ("footwear", "Footwear")]

# Which chest each category goes to (chest roles; empty role -> "default")
ROUTES = {"log": "wood", "board": "wood", "lumber_extra": "other",
          "ore": "ore", "ingot": "metal", "granite": "metal", "sand": "metal",
          "gem": "gems", "fish": "fish", "fish_steak": "fish", "fish_loot": "fish",
          "footwear": "other"}
# "ore" has its own chest (some shards' metal chests refuse ore); unset ->
# the Other chest, then Default - never the Metal chest.
CHEST_ROLES = ["wood", "metal", "ore", "gems", "fish", "other", "default", "tools"]
# "tools": nothing is unloaded there; gatherers take spare tools FROM it on home trips

# Tiles
TREES = [0x0C95, 0x0C96, 0x0C99, 0x0C9B, 0x0C9C, 0x0C9D, 0x0C8A, 0x0CA6, 0x0CA8, 0x0CAA,
         0x0CAB, 0x0CC3, 0x0CC4, 0x0CC8, 0x0CC9, 0x0CCA, 0x0CCB, 0x0CCC, 0x0CCD, 0x0CD0,
         0x0CD3, 0x0CD6, 0x0CD8, 0x0CDA, 0x0CDD, 0x0CE0, 0x0CE3, 0x0CE6, 0x0CF8, 0x0CFB,
         0x0CFE, 0x0D01, 0x0D25, 0x0D27, 0x0D35, 0x0D37, 0x0D38, 0x0D42, 0x0D43, 0x0D59,
         0x0D70, 0x0D85, 0x0D94, 0x0D96, 0x0D98, 0x0D9A, 0x0D9C, 0x0D9E, 0x0DA0, 0x0DA2,
         0x0DA4, 0x0DA8]
WATER_LAND = [(0x00A8, 0x00AB), (0x0136, 0x0137)]
WATER_STATIC = [(0x1797, 0x179C), (0x346E, 0x3485), (0x3490, 0x34AB), (0x34B5, 0x35D5)]
MINE_LAND = [(0x00DC, 0x00F7), (0x010C, 0x0117), (0x01AF, 0x01B0), (0x01D3, 0x01EF),
             (0x022C, 0x0266), (0x026B, 0x026D), (0x02BC, 0x02CB), (0x0623, 0x063E),
             (0x086C, 0x086C), (0x08C1, 0x08C5), (0x0AE9, 0x0AF4)]   # from Unverified\MineOre.py
FISH_GRID = [(-6, -6), (-6, 0), (-6, 6), (2, -6), (2, 0), (2, 6), (6, -6), (6, 0), (6, 6)]


def category_of(graphic):
    g = int(graphic)
    for c, ids in CATEGORIES.items():
        if g in ids:
            return c
    return ""


def graphics_of(name):
    """Item ids of a category or a group name."""
    if name in CATEGORIES:
        return set(CATEGORIES[name])
    out = set()
    for c in GROUPS.get(name, []):
        out.update(CATEGORIES.get(c, []))
    return out


def in_ranges(graphic, ranges):
    for lo, hi in ranges:
        if lo <= graphic <= hi:
            return True
    return False


# ============================================================================
# SETTINGS (per character)
# ============================================================================
K = "Gathering:"
cfg = {"pet": 0, "fire_beetle": 0, "chopper": 0, "fish_store": 0,
       "pet_limit": 1600, "margin": 50, "ride_pet": True, "what": "resources"}
chests = dict((r, 0) for r in CHEST_ROLES)

TIMING = {"move": 650, "verify": 350, "open": 700, "mount": 1300, "equip": 1000,
          "convert": 1300, "smelt": 700, "chop_fish": 800, "approach": 25000,
          "repath": 3000, "pet_wait": 6000}
REACH = 2                       # tiles to a pack animal / container on the ground

# Where each chest stands, so it can be walked to right after a recall, before the
# client has loaded it: serial -> (map, x, y). Saved when set and whenever seen.
chest_pos = {}


def _load_chest_pos():
    chest_pos.clear()
    for part in core.pget(K + "chestpos", "").split(";"):
        f = part.split(",")
        if len(f) == 4:
            try:
                chest_pos[int(f[0])] = (int(f[1]), int(f[2]), int(f[3]))
            except:
                pass


def remember_pos(serial):
    """Store where a chest (or the container holding it) stands, if it is in view."""
    serial = int(serial or 0)
    if not serial or serial not in set(chests.values()):
        return
    r = _root_item(serial)
    try:
        if r is None or not r.OnGround:
            return
        p = (map_id(), int(r.X), int(r.Y))
    except:
        return
    if chest_pos.get(serial) != p:
        chest_pos[serial] = p
        core.pset(K + "chestpos", ";".join("%d,%d,%d,%d" % (s, v[0], v[1], v[2])
                                           for s, v in chest_pos.items()))


def _load_cfg():
    for k in ("pet", "fire_beetle", "chopper", "fish_store", "pet_limit", "margin"):
        cfg[k] = core.pget_int(K + k, cfg[k])
    cfg["ride_pet"] = core.pget_bool(K + "ride_pet", True)
    w = core.pget(K + "what", "resources")
    cfg["what"] = w if w in dict(WHAT_CHOICES) else "resources"
    for r in CHEST_ROLES:
        chests[r] = core.pget_int(K + "chest:" + r, 0)
    _load_chest_pos()


def set_cfg(key, value):
    cfg[key] = value
    core.pset(K + key, ("1" if value else "0") if isinstance(value, bool) else value)
    core.request_redraw()


def set_chest(role, serial):
    chests[role] = int(serial or 0)
    core.pset(K + "chest:" + role, chests[role])
    remember_pos(serial)
    core.request_redraw()


def chest_for(category):
    role = ROUTES.get(category, "other")
    for r in (role, "other", "default"):
        if chests.get(r):
            return chests[r]
    return 0


# ============================================================================
# BASIC HELPERS
# ============================================================================
def now():
    return core.now_ms()


def item(serial):
    try:
        return API.FindItem(int(serial)) if serial else None
    except:
        return None


def items_in(container, recursive=False):
    try:
        return list(API.ItemsInContainer(int(container), recursive) or [])
    except:
        return []


def backpack_items(recursive=False):
    return items_in(API.Backpack, recursive)


def props(serial, wait=False):
    try:
        return API.ItemNameAndProps(int(serial), wait, 2) or ""
    except:
        return ""


def name_of(it):
    try:
        if it.Name:
            return str(it.Name).strip()
    except:
        pass
    s = getattr(it, "Serial", None)
    return props(s).split("\n")[0].strip() if s is not None else ""


def numbers(text):
    out, cur = [], ""
    for ch in text or "":
        if ch.isdigit():
            cur += ch
        elif ch == "," and cur:
            continue
        else:
            if cur:
                out.append(int(cur))
                cur = ""
    if cur:
        out.append(int(cur))
    return out


def unit_weight(it):
    """Weight of ONE unit of the stack, in stones."""
    try:
        d = it.GetItemData()
        w = int(d.Weight) if d is not None else 255
        if 0 < w < 255:
            return float(w)
    except:
        pass
    return float(UNIT_WEIGHT.get(int(it.Graphic), 1))


def stack_weight(it):
    """Tooltip weight ('Weight: N stones') or unit weight x amount."""
    for line in props(it.Serial).split("\n"):
        if "weight" in line.lower():
            n = numbers(line)
            if n:
                return n[0]
    return unit_weight(it) * max(1, int(it.Amount or 1))


def count(container, what=None, hue=None):
    m = matcher(what)
    total = 0
    for it in items_in(container, True):
        if m(it) and (hue is None or int(it.Hue) == hue):
            total += max(1, int(it.Amount or 1))
    return total


def is_mounted():
    # IsMounted is the client's own flag; Player.Mount can stay set after you
    # get off (it made gatherers wait for a dismount forever).
    try:
        return bool(API.Player.IsMounted)
    except:
        pass
    try:
        m = API.Player.Mount
        return m is not None and int(getattr(m, "Serial", 0) or 0) != 0
    except:
        return False


def pet_mobile():
    return core.mob(cfg["pet"])


def heavy(margin=None):
    p = API.Player
    return p.Weight >= p.WeightMax - (cfg["margin"] if margin is None else margin)


def player_free(margin=None):
    p = API.Player
    return max(0, p.WeightMax - (cfg["margin"] if margin is None else margin) - p.Weight)


_wcache = {}


def mobile_weight(serial, cache_ms=1500):
    """Pack animal weight from its tooltip ('Weight: N' / 'N stones') or its
    pack's contents. None when unknown (e.g. you ride it)."""
    if not serial:
        return None
    c = _wcache.get(serial)
    if c and now() - c[0] < cache_ms:
        return c[1]
    m = core.mob(serial)
    if m is None:
        return None
    val = None
    srcs = [serial]
    try:
        if m.Backpack is not None:
            srcs.append(int(m.Backpack.Serial))
    except:
        pass
    for s in srcs:
        for line in props(s).split("\n"):
            low = line.lower()
            if "stones" in low:
                n = numbers(low.split("stones")[0])
                if n:
                    val = n[-1]
                    break
            if "weight" in low:
                n = numbers(low)
                if n:
                    val = n[0]
                    break
        if val is not None:
            break
    if val is None and len(srcs) > 1:
        val = int(sum(unit_weight(i) * max(1, int(i.Amount or 1)) for i in items_in(srcs[1])))
    _wcache[serial] = (now(), val)
    return val


def pet_weight():
    return mobile_weight(cfg["pet"])


def pet_free():
    w = pet_weight()
    return None if w is None else max(0, cfg["pet_limit"] - w)


def fits(it, free_stones):
    """How many units of the stack fit in free_stones."""
    if free_stones is None:
        return int(it.Amount or 1)
    u = unit_weight(it)
    return max(0, min(int(it.Amount or 1), int(free_stones // u) if u > 0 else int(it.Amount or 1)))


def matcher(what):
    """what: None/'resources', a category or group name, a list of item ids,
    or fn(item) -> bool."""
    if callable(what):
        return what
    if isinstance(what, (list, tuple, set)):
        ids = set(int(x) for x in what)
    else:
        ids = graphics_of(what or "resources")
    return lambda it: int(it.Graphic) in ids


# ----------------------------- equipment ------------------------------------
def in_hand(graphics):
    gs = set(graphics)
    for layer in HAND_LAYERS:
        try:
            it = API.FindLayer(layer)
        except:
            it = None
        if it is not None and int(it.Graphic) in gs:
            return it
    return None


def find_tool(graphics):
    """Tool in your hands first, then in the backpack (any depth)."""
    it = in_hand(graphics)
    if it is not None:
        return it
    gs = set(graphics)
    for i in backpack_items(True):
        if int(i.Graphic) in gs:
            return i
    return None


def equip(graphics):
    """True if already in hand; otherwise starts equipping (move channel) and
    returns False - call again next tick. None = no such tool."""
    if in_hand(graphics) is not None:
        return True
    if not core.free("move"):
        return False
    tool = find_tool(graphics)
    if tool is None:
        return None
    try:
        API.ClearLeftHand()
        API.ClearRightHand()
    except:
        pass
    try:
        API.EquipItem(int(tool.Serial))
    except:
        return None
    core.hold("move", TIMING["equip"])
    return False


def mount_pet():
    m = pet_mobile()
    if m is None or is_mounted():
        return False
    try:
        API.Mount(int(m.Serial))
        core.hold("move", TIMING["mount"])
        return True
    except:
        return False


def ride_ready(state, serial=None):
    """For gatherers, before travelling / working: ride the pack animal (or
    `serial`, e.g. the fire beetle). A pet you don't ride stays behind on recall.
    True = go on (riding, riding is off, or it can't be done - warned once);
    False = mounting / walking to it now, call again shortly.
    state: a dict the caller keeps; reset with state.clear() on start."""
    serial = int(serial or cfg["pet"] or 0)
    if not cfg["ride_pet"] or not serial or is_mounted():
        state.clear()
        return True
    if state.get("tries", 0) >= 4:
        if not state.get("warned"):
            state["warned"] = True
            core.head("Could not mount the pack animal - going on without it", core.HUE_WARN)
        return True
    m = core.mob(serial)
    if m is None:
        state["tries"] = 4                  # not in sight: nothing to walk to
        return ride_ready(state, serial)
    if not core.free("move"):
        return False
    state["tries"] = state.get("tries", 0) + 1
    try:
        if int(m.Distance) > 1:
            API.PathfindEntity(int(m.Serial), 1)
            core.hold("move", 1500)
            return False
        API.Mount(int(m.Serial))
        core.hold("move", TIMING["mount"])
    except:
        pass
    return False


def dismount():
    if not is_mounted():
        return False
    try:
        API.Dismount()
        core.hold("move", TIMING["mount"])
        return True
    except:
        return False


# ============================================================================
# ENDPOINTS: "player" | "pet" | "ground" | "bank" | "route" | "chest:<role>" | serial
# ============================================================================
def endpoint(ep):
    if ep == "player":
        return {"kind": "player", "serial": int(API.Backpack), "label": "Backpack"}
    if ep == "pet":
        m = pet_mobile()
        s = 0
        try:
            s = int(m.Backpack.Serial) if m is not None and m.Backpack is not None else 0
        except:
            s = 0
        return {"kind": "pet", "serial": s, "mobile": cfg["pet"], "label": "Pack animal"}
    if ep == "ground":
        return {"kind": "ground", "serial": 0, "label": "Ground"}
    if ep == "route":
        return {"kind": "route", "serial": 0, "label": "Chests"}
    if ep == "bank":
        return {"kind": "container", "serial": int(API.Bank or 0), "label": "Bank"}
    if isinstance(ep, str) and ep.startswith("chest:"):
        role = ep[6:]
        s = chests.get(role) or chests.get("default") or 0
        return {"kind": "container", "serial": int(s), "label": "Chest (%s)" % role}
    return {"kind": "container", "serial": int(ep or 0), "label": name_of(item(ep)) if item(ep) else "Container"}


def _root_item(serial):
    it = item(serial)
    if it is None:
        return None
    try:
        root = int(it.RootContainer or 0)
        if root and root != int(it.Serial):
            r = item(root)
            if r is not None:
                return r
            if root == int(API.Player.Serial):
                return None             # inside your backpack
    except:
        pass
    return it


def reachable(e):
    k = e["kind"]
    if k in ("player", "ground", "route"):
        return True
    if k == "pet":
        m = core.mob(e["mobile"])
        try:
            return m is not None and e["serial"] and int(m.Distance) <= REACH
        except:
            return False
    it = item(e["serial"])
    if it is None:
        return False
    try:
        if int(it.RootContainer or 0) == int(API.Player.Serial):
            return True
    except:
        pass
    r = _root_item(e["serial"])
    try:
        return r is None or int(r.Distance) <= REACH
    except:
        return False


def _approach(e):
    """Start walking to a pack animal / container out of reach. False = nowhere
    to walk to yet (e.g. the chest isn't loaded after a recall and its spot is unknown)."""
    try:
        if e["kind"] == "pet":
            m = core.mob(e["mobile"])
            if m is None:
                return False
            API.PathfindEntity(int(m.Serial), 1)
            return True
        r = _root_item(e["serial"])
        if r is not None:
            remember_pos(e["serial"])
            API.Pathfind(int(r.X), int(r.Y), distance=1)
            return True
        p = chest_pos.get(int(e["serial"] or 0))
        if p and p[0] == map_id():
            API.Pathfind(p[1], p[2], distance=1)    # walk to where it stood last time
            return True
    except:
        pass
    return False


def _call_pet(j):
    """A pack animal on foot follows you when you walk away from it."""
    if j.get("pet_called") or is_mounted() or not _needs_pet(j):
        return
    if pet_mobile() is None:
        return
    j["pet_called"] = True
    try:
        API.Msg("all follow me")
    except:
        pass


def _walk_step(j, e):
    """Walk until e is in reach: True = in reach, False = walking / waiting,
    None = gave up (no path or too long). Re-paths every few seconds."""
    if reachable(e):
        j["walk"] = None
        if e["kind"] == "container":
            remember_pos(e["serial"])
        return True
    n = now()
    key = "%s:%s" % (e["kind"], e["serial"])
    w = j.get("walk")
    if not w or w["key"] != key:
        w = j["walk"] = {"key": key, "deadline": n + TIMING["approach"], "next": 0}
    if n > w["deadline"]:
        j["walk"] = None
        return None
    if n >= w["next"]:
        if _approach(e):
            _call_pet(j)
            core.set_status("%s: walking to %s" % (j["label"], e["label"]))
            w["next"] = n + TIMING["repath"]
        else:
            w["next"] = n + 1000            # not loaded yet: look again in a second
    return False


def _src_items(e, m):
    if e["kind"] == "ground":
        try:
            return [i for i in (API.GetItemsOnGround(REACH) or []) if m(i)]
        except:
            return []
    if not e["serial"]:
        return []
    return [i for i in items_in(e["serial"]) if m(i)]


# ============================================================================
# JOBS
# ============================================================================
jobs = []
_seq = {"n": 0}
stats = {"moved": 0, "failed": 0}


def busy():
    return bool(jobs)


def cancel_jobs(reason="Gathering jobs cancelled"):
    while jobs:
        j = jobs.pop(0)
        _call(j.get("on_fail"), reason)
    core.set_status(reason)


def _call(fn, arg=None):
    if fn:
        try:
            fn(arg)
        except Exception as e:
            core.say("Gathering callback error: %s" % e, core.HUE_ERR)


def _job(kind, label, on_done, on_fail, **kw):
    _seq["n"] += 1
    j = {"id": _seq["n"], "type": kind, "label": label, "stage": "prep", "at": 0,
         "on_done": on_done, "on_fail": on_fail, "plan": [], "result":
         {"moved": 0, "failed": 0, "full": False, "converted": 0}}
    j.update(kw)
    return j


def _add(j, front=False):
    if front:
        jobs.insert(0, j)
    else:
        jobs.append(j)
    core.set_status(j["label"])
    return j["id"]


def transfer(src, dst, what=None, on_done=None, on_fail=None, limit=None, keep=0,
             remount=None, label=None, front=False, max_items=None):
    """Move matching items from src to dst (see ENDPOINTS).
       limit  - max stones to put into dst (pack animal: its weight limit is used anyway)
       keep   - units of each stack to leave behind
       remount- ride the pack animal again afterwards (default: setting)
       max_items - move at most this many stacks / items (e.g. 3 pickaxes)
    on_done(result) with result["moved"], ["failed"], ["full"]."""
    if remount is None:
        remount = cfg["ride_pet"]
    lbl = label or "Move %s: %s -> %s" % (what if isinstance(what, str) else "items",
                                         endpoint(src)["label"], endpoint(dst)["label"])
    return _add(_job("transfer", lbl, on_done, on_fail, src=src, dst=dst,
                     match=matcher(what), limit=limit, keep=keep, remount=remount,
                     cur=None, tries=0, was_mounted=False, free=None,
                     max_items=max_items), front)


def take_tools(graphics, want, on_done=None, on_fail=None, front=False, label=None):
    """Top the backpack up to `want` of these tools from the Tools chest.
    Returns the job id, or 0 when nothing is needed / no Tools chest is set."""
    need = int(want) - count(API.Backpack, list(graphics))
    if need <= 0 or not chests.get("tools"):
        return 0
    return transfer(chests["tools"], "player", list(graphics), on_done, on_fail,
                    label=label or "Taking tools from the Tools chest", front=front,
                    max_items=need)


def unload(src="player", what=None, on_done=None, on_fail=None, front=False):
    """Each matching item to the chest of its kind (ROUTES / chest roles)."""
    return transfer(src, "route", what, on_done, on_fail,
                    label="Unload %s to chests" % endpoint(src)["label"], front=front)


def convert(mode, tool, what, target=None, on_done=None, on_fail=None, label="Convert",
            delay=None, need_equip=False, dismount_first=False, min_amount=1, front=False,
            mount=0, on_each=None):
    """mode 'tool': use the tool, target each matching item (logs -> boards, chop fish)
       mode 'item': use each matching item, target `target` (ore -> fire beetle / forge)
       tool  - serial or list of item ids; target - serial or (x, y, z, graphic)."""
    return _add(_job("convert", label, on_done, on_fail, mode=mode, tool=tool,
                     match=matcher(what), target=target, delay=delay or TIMING["convert"],
                     need_equip=need_equip, dismount_first=dismount_first,
                     min_amount=min_amount, was_mounted=False, mount=mount,
                     on_each=on_each, used=None), front)


def call(fn, label="Next", front=False):
    """A job that just runs fn() when its turn comes (to chain things)."""
    return _add(_job("call", label, None, None, fn=fn), front)


def wait_job(ms, label="Waiting", front=False):
    return _add(_job("wait", label, None, None, ms=ms), front)


# ----------------------------- recipes --------------------------------------
def convert_logs(on_done=None, on_fail=None, front=False, on_each=None):
    return convert("tool", AXES, [LOG], on_done=on_done, on_fail=on_fail,
                   label="Logs -> boards", need_equip=True, front=front, on_each=on_each)


SMELT_PASSES = 10              # most smelting rounds for one smelt() call
SMELT_SETTLE_MS = 600          # let the last stack's new amount arrive before counting


def smeltable(it):
    """Ore that can be smelted: any ore, small ore only 2 or more."""
    return int(it.Graphic) in ORE and \
        (int(it.Graphic) != SMALL_ORE or int(it.Amount or 1) >= 2)


def smeltable_ore():
    return count(API.Backpack, smeltable)


_smelt_hooks = {}              # name -> (begin(), end()) - e.g. Mining's gain counter


def on_smelt(name, begin, end):
    """Run begin() before every smelt (any caller, any button) and end() once
    it has settled - done or failed. Mining lowers its ore counts with this.
    One pair per name: a reloaded module replaces its own."""
    _smelt_hooks[name] = (begin, end)


def _hooks(i):
    for h in list(_smelt_hooks.values()):
        try:
            h[i]()
        except Exception as e:
            core.say("Gathering smelt hook error: %s" % e, core.HUE_ERR)


def smelt(on_done=None, on_fail=None, front=False, on_each=None, _pass=0):
    """Ore -> ingots on your fire beetle (or a forge next to you when no beetle).
    Each stack is smelted whole. A failed smelt leaves part of the stack, so
    rounds repeat until no smeltable ore is left - while each round still
    used some ore (ore you can't smelt at all stops it) and at most
    SMELT_PASSES rounds. on_smelt() hooks run around the whole smelt."""
    if _pass == 0 and _smelt_hooks:
        _hooks(0)
        done0, fail0 = on_done, on_fail

        def on_done(r=None):
            _hooks(1)
            _call(done0, r)

        def on_fail(why=None):
            _hooks(1)
            _call(fail0, why)
    target = cfg["fire_beetle"] if core.mob(cfg["fire_beetle"]) or is_mounted() else 0
    if not target:
        f = find_forge()
        target = f
    if not target:
        _call(on_fail, "No fire beetle / forge")
        return 0
    before = smeltable_ore()

    def round_done(r):
        def check():
            left = smeltable_ore()
            if left and left < before and _pass + 1 < SMELT_PASSES:
                core.set_status("Smelting again: %d ore left" % left)
                smelt(on_done, on_fail, front=True, on_each=on_each, _pass=_pass + 1)
                return
            if left:
                core.set_status("Smelting: %d ore could not be smelted" % left)
            _call(on_done, r)
        # queued at the front in reverse: the wait runs first, then the check
        call(check, label="Smelting: counting ore", front=True)
        wait_job(SMELT_SETTLE_MS, label="Smelting: settling", front=True)

    return convert("item", None, smeltable, target=target, on_done=round_done,
                   on_fail=on_fail, label="Smelting ore" if not _pass else
                   "Smelting ore (round %d)" % (_pass + 1), delay=TIMING["smelt"],
                   dismount_first=(target == cfg["fire_beetle"]), front=front,
                   mount=cfg["fire_beetle"] if target == cfg["fire_beetle"] else 0,
                   on_each=on_each)


def chop_fish(on_done=None, on_fail=None, front=False, on_each=None):
    tool = cfg["chopper"] or CHOPPERS
    return convert("tool", tool, lambda it: fish_action(it) == "chop", on_done=on_done,
                   on_fail=on_fail, label="Chopping fish", delay=TIMING["chop_fish"], front=front,
                   on_each=on_each)


def store_fish(force=False, on_done=None, on_fail=None, front=False):
    dst = cfg["fish_store"] or chests.get("fish") or 0
    if not dst:
        _call(on_fail, "No fish container set")
        return 0
    return transfer("player", dst, lambda it: fish_action(it) == "store", on_done, on_fail,
                    label="Storing fish", front=front)


def drop_footwear(on_done=None, front=False):
    return transfer("player", "ground", "footwear", on_done, label="Dropping footwear", front=front)


def load_pet(what="wood", on_done=None, on_fail=None, front=False):
    return transfer("player", "pet", what, on_done, on_fail, label="Loading pack animal",
                    front=front)


def home_trip(back=None, sources=("pet", "player"), what=None, mark_rune=0, home=None,
              on_done=None, on_fail=None, label="Home trip", restock=None, ride=0,
              follower=0, mount=True, follow=False, check=None):
    """(Mark mark_rune) -> travel home -> unload each source to its chests ->
    (take tools from the Tools chest) -> travel back (a Travel destination) ->
    remount. home: Travel destination, default = Travel's saved Home.
    restock: [(tool graphics, how many to have in the backpack)].
    ride: the animal to ride back (default: the pack animal).
    follower: an animal walking with you (e.g. the fire beetle): it is called
    to follow and waited for before travelling back.
    mount=False: nothing is ridden (bonded pets travel with you on foot).
    follow=True: say "all follow me" before each travel spell (home and back).
    check: fn() run at home after unloading / restocking; a non-empty string it
    returns fails the trip there (you stay home) with that reason."""
    return _add(_job("trip", label, on_done, on_fail, back=back, sources=list(sources),
                     what=what, mark=mark_rune, home=home, flag=None,
                     restock=list(restock or []), ride_serial=int(ride or 0),
                     follower=int(follower or 0), mount_back=bool(mount),
                     follow=bool(follow), followed=set(), check=check))


def mob_near(serial, dist=2):
    """A mobile of yours is within dist tiles (True when serial is 0)."""
    if not serial:
        return True
    m = core.mob(serial)
    try:
        return m is not None and int(m.Distance) <= dist
    except:
        return False


def home_book():
    """Travel's saved Home, only when it is a runebook / atlas slot (gatherers
    travel by books only). Returns (destination, None) or (None, why)."""
    T = _travel()
    if T is None:
        return None, "turn the Travel module ON"
    h = T["saved"]("home")
    if not h:
        return None, "no Home saved in Travel (travel home with a book, then Save last as Home)"
    if h.get("kind") != "book":
        return None, "Travel's Home is a rune - save a runebook slot as Home"
    return h, None


def route_dest(route):
    """The route's current spot as a Travel destination (book + slot), or None."""
    cur = route.current() if route is not None else None
    T = _travel()
    if cur is None or T is None:
        return None
    return {"kind": "book", "serial": int(cur[0]), "slot": int(cur[1]), "method": T["method"]()}


FOLLOW_CURSOR_MS = 1500        # how long "all follow me" may take to show a cursor
FOLLOW_SETTLE_MS = 1700        # callers wait this long before travelling


def pet_follow():
    """Say "all follow me". Some shards answer with a "who should they follow?"
    target cursor: it is clicked on yourself, and when no cursor comes it is
    given up after FOLLOW_CURSOR_MS (nothing is left open to block mining or
    travel). False = the cursor is busy right now; try again shortly."""
    if core.has_target() and not core.pending_label():
        core.cancel_target()            # a stray cursor would block everything after
    return core.begin("All follow me", lambda: API.Msg("all follow me"), targets=["self"],
                      timeout_ms=FOLLOW_CURSOR_MS, need=("cursor",))


# ----------------------------- job engine -----------------------------------
def _fail(j, why):
    if jobs and jobs[0] is j:
        jobs.pop(0)
    _restore_mount(j)
    core.say("%s: %s" % (j["label"], why), core.HUE_WARN)
    _call(j.get("on_fail"), why)


def _done(j, msg=None):
    if jobs and jobs[0] is j:
        jobs.pop(0)
    _restore_mount(j)
    r = j["result"]
    core.set_status(msg or "%s: done (%d moved%s)" % (j["label"], r["moved"] + r["converted"],
                                                     ", FULL" if r["full"] else ""))
    _call(j.get("on_done"), r)


def _restore_mount(j):
    if j.get("was_mounted") and j.get("remount", True) and not is_mounted():
        if j.get("mount"):
            try:
                API.Mount(int(j["mount"]))      # e.g. the fire beetle you were riding
                core.hold("move", TIMING["mount"])
            except:
                pass
        else:
            mount_pet()


def step_jobs():
    if not jobs:
        return False
    j = jobs[0]
    if now() < j["at"]:
        return False
    try:
        return _STAGE[j["type"]](j)
    except Exception as e:
        _fail(j, "error %s" % e)
        return False


def _needs_pet(j):
    return "pet" in (j.get("src"), j.get("dst"))


def _walk_target(j, ep):
    """The container to walk to for an end of a transfer (None: nothing to walk to).
    'route': the chest of the first item to unload (any set chest if unknown)."""
    e = endpoint(ep)
    if e["kind"] == "container":
        return e
    if e["kind"] != "route":
        return None
    src = endpoint(j["src"])
    for it in _src_items(src, j["match"]):
        c = chest_for(category_of(it.Graphic))
        if c:
            return endpoint(c)
    for r in CHEST_ROLES:
        if r != "tools" and chests.get(r):
            return endpoint(chests[r])
    return None


# Ways to drop at your feet, tried in order when one doesn't land:
# your own Z first (docks, boats, floors: the map Z there is the land below),
# then TazUO's own Z guess, then the tile next to you at your Z.
_DROP_WAYS = [(0, 0, "me"), (0, 0, None), (1, 0, "me"), (0, 1, "me")]


def _drop_ground(serial, amount, attempt):
    dx, dy, z = _DROP_WAYS[min(attempt, len(_DROP_WAYS) - 1)]
    if z == "me":
        API.MoveItemOffset(int(serial), int(amount), dx, dy, int(API.Player.Z))
    else:
        API.MoveItemOffset(int(serial), int(amount), dx, dy)


def _j_transfer(j):
    st = j["stage"]
    n = now()
    if st == "prep":
        for ep in (j["src"], j["dst"]):
            e = endpoint(ep)
            if e["kind"] == "container" and not e["serial"]:
                return _fail(j, "%s is not set" % e["label"])
            if e["kind"] == "route" and not any(v for r, v in chests.items() if r != "tools"):
                return _fail(j, "No chests set")
        j["stage"] = "walk"
        return False

    if st == "walk":
        # Walk to the containers first, still riding: a pack animal you ride comes along
        for ep in (j["src"], j["dst"]):
            e = _walk_target(j, ep)
            if e is None:
                continue
            r = _walk_step(j, e)
            if r is None:
                return _fail(j, "can't reach %s" % e["label"])
            if not r:
                return False
        j["stage"] = "dismount"
        return False

    if st == "dismount":
        if _needs_pet(j) and is_mounted():
            if not core.free("move"):
                return False
            try:
                j["mount"] = int(API.Player.Mount.Serial)
            except:
                pass
            dismount()
            j["was_mounted"] = True
            j["at"] = n + TIMING["mount"]
            return True
        j["stage"] = "reach"
        return False

    if st == "reach":
        if _needs_pet(j):
            e = endpoint("pet")
            if not e["serial"]:
                return _fail(j, "Pack animal not found")
            r = _walk_step(j, e)
            if r is None:
                return _fail(j, "Pack animal out of reach")
            if not r:
                return False
        j["stage"] = "open"
        return False

    if st == "walk_chest":
        # an item's chest is out of reach (chests in different spots): walk there
        e = endpoint(j["wchest"])
        r = _walk_step(j, e)
        if r is None:
            core.say("Can't reach the chest for %s" % j["wcat"], core.HUE_WARN)
            j["plan"].pop(0)
            j["result"]["failed"] += 1
            j["stage"] = "move"
            return False
        if not r:
            return False
        if _needs_pet(j) and not reachable(endpoint("pet")):
            # the pack animal is following: give it a moment
            j.setdefault("pet_wait", n + TIMING["pet_wait"])
            if n < j["pet_wait"]:
                return False
            j.pop("pet_wait", None)
            core.say("Pack animal did not follow to the chest", core.HUE_WARN)
            j["plan"].pop(0)
            j["result"]["failed"] += 1
            j["stage"] = "move"
            return False
        j.pop("pet_wait", None)
        try:
            API.UseObject(int(j["wchest"]))
        except:
            pass
        j["stage"], j["at"] = "move", n + TIMING["open"]
        return True

    if st == "open":
        for ep in (j["src"], j["dst"]):
            e = endpoint(ep)
            if e["kind"] in ("pet", "container") and e["serial"]:
                try:
                    API.UseObject(e["serial"])
                except:
                    pass
        j["stage"], j["at"] = "plan", n + TIMING["open"]
        return True

    if st == "plan":
        src = endpoint(j["src"])
        j["src_serial"] = src["serial"]
        j["plan"] = [int(i.Serial) for i in _src_items(src, j["match"])]
        if j.get("max_items") is not None:
            j["plan"] = j["plan"][:max(0, int(j["max_items"]))]
        if j["dst"] == "pet":
            j["free"] = pet_free() if j["limit"] is None else j["limit"]
            if j["free"] is None:
                j["free"] = cfg["pet_limit"]
        elif j["dst"] == "player":
            j["free"] = player_free(0) if j["limit"] is None else j["limit"]
        else:
            j["free"] = j["limit"]
        j["stage"] = "move"
        return False

    if st == "move":
        if not j["plan"]:
            return _done(j)
        if not core.free("move"):
            return False
        serial = j["plan"][0]
        it = item(serial)
        if it is None:
            j["plan"].pop(0)
            return False
        amount = max(0, int(it.Amount or 1) - int(j["keep"] or 0))
        if j["free"] is not None:
            fit = fits(it, j["free"])
            if fit <= 0:
                j["result"]["full"] = True
                return _done(j)
            amount = min(amount, fit)
        if amount <= 0:
            j["plan"].pop(0)
            return False
        dst = endpoint(j["dst"])
        if dst["kind"] == "route":
            dser = chest_for(category_of(it.Graphic))
            if not dser:
                core.say("No chest set for %s" % (category_of(it.Graphic) or "item"), core.HUE_WARN)
                j["plan"].pop(0)
                j["result"]["failed"] += 1
                return False
            if not reachable(endpoint(dser)):
                j["wchest"], j["wcat"] = dser, category_of(it.Graphic) or "item"
                j["stage"] = "walk_chest"
                return False
        else:
            dser = dst["serial"]
        whole = amount >= int(it.Amount or 1)
        try:
            if dst["kind"] == "ground":
                _drop_ground(serial, 0 if whole else amount, j["tries"])
            else:
                API.MoveItem(serial, int(dser), 0 if whole else amount)
        except Exception as e:
            j["plan"].pop(0)
            j["result"]["failed"] += 1
            core.say("Move failed: %s" % e, core.HUE_WARN)
            return False
        core.hold("move", TIMING["move"])
        j["cur"] = {"serial": serial, "amount": amount, "before": int(it.Amount or 1),
                    "unit": unit_weight(it), "whole": whole}
        j["stage"], j["at"] = "verify", n + TIMING["move"] + TIMING["verify"]
        return True

    if st == "verify":
        c = j["cur"]
        it = item(c["serial"])
        if j["src"] == "ground":
            moved = it is None or not it.OnGround
        else:
            moved = it is None or int(it.Container or 0) != int(j["src_serial"]) or \
                (not c["whole"] and int(it.Amount or 0) < c["before"])
        if moved:
            j["result"]["moved"] += 1
            stats["moved"] += 1
            if j["free"] is not None:
                j["free"] -= c["unit"] * c["amount"]
            if c["whole"] or it is None:
                j["plan"].pop(0)
            j["tries"] = 0
        elif j["tries"] < (len(_DROP_WAYS) - 1 if j["dst"] == "ground" else 1):
            j["tries"] += 1                 # try the same stack again (ground: another way)
        else:
            j["plan"].pop(0)
            j["tries"] = 0
            j["result"]["failed"] += 1
            stats["failed"] += 1
            if j["dst"] == "ground":
                core.say("%s: the server refused the drop here" % j["label"], core.HUE_WARN)
        j["stage"] = "move"
        return False
    return False


def _resolve_tool(tool):
    if not tool:
        return None
    if isinstance(tool, (list, tuple, set)):
        return find_tool(tool)
    return item(tool)


def _j_convert(j):
    st = j["stage"]
    n = now()
    if st == "prep":
        if j["dismount_first"] and is_mounted():
            if not core.free("move"):
                return False
            try:
                j["mount"] = int(API.Player.Mount.Serial)    # ride the same animal again
            except:
                pass
            dismount()
            j["was_mounted"] = True
            j["at"] = n + TIMING["mount"]
            return True
        j["stage"] = "equip"
        return False
    if st == "equip":
        if j["mode"] == "tool" and j["need_equip"] and isinstance(j["tool"], (list, tuple)):
            r = equip(j["tool"])
            if r is None:
                return _fail(j, "No tool")
            if not r:
                return False
        j["stage"] = "plan"
        return False
    if st == "plan":
        j["plan"] = [int(i.Serial) for i in backpack_items(True) if j["match"](i)]
        j["stage"] = "use"
        return False
    if st == "use":
        _report_used(j)                     # the stack used last time: how much went
        if not j["plan"]:
            return _done(j)
        serial = j["plan"][0]
        it = item(serial)
        if it is None:
            j["plan"].pop(0)
            return False
        j["used"] = {"serial": serial, "graphic": int(it.Graphic), "hue": int(it.Hue),
                     "before": max(1, int(it.Amount or 1))}
        if j["mode"] == "tool":
            tool = _resolve_tool(j["tool"])
            if tool is None:
                return _fail(j, "No tool")
            ok = core.use_item(int(tool.Serial), target=serial, label=j["label"])
        else:
            ok = core.use_item(serial, target=j["target"], label=j["label"])
        if not ok:
            j["used"] = None
            return False                    # cursor busy: next tick
        j["plan"].pop(0)
        j["result"]["converted"] += 1
        j["at"] = n + j["delay"]
        return True
    return False


def _report_used(j):
    """on_each(graphic, hue, amount): units of a stack the conversion used up
    (logs cut into boards, ore smelted, fish chopped) - for gain counters."""
    u = j.get("used")
    j["used"] = None
    if not u or not j.get("on_each"):
        return
    it = item(u["serial"])
    left = 0 if it is None else max(0, int(it.Amount or 0))
    gone = u["before"] - left
    if gone > 0:
        try:
            j["on_each"](u["graphic"], u["hue"], gone)
        except Exception as e:
            core.say("Gathering counter error: %s" % e, core.HUE_ERR)


def _j_call(j):
    jobs.pop(0)
    try:
        j["fn"]()
    except Exception as e:
        core.say("Gathering step error: %s" % e, core.HUE_ERR)
    return False


def _j_wait(j):
    if j["stage"] == "prep":
        j["stage"], j["at"] = "go", now() + j["ms"]
        return False
    jobs.pop(0)
    return False


def _travel():
    return core.service("travel")


def _j_trip(j):
    T = _travel()
    if T is None or not T["ready"]():
        return _fail(j, "Turn the Travel module ON")
    if T["busy"]():
        return False
    st = j["stage"]

    def _ok(r=None):
        j["flag"] = "ok"

    def _bad(why=None):
        j["flag"] = "fail:%s" % why

    def _travel_stage(start_fn, method, next_stage):
        if j["flag"] is None:
            ok, why = T["can_travel"](method)
            if not ok:
                core.set_status("%s: %s - waiting" % (j["label"], why))
                j["at"] = now() + 1000
                return False
            if j.get("follow") and method != "mark" and st not in j["followed"]:
                j["followed"].add(st)       # once per leg, not on every retry tick
                pet_follow()
                j["at"] = now() + FOLLOW_SETTLE_MS   # its cursor answered / gone first
                return True
            j["flag"] = "go"
            if not start_fn():
                if j["flag"] == "go":
                    j["flag"] = None        # spell channel busy: again next tick
                return False
            return True
        if j["flag"] == "go":
            return False
        if j["flag"].startswith("fail"):
            return _fail(j, j["flag"][5:])
        j["flag"] = None
        j["stage"] = next_stage
        return False

    if st == "prep":
        j["stage"] = "mark" if j["mark"] else "home"
        return False
    if st == "mark":
        return _travel_stage(lambda: T["mark"](j["mark"], _ok, _bad), "mark", "home")
    if st == "home":
        home = j["home"] or T["saved"]("home")
        if not home:
            return _fail(j, "No Home saved in Travel")
        return _travel_stage(lambda: T["go_dest"](home, _ok, _bad), home["method"], "unload")
    if st == "unload":
        # sub jobs run right after this one; this job continues when they finish
        j["stage"] = "mount"
        # queued at the front in reverse: unloads run first, then the tool restock
        for graphics, want in reversed(j.get("restock") or []):
            take_tools(graphics, want, front=True)
        for s in reversed(j["sources"]):
            unload(s, j["what"], front=True)     # they go before this job
        return True
    if st == "mount":
        # Unloaded and restocked: the caller's check may keep you home (e.g. the
        # Tools chest gave no tools) instead of travelling back for nothing.
        if j.get("check") and not j.get("checked"):
            j["checked"] = True
            why = j["check"]()
            if why:
                return _fail(j, why)
        # Ride the pack animal BEFORE travelling back, or it stays at home.
        # Walks to it first; gives up after a few tries (e.g. a llama).
        if j.get("mount_back", True) and \
                not ride_ready(j.setdefault("ride", {}), j.get("ride_serial")):
            j["at"] = now() + 400
            return False
        j["stage"] = "gather"
        return False
    if st == "gather":
        # An animal walking with you (e.g. the fire beetle) must be next to
        # you or it is left at home.
        f = j.get("follower")
        if f and j["back"] and not mob_near(f):
            if not j.get("pet_deadline"):
                j["pet_deadline"] = now() + TIMING["pet_wait"] * 2
                pet_follow()
            if now() < j["pet_deadline"]:
                core.set_status("%s: waiting for your animal to follow" % j["label"])
                j["at"] = now() + 500
                return False
            core.say("%s: your animal is not next to you - it may stay home" % j["label"],
                     core.HUE_WARN)
        j["stage"] = "back"
        return False
    if st == "back":
        if not j["back"]:
            return _done(j, "Home trip done")
        return _travel_stage(lambda: T["go_dest"](j["back"], _ok, _bad), j["back"]["method"],
                             "done")
    if st == "done":
        return _done(j, "Home trip done")
    return False


_STAGE = {"transfer": _j_transfer, "convert": _j_convert, "call": _j_call, "wait": _j_wait,
          "trip": _j_trip}


# ============================================================================
# SHARED HARVEST HELPERS
# ============================================================================
def find_forge(rng=2):
    p = API.Player
    try:
        for s in API.GetStaticsInArea(p.X - rng, p.Y - rng, p.X + rng, p.Y + rng) or []:
            if int(s.Graphic) in FORGES:
                return (int(s.X), int(s.Y), int(s.Z), int(s.Graphic))
    except:
        pass
    try:
        for it in API.GetItemsOnGround(rng) or []:
            if int(it.Graphic) in FORGES:
                return int(it.Serial)
    except:
        pass
    return 0


def scan_statics(graphics, radius):
    """[(x, y, z, graphic)] of matching statics around you, nearest first."""
    p = API.Player
    gs = set(graphics)
    out, seen = [], set()
    try:
        for s in API.GetStaticsInArea(p.X - radius, p.Y - radius, p.X + radius, p.Y + radius) or []:
            g = int(s.Graphic)
            if g in gs and (s.X, s.Y) not in seen:
                seen.add((s.X, s.Y))
                out.append((int(s.X), int(s.Y), int(s.Z), g))
    except:
        pass
    out.sort(key=lambda t: (t[0] - p.X) ** 2 + (t[1] - p.Y) ** 2)
    return out


def water_spots(offsets=None):
    """Fishable spots of the 9-spot grid: [(x, y, z, graphic or None for land)]."""
    p = API.Player
    out = []
    for dx, dy in offsets or FISH_GRID:
        x, y = p.X + dx, p.Y + dy
        try:
            land = API.GetTile(x, y)
        except:
            land = None
        if land is not None and in_ranges(int(land.Graphic), WATER_LAND):
            out.append((x, y, int(land.Z), None))
            continue
        try:
            for s in API.GetStaticsAt(x, y) or []:
                if in_ranges(int(s.Graphic), WATER_STATIC):
                    out.append((x, y, int(s.Z), int(s.Graphic)))
                    break
        except:
            pass
    return out


def mine_spot_near():
    """A mineable land tile at your feet or next to you, or None."""
    p = API.Player
    for dx in (0, -1, 1):
        for dy in (0, -1, 1):
            try:
                t = API.GetTile(p.X + dx, p.Y + dy)
            except:
                t = None
            if t is not None and in_ranges(int(t.Graphic), MINE_LAND):
                return (p.X + dx, p.Y + dy, int(t.Z), None)
    return None


def map_id():
    try:
        return int(API.GetMap())
    except:
        return -1


class SpotMemory(object):
    """map,x,y -> time; a spot is skipped for cooldown_ms after mark().
    bank=(w, h): resources are shared by every tile of a w x h block (RunUO /
    ServUO harvest banks: lumberjacking 4x3, mining 8x8), so emptying one tree
    empties its neighbours too - the whole block is remembered. Saved per
    character with the time it was emptied, so it survives restarts."""

    def __init__(self, key, cooldown_ms, bank=(1, 1)):
        self.key, self.cooldown = key, cooldown_ms
        self.bw, self.bh = max(1, int(bank[0])), max(1, int(bank[1]))
        self.d = {}
        raw = core.pget(key, "")
        for part in raw.split("|"):
            f = part.split(",")
            if len(f) >= 4:
                try:
                    self.d[(int(f[0]), int(f[1]), int(f[2]))] = float(f[3])
                except:
                    pass
        self.prune()

    def _save(self):
        core.pset(self.key, "|".join("%d,%d,%d,%.0f" % (k[0], k[1], k[2], v)
                                     for k, v in self.d.items()))

    def prune(self):
        t = time.time()
        old = [k for k, v in self.d.items() if t - v >= self.cooldown / 1000.0]
        for k in old:
            del self.d[k]
        if old:
            self._save()

    def _k(self, x, y):
        return (map_id(), int(x) // self.bw, int(y) // self.bh)

    def mark(self, x, y):
        self.d[self._k(x, y)] = time.time()
        self._save()

    def cooling(self, x, y):
        v = self.d.get(self._k(x, y))
        return v is not None and time.time() - v < self.cooldown / 1000.0

    def left_min(self, x, y):
        """Minutes until the spot has resources again (0 = ready)."""
        v = self.d.get(self._k(x, y))
        if v is None:
            return 0
        return max(0, int((self.cooldown / 1000.0 - (time.time() - v)) / 60 + 0.99))

    def count(self):
        self.prune()
        return len(self.d)

    def clear(self):
        self.d.clear()
        self._save()


class Tracker(object):
    """Counts what grows in your backpack: key_fn(item) -> name or None.
    Deposits never count as negative. Saved per character."""

    def __init__(self, key, key_fn):
        self.key, self.key_fn = key, key_fn
        self.last = {}
        self.counts = {}
        for part in core.pget(key, "").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    self.counts[k] = int(v)
                except:
                    pass

    def _now(self):
        cur = {}
        for it in backpack_items(True):
            k = self.key_fn(it)
            if k:
                cur[k] = cur.get(k, 0) + max(1, int(it.Amount or 1))
        return cur

    def snapshot(self):
        self.last = self._now()

    def update(self):
        cur = self._now()
        changed = False
        for k, v in cur.items():
            got = v - self.last.get(k, 0)
            if got > 0:
                self.counts[k] = self.counts.get(k, 0) + got
                changed = True
        self.last = cur
        if changed:
            core.pset(self.key, ";".join("%s=%d" % kv for kv in self.counts.items()))
        return changed

    def _save(self):
        core.pset(self.key, ";".join("%s=%d" % kv for kv in self.counts.items()))

    def consume(self, key, n):
        """n units of `key` were turned into something else (logs -> boards,
        ore -> ingots, fish -> steaks): its count goes down. The product is
        counted by update() when it shows up in the pack."""
        if not key or n <= 0:
            return
        self.counts[key] = max(0, self.counts.get(key, 0) - n)
        # last = what the pack really holds now. Lowering last by n when an
        # update() already saw the drop made the next update() count those
        # n units again as new.
        self.last[key] = min(self.last.get(key, 0), self._now().get(key, 0))
        self._save()

    def hold(self, is_input):
        """Before a conversion (ore -> ingots): count what came in so far, then
        remember the inputs (keys where is_input(key)) in the pack."""
        self.update()
        self._held = dict((k, v) for k, v in self._now().items() if is_input(k))

    def release(self):
        """After the conversion settled: inputs that went down were used up
        (smelted, or lost to a failed smelt), so they leave the gains; the
        products are counted once by update(). Measured on the whole pack, so
        a slow server or a stack that merged cannot count anything twice."""
        held = getattr(self, "_held", None)
        self._held = None
        if not held:
            self.update()
            return
        cur = self._now()
        for k, v in held.items():
            gone = v - cur.get(k, 0)
            if gone > 0:
                self.counts[k] = max(0, self.counts.get(k, 0) - gone)
            self.last[k] = cur.get(k, 0)
        self._save()
        self.update()

    def consumer(self):
        """on_each callback for Gathering conversions: consume by item kind."""
        class _It(object):
            def __init__(s, g, h, n):
                s.Graphic, s.Hue, s.Amount = g, h, n
        return lambda g, h, n: self.consume(self.key_fn(_It(g, h, n)), n)

    def reset(self):
        self.counts = {}
        core.pset(self.key, "")


class GainsTable(object):
    """The gains window of a gathering module: every resource the job can give,
    with counts from a Tracker, updated in place (no rebuild).
    sections: [(title, columns, rows)]
        columns: ["Logs", "Boards"]   rows: [("Oak", ["log_oak", "board_oak"]), ...]
        columns: None                 rows: [("Diamond", "gem_diamond"), ...]  (2 per line)
    """

    def __init__(self, tracker, sections):
        self.t, self.sections = tracker, sections
        self.labels = {}
        self.shown = {}
        self.total_lbl = None
        self.rate_lbl = None
        self.started = time.time()
        self._base = None

    def keys(self):
        out = []
        for _, cols, rows in self.sections:
            for _, k in rows:
                out.extend(k if isinstance(k, (list, tuple)) else [k])
        return [k for k in out if k]

    def draw(self, ui, reset_cb):
        self.labels, self.shown = {}, {}
        c = self.t.counts
        name_w = 84
        for title, cols, rows in self.sections:
            ui.heading(title)
            if cols:
                cw = (ui.W - 2 * ui.PAD - name_w) // len(cols)
                for i, col in enumerate(cols):
                    ui.label(col, ui.PAD + name_w + i * cw, ui.y, 11, ui.C_DIM)
                ui.y += 15
                for i, (name, keys) in enumerate(rows):
                    if i % 2:
                        ui.box(ui.PAD - 2, ui.y - 1, ui.W - 2 * ui.PAD + 4, 16, ui.C_ROW)
                    ui.label(name, ui.PAD, ui.y, 11)
                    for j, k in enumerate(keys):
                        if k:
                            self._cell(ui, k, ui.PAD + name_w + j * cw, c)
                    ui.y += 16
            else:
                half = (ui.W - 2 * ui.PAD) // 2
                for i, (name, k) in enumerate(rows):
                    x = ui.PAD + (i % 2) * half
                    ui.label(name[:13], x, ui.y, 11)
                    self._cell(ui, k, x + half - 34, c)
                    if i % 2 or i == len(rows) - 1:
                        ui.y += 16
            ui.y += 4
        self.total_lbl = ui.text_row("")
        self.rate_lbl = ui.text_row("")
        ui.grid([("Reset counts", reset_cb)], cols=1)
        if self._base is None:
            self.session()
        self.refresh()

    def session(self):
        """Start the per-hour count again (on start / reset)."""
        self.started = time.time()
        self._base = self.total()

    def _cell(self, ui, k, x, c):
        v = c.get(k, 0)
        self.labels[k] = ui.label(str(v), x, ui.y, 11, ui.C_TEXT if v else ui.C_DIM)
        self.shown[k] = v

    def total(self):
        return sum(self.t.counts.get(k, 0) for k in self.keys())

    def refresh(self):
        """Cheap: only labels whose number changed are touched."""
        c = self.t.counts
        for k, lbl in self.labels.items():
            v = c.get(k, 0)
            if v != self.shown.get(k):
                self.shown[k] = v
                try:
                    lbl.SetText(str(v))
                except:
                    pass
        tot = self.total()
        if self._base is None:
            return
        hrs = max(1.0 / 60, (time.time() - self.started) / 3600.0)
        try:
            self.total_lbl.SetText("Total: %d" % tot)
            self.rate_lbl.SetText("This run: %d  (%d / hour)" %
                                  (tot - self._base, int((tot - self._base) / hrs)))
        except:
            pass

    def signature(self):
        """Rebuild only when a counter appears or disappears (colour of 0s)."""
        return tuple(sorted(k for k in self.keys() if self.t.counts.get(k, 0)))


class Route(object):
    """Travel spots in order: books [(serial, slots)], position saved."""

    def __init__(self, key):
        self.key = key
        self.books = []
        for part in core.pget(key + ":Books", "").split(";"):
            if "," in part:
                try:
                    s, n = part.split(",", 1)
                    self.books.append([int(s), int(n)])
                except:
                    pass
        self.pos = core.pget_int(key + ":Pos", 0)

    def _save(self):
        core.pset(self.key + ":Books", ";".join("%d,%d" % (s, n) for s, n in self.books))
        core.pset(self.key + ":Pos", self.pos)
        core.request_redraw()

    def total(self):
        return sum(n for _, n in self.books)

    def at(self, pos):
        for s, n in self.books:
            if pos < n:
                return s, pos + 1
            pos -= n
        return None

    def current(self):
        if not self.total():
            return None
        return self.at(self.pos % self.total())

    def advance(self):
        if self.total():
            self.pos = (self.pos + 1) % self.total()
            self._save()
        return self.current()

    def add(self, serial, slots):
        self.books.append([int(serial), int(slots)])
        self._save()

    def change_slots(self, i, d, maximum=48):
        if 0 <= i < len(self.books):
            self.books[i][1] = max(1, min(maximum, self.books[i][1] + d))
            self._save()

    def remove(self, i):
        if 0 <= i < len(self.books):
            del self.books[i]
            self.pos = 0
            self._save()

    def reset(self):
        self.pos = 0
        self._save()

    def text(self):
        cur = self.current()
        if not cur:
            return "Route: none"
        return "Route: spot %d/%d (slot %d)" % (self.pos % self.total() + 1, self.total(), cur[1])

    def draw(self, ui, add_cb):
        """Rows for a module's tab: book, slots - +, X; then Add / Reset."""
        for i, (s, n) in enumerate(self.books):
            ui.box(ui.PAD, ui.y, 180, 22, ui.C_ROW)
            ui.label(("%s" % (name_of(item(s)) if item(s) else "0x%08X" % s))[:16],
                     ui.PAD + 4, ui.y + 4, 12)
            ui.label("%d" % n, ui.PAD + 150, ui.y + 4, 12, ui.C_TITLE)
            ui.button("-", ui.PAD + 184, ui.y, 28, 22, (lambda i=i: self.change_slots(i, -1)))
            ui.button("+", ui.PAD + 214, ui.y, 28, 22, (lambda i=i: self.change_slots(i, 1)))
            ui.button("X", ui.PAD + 246, ui.y, 34, 22, (lambda i=i: self.remove(i)), ui.OFF)
            ui.y += 25
        ui.grid([("Add book/atlas", add_cb), ("Restart route", self.reset)], cols=2)


def route_add(route, default_slots=16):
    """Queue-safe: you target a runebook / atlas and it is added to the route."""
    core.head("Target a runebook / runic atlas for the route", core.HUE_INFO)
    s = API.RequestTarget(15)
    if s:
        it = item(s)
        slots = 48 if it is not None and int(it.Graphic) in (0x9C16, 0x9C17, 0x9C18, 0x9C19) \
            else default_slots
        route.add(int(s), slots)


# ============================================================================
# FISH RULES (Grid Fisher v2)
# ============================================================================
FISH_RULES = {
    "store": True,                        # special fish -> fish container
    "store_exclude_ids": list(FISH_COMMON),
    "store_exclude_names": ["peculiar"],
    # big fish: weight > big_fish_min -> stored (trophy), otherwise chopped
    "store_big_fish": True, "big_fish_name": "big fish", "big_fish_min": 200,
    "store_extra_ids": [],
    "chop": True,
    "preserve_ids": [], "preserve_names": [],
    "never_chop_over": 566,
}


def is_big_fish(it):
    return FISH_RULES["big_fish_name"] in name_of(it).lower()


def big_fish_over(it):
    """A big fish heavier than the store limit."""
    return is_big_fish(it) and stack_weight(it) > FISH_RULES["big_fish_min"]


BASIC_FISH_NAMES = ("fish", "fishes", "raw fish")


def _plain_name(nm):
    """'12 Fish' / 'a fish' -> 'fish' (amount and article removed)."""
    s = "".join(ch for ch in (nm or "").lower() if not ch.isdigit() and ch != ",").strip()
    for art in ("a ", "an "):
        if s.startswith(art):
            s = s[len(art):].strip()
    return s


def is_basic_fish(it, nm=None):
    """Plain 'fish' only. High Seas fish (Bluefish, Red Snook...) share the
    plain fish graphics, so the NAME decides; an unknown name is not basic."""
    if int(it.Graphic) not in FISH_COMMON:
        return False
    s = _plain_name(nm if nm is not None else name_of(it))
    return s in BASIC_FISH_NAMES or \
        any(x in s for x in FISH_RULES["store_exclude_names"])


def fish_action(it):
    """'store' | 'chop' | 'keep' | '' (not fish) for a backpack item.
    Only plain fish (and big fish under the limit) are ever chopped; every
    other fish is stored, or kept when storing is off."""
    r = FISH_RULES
    g = int(it.Graphic)
    if g in r["store_extra_ids"]:
        return "store"
    if g not in FISH:
        return ""
    nm = name_of(it).lower()
    if not nm.strip():
        return "keep"                       # name not loaded yet: decide later
    if r["store_big_fish"] and r["big_fish_name"] in nm:
        # the limit alone decides: above -> store, at/below -> chop
        if stack_weight(it) > r["big_fish_min"]:
            return "store"
        if not r["chop"] or g in r["preserve_ids"] or any(x in nm for x in r["preserve_names"]):
            return "keep"
        return "chop"
    if not is_basic_fish(it, nm):
        return "store" if r["store"] else "keep"
    if not r["chop"] or g in r["preserve_ids"] or any(x in nm for x in r["preserve_names"]):
        return "keep"
    if stack_weight(it) > r["never_chop_over"]:
        return "keep"
    return "chop"


# ============================================================================
# ONE GATHERER AT A TIME
# ============================================================================
gatherers = {}          # name -> stop_fn


def register_gatherer(name, stop_fn):
    gatherers[name] = stop_fn


def ensure_modules(names=("Travel", "Gathering")):
    """A gatherer starts: the modules it relies on are turned ON."""
    h = core.service("host")
    if h is None:
        return
    for n in names:
        try:
            if not h["is_on"](n):
                h["set_module"](n, True)
        except:
            pass


def claim(name):
    """A gatherer starts: every other one stops (they share hands and the pack)."""
    ensure_modules()
    for other, stop in gatherers.items():
        if other != name:
            try:
                stop()
            except:
                pass


class Runner(object):
    """Small state machine helper for gathering modules.
    stage: name of the next handler; at: not before this time (ms)."""

    def __init__(self, name):
        self.name = name
        self.running = False
        self.stage = "start"
        self.at = 0
        self.msg = "Stopped"

    def go(self, stage, delay=0):
        self.stage = stage
        self.at = now() + int(delay)

    def say(self, msg, hue=None):
        self.msg = msg
        core.set_status("%s: %s" % (self.name, msg))
        if hue is not None:
            core.head("%s: %s" % (self.name, msg), hue)

    def ready(self):
        """True when the handler may run this tick."""
        if not self.running or now() < self.at:
            return False
        if not _on["v"]:
            self.say("turn the Gathering module ON (it moves the items)")
            return False
        if busy():
            return False
        T = _travel()
        if T is not None and T["busy"]():
            return False
        return True


# ============================================================================
# MODULE: UI and actions for moving / converting by hand
# ============================================================================
def _pick(prompt):
    core.head(prompt, core.HUE_INFO)
    return API.RequestTarget(15) or 0


def pick_pet():
    s = _pick("Target your pack animal")
    if s:
        set_cfg("pet", int(s))


def pick_fire_beetle():
    s = _pick("Target your fire beetle")
    if s:
        set_cfg("fire_beetle", int(s))


def pick_chopper():
    s = _pick("Target your fish chopper (cleaver / knife / dagger)")
    if s:
        set_cfg("chopper", int(s))


def pick_fish_store():
    s = _pick("Target the container for special fish")
    if s:
        set_cfg("fish_store", int(s))


def pick_chest(role):
    s = _pick("Target the %s chest" % role)
    if s:
        set_chest(role, int(s))


def set_what(w):
    set_cfg("what", w)


def _what():
    return cfg["what"]


def _container_then(fn):
    s = _pick("Target the container")
    if s:
        core.run_now(fn, int(s))


def hand_move(src, dst):
    if src == "pick":
        return _container_then(lambda s: transfer(s, dst, _what()))
    if dst == "pick":
        return _container_then(lambda d: transfer(src, d, _what()))
    transfer(src, dst, _what())


def hand_cc():
    a = _pick("Target the container to take FROM")
    if not a:
        return
    b = _pick("Target the container to put INTO")
    if b:
        transfer(int(a), int(b), _what())


def step_gather_jobs():
    return step_jobs()


STEPS = [(115, "Gathering: item jobs", step_gather_jobs)]

Q = core.queue
ACTIONS = [
    ("ga_p2pet",   "Move", "You -> Pet",        Q(hand_move, "player", "pet")),
    ("ga_pet2p",   "Move", "Pet -> You",        Q(hand_move, "pet", "player")),
    ("ga_p2route", "Move", "You -> Chests",     Q(hand_move, "player", "route")),
    ("ga_pet2rt",  "Move", "Pet -> Chests",     Q(hand_move, "pet", "route")),
    ("ga_p2c",     "Move", "You -> Cont.",      Q(hand_move, "player", "pick")),
    ("ga_pet2c",   "Move", "Pet -> Cont.",      Q(hand_move, "pet", "pick")),
    ("ga_c2p",     "Move", "Cont. -> You",      Q(hand_move, "pick", "player")),
    ("ga_c2pet",   "Move", "Cont. -> Pet",      Q(hand_move, "pick", "pet")),
    ("ga_c2c",     "Move", "Cont. -> Cont.",    Q(hand_cc)),
    ("ga_g2p",     "Move", "Ground -> You",     Q(hand_move, "ground", "player")),
    ("ga_p2g",     "Move", "You -> Ground",     Q(hand_move, "player", "ground")),
    ("ga_pet2g",   "Move", "Pet -> Ground",     Q(hand_move, "pet", "ground")),
    ("ga_logs",    "Convert", "Logs->Boards",   Q(convert_logs)),
    ("ga_smelt",   "Convert", "Smelt Ore",      Q(smelt)),
    ("ga_chop",    "Convert", "Chop Fish",      Q(chop_fish)),
    ("ga_store",   "Convert", "Store Fish",     Q(store_fish, True)),
    ("ga_shoes",   "Convert", "Drop Shoes",     Q(drop_footwear)),
    ("ga_home",    "Convert", "Home + Unload",  Q(home_trip)),
    ("ga_mount",   "Other", "Mount/Dismount",   Q(lambda: dismount() or mount_pet())),
    ("ga_cancel",  "Other", "Cancel Jobs",      lambda: cancel_jobs()),
]

DEFAULT_PINS = ["ga_p2pet", "ga_pet2p", "ga_p2route", "ga_pet2rt", "ga_mount", "ga_cancel"]


class _Lib(object):
    """core.service("gathering") - attribute access to this module's functions/data."""

    def __getattr__(self, name):
        try:
            return _G[name]
        except KeyError:
            raise AttributeError(name)


_on = {"v": True}


def gump_ids():
    """Server gump ids open right now (best effort: TazUO may not expose them)."""
    ids = []
    try:
        for g in API.GetAllGumps() or []:
            for obj in (g, getattr(g, "Gump", None)):
                v = getattr(obj, "ServerSerial", None) if obj is not None else None
                if v:
                    ids.append(int(v))
                    break
    except:
        pass
    if not ids:
        try:
            v = API.HasGump()
            if v:
                ids.append(int(v))
        except:
            pass
    return ids


def load():
    _load_cfg()
    core.services["gathering"] = _Lib()


def on_start():
    _on["v"] = True


def on_stop():
    _on["v"] = False
    if jobs:
        cancel_jobs("Gathering stopped")
    for stop in list(gatherers.values()):
        try:
            stop()
        except:
            pass


def _w_text():
    p = API.Player
    pw = pet_weight()
    pet = "?" if pw is None else "%d/%d" % (pw, cfg["pet_limit"])
    return "You %d/%d  Pet %s" % (p.Weight, p.WeightMax, pet)


def main_info():
    try:
        if jobs:
            return "Job: %s" % jobs[0]["label"]
        return _w_text()
    except:
        return ""


def tab_signature():
    return (tuple(sorted(cfg.items())), tuple(sorted(chests.items())))


_w = {"status": None, "weights": None}


def _serial_row(ui, label, serial, pick_cb, clear_cb):
    it = item(serial) if serial else None
    mob = core.mob(serial) if serial and it is None else None
    txt = name_of(it) if it is not None else (core.pet_name(mob) if mob is not None else
                                             ("(not set)" if not serial else "0x%08X" % serial))
    ui.box(ui.PAD, ui.y, 196, 22, ui.C_SEL if serial else ui.C_ROW)
    ui.label(("%s: %s" % (label, txt))[:30], ui.PAD + 4, ui.y + 4, 11)
    ui.button("Set", ui.PAD + 200, ui.y, 42, 22, pick_cb)
    ui.button("X", ui.PAD + 246, ui.y, 34, 22, clear_cb, ui.OFF if serial else None)
    ui.y += 25


SETUP_ROWS = {
    "pet": ("Pack animal", pick_pet), "fire_beetle": ("Fire beetle", pick_fire_beetle),
    "chopper": ("Fish chopper", pick_chopper), "fish_store": ("Fish box", pick_fish_store)}


def setup_signature():
    return (tuple(sorted(cfg.items())), tuple(sorted(chests.items())), bool(jobs))


def draw_setup(ui, rows=("pet",), roles=("default",), pet_limit=True, ride_toggle=True):
    """The shared setup a gathering module needs, drawn inside its Options."""
    ui.heading("Animals, tools and chests")
    for k in rows:
        label, fn = SETUP_ROWS[k]
        _serial_row(ui, label, cfg[k], Q(fn), (lambda k=k: set_cfg(k, 0)))
    for r in roles:
        _serial_row(ui, "%s chest" % r.title(), chests[r], Q(pick_chest, r),
                    (lambda r=r: set_chest(r, 0)))
    if pet_limit and "pet" in rows:
        ui.stepper("Pet weight limit %d" % cfg["pet_limit"],
                   lambda: set_cfg("pet_limit", max(100, cfg["pet_limit"] - 100)),
                   lambda: set_cfg("pet_limit", cfg["pet_limit"] + 100))
        if ride_toggle:
            ui.toggles([("Ride pack animal", cfg["ride_pet"],
                         lambda: set_cfg("ride_pet", not cfg["ride_pet"]))], cols=1)
    ui.grid([("Mount/Dismount", Q(lambda: dismount() or mount_pet())),
             ("Cancel Jobs", lambda: cancel_jobs(), ui.OFF if jobs else None)], cols=2)


def build_tab(ui):
    ui.heading("Setup")
    _serial_row(ui, "Pack animal", cfg["pet"], Q(pick_pet), lambda: set_cfg("pet", 0))
    _serial_row(ui, "Fire beetle", cfg["fire_beetle"], Q(pick_fire_beetle),
                lambda: set_cfg("fire_beetle", 0))
    _serial_row(ui, "Fish chopper", cfg["chopper"], Q(pick_chopper), lambda: set_cfg("chopper", 0))
    _serial_row(ui, "Fish box", cfg["fish_store"], Q(pick_fish_store),
                lambda: set_cfg("fish_store", 0))
    ui.heading("Chests (unload: each kind to its chest)")
    for r in CHEST_ROLES:
        _serial_row(ui, r.title(), chests[r], Q(pick_chest, r), (lambda r=r: set_chest(r, 0)))
    ui.stepper("Pet weight limit %d" % cfg["pet_limit"],
               lambda: set_cfg("pet_limit", max(100, cfg["pet_limit"] - 100)),
               lambda: set_cfg("pet_limit", cfg["pet_limit"] + 100))
    ui.stepper("Your weight margin %d" % cfg["margin"],
               lambda: set_cfg("margin", max(0, cfg["margin"] - 10)),
               lambda: set_cfg("margin", cfg["margin"] + 10))
    ui.toggles([("Ride pack animal", cfg["ride_pet"], lambda: set_cfg("ride_pet", not cfg["ride_pet"]))],
               cols=1)

    ui.heading("What to move")
    ui.grid([(label, (lambda w=w: set_what(w)), ui.ON if cfg["what"] == w else None)
             for w, label in WHAT_CHOICES], cols=3)
    ui.heading("Move")
    ui.grid([(a[2], a[3], None, a[0]) for a in ACTIONS if a[1] == "Move"], cols=3)
    ui.heading("Convert / trips")
    ui.grid([(a[2], a[3], None, a[0]) for a in ACTIONS if a[1] == "Convert"], cols=3)
    ui.grid([(a[2], a[3], ui.OFF if a[0] == "ga_cancel" else None, a[0])
             for a in ACTIONS if a[1] == "Other"], cols=2)
    _w["weights"] = ui.text_row("")
    _w["status"] = ui.text_row("")
    refresh_tab()


def refresh_tab():
    try:
        _w["weights"].SetText(_w_text()[:44])
        _w["status"].SetText(("Jobs: %d %s" % (len(jobs), jobs[0]["label"] if jobs else
                                               "(moved %d, failed %d)" % (stats["moved"],
                                                                         stats["failed"])))[:44])
    except:
        pass
