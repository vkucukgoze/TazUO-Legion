import API
import re
import time

# Cooking Trainer (standalone, TazUO)
#
# Pick one of two products at the top of the window:
#   Dough      - 1 sack of flour + 1 water. Closed sacks are opened one by one
#                (the recipe wants an open sack). The pitchers in your backpack
#                are refilled at the Water you set.
#   Fish Steak - raw fish steaks, cooked near the Fire you set. The menu cooks
#                every raw fish steak you carry in ONE craft, so only "Fish at
#                once" (default 1) are taken from the chest each time. Extra ones
#                you carry are put into the chest first.
#
# Raw materials come from the Chest and the finished food goes back into it: when
# "Store at" pieces are in the backpack, when you get heavy, and when a run ends.
# Food you already carried at the start stays with you. Raw materials in a bag
# inside the chest are only seen when you opened that bag yourself.
#
# Set Chest, Fire and Water in the window (dough needs no fire, fish no water).
# The trainer works from ONE tile within 2 tiles of both places it needs; the tile
# you stand on is used when it fits. Only when there is no such tile does it walk
# between them.
#
# Needs: a cooking tool in the backpack (skillet, rolling pin or flour sifter), or
# "Make tools" ON with Tinkering 40+, tinker's tools and the Ingot box: then
# skillets are made. Dough needs at least one pitcher in the backpack.
#
# Closing the window stops the script.
#
# Menu buttons (category 1 + 20 * n, item 2 + 20 * n) follow the ServUO menu order,
# which matches the UOAlive wiki. If one makes something else the run stops and
# says so: fix it in RECIPES.

DOUGH, FISH = "dough", "fish"
# key: (name, category button, item button, graphic of the finished food)
RECIPES = {
    DOUGH: ("Dough", 1, 22, 0x103D),            # Ingredients, 2nd item
    FISH:  ("Fish Steak", 61, 42, 0x097B),      # Barbecue, 3rd item
}
MAX_SKILL = 100.0        # neither product gives gains above this (ServUO: 0 - 100)

RAW_FISH = 0x097A
FLOUR_CLOSED = (0x1039, 0x1045)
FLOUR_OPEN = (0x103A, 0x1046)
FLOUR_WEIGHT = 5         # stones per sack: limits what is taken at once
PITCHER_EMPTY = (0x0FF6, 0x0FF7, 0x09A7)
PITCHER_WATER = (0x0FF8, 0x0FF9, 0x1F9D, 0x1F9E)
COOK_TOOLS = (0x097F, 0x1043, 0x103E)           # skillet, rolling pin, flour sifter
COOK_TOOL_WORDS = ("skillet", "rolling pin", "flour sifter")

# Tinkering: "Tools" category, then the item: (name, button, skill to make it at, ingots)
INGOT = 0x1BF2
TINKER_TOOLS = (0x1EB8, 0x1EB9, 0x1EBA, 0x1EBB, 0x1EBC)
TOOLS_CATEGORY = 41
SKILLET = ("Skillet", 362, 40.0, 4)
TINKER_KIT = ("Tinker's Tools", 62, 20.0, 2)
INGOT_BUTTON = 100       # the ingot box's "withdraw 100 iron ingots"
INGOT_BOX_DEFAULT = 0x405526B9

REACH = 2                # tiles: the server's limit for chest, fire and water
MOVE_DELAY = 1.1         # s between two item moves
USE_DELAY = 0.7          # s after using an item
WALK_TIMEOUT = 25.0
WEIGHT_MARGIN = 30
SPOT_TRIES = 4           # tiles tried when looking for a spot that reaches both places
SPOT_PATH = 40           # steps: a longer way to a spot isn't taken

NUMBERS = ("target", "flour", "fish", "store", "tools")
PLACES = {"chest": "Chest", "fire": "Fire", "water": "Water", "ingots": "Ingot box"}

cfg = {"product": DOUGH, "target": 100.0, "flour": 20, "fish": 1, "store": 50, "tools": 2,
       "make": 1}
places = {}              # name -> (serial, x, y, z, graphic); serial 0 = a static
st = {"want": False, "running": False, "stop": False, "status": "Stopped",
      "spot": None, "spot_sig": None, "chest_open": False, "no_open": False,
      "refill_bad": False, "tools_bad": False, "next_act": 0.0, "idle": 0, "own": {},
      "key": None, "box_gid": 0}
stats = {}
actions = []             # clicks that need a target cursor


class Stop(Exception):
    """Ends a run; the text is shown as the reason."""


class Quit(Exception):
    """Ends the script (window closed, script stopped)."""


# ---------------------------------------------------------
# SMALL HELPERS
# ---------------------------------------------------------
def msg(text, hue=66):
    API.SysMsg("Cooking: " + text, hue)


def halt(text):
    msg(text, 33)
    try:
        API.HeadMsg(text, int(API.Player.Serial), 33)
    except Exception:
        pass
    raise Stop(text)


def skill(name="Cooking"):
    s = API.GetSkill(name)
    return float(s.Value) if s and s.Value is not None else 0.0


def goal_skill():
    s = API.GetSkill("Cooking")
    cap = float(s.Cap) if s and s.Cap else 100.0
    return min(cap, MAX_SKILL, float(cfg["target"]))


def graphic(it):
    return int(it.Graphic)


def name_of(it):
    return str(it.Name or "").lower()


def amount(it):
    return int(it.Amount or 1)


def exists(serial):
    return bool(serial) and API.FindItem(int(serial)) is not None


def pack():
    return list(API.ItemsInContainer(API.Backpack, True) or [])


def in_pack(graphics):
    return [it for it in pack() if graphic(it) in graphics]


def count(graphics):
    return sum(amount(it) for it in in_pack(graphics))


def raw_ids():
    return (RAW_FISH,) if product() == FISH else FLOUR_CLOSED + FLOUR_OPEN


def product():
    """The product being made. Switching during a run counts from the next craft on."""
    return st["key"] or cfg["product"]


def finished(g):
    """Finished pieces of this run (not the ones you carried before)."""
    return max(0, count((g,)) - st["own"].get(g, 0))


def finished_all():
    return sum(finished(r[3]) for r in RECIPES.values())


def heavy():
    p = API.Player
    return p.Weight > p.WeightMax - WEIGHT_MARGIN


def cook_tools():
    return [it for it in pack() if graphic(it) in COOK_TOOLS
            or any(w in name_of(it) for w in COOK_TOOL_WORDS)]


def tinker_tools():
    return [it for it in pack() if graphic(it) in TINKER_TOOLS or "tinker's tool" in name_of(it)]


def has_water(it):
    return graphic(it) in PITCHER_WATER or "pitcher of water" in name_of(it)


def pitchers():
    """(pitchers with water, empty pitchers) in the backpack."""
    full = [it for it in pack() if has_water(it)]
    return full, in_pack(PITCHER_EMPTY)


# ---------------------------------------------------------
# WAITING
# ---------------------------------------------------------
def pump():
    """Keeps the window alive. Raises Quit / Stop."""
    if API.StopRequested:
        raise Quit()
    API.ProcessCallbacks()
    if not window_open():
        raise Quit()
    if ui["rebuild"]:
        build_window()
    if time.time() >= ui["next"]:
        ui["next"] = time.time() + 0.5
        refresh_window()
        save_pos()
    if st["stop"]:
        raise Stop("")


def wait(seconds):
    end = time.time() + seconds
    pump()
    left = end - time.time()
    while left > 0:
        API.Pause(min(0.05, left))
        pump()
        left = end - time.time()


def until(test, seconds):
    """Waits until test() is true. False when it didn't happen in time."""
    end = time.time() + seconds
    while not test():
        if time.time() >= end:
            return False
        wait(0.05)
    return True


def act(fn, delay):
    """Runs an item action as soon as the server takes one again."""
    left = st["next_act"] - time.time()
    if left > 0:
        wait(left)
    fn()
    st["next_act"] = time.time() + delay


def use(serial):
    act(lambda: API.UseObject(int(serial)), USE_DELAY)


def move(serial, dest, n):
    act(lambda: API.MoveItem(int(serial), int(dest), int(n)), MOVE_DELAY)


def status(text):
    st["status"] = text


# ---------------------------------------------------------
# PLACES AND WALKING
# ---------------------------------------------------------
def here():
    return int(API.Player.X), int(API.Player.Y)


def dist(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def place_xy(name):
    p = places.get(name)
    if not p:
        return None
    it = API.FindItem(p[0]) if p[0] else None
    return (int(it.X), int(it.Y)) if it is not None else (p[1], p[2])


def near(name):
    xy = place_xy(name)
    return xy is not None and dist(here(), xy) <= REACH


def walk(xy, reach, what):
    """Walks to within `reach` tiles (0 = onto the tile). Your own height is passed
    on, because the ground's height is wrong inside a house."""
    end, again = time.time() + WALK_TIMEOUT, 0
    try:
        while dist(here(), xy) > reach:
            if time.time() >= end:
                return False
            status("Walking to the " + what)
            if time.time() >= again:
                again = time.time() + 3.0
                API.Pathfind(xy[0], xy[1], int(API.Player.Z), min(reach, 1))
            wait(0.1)
        return True
    finally:
        if API.Pathfinding():
            API.CancelPathfinding()


def go_to(name):
    if place_xy(name) is None:
        halt("Set the %s first." % PLACES[name])
    if not walk(place_xy(name), REACH, PLACES[name]):
        halt("Can't reach the %s." % PLACES[name])


def needed():
    return ("chest", "fire") if product() == FISH else ("chest", "water")


def blocked(x, y):
    """True when something solid stands on a tile, at your height."""
    z = int(API.Player.Z)
    for read in (API.GetStaticsAt, API.GetMultisAt):
        try:
            for t in read(x, y) or []:
                if t.Impassible and z <= int(t.Z) < z + 16:
                    return True
        except Exception:
            pass
    for it in API.GetItemsOnGround(12) or []:
        if int(it.X) == x and int(it.Y) == y and z - 2 <= int(it.Z) < z + 16:
            data = it.GetItemData()
            if data and data.IsImpassable:
                return True
    return False


def path_ok(x, y):
    """A short way leads exactly onto the tile. Pathfind must never be sent to an
    unreachable tile: it falls back to the world map and walks you off."""
    path = API.GetPath(x, y, int(API.Player.Z), 0)
    if not path or len(path) > SPOT_PATH:
        return False
    last = path[len(path) - 1]
    return int(last.X) == x and int(last.Y) == y


def find_spot():
    """The tile within reach of both places the product needs, or None."""
    a, b = [place_xy(n) for n in needed()]
    tiles = [(x, y) for x in range(max(a[0], b[0]) - REACH, min(a[0], b[0]) + REACH + 1)
             for y in range(max(a[1], b[1]) - REACH, min(a[1], b[1]) + REACH + 1)]
    me = here()
    if me in tiles:
        return me
    tiles = [t for t in tiles if t != a and t != b]
    tiles.sort(key=lambda t: dist(t, me))
    tried = 0
    for x, y in tiles:
        pump()
        if blocked(x, y):
            continue
        if path_ok(x, y):
            return x, y
        tried += 1
        if tried >= SPOT_TRIES:
            break
    return None


def go_to_work():
    """To the place the next craft is made at."""
    for name in needed():
        if place_xy(name) is None:
            halt("Set the %s first." % PLACES[name])
    sig = (product(),) + tuple(place_xy(n) for n in needed())
    if sig != st["spot_sig"]:
        st["spot_sig"], st["spot"] = sig, find_spot()
        if st["spot"] is None:
            msg("no free tile reaches both the Chest and the %s: walking between them."
                % PLACES[needed()[1]], 33)
    if st["spot"] is not None:
        if walk(st["spot"], 0, "cooking spot"):
            return
        st["spot"] = None                       # somebody stands there
    if product() == FISH:
        go_to("fire")                           # dough can be made anywhere


# ---------------------------------------------------------
# THE CHEST
# ---------------------------------------------------------
def chest_items():
    return list(API.ItemsInContainer(places["chest"][0], True) or [])


def chest_raw():
    ids = raw_ids()
    return sorted([it for it in chest_items() if graphic(it) in ids], key=lambda it: -amount(it))


def open_chest():
    """The content is only known once the chest was opened."""
    if st["chest_open"]:
        return
    if not exists(places["chest"][0]):
        halt("The Chest is not in view.")
    use(places["chest"][0])
    until(chest_items, 2.5)
    wait(0.3)
    st["chest_open"] = True


def take_raw(goal):
    """Takes raw material until `goal` pieces are in the backpack."""
    go_to("chest")
    # already there: drop the food off (with a spot, fish waits for "Store at")
    if finished_all() and (st["spot"] is None or product() == DOUGH):
        store()
    status("Taking raw materials")
    open_chest()
    if not chest_raw():
        st["chest_open"] = False                # look again before giving up
        open_chest()
    tries, start = 0, count(raw_ids())
    while tries < 3:
        have, raw = count(raw_ids()), chest_raw()
        if have >= goal or not raw:
            break
        it = raw[tries % len(raw)]
        move(it.Serial, API.Backpack, min(amount(it), goal - have))
        tries = 0 if until(lambda: count(raw_ids()) > have, 1.5) else tries + 1
    stats["taken"] += max(0, count(raw_ids()) - start)
    if not count(raw_ids()):
        what = "raw fish steaks" if product() == FISH else "sacks of flour"
        halt(("The %s can't be taken out of the Chest." if chest_raw() else
              "No %s left in the Chest.") % what)


def put(g, left):
    """Moves pieces of a graphic into the chest until left() is 0."""
    tries = 0
    while left() > 0:
        stacks, before = in_pack((g,)), count((g,))
        if not stacks or tries >= 3:
            halt("The Chest doesn't take the food (is it full?).")
        move(stacks[0].Serial, places["chest"][0], min(amount(stacks[0]), left()))
        tries = 0 if until(lambda: count((g,)) < before, 1.5) else tries + 1


def store():
    if not finished_all():
        return
    go_to("chest")
    status("Storing the food")
    for r in RECIPES.values():
        put(r[3], lambda g=r[3]: finished(g))


# ---------------------------------------------------------
# RAW MATERIALS AND WATER
# ---------------------------------------------------------
def check_raw():
    if product() == FISH:
        goal = int(cfg["fish"])
        if count((RAW_FISH,)) > goal:           # carried ones would all be cooked at once
            go_to("chest")
            status("Putting extra raw fish away")
            put(RAW_FISH, lambda: count((RAW_FISH,)) - goal)
        if not count((RAW_FISH,)):
            take_raw(goal)
        return
    if not count(raw_ids()):
        if heavy():
            store()
        p = API.Player
        room = int(p.WeightMax - WEIGHT_MARGIN - p.Weight) // FLOUR_WEIGHT
        take_raw(max(1, min(int(cfg["flour"]), room)))
    check_water()
    open_flour()


def open_flour():
    """The recipe wants an open sack: a double-click opens one."""
    tries = 0
    while tries < 2 and not st["no_open"]:
        closed = in_pack(FLOUR_CLOSED)
        if in_pack(FLOUR_OPEN) or not closed:
            return
        status("Opening flour")
        use(closed[0].Serial)
        if until(lambda: in_pack(FLOUR_OPEN), 2.0):
            return
        cancel_target()
        tries += 1
    if not st["no_open"]:
        st["no_open"] = True
        msg("the sack of flour didn't open, trying with closed sacks.", 33)


def cancel_target():
    if API.HasTarget():
        API.CancelTarget()


def check_water():
    """Refills empty pitchers: at once when the water is in reach, else in one walk
    when all of them are empty."""
    full, empty = pitchers()
    if not full and not empty:
        halt("Put at least one pitcher in your backpack.")
    if not empty or (full and (st["refill_bad"] or not near("water"))):
        return
    go_to("water")
    status("Filling pitchers")
    st["refill_bad"] = not all(fill(int(it.Serial)) for it in empty)
    if not pitchers()[0]:
        halt("The pitchers can't be filled at the Water you set.")


def fill(serial):
    """Fills one empty pitcher. True when it holds water."""
    def filled():
        it = API.FindItem(serial)
        return it is not None and has_water(it)
    source, x, y, z, g = places["water"]
    for _ in range(3):
        cancel_target()
        use(serial)
        if not until(API.HasTarget, 2.0):
            continue
        if source:
            API.Target(source)
        elif g:
            API.Target(x, y, z, g)
        else:
            API.Target(x, y, z)
        if until(filled, 2.0):
            return True
    cancel_target()
    return False


# ---------------------------------------------------------
# SERVER GUMPS
# A reply to the wrong gump, or with a button it doesn't have, gets the client
# disconnected on UOAlive, and the gump ids change every few days. So a gump is
# only used when it opened after using the tool AND shows the craft's name, and
# only a button it really has is pressed.
# ---------------------------------------------------------
BUTTON_RE = re.compile(r"\{\s*(?:button|buttontileart)\s+([^}]*)\}", re.I)


def attr(g, name):
    for obj in (g, getattr(g, "Gump", None)):
        try:
            v = getattr(obj, name, None) if obj is not None else None
        except Exception:
            v = None
        if v:
            return v
    return None


def gump_marks():
    """{gump id: serial of that copy} of the server gumps open now. A gump sent
    again gets a new serial although its id stays the same."""
    marks = {}
    for g in API.GetAllGumps() or []:
        if getattr(g, "IsFromServer", True) is False:
            continue
        gid = int(attr(g, "ServerSerial") or 0)
        if gid and gid not in ui["own"]:
            marks[gid] = int(attr(g, "LocalSerial") or 0)
    return marks


def new_gumps(before):
    """Gumps that opened, or were sent again, since `before`."""
    now = gump_marks()
    return [i for i in now if i not in before] + \
        [i for i in now if i in before and now[i] and before[i] and now[i] != before[i]]


def gump_text(gid):
    return str(API.GetGumpContents(gid) or "").lower() if gid else ""


def gump_buttons(gid):
    """Button ids of an open gump, or None when its layout can't be read."""
    g = API.GetGump(gid)
    text = attr(g, "PacketGumpText") if g is not None else None
    ids = set()
    for m in BUTTON_RE.finditer(str(text or "")):
        parts = m.group(1).split()
        if len(parts) >= 7 and parts[6].isdigit():
            ids.add(int(parts[6]))
    return ids or None


def reply(gid, button):
    have = gump_buttons(gid)
    if have is not None and button not in have:
        return False
    API.ReplyGump(button, gid)
    return True


class Menu(object):
    """The crafting menu of one skill, found by a word in its text."""

    def __init__(self, word, tools):
        self.word, self.tools, self.gid = word, tools, 0

    def find(self, before=None):
        if self.gid and API.HasGump(self.gid) and self.word in gump_text(self.gid):
            return self.gid
        for gid in (new_gumps(before) if before is not None else []):
            if self.word in gump_text(gid):
                self.gid = gid
                return gid
        return 0

    def wait_for(self, before, seconds):
        end = time.time() + seconds
        while time.time() < end:
            gid = self.find(before)
            if gid or API.InJournal("worn out your tool"):
                return gid
            wait(0.05)
        return 0

    def press(self, button):
        """Presses a button (opens the menu first) and waits until the menu is
        back. Returns (was it pressed, gump id or 0)."""
        gid = self.find()
        if not gid:
            tools = self.tools()
            if not tools:
                return False, 0
            before = gump_marks()
            use(tools[0].Serial)
            gid = self.wait_for(before, 5)
            if not gid:
                return False, 0
        wait(0.2)
        before = gump_marks()
        before.pop(gid, None)
        if not reply(gid, button):
            halt("The %s menu has no button %d." % (self.word, button))
        wait(0.3)                               # until the pressed copy is gone
        return True, self.wait_for(before, 6)

    def close(self):
        if self.gid and API.HasGump(self.gid):
            API.CloseGump(self.gid)


cook_menu = Menu("cooking", cook_tools)
tinker_menu = Menu("tinker", tinker_tools)


# ---------------------------------------------------------
# TOOLS
# ---------------------------------------------------------
def iron():
    return sum(amount(it) for it in pack() if graphic(it) == INGOT and int(it.Hue) == 0)


def get_iron(need):
    """Withdraws iron ingots from the ingot box. True when enough are carried."""
    if iron() >= need:
        return True
    if not places.get("ingots") or not exists(places["ingots"][0]):
        return False
    go_to("ingots")
    status("Taking ingots")
    before = gump_marks()
    use(places["ingots"][0])

    def box():
        for gid in new_gumps(before):
            if INGOT_BUTTON in (gump_buttons(gid) or ()):
                st["box_gid"] = gid
        gid = st["box_gid"]
        return gid if gid and API.HasGump(gid) else 0
    if not until(box, 5):
        msg("the Ingot box's window did not open.", 33)
        return False
    gid = box()
    wait(0.3)
    if reply(gid, INGOT_BUTTON):
        until(lambda: iron() >= need, 5)
        until(lambda: API.HasGump(gid), 1.5)    # it comes back after a withdraw
    if API.HasGump(gid):
        API.CloseGump(gid)
    return iron() >= need


def make_tool(recipe, tools):
    """Makes one tool with Tinkering. True when it worked."""
    name, button, _, need = recipe
    if not tinker_tools():
        msg("no tinker's tools to make a %s." % name, 33)
        return False
    if not get_iron(need):
        msg("no iron ingots to make a %s (set the Ingot box)." % name, 33)
        return False
    status("Making a " + name)
    cook_menu.close()                           # every craft's menu has the same id
    API.ClearJournal()
    before = len(tools())
    if tinker_menu.press(TOOLS_CATEGORY)[1]:
        tinker_menu.press(button)
        until(lambda: len(tools()) > before, 1.5)
    tinker_menu.close()
    return len(tools()) > before


def check_tools():
    keep = max(1, int(cfg["tools"]))
    tries = 0
    while (len(cook_tools()) < keep and tries < 8 and cfg["make"]
           and (not st["tools_bad"] or not cook_tools())
           and skill("Tinkering") >= SKILLET[2]):
        tries += 1
        if len(tinker_tools()) == 1:            # the last kit would be used up: make another
            make_tool(TINKER_KIT, tinker_tools)
        if not make_tool(SKILLET, cook_tools) and (not tinker_tools() or iron() < SKILLET[3]):
            break
    if len(cook_tools()) < keep and tries:
        st["tools_bad"] = True                  # not tried again before every craft
    if not cook_tools():
        halt("No cooking tool left (skillets need Make tools ON, Tinkering %d, tinker's tools "
             "and ingots)." % SKILLET[2])


# ---------------------------------------------------------
# COOKING
# ---------------------------------------------------------
def snapshot():
    return dict((int(it.Serial), amount(it)) for it in pack())


def check_made(name, g, before):
    """Stops when the menu button made something else."""
    known = (g, RAW_FISH, INGOT) + FLOUR_CLOSED + FLOUR_OPEN + PITCHER_EMPTY + PITCHER_WATER
    for it in pack():
        if amount(it) > before.get(int(it.Serial), 0) and graphic(it) not in known and name_of(it):
            halt("The %s button made '%s' (0x%04X). Fix its button in RECIPES."
                 % (name, it.Name, graphic(it)))


def craft():
    name, category, button, g = RECIPES[product()]
    ids = raw_ids()
    raw, food, value, snap = count(ids), count((g,)), skill(), snapshot()
    status("Making " + name)
    API.ClearJournal()
    gid = 0
    if cook_menu.press(category)[1]:
        gid = cook_menu.press(button)[1]
        until(lambda: count((g,)) > food or count(ids) < raw, 1.0)
    text = gump_text(gid)
    made = max(0, count((g,)) - food)
    if not made and count(ids) >= raw:
        if "fire source" in text or API.InJournal("fire source"):
            halt("The Fire you set is no fire source, or it is too far away.")
        if "failed to create" not in text and not API.InJournal("failed to create"):
            st["idle"] += 1                     # lag, menu closed: not counted
            if st["idle"] >= 5:
                halt("Nothing gets made. Menu: %s" % (" ".join(text.split())[-150:] or "not open"))
            return
    elif not made:
        until(lambda: count((g,)) > food, 0.3)  # the food can arrive after the raw item left
        made = max(0, count((g,)) - food)
        if not made:
            check_made(name, g, snap)
    st["idle"] = 0
    stats["crafts"] += 1
    stats["made"] += made
    if not made:
        stats["failed"] += 1
    gained = skill() - value
    if gained > 0.001:
        stats["gains"] += 1
        stats["gained"] += gained


def train():
    st.update({"running": True, "stop": False, "spot": None, "spot_sig": None, "idle": 0,
               "chest_open": False, "no_open": False, "refill_bad": False, "tools_bad": False,
               "own": dict((r[3], count((r[3],))) for r in RECIPES.values())})
    reset_stats()
    ui["rebuild"] = True
    why = ""
    try:
        while skill() < goal_skill():
            while actions:
                actions.pop(0)()
            st["key"] = cfg["product"]
            go_to_work()
            check_tools()
            check_raw()
            go_to_work()
            craft()
            if finished_all() and (finished_all() >= int(cfg["store"]) or heavy()):
                store()
            pump()
        why = "Done: %.1f reached" % skill()
        msg(why)
    except Stop as e:
        why = str(e) or "Stopped"
    finally:
        st["stop"] = False
        cancel_target()
    try:
        if why == "Stopped":
            wait(1.5)                           # the craft in progress still finishes
        store()                                 # the food goes to the chest at the end
    except Stop:
        pass
    st.update({"running": False, "stop": False, "key": None, "status": why})
    ui["rebuild"] = True


def reset_stats():
    stats.update({"start": time.time(), "end": 0, "gains": 0, "gained": 0.0, "crafts": 0,
                  "failed": 0, "made": 0, "taken": 0})


# ---------------------------------------------------------
# SETTINGS (saved per character)
# ---------------------------------------------------------
KEY = "CookingTrainer:"


def pget(key, default=""):
    v = API.GetPersistentVar(key, "", API.PersistentVar.Char)
    return default if v in (None, "") else str(v)


def pset(key, value):
    API.SavePersistentVar(KEY + key, str(value), API.PersistentVar.Char)


def load():
    for key in cfg:
        v = pget(KEY + key)
        try:
            cfg[key] = type(cfg[key])(v) if v else cfg[key]
        except ValueError:
            pass
    if cfg["product"] not in RECIPES:
        cfg["product"] = DOUGH
    for name in PLACES:
        try:
            p = tuple(int(v) for v in pget(KEY + name).split(","))
            if len(p) == 5:
                places[name] = p
        except ValueError:
            pass
    if "ingots" not in places:                  # the box your other crafters use
        try:
            box = int(float(pget("Craft:IngotBox", INGOT_BOX_DEFAULT)))
        except ValueError:
            box = INGOT_BOX_DEFAULT
        places["ingots"] = (box, 0, 0, 0, 0)
    try:
        ui["scale"] = max(60, min(160, int(pget(KEY + "Scale", 100))))
        x, y = pget(KEY + "Pos", "500,300").split(",")
        ui["pos"] = (int(x), int(y))
    except ValueError:
        pass


def apply_numbers():
    """Takes over the typed settings. False when one isn't a number."""
    new = {}
    try:
        for key, box in ui["boxes"].items():
            new[key] = float(str(box.Text).strip())
    except ValueError:
        msg("the settings must be numbers.", 33)
        return False
    limits = {"target": (0.1, MAX_SKILL), "flour": (1, 100), "fish": (1, 500), "store": (1, 500),
              "tools": (1, 10)}
    for key, v in new.items():
        lo, hi = limits[key]
        cfg[key] = type(cfg[key])(max(lo, min(hi, v)))
        ui["shown"][key] = str(ui["boxes"][key].Text)   # the box shows the applied value now
        pset(key, cfg[key])
    ui["typed"] = {}
    ui["rebuild"] = True
    return True


def ask_place(name):
    msg("target your %s." % PLACES[name].lower())
    o = API.RequestAnyTarget(15)
    if o is None:
        msg("nothing picked.", 33)
        return
    serial = int(getattr(o, "Serial", 0) or 0)
    if serial and (serial < 0x40000000 or getattr(o, "OnGround", True) is False):
        msg("the %s must stand on the ground." % PLACES[name], 33)
        return
    if not serial and name in ("chest", "ingots"):
        msg("that is not a container.", 33)
        return
    land = "land" in str(type(o)).lower()
    places[name] = (serial, int(o.X), int(o.Y), int(o.Z), 0 if land else int(o.Graphic))
    pset(name, ",".join(str(v) for v in places[name]))
    st["chest_open"] = st["refill_bad"] = st["tools_bad"] = False
    msg("%s set." % PLACES[name])
    ui["rebuild"] = True


# ---------------------------------------------------------
# WINDOW (style "A Midnight", compact: 12 units = 18px text at 100%)
# ---------------------------------------------------------
BG, C_BORDER, C_ROW, C_INPUT = "#0F1216", "#2C3542", "#1A1F26", "#080A0D"
C_TITLE, C_TEXT, C_HEAD, C_DIM, C_GOOD = "#FFFFFF", "#F2F4F7", "#5AB0FF", "#AEB9C7", "#6FD39A"
C_BTN, C_BTN_BORDER, C_ON, C_OFF, C_SET = "#2B3440", "#46566B", "#2E8B57", "#8B2E2E", "#1F4A33"
W, PAD, GAP = 330, 8, 4
INNER = W - 2 * PAD
CELLS = [("time", "Time"), ("rate", "Rate / h"), ("eta", "ETA"),
         ("gains", "Gains"), ("crafts", "Crafts"), ("fail", "Fail"),
         ("made", "Made"), ("taken", "Taken"), ("water", "Water")]
FIELDS = [("target", "Target skill"), ("flour", "Flour at once"), ("fish", "Fish at once"),
          ("store", "Store at"), ("tools", "Keep tools")]
ui = {"g": None, "scale": 100, "pos": (500, 300), "rebuild": False, "next": 0.0, "labels": {},
      "boxes": {}, "typed": {}, "bar": None, "own": set()}


def S(v):
    return int(round(v * ui["scale"] / 100.0 * 1.5))


def fill_box(g, x, y, w, h, color):
    b = API.Gumps.CreateGumpColorBox(1.0, color)
    b.SetRect(S(x), S(y), S(w), S(h))
    g.Add(b)
    return b


def label(g, text, x, y, size, color, w, align="left"):
    c = API.Gumps.CreateGumpTTFLabel(str(text) or " ", S(size), color, aligned=align,
                                     maxWidth=S(w))
    c.SetRect(S(x), S(y), S(w), S(size + 4))
    c.SetAcceptMouseInput(False)
    g.Add(c)
    return c


def button(g, text, x, y, w, h, cb, color=C_BTN):
    fill_box(g, x, y, w, h, C_BTN_BORDER)
    face = fill_box(g, x + 0.6, y + 0.6, w - 1.2, h - 1.2, color)
    label(g, text, x, y + (h - 12) / 2.0 - 1.5, 12, C_TITLE, w, "center")
    API.Gumps.AddControlOnClick(face, cb)


def window_open():
    return ui["g"] is not None and not ui["g"].IsDisposed


def save_pos():
    if window_open():
        p = (int(ui["g"].GetX()), int(ui["g"].GetY()))
        if p != ui["pos"]:
            ui["pos"] = p
            pset("Pos", "%d,%d" % p)


def on_product(key):
    def cb():
        cfg["product"] = key
        pset("product", key)
        ui["rebuild"] = True
    return cb


def on_start():
    if st["running"]:
        st["stop"] = True
    elif apply_numbers():
        st["want"] = True


def on_make():
    cfg["make"] = 0 if cfg["make"] else 1
    pset("make", cfg["make"])
    st["tools_bad"] = False
    ui["rebuild"] = True


def on_scale(step):
    def cb():
        ui["scale"] = max(60, min(160, ui["scale"] + step))
        pset("Scale", ui["scale"])
        ui["rebuild"] = True
    return cb


def build_window():
    """Never called from a click: a window must not be disposed inside its own click."""
    ui["rebuild"] = False
    for key, box in ui["boxes"].items():        # keep what was typed but not applied
        if window_open() and str(box.Text) != ui["shown"].get(key):
            ui["typed"][key] = str(box.Text)
    save_pos()
    old = ui["g"]
    G = API.Gumps
    g = G.CreateGump(True, True, True)
    edge, bg = G.CreateGumpColorBox(1.0, C_BORDER), G.CreateGumpColorBox(1.0, BG)
    g.Add(edge)
    g.Add(bg)
    L = ui["labels"] = {}
    y = PAD
    label(g, "Cooking Trainer", PAD, y, 15, C_TITLE, 200)
    button(g, "-", W - PAD - 84, y, 22, 20, on_scale(-10))
    label(g, "%d%%" % ui["scale"], W - PAD - 60, y + 2, 11, C_DIM, 36, "center")
    button(g, "+", W - PAD - 22, y, 22, 20, on_scale(10))
    y += 25
    half = (INNER - GAP) / 2.0
    for n, key in enumerate((DOUGH, FISH)):
        button(g, RECIPES[key][0], PAD + n * (half + GAP), y, half, 22, on_product(key),
               C_ON if cfg["product"] == key else C_BTN)
    y += 27
    L["status"] = label(g, " ", PAD, y, 12, C_GOOD, INNER)
    y += 17
    L["skill"] = label(g, " ", PAD, y, 13, C_TEXT, INNER)
    L["gained"] = label(g, " ", PAD, y, 13, C_HEAD, INNER, "right")
    y += 19
    ui["bar"] = G.CreateGumpSimpleProgressBar(S(INNER), max(4, S(5)), "#2A2F36", "#3FA9F5", 0, 1000)
    ui["bar"].SetPos(S(PAD), S(y))
    g.Add(ui["bar"])
    y += 9
    cw = (INNER - 2 * GAP) / 3.0
    for n, (key, text) in enumerate(CELLS):
        x = PAD + (n % 3) * (cw + GAP)
        fill_box(g, x, y, cw, 20, C_ROW)
        label(g, text, x + 4, y + 3, 12, C_DIM, cw - 8)
        L[key] = label(g, " ", x + 4, y + 3, 12, C_TEXT, cw - 8, "right")
        y += 22 if n % 3 == 2 else 0
    y += 3
    run = st["running"]
    button(g, "Stop" if run else "Start", PAD, y, half, 24, on_start, C_OFF if run else C_ON)
    button(g, "Apply settings", PAD + half + GAP, y, half, 24, apply_numbers)
    y += 29
    ui["boxes"], ui["shown"], bw = {}, {}, 48
    for n, (key, text) in enumerate(FIELDS):
        x = PAD + (n % 2) * (half + GAP)
        fill_box(g, x, y, half - bw - 2, 22, C_ROW)
        label(g, text, x + 4, y + 4, 12, C_DIM, half - bw - 8)
        fill_box(g, x + half - bw, y, bw, 22, C_INPUT)
        ui["shown"][key] = ("%g" % cfg[key])
        t = G.CreateGumpTextBox(ui["typed"].get(key, ui["shown"][key]), S(bw - 4), S(22), False,
                                S(12))
        t.SetPos(S(x + half - bw + 3), S(y + 1))
        g.Add(t)
        ui["boxes"][key] = t
        y += 25 if n % 2 else 0
    button(g, "Make tools: %s" % ("ON" if cfg["make"] else "OFF"), PAD + half + GAP, y, half, 22,
           on_make, C_ON if cfg["make"] else C_OFF)
    y += 25
    for name in ("chest", "fire", "water", "ingots"):
        p = places.get(name)
        # items are "set" when they are around you; statics are always there
        text = "none" if not p else "set" if (not p[0] or exists(p[0])) else "not in view"
        fill_box(g, PAD, y, INNER - 46, 22, C_SET if text == "set" else C_ROW)
        label(g, "%s: %s" % (PLACES[name], text), PAD + 4, y + 4, 12, C_TEXT, INNER - 56)
        button(g, "Set", W - PAD - 44, y, 44, 22,
               lambda name=name: actions.append(lambda: ask_place(name)))
        y += 25
    y += PAD - 3
    edge.SetRect(0, 0, S(W), S(y))
    bg.SetRect(1, 1, S(W) - 2, S(y) - 2)
    g.SetRect(ui["pos"][0], ui["pos"][1], S(W), S(y))
    G.AddGump(g)
    ui["g"] = g
    own = attr(g, "ServerSerial")
    if own:
        ui["own"].add(int(own))
    if old is not None and not old.IsDisposed:
        old.Dispose()
    refresh_window()


def hms(sec):
    sec = int(max(0, sec))
    return "%d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)


def refresh_window():
    val, goal = skill(), goal_skill()
    if st["running"]:
        stats["end"] = time.time()
    spent = max(0, stats["end"] - stats["start"]) if stats["end"] else 0
    rate = stats["gained"] / (spent / 3600.0) if spent > 60 else 0.0
    full, empty = pitchers()
    show = {"status": st["status"], "skill": "Cooking %.1f / %.1f" % (val, goal),
            "gained": "%+.1f" % stats["gained"], "time": hms(spent), "rate": "%.1f" % rate,
            "eta": hms((goal - val) / rate * 3600) if rate > 0 else "-", "gains": stats["gains"],
            "crafts": stats["crafts"], "made": stats["made"], "taken": stats["taken"],
            "fail": "%d%%" % (100 * stats["failed"] // max(1, stats["crafts"])),
            "water": "%d/%d" % (len(full), len(full) + len(empty))}
    for key, text in show.items():
        ui["labels"][key].SetText(str(text) or " ")
    ui["bar"].SetProgress(int(val * 10), max(1, int(goal * 10)))


# ---------------------------------------------------------
def main():
    load()
    reset_stats()
    build_window()
    try:
        while not API.StopRequested:
            pump()
            while actions:
                actions.pop(0)()
            if st["want"]:
                st["want"] = False
                train()
            API.Pause(0.05)
    except Quit:
        pass
    if window_open():
        ui["g"].Dispose()


main()
