# ============================================================================
# _Crafting.py - shared crafting service of Ultimate (background, no window)
#
# The Crafting modules (_Tailoring, _Carpentry, _Blacksmithy, _Tinkering) are
# skill trainers built on the Trainer class below. Ported from the standalone
# Trainers\*.py scripts.
#
# * One crafter at a time. Start turns every other Ultimate module OFF.
#   A running crafter holds the loop (it is blocking): Ultimate's windows,
#   clicks and lock stay alive through the host's pump().
# * Each crafter has ONE window (its main menu) with everything: status,
#   skill, stats, Start/Stop, Plan, Rescan, Reset, target and settings.
#   Closing it turns the module OFF. At the target it stops and shows "Done".
# * Item choice: the cheapest item (material per skill gain) for your skill,
#   from the uoalive wiki item lists.
# * Tools: "Keep tools" N in the backpack. Below N, a tool is made with
#   Tinkering when your Tinkering skill is high enough (tinker's tools and
#   iron ingots needed). The last tool gone and none can be made: it stops.
# * One shared Ingot box (resource box, button 100 = 100 iron ingots) for all
#   crafters: ingots for tools, and the material of Blacksmithy / Tinkering.
#   Tailoring / Carpentry have their own cloth / board box.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")
import time
import math

BACKGROUND = True     # always ON, no window: the Crafting modules use it
_G = globals()

INGOT_ID = 0x1BF2
TRASH_BARREL_ID = 0x0E77
TRASH_RANGE = 5                      # no Trash barrel set: one this near is used
TRASH_KEY = "Craft:TrashBarrel"      # the Trash barrel picked in a window (all crafters)
WEIGHT_MARGIN = 30
REACH = 2                            # tiles: a box this near can be used
WALK_TIMEOUT = 25.0                  # seconds to walk to a box before giving up

# Resource box: using it opens a gump; button 100 withdraws 100 iron ingots.
INGOT_BOX_DEFAULT = 0x405526B9
RESOURCE_GUMP_ID = 0x28B3BAE3        # first guess only: UOAlive's gump ids change (see box_gump)
INGOT_BUTTON = 100
MAX_WITHDRAWS = 10
INGOT_BOX_KEY = "Craft:IngotBox"

# UOAlive craft gumps number buttons 1 + type + 20 * index:
# category = 1 + 20*i, item = 2 + 20*i.
BTN_SPACING = 20
MAX_CATEGORIES = 14
# made items to trash are kept in the backpack until this many items are in it
# (or the pack is nearly overweight), then trashed in one batch
PACK_LIMIT = 110
TEACH_IDLE = 90          # s: learning the menu stops when no category is clicked this long
TEACH_CLOSED = 2.5       # s: the menu gone this long = you closed it (a click is shorter)

# Tinkering: the tool kit, and the tools it makes for the other crafts.
# No gump id here: on UOAlive every craft's menu has the SAME id, and it changes now
# and then (0xBF9E87DA, 0x8E529178, 0x723BA02C in Dec 2026). See CraftGump.
# words only Ultimate's own windows show: such a gump is never taken for a crafting menu
OWN_WINDOW_WORDS = ("lifetime", "rescan", "ultimate", "trash barrel", "keep tools")
TINKER_TOOL_GRAPHICS = (0x1EB8, 0x1EB9, 0x1EBA, 0x1EBB, 0x1EBC)
TOOL_CATEGORY = 41                   # Tinkering "Tools" menu
# kind -> (name, item button, Tinkering minimum, iron ingots). Buttons follow the
# ServUO tools list (tinker's tools 62, tongs 242 are proven on UOAlive).
TOOL_RECIPES = {
    "tinker":       ("Tinker's Tools", 62, 10.0, 2),
    "sewing":       ("Sewing Kit", 122, 10.0, 2),
    "saw":          ("Saw", 142, 30.0, 4),
    "dovetail":     ("Dovetail Saw", 162, 30.0, 4),
    "tongs":        ("Tongs", 242, 35.0, 1),
    "smith_hammer": ("Smith's Hammer", 262, 40.0, 4),
    # 21st in the ServUO tools list (282 is the Sledge Hammer); skill and ingots
    # from the uoalive wiki. Button confirmed by a recording in game (26 Dec 2026).
    "fletcher":     ("Fletcher's Tools", 402, 35.0, 3),
}
TOOL_MARGIN = 10.0                   # Tinkering this far above the minimum (~20% success)
TOOL_TRIES = 6

# style "A Midnight"
C_GOOD, C_WARN, C_INPUT = "#6FD39A", "#F0B050", "#080A0D"
C_BAR_BG, C_BAR_FG = "#2A2F36", "#3FA9F5"

shared = {"ingot_box": INGOT_BOX_DEFAULT, "trash": 0, "box_gid": RESOURCE_GUMP_ID}


class Stop(Exception):
    """Ends a crafting run. The text (if any) is shown as the reason."""
    pass


# ----------------------------- small helpers --------------------------------
def now():
    return time.time()


def msg(text, hue=0x3B2):
    try:
        API.SysMsg(str(text), hue)
    except:
        pass


def err(text):
    msg(text, 33)
    try:
        API.HeadMsg(str(text), API.Player.Serial, 33)
    except:
        pass


def norm(s):
    """Item name -> lower-case words ("Wizard's Hat" -> "wizards hat",
    "Armoire (red)" -> "armoire")."""
    s = str(s).lower()
    if "(" in s:
        s = s.split("(")[0]
    out = []
    for ch in s:
        if ch == "'":
            continue
        out.append(ch if ch.isalnum() else " ")
    return " ".join("".join(out).split())


def norm_text(s):
    """Gump text -> lower-case words (brackets become spaces)."""
    return norm(str(s).replace("(", " ").replace(")", " "))


def key_of(name):
    return norm(name).replace(" ", "_")


def encode(d):
    return ";".join("%s=%s" % (k, d[k]) for k in sorted(d))


def decode(s, into):
    for part in str(s).split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        if k not in into:
            continue
        try:
            into[k] = float(v) if isinstance(into[k], float) else int(float(v))
        except:
            pass


def hms(sec):
    sec = int(max(0, sec))
    return "%d:%02d:%02d" % (sec // 3600, (sec % 3600) // 60, sec % 60)


def fmt(v):
    return ("%.1f" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def item_ok(serial):
    try:
        return bool(serial) and API.FindItem(int(serial)) is not None
    except:
        return False


def pack_items():
    try:
        return API.ItemsInContainer(API.Backpack, True) or []
    except:
        return []


def g_of(it):
    try:
        return int(it.Graphic)
    except:
        return -1


def name_of(it):
    try:
        return str(it.Name or "").lower()
    except:
        return ""


def amount_of(it):
    try:
        return int(it.Amount) if it.Amount else 1
    except:
        return 1


def count_graphic(container, graphic, hue=1337):
    if not container:
        return 0
    try:
        items = API.FindTypeAll(graphic, container, hue=hue)
    except:
        return 0
    return sum(amount_of(i) for i in (items or []))


def ingots():
    return count_graphic(API.Backpack, INGOT_ID, 0)


def is_tinker_tool(it):
    n = name_of(it)
    return g_of(it) in TINKER_TOOL_GRAPHICS or "tinker" in n or "tool kit" in n


def tinker_tools():
    return [it for it in pack_items() if is_tinker_tool(it)]


def tinker_skill():
    try:
        return float(API.GetSkill("Tinkering").Value)
    except:
        return 0.0


def _root(it):
    """The item on the floor that holds `it` (itself if it's on the floor)."""
    try:
        if getattr(it, "OnGround", True) is not False:
            return it
        r = API.FindItem(int(it.RootContainer)) if it.RootContainer else None
        return r if r is not None else it
    except:
        return it


def in_reach(serial):
    """True when the item is in the backpack or within REACH tiles."""
    it = API.FindItem(int(serial)) if serial else None
    if it is None:
        return False
    try:
        if int(it.RootContainer or 0) == int(API.Player.Serial):
            return True
        return int(_root(it).Distance) <= REACH
    except:
        return False


def walk_to(tr, serial, what):
    """Walks next to a container (blocking, the host keeps running).
    True when it's in reach, False when it isn't loaded or no path was found."""
    if not item_ok(serial):
        return False
    if in_reach(serial):
        return True
    old = tr.st["action"]
    tr.set_status("Running", "Walking to the " + what)
    end, nxt = now() + WALK_TIMEOUT, 0
    try:
        while now() < end:
            it = API.FindItem(int(serial))
            if it is None:
                return False
            if in_reach(serial):
                return True
            if now() >= nxt:
                r = _root(it)
                API.Pathfind(int(r.X), int(r.Y), distance=1)
                nxt = now() + 3.0
            tr.wait(0.2)
        return in_reach(serial)
    finally:
        try:
            if API.Pathfinding():
                API.CancelPathfinding()
        except:
            pass
        tr.set_status("Running", old)


def set_trash_barrel(serial):
    shared["trash"] = int(serial)
    core.pset(TRASH_KEY, int(serial))


def trash_barrel_ok():
    return item_ok(shared["trash"])


def find_trash_barrel():
    try:
        barrels = API.GetItemsOnGround(TRASH_RANGE, TRASH_BARREL_ID)
    except:
        barrels = None
    if not barrels:
        return None
    return min(barrels, key=lambda b: b.Distance)


def gump_ids():
    """Server gump ids open right now (never Ultimate's own windows: a reply
    to one of those gets the client disconnected)."""
    ids = core.server_gump_ids()
    try:
        v = API.HasGump()
        if v and int(v) not in ids and int(v) not in core.own_gumps:
            ids.append(int(v))
    except:
        pass
    return ids


def gump_marks():
    """{gump id: serial of that copy} of the server gumps open now. The server
    gives every gump it sends a new serial, so a gump sent again shows up as a
    change even though its id stays the same (serial 0 = can't be read)."""
    marks = dict((i, 0) for i in gump_ids())
    try:
        for g in API.GetAllGumps() or []:
            gid = core.gump_serial(g)
            if gid not in marks:
                continue
            for obj in (g, getattr(g, "Gump", None)):
                v = getattr(obj, "LocalSerial", None) if obj is not None else None
                if v:
                    marks[gid] = int(v)
                    break
    except:
        pass
    return marks


def new_gumps(before):
    """(ids not open in `before`, ids open then but sent again since)."""
    unseen, resent = [], []
    for i, mark in gump_marks().items():
        if i not in before:
            unseen.append(i)
        elif mark and before[i] and mark != before[i]:
            resent.append(i)
    return unseen, resent


def new_box_gump(before, button):
    """The box gump that opened since `before` (0 if none): the one that has
    `button`, or the only new one when its buttons can't be read."""
    unseen, resent = new_gumps(before)
    for i in unseen + resent:
        if button in (core.gump_buttons(i) or ()):
            return i
    if len(unseen) == 1 and core.gump_buttons(unseen[0]) is None:
        return unseen[0]
    return 0


def gump_text(gid):
    if not gid:
        return ""
    try:
        return str(API.GetGumpContents(gid) or "")
    except:
        return ""


def wait_gump(tr, timeout, gump):
    end = now() + timeout
    while now() < end:
        if API.HasGump(gump):
            return True
        tr.wait(0.1)
    return False


def box_gump(tr, box, button):
    """Uses a resource box and returns the id of the gump it opens, or 0. The id
    is taken from what opens, since the server changes it now and then."""
    before = gump_marks()
    API.UseObject(int(box))
    end = now() + 5
    while now() < end:
        tr.wait(0.1)
        gid = new_box_gump(before, button)
        if gid:
            shared["box_gid"] = gid
            return gid
    gid = shared["box_gid"]                 # it was open already and wasn't sent again
    return gid if API.HasGump(gid) else 0


def set_ingot_box(serial):
    shared["ingot_box"] = int(serial)
    core.pset(INGOT_BOX_KEY, int(serial))


def ingot_box_ok():
    return item_ok(shared["ingot_box"])


def withdraw_ingots(tr, goal):
    """Presses the ingot box's 'withdraw 100' until `goal` ingots are in the
    backpack. Returns the ingots gained, or -1 when the box isn't set / near."""
    box = shared["ingot_box"]
    if not item_ok(box):
        return -1
    if not walk_to(tr, box, "Ingot box"):
        err("Can't reach the Ingot box.")
        return -1
    start, gid = ingots(), 0
    for _ in range(MAX_WITHDRAWS):
        have = ingots()
        if have >= goal:
            break
        if not gid or not API.HasGump(gid):
            gid = box_gump(tr, box, INGOT_BUTTON)
            if not gid:
                err("Ingot box gump did not open.")
                break
            tr.wait(0.5)
        if not core.reply_gump(INGOT_BUTTON, gid):
            err("Ingot box gump has no button %d." % INGOT_BUTTON)
            break
        tr.wait(0.2)
        wait_gump(tr, 5, gid)                   # the box gump comes back after each withdraw
        tr.wait(0.3)
        if ingots() <= have:
            break
    try:
        if gid:
            API.CloseGump(gid)
    except:
        pass
    return ingots() - start


# ----------------------------- crafting gump --------------------------------
class CraftGump(object):
    """A skill's crafting gump: found by a word in its text, its id learned
    and saved. The same id may be used by every craft, so the text decides."""

    def __init__(self, word, key, default_id=0, strict=False):
        self.word = word
        self.key = key
        self.strict = strict                    # only a gump whose text has the word; id not saved
        self.gid = default_id if strict else (core.pget_int(key, 0) or default_id)

    @staticmethod
    def _ours(gid, text):
        """One of Ultimate's windows (or another script's): never the crafting menu."""
        t = text.lower()
        return gid in core.own_gumps or any(w in t for w in OWN_WINDOW_WORDS)

    def _mine(self, gid):
        t = gump_text(gid)
        if self._ours(gid, t):
            return False
        return (not t) or self.word in t.lower()    # unreadable text: trust the id

    def _learn(self, gid):
        if gid != self.gid:
            self.gid = gid
            if not self.strict:
                core.pset(self.key, gid)
            msg("%s gump id: 0x%08X" % (self.word.capitalize(), gid), 66)

    def find(self, before=None):
        """The open crafting gump's id, or 0. A new id is only learned from a
        gump that appeared after the tool was used (`before` = gump_marks() then)."""
        gid = self.gid
        if gid and API.HasGump(gid) and self._mine(gid):
            return gid
        if before is None:
            return 0
        boxes = (RESOURCE_GUMP_ID, shared["box_gid"])
        new, resent = [[i for i in ids if i not in boxes] for ids in new_gumps(before)]
        for i in new + resent:
            t = gump_text(i)
            if t and self.word in t.lower() and not self._ours(i, t):
                self._learn(i)                  # the next press must know this menu again
                return i
        if self.strict:
            return 0
        if len(new) == 1 and not gump_text(new[0]) and new[0] not in core.own_gumps:
            self._learn(new[0])                 # text unreadable: the one that just appeared
            return new[0]
        return 0

    def wait_for(self, tr, timeout, before=None):
        end = now() + timeout
        while now() < end:
            gid = self.find(before)
            if gid:
                return gid
            tr.wait(0.1)
        return 0

    def open(self, tr, tool):
        gid = self.find()
        if gid:
            return gid
        if tool is None:
            return 0
        before = gump_marks()
        API.UseObject(int(tool.Serial))
        gid = self.wait_for(tr, 10, before)
        if not gid and self.strict:
            # shows the ids really open (diagnosis)
            msg("%s menu not found. Open gumps: %s" %
                (self.word.capitalize(),
                 ", ".join("0x%08X" % i for i in gump_ids()) or "none"), 33)
        return gid

    def press(self, tr, button, tool):
        """Presses a button and waits for the gump to come back. Returns its id or 0."""
        gid = self.open(tr, tool)
        if not gid:
            return 0
        tr.wait(0.2)
        before = gump_marks()
        before.pop(gid, None)
        if not core.reply_gump(button, gid):
            msg("%s gump has no button %d: not pressed." % (self.word.capitalize(), button), 33)
            return 0
        tr.wait(0.4)
        return self.wait_for(tr, 6, before)

    def close(self):
        try:
            if self.gid and API.HasGump(self.gid):
                API.CloseGump(self.gid)
        except:
            pass


TINKER = {"g": None}       # the shared tinkering gump (made in load())


# ============================================================================
# TRAINER
# ============================================================================
BASE_DEFAULTS = {"target": 100.0, "min_pct": 20, "max_pct": 95, "restock": 200,
                 "keep_tools": 2, "make_tools": 1, "hiding": 1, "chest": 0, "box_btn": 0}


class Trainer(object):
    NAME = ""                  # module name (= window title)
    SKILL = ""
    GUMP_WORD = ""             # word in the crafting gump's text
    GUMP_DEFAULT = 0
    OLD = ""                   # key prefix of the old standalone trainer (settings are taken over)
    MAT = "material"           # unit in texts: ingots / boards / cloth
    SCAN = True                # read the crafting menu for the item buttons
    USE_PCT = True             # skip items outside Min % .. Max % success
    SPAN = 50.0                # max skill = min + SPAN
    USES_INGOT_BOX = False     # the material comes from the shared ingot box
    BOX_TEXT = "Box"           # own material box (None = no own box)
    TOOL_KINDS = []            # TOOL_RECIPES keys this craft's tools are made from, best first
    TOOL_TEXT = "tools"
    BACK_LABEL = "Box"
    CANDIDATES = []            # (name, min skill, material)
    OTHER_NAMES = ""           # every other menu item, "|"-separated (keeps positions right)
    MADE_AS = {}               # item key -> names the made item may have instead (fixed buttons)
    EXTRA_DEFAULTS = {}
    MENU_W = 330
    HINT = ""

    def __init__(self):
        self.cfg = dict(BASE_DEFAULTS)
        self.cfg.update(self.EXTRA_DEFAULTS)
        self.st = {"running": False, "want": False, "stop": False, "status": "Stopped",
                   "action": "", "box_empty": False, "box_mode": None, "box_gump": 0,
                   "warned_barrel": False, "idle": 0, "tools_broken": False, "pick": None}
        self.session = {}
        self.totals = {"crafts": 0, "ok": 0, "mat": 0, "gained": 0, "refund": 0}
        self.buttons = {}          # key -> (category button, item button)
        self.learn_max = {}        # key -> skill above which the item gave no gains
        self.learn_min = {}        # key -> skill needed before trying again
        self.track = {}            # key -> expected gains since its last gain
        self.actions = []          # clicks that need the loop (target picks, rescan)
        self.w = {"labels": {}, "boxes": {}, "bar": None}
        self._next = {"at": None, "val": None}
        self.items = {}
        for row in self.CANDIDATES:
            it = {"name": row[0], "min": float(row[1]), "cost": int(row[2])}
            if len(row) > 3 and row[3]:          # (category button, item button); None = not set yet
                it["btn"] = row[3]
            self.items[key_of(row[0])] = it
        names = [norm(r[0]) for r in self.CANDIDATES] + \
            [norm(n) for n in self.OTHER_NAMES.replace("\n", "").split("|") if n.strip()]
        self.all_names = sorted(set(names), key=lambda n: -len(n))
        self.gump = self.make_gump()
        self.reset_session()

    def make_gump(self):
        return CraftGump(self.GUMP_WORD, self.k("Gump"), self.GUMP_DEFAULT)

    # ----- persistence -----
    def k(self, suffix):
        return "Craft:%s:%s" % (self.NAME, suffix)

    def _get(self, suffix):
        """New key, or the old standalone trainer's (first run after the move)."""
        v = core.pget(self.k(suffix), "")
        if v == "" and self.OLD:
            v = core.pget("%s:%s" % (self.OLD, suffix), "")
        return v

    def load(self):
        decode(self._get("Config"), self.cfg)
        tot = dict(self.totals)
        old = {"cloth": 0, "boards": 0, "ingots": 0}
        decode(self._get("Totals"), tot)
        decode(self._get("Totals"), old)
        if not core.pget(self.k("Totals"), ""):      # old trainers named the material
            tot["mat"] = max(tot["mat"], old["cloth"], old["boards"], old["ingots"])
        self.totals.update(tot)
        for part in str(self._get("Buttons")).split(";"):
            try:
                key, v = part.split("=", 1)
                c, b = v.split(",", 1)
                if key in self.items:
                    self.buttons[key] = (int(c), int(b))
            except:
                pass
        for part in str(self._get("Learned")).split(";"):
            try:
                kind, key, v = part.split(":", 2)
                self.parse_learned(kind, key, v)
            except:
                pass

    def parse_learned(self, kind, key, v):
        if kind == "max":
            self.learn_max[key] = float(v)
        elif kind == "min":
            self.learn_min[key] = float(v)

    def learned_parts(self):
        return ["max:%s:%.1f" % (key, v) for key, v in self.learn_max.items()] + \
               ["min:%s:%.1f" % (key, v) for key, v in self.learn_min.items()]

    def save_cfg(self):
        core.pset(self.k("Config"), encode(self.cfg))

    def save_totals(self):
        core.pset(self.k("Totals"), encode(self.totals))

    def save_buttons(self):
        core.pset(self.k("Buttons"), ";".join("%s=%d,%d" % (key, c, b) for key, (c, b)
                                               in sorted(self.buttons.items())))

    def save_learned(self):
        core.pset(self.k("Learned"), ";".join(self.learned_parts()))

    def reset_session(self):
        self.session.clear()
        self.session.update({"start": now(), "gains": 0, "gained": 0, "crafts": 0, "ok": 0,
                             "mat": 0, "taken": 0, "refund": 0, "exp": 0.0, "items": {}})

    # ----- status -----
    def set_status(self, status, action=None):
        self.st["status"] = status
        if action is not None:
            self.st["action"] = action
        core.set_status("%s: %s%s" % (self.NAME, status,
                                      (" - " + self.st["action"]) if self.st["action"] else ""))

    def halt(self, text):
        err("%s: %s" % (self.NAME, text))
        raise Stop(text)

    # ----- skill -----
    def skill_value(self):
        try:
            return float(API.GetSkill(self.SKILL).Value)
        except:
            return 0.0

    def skill_cap(self):
        try:
            return float(API.GetSkill(self.SKILL).Cap) or 100.0
        except:
            return 100.0

    def skill_goal(self):
        return min(self.skill_cap(), float(self.cfg["target"]))

    # ----- items in the pack (override per craft) -----
    def is_tool(self, it):
        return False

    def is_material(self, it):
        return g_of(it) == INGOT_ID and getattr(it, "Hue", 0) == 0

    def is_supply(self, it):
        """Never counted as a crafted item."""
        return self.is_tool(it) or is_tinker_tool(it) or self.is_material(it) or \
            g_of(it) == INGOT_ID

    def material_count(self):
        return sum(amount_of(it) for it in pack_items() if self.is_material(it))

    def tools(self):
        return [it for it in pack_items() if self.is_tool(it)]

    def tool(self):
        t = self.tools()
        return t[0] if t else None

    # ----- the cooperative wait -----
    def pump(self):
        if self.st["stop"]:
            raise Stop()
        h = core.service("host")
        if h is not None and "pump" in h:
            if not h["pump"]():                 # master menu closed / script stopping
                self.st["stop"] = True
                raise Stop()
        else:
            try:
                API.ProcessCallbacks()
            except:
                pass
        if API.StopRequested or self.st["stop"]:
            raise Stop()

    def wait(self, seconds):
        end = now() + seconds
        while True:
            self.pump()
            left = end - now()
            if left <= 0:
                return
            API.Pause(min(0.05, left))

    # ----- item choice -----
    def item_range(self, key):
        it = self.items[key]
        lo = max(it["min"], self.learn_min.get(key, -999.0))
        hi = min(it["min"] + self.SPAN, self.learn_max.get(key, 999.0))
        return lo, hi

    @staticmethod
    def gain_chance(p, skill, cap):
        """RunUO/ServUO (AOS) chance of a gain per attempt at success chance p."""
        b = max(0.0, (cap - skill) / cap) / 2.0
        return max(0.01, (b + 0.5 * p * (1 - p)) / 2.0)

    def raw_p(self, key, skill):
        return max(0.0, min(1.0, (skill - self.items[key]["min"]) / self.SPAN))

    def evaluate(self, key, skill, cap):
        """(score, success, material per try), or None if no gain is possible.
        A failure loses half the material."""
        lo, hi = self.item_range(key)
        if skill < lo or skill >= hi:
            return None
        p = self.raw_p(key, skill)
        c = self.items[key]["cost"]
        cost = p * c + (1 - p) * max(1, c // 2)
        return cost / self.gain_chance(p, skill, cap), p, cost

    def usable(self, key):
        if "btn" in self.items[key]:
            return True
        if not self.SCAN:                       # fixed buttons: an item without one is skipped
            return False
        return not self.buttons or key in self.buttons      # before the first scan, trust the wiki

    def best_item(self, skill, cap=None):
        """Cheapest item at this skill: (key, score, success) or None."""
        cap = cap or self.skill_cap()
        lo_p, hi_p = self.cfg["min_pct"] / 100.0, self.cfg["max_pct"] / 100.0
        best, loose = None, None
        for key in self.items:
            if not self.usable(key):
                continue
            r = self.evaluate(key, skill, cap)
            if r is None:
                continue
            score, p = r[0], r[1]
            if loose is None or score < loose[1]:
                loose = (key, score, p)
            if (not self.USE_PCT or lo_p <= p <= hi_p) and (best is None or score < best[1]):
                best = (key, score, p)
        return best or loose

    def choose(self, skill):
        b = self.best_item(skill)
        return b[0] if b else None

    def need_of(self, key):
        return self.items[key]["cost"]

    def plan(self, skill, goal):
        cap = self.skill_cap()
        out = []
        s = round(skill, 1)
        while s < goal:
            b = self.best_item(s, cap)
            if b is None:
                out.append([s, goal, None, 0])
                break
            key, score = b[0], b[1]
            if out and out[-1][2] == key:
                out[-1][1] = round(s + 0.1, 1)
                out[-1][3] += score
            else:
                out.append([s, round(s + 0.1, 1), key, score])
            s = round(s + 0.1, 1)
        return out

    def show_plan(self):
        rows = self.plan(self.skill_value(), self.skill_goal())
        if not rows:
            msg("%s: nothing to do, the target is reached." % self.NAME, 66)
            return
        total = 0
        msg("%s plan (%s are a rough estimate):" % (self.NAME, self.MAT), 66)
        for a, b, key, n in rows:
            if key is None:
                if not self.SCAN:
                    msg("  %5.1f - %5.1f  no item with a button covers this (buttons in "
                        "_%s.py; restart Ultimate after editing it)" % (a, b, self.NAME), 33)
                else:
                    msg("  %5.1f - %5.1f  no usable item gives gains here" % (a, b), 33)
                continue
            total += n
            msg("  %5.1f - %5.1f  %-24s %2d %s  ~%d" %
                (a, b, self.items[key]["name"], self.items[key]["cost"], self.MAT, n), 0x3B2)
        msg("  Total ~%d %s" % (total, self.MAT), 66)

    def next_switch(self, skill, key):
        sig = (round(skill, 1), key, self.skill_goal(), self.cfg["min_pct"], self.cfg["max_pct"],
               len(self.buttons), len(self.learn_max), len(self.learn_min), self.model_sig())
        if self._next["at"] != sig:
            self._next["at"], self._next["val"] = sig, self._next_switch(skill, key)
        return self._next["val"]

    def model_sig(self):
        return None

    def _next_switch(self, skill, key):
        s, goal = round(skill + 0.1, 1), self.skill_goal()
        while s < goal:
            b = self.best_item(s)
            if b is None or b[0] != key:
                return (s, b[0] if b else None)
            s = round(s + 0.1, 1)
        return None

    def pick_text(self, val):
        b = self.best_item(val)
        if not b:
            return "No item gives gains at this skill", ""
        key, score, p = b
        it = self.items[key]
        nx = self.next_switch(val, key)
        nxt = ("Next: %s at %.1f" % (self.items[nx[1]]["name"] if nx[1] else "nothing", nx[0])) \
            if nx else "No change before the target"
        return ("%s - %d %s, %d%% success, ~%.0f / 0.1" %
                (it["name"], it["cost"], self.MAT, int(p * 100), score)), nxt

    # ----- the crafting menu -----
    def button_of(self, key):
        it = self.items[key]
        return it["btn"] if "btn" in it else self.buttons[key]

    def press(self, button):
        return self.gump.press(self, button, self.tool())

    def names_in(self, text):
        """Known item names in the order they appear in the gump text (longest match wins)."""
        t = " " + norm_text(text) + " "
        hits = []
        for n in self.all_names:
            pat = " " + n + " "
            i = t.find(pat)
            while i >= 0:
                hits.append((i, -len(n), n))
                i = t.find(pat, i + 1)
        hits.sort()
        out, end = [], -1
        for start, neg, n in hits:
            if start < end - 1:             # inside a longer name ('mace' in 'war mace')
                continue
            out.append(n)
            end = start + len(n) + 2
        return out

    def _teach_prompt(self, cat):
        if cat == 0:
            text = "Click the FIRST (top) category of the crafting menu"
        else:
            text = "Got category %d. Click the next one, or close the menu when done" % cat
        self.set_status("Running", "Learning menu: category %d" % (cat + 1))
        core.head(text, core.HUE_INFO)
        msg("%s: %s." % (self.NAME, text), 66)

    def scan_menu(self):
        """Guided: the trainer opens the crafting menu and YOU click its
        categories, top to bottom; each page is read as it comes back. The
        script sends no button presses while learning (a wrong button gets the
        client disconnected). Close the menu after the last category."""
        if self.tool() is None:
            self.halt("No %s in your backpack." % self.TOOL_TEXT)
        self.set_status("Running", "Opening the crafting menu")
        gid = self.gump.open(self, self.tool())
        if not gid:
            self.halt("The crafting menu did not open.")
        found, cat = {}, 0
        last = gump_text(gid)
        self._teach_prompt(cat)
        idle_end, gone_since, resent = now() + TEACH_IDLE, None, False
        while True:
            self.pump()
            API.Pause(0.03)
            if not API.HasGump(gid):
                gone_since = gone_since or now()
                resent = True                   # a click closes it until the server sends it back
                if now() - gone_since > TEACH_CLOSED:
                    break                       # you closed the menu: done
                continue
            gone_since = None
            text = gump_text(gid)
            if not resent and text == last:
                if now() > idle_end:
                    err("%s: no category clicked for %d s - stopped learning."
                        % (self.NAME, TEACH_IDLE))
                    break
                continue
            self.wait(0.2)                      # let the whole page arrive
            text = gump_text(gid)
            resent, last = False, text
            names = self.names_in(text)
            for idx, n in enumerate(names):
                key = n.replace(" ", "_")
                if key in self.items and key not in found:
                    found[key] = (1 + BTN_SPACING * cat, 2 + BTN_SPACING * idx)
            msg("  Category %d: %s" % (cat + 1, ", ".join(names[:4]) + (" ..." if len(names) > 4
                                                                         else "") or "-"), 0x3B2)
            cat += 1
            if cat >= MAX_CATEGORIES:
                break
            idle_end = now() + TEACH_IDLE
            self._teach_prompt(cat)
        self.gump.close()
        if not found:
            self.halt("No items recognised: click the categories while the trainer asks "
                      "(Rescan to try again).")
        self.buttons.clear()
        self.buttons.update(found)
        self.save_buttons()
        missing = [self.items[key]["name"] for key in self.items if key not in found]
        msg("%s: crafting menu read, %d items usable." % (self.NAME, len(found)), 66)
        if missing:
            msg("Not in the menu (skipped): " + ", ".join(sorted(missing)), 0x3B2)

    def rescan(self):
        self.learn_max.clear()
        self.learn_min.clear()
        self.track.clear()
        self.save_learned()
        self.scan_menu()

    # ----- crafting -----
    def snapshot(self):
        snap = {}
        for it in pack_items():
            try:
                if self.is_material(it) or g_of(it) == INGOT_ID:
                    continue
                snap[int(it.Serial)] = amount_of(it)
            except:
                pass
        return snap

    def new_items(self, before):
        out = []
        for serial, amt in self.snapshot().items():
            if serial not in before or amt > before[serial]:
                it = API.FindItem(serial)
                if it is not None and not self.is_supply(it):
                    out.append(it)
        return out

    def check_name(self, key, made):
        """If the crafted item isn't the one asked for, shift that category's buttons to fit."""
        want = norm(self.items[key]["name"])
        for it in made:
            got = norm(it.Name or "")
            if not got or want in got:
                return
            got_key = None
            for n in self.all_names:
                if n in got:
                    got_key = n.replace(" ", "_")
                    break
            cat, btn = self.buttons[key]
            if got_key in self.buttons and self.buttons[got_key][0] == cat:
                shift = btn - self.buttons[got_key][1]
                for kk, (c, b) in list(self.buttons.items()):
                    if c == cat:
                        self.buttons[kk] = (c, b + shift)
                self.save_buttons()
                msg("Got %s instead of %s: buttons of that menu shifted." %
                    (it.Name, self.items[key]["name"]), 33)
            else:
                self.buttons.pop(key, None)
                self.save_buttons()
                err("Got '%s' instead of %s: %s is skipped (Rescan to retry)." %
                    (it.Name, self.items[key]["name"], self.items[key]["name"]))
            return

    def craft_text_check(self, key, text):
        """Extra checks on a failed craft (e.g. Blacksmithy: anvil and forge)."""
        pass

    def after_craft(self, key, before_skill, made):
        pass

    def verify_made(self, key, made):
        """Fixed buttons: an item that comes out as something else stops the run
        and names what it made, so its button can be fixed in the module file."""
        words = norm(self.items[key]["name"]).split()
        want = set([words[0], words[-1]])       # "gargish ... kilt", "quarter ... staff"
        also = [norm(a) for a in self.MADE_AS.get(key, ())]
        for it in made:
            got = norm(it.Name or "")
            if any(a in got for a in also):     # the name the item really gets
                continue
            if got and not all(w in got for w in want):
                self.halt("%s button %s made '%s'. Fix its button in _%s.py."
                          % (self.items[key]["name"], self.items[key].get("btn"), it.Name,
                             self.NAME))

    def craft(self, key):
        """Makes one item. Returns the new items (empty on failure)."""
        cat, btn = self.button_of(key)
        snap = self.snapshot()
        before_mat = self.material_count()
        before_skill = self.skill_value()
        API.ClearJournal()

        if not self.press(cat):
            err("%s category did not open." % self.NAME)
            self._idle("the category did not open")
            return []
        self.wait(0.3)
        gid = self.press(btn)
        self.wait(0.3)
        made = self.new_items(snap)
        end = now() + 0.6
        while not made and now() < end:
            self.wait(0.1)
            made = self.new_items(snap)

        used = max(0, before_mat - self.material_count())
        text = gump_text(gid).lower() if gid else ""
        if not made and used == 0:
            self.craft_text_check(key, text)
            if "required skill" in text or API.InJournal("required skill"):
                self.learn_min[key] = self.skill_value() + 1.0
                self.save_learned()
                msg("%s needs more skill: skipped until %.1f." %
                    (self.items[key]["name"], self.learn_min[key]), 33)
                return []
            self._idle("%s: nothing made and no %s used. Gump: %s"
                       % (self.items[key]["name"], self.MAT, text[:160]))
            return []
        self.st["idle"] = 0

        gained = int(round((self.skill_value() - before_skill) * 10))
        p = self.raw_p(key, before_skill)
        expect = self.gain_chance(p, before_skill, self.skill_cap())
        s = self.session
        s["exp"] += expect
        s["crafts"] += 1
        self.totals["crafts"] += 1
        s["mat"] += used
        self.totals["mat"] += used
        self.after_craft(key, before_skill, made)
        if not self.SCAN:
            self.verify_made(key, made)
        if made:
            s["ok"] += 1
            self.totals["ok"] += 1
            name = self.items[key]["name"]
            s["items"][name] = s["items"].get(name, 0) + len(made)
            if self.SCAN:
                self.check_name(key, made)
        if gained > 0:
            s["gains"] += 1
            s["gained"] += gained
            self.totals["gained"] += gained
            self.track[key] = 0.0
        elif self.SCAN:
            self.learn_no_gain(key, expect)
        self.save_totals()
        return made

    def _idle(self, why):
        """Nothing happened (lag, gump closed): not counted; 5 in a row stop."""
        self.st["idle"] += 1
        if self.st["idle"] >= 5:
            self.st["idle"] = 0
            self.halt(why)

    def learn_no_gain(self, key, expect):
        """Drops an item above this skill when it gave far fewer gains than expected."""
        calib = (self.session["gains"] + 2.0) / (self.session["exp"] + 2.0)
        self.track[key] = self.track.get(key, 0.0) + expect * min(1.0, calib)
        if self.track[key] >= 6.0:
            self.learn_max[key] = self.skill_value()
            self.track[key] = 0.0
            self.save_learned()
            msg("%s stopped giving gains: not used above %.1f." %
                (self.items[key]["name"], self.learn_max[key]), 33)

    # ----- disposing of what was made -----
    def dispose(self, key, items):
        self.keep_trash(items)

    # Made items to trash are kept in the backpack and trashed in batches: when
    # the pack holds PACK_LIMIT items, when it is nearly overweight, and at the
    # end of a run (stop, done or error). One walk to the barrel per batch.
    def keep_trash(self, items):
        pend = self.st.setdefault("pending", {})
        for it in items:
            try:
                pend[int(it.Serial)] = 1
            except:
                pass
        if self.near_overweight() or len(pack_items()) >= PACK_LIMIT:
            self.flush_trash()

    def flush_trash(self):
        pend = self.st.get("pending", {})
        self.st["pending"] = {}
        items = [API.FindItem(int(s)) for s in pend if item_ok(s)]
        items = [it for it in items if it is not None]
        if items:
            self.trash(items)

    def trash(self, items):
        items = [it for it in items if item_ok(it.Serial)]
        if not items:
            return
        barrel = None
        if trash_barrel_ok():                   # the one picked in the window
            if walk_to(self, shared["trash"], "trash barrel"):
                barrel = API.FindItem(int(shared["trash"]))
            elif not self.st["warned_barrel"]:
                self.st["warned_barrel"] = True
                err("Can't reach the Trash barrel: crafted items stay in the backpack.")
        else:
            barrel = find_trash_barrel()
        if not barrel:
            p = API.Player
            if p.Weight > p.WeightMax - WEIGHT_MARGIN:
                self.halt("Nearly overweight and no trash barrel to use (set one, or stand "
                          "within %d tiles of one)." % TRASH_RANGE)
            if not self.st["warned_barrel"]:
                self.st["warned_barrel"] = True
                err("No trash barrel within %d tiles: crafted items stay in the backpack."
                    % TRASH_RANGE)
            return
        self.set_status("Running", "Trashing")
        for it in items:
            if item_ok(it.Serial):
                API.MoveItem(int(it.Serial), int(barrel.Serial))
                self.wait(1.1)

    # ----- salvage bag (UOAlive: context menu "Salvage All") -----
    # Crafted items are dropped in the bag (cfg "salvage_bag", in the backpack)
    # and salvaged together once "salvage_at" are in it, when nearly
    # overweight, or before a restock. A craft opts in from its dispose().
    SALVAGE_TEXT = "Salvage All"
    SALVAGE_ENTRY = 2                    # the recorded entry index, used if the text isn't found
    SALVAGE_BAG_DEFAULT = 0x41213076

    def salvage_bag(self):
        """The salvage bag's serial when it's set and in the backpack, else 0."""
        b = int(self.cfg.get("salvage_bag", 0) or 0)
        return b if (item_ok(b) and in_reach(b)) else 0

    def near_overweight(self):
        try:
            p = API.Player
            return p.Weight > p.WeightMax - WEIGHT_MARGIN
        except:
            return False

    def bag_add(self, key, items):
        """Drops crafted items in the salvage bag. False when there's no bag."""
        bag = self.salvage_bag()
        if not bag:
            return False
        pend = self.st.setdefault("bag_items", {})
        self.set_status("Running", "Into the salvage bag")
        for it in items:
            s = int(it.Serial)
            if item_ok(s):
                API.MoveItem(s, bag)
                self.wait(1.1)
                pend[s] = key
        if len(pend) >= max(1, int(self.cfg.get("salvage_at", 10))) or self.near_overweight():
            self.flush_salvage()
        return True

    def before_salvage(self):
        """Hook: e.g. Blacksmithy walks to the smithy first."""
        pass

    def flush_salvage(self):
        """Salvage All on the bag. Returns the material it gave back."""
        pend = dict((s, k) for s, k in self.st.get("bag_items", {}).items() if item_ok(s))
        bag = self.salvage_bag()
        if not pend or not bag:
            self.st["bag_items"] = {}
            return 0
        self.before_salvage()
        self.set_status("Running", "Salvaging")
        have = self.material_count()
        API.ClearJournal()
        ok = False
        try:
            ok = API.ContextMenu(bag, self.SALVAGE_TEXT, 3)
        except:
            ok = False
        if not ok:
            API.ContextMenu(bag, self.SALVAGE_ENTRY)
        end = now() + 5.0
        while now() < end and any(item_ok(s) for s in pend):
            self.wait(0.2)
        self.wait(0.6)
        got = max(0, self.material_count() - have)
        self.st["bag_items"] = {}
        self.session["refund"] += got
        self.session["mat"] -= got
        self.totals["refund"] += got
        self.totals["mat"] -= got
        left = [(s, k) for s, k in pend.items() if item_ok(s)]
        if left:
            self.salvage_left(left, got)
        return got

    def salvage_left(self, left, got):
        """Items the bag didn't salvage: (serial, item key). Trashed by default."""
        items = [API.FindItem(s) for s, k in left]
        self.trash([it for it in items if it is not None])

    def walk_to_spot(self, x, y, what):
        """Walks within REACH tiles of a spot. True when there."""
        def dist():
            p = API.Player
            return max(abs(int(p.X) - int(x)), abs(int(p.Y) - int(y)))
        if dist() <= REACH:
            return True
        old = self.st["action"]
        self.set_status("Running", "Walking to the " + what)
        end, nxt = now() + WALK_TIMEOUT, 0
        try:
            while now() < end:
                if dist() <= REACH:
                    return True
                if now() >= nxt:
                    API.Pathfind(int(x), int(y), distance=1)
                    nxt = now() + 3.0
                self.wait(0.2)
            return dist() <= REACH
        finally:
            try:
                if API.Pathfinding():
                    API.CancelPathfinding()
            except:
                pass
            self.set_status("Running", old)

    def ask_salvage_bag(self):
        s = self.ask("salvage bag (in your backpack)")
        if s:
            self.cfg["salvage_bag"] = int(s)
            self.save_cfg()
            msg("Salvage bag set.", 66)
            core.request_redraw()

    def clear_salvage_bag(self):
        self.cfg["salvage_bag"] = 0
        self.save_cfg()
        core.request_redraw()

    def salvage_pick_row(self, ui):
        b = int(self.cfg.get("salvage_bag", 0) or 0)
        on = item_ok(b)
        ui.pick_row("Salvage bag: %s" % (("set" if in_reach(b) else "not in pack") if on
                                         else "none"), on,
                    self.later(self.ask_salvage_bag), self.clear_salvage_bag)

    # ----- material -----
    def before_restock(self, need):
        pass

    def after_take(self, goal):
        pass

    def is_box_source(self, it):
        """What is taken from a plain-container box (material, then e.g. bolts)."""
        return self.is_material(it)

    def check_material(self, need):
        if self.material_count() >= need:
            return
        self.before_restock(need)
        if self.material_count() >= need:
            return
        self.set_status("Running", "Restocking %s" % self.MAT)
        goal = max(int(self.cfg["restock"]), need)
        if self.USES_INGOT_BOX:
            got = withdraw_ingots(self, goal)
            if got < 0:
                self.halt("Not enough ingots and the Ingot box isn't set or can't be reached.")
        else:
            got = self.take_from_box(goal)
        if got > 0:
            self.session["taken"] += got
            self.st["box_empty"] = False
        else:
            self.st["box_empty"] = True
        if self.material_count() < need:
            self.halt("Not enough %s (need %d)." % (self.MAT, need))

    def _box_mode(self):
        """'gump' if using the box opens a gump, else 'container'."""
        if self.st["box_mode"]:
            return self.st["box_mode"]
        box = int(self.cfg["chest"])
        if not walk_to(self, box, self.BOX_TEXT):
            self.halt("Can't reach the %s." % self.BOX_TEXT)
        before = gump_marks()
        API.UseObject(box)
        end = now() + 2.5
        mode, gid = "container", 0
        while now() < end:
            self.wait(0.1)
            if API.HasGump(RESOURCE_GUMP_ID):
                mode, gid = "gump", RESOURCE_GUMP_ID
                break
            new = [i for i in new_gumps(before)[0] if i != box]
            g = new_box_gump(before, int(self.cfg["box_btn"])) or (new[0] if new else 0)
            if g:
                mode, gid = "gump", g
                break
        self.st["box_mode"], self.st["box_gump"] = mode, gid
        self.wait(0.3)
        return mode

    def take_from_box(self, goal):
        """Restocks from the craft's own box. Returns material gained."""
        if not item_ok(self.cfg["chest"]):
            self.halt("Not enough %s and no %s set. Use 'Set' on %s." %
                      (self.MAT, self.BOX_TEXT.lower(), self.BOX_TEXT))
        if not walk_to(self, self.cfg["chest"], self.BOX_TEXT):
            self.halt("Can't reach the %s." % self.BOX_TEXT)
        start = self.material_count()
        if self._box_mode() == "container":
            try:
                stacks = API.ItemsInContainer(int(self.cfg["chest"]), True) or []
            except:
                stacks = []
            srcs = [i for i in stacks if self.is_material(i)] + \
                   [i for i in stacks if self.is_box_source(i) and not self.is_material(i)]
            for it in srcs:
                have = self.material_count()
                if have >= goal:
                    break
                amt = min(amount_of(it), goal - have) if self.is_material(it) else 1
                API.MoveItem(int(it.Serial), int(API.Backpack), amt)
                self.wait(1.1)
                self.after_take(goal)
            return self.material_count() - start
        btn = int(self.cfg["box_btn"])
        gid = self.st["box_gump"] or RESOURCE_GUMP_ID
        if not btn:
            self.halt("Your box opens a gump: type its withdraw-%s button in 'Box btn'. Gump: %s"
                      % (self.MAT, gump_text(gid)[:160]))
        for _ in range(MAX_WITHDRAWS):
            have = self.material_count()
            if have >= goal:
                break
            if not API.HasGump(gid):
                API.UseObject(int(self.cfg["chest"]))
                if not wait_gump(self, 5, gid):
                    err("Box gump did not open.")
                    break
                self.wait(0.5)
            if not core.reply_gump(btn, gid):
                self.halt("The %s gump has no button %d: fix 'Box btn'." % (self.BOX_TEXT, btn))
            self.wait(0.2)
            wait_gump(self, 5, gid)
            self.wait(0.3)
            self.after_take(goal)
            if self.material_count() <= have:
                break
        try:
            API.CloseGump(gid)
        except:
            pass
        return self.material_count() - start

    # ----- tools, made with Tinkering -----
    def can_make(self, kind):
        return tinker_skill() >= TOOL_RECIPES[kind][2] + TOOL_MARGIN

    def makeable_kind(self):
        for kind in self.TOOL_KINDS:
            if self.can_make(kind):
                return kind
        return None

    def craft_tool(self, kind):
        """Makes one tool with Tinkering. Returns True if one was made."""
        name, btn, mn, ing = TOOL_RECIPES[kind]
        # the last tinker's tool would be used up making other tools: keep one more
        if kind != "tinker" and len(tinker_tools()) == 1 and self.can_make("tinker"):
            self.craft_tool("tinker")
        tk = tinker_tools()
        if not tk:
            err("%s: no tinker's tools to make a %s." % (self.NAME, name))
            return False
        if ingots() < ing:
            withdraw_ingots(self, max(ing, 20))
            if ingots() < ing:
                err("%s: no iron ingots to make a %s (set the Ingot box)." % (self.NAME, name))
                return False
        self.set_status("Running", "Making a %s" % name)
        if self.gump is not TINKER["g"]:
            self.gump.close()           # the same gump id may be shared by every craft
        counter = tinker_tools if kind == "tinker" else self.tools
        before = len(counter())
        snap = self.snapshot()
        tg = TINKER["g"]
        if not tg.press(self, TOOL_CATEGORY, tk[0]):
            err("%s: tinkering menu did not open." % self.NAME)
            return False
        self.wait(0.3)
        tg.press(self, btn, tinker_tools()[0] if tinker_tools() else tk[0])
        end = now() + 1.5
        while len(counter()) <= before and now() < end:
            self.wait(0.1)
        if self.gump is not TINKER["g"]:
            tg.close()
        made = len(counter()) > before
        if made:
            msg("%s: made a %s." % (self.NAME, name), 66)
        else:
            wrong = self.new_items(snap)
            if wrong:
                err("%s: Tinkering button %d made '%s', not a %s." %
                    (self.NAME, btn, wrong[0].Name, name))
        return made

    def check_tools(self):
        keep = max(1, int(self.cfg["keep_tools"]))
        start = len(self.tools())
        if start >= keep:
            return
        if self.cfg["make_tools"] and not self.st["tools_broken"]:
            tries = 0
            while len(self.tools()) < keep and tries < TOOL_TRIES:
                kind = self.makeable_kind()
                if kind is None:
                    break
                tries += 1
                ok = self.craft_tool(kind)
                if tries >= 3 and len(self.tools()) <= start:
                    self.st["tools_broken"] = True
                    err("%s: tools made don't show up - stopped making them." % self.NAME)
                    break
                if not ok and not tinker_tools():
                    break
        if not self.tools():
            why = ""
            if self.cfg["make_tools"] and self.TOOL_KINDS:
                rec = TOOL_RECIPES[self.TOOL_KINDS[0]]
                why = " (making one needs Tinkering %.0f, tinker's tools and ingots)" % \
                    (rec[2] + TOOL_MARGIN)
            self.halt("No %s left%s." % (self.TOOL_TEXT, why))

    # ----- the run -----
    def toggle(self):
        if self.st["running"]:
            self.st["stop"] = True
        else:
            self.st["want"] = True
        core.request_redraw()

    def stop(self):
        self.st["want"] = False
        if self.st["running"]:
            self.st["stop"] = True

    def later(self, fn):
        """A click callback that needs the loop (target cursor, gump presses)."""
        def cb():
            if self.st["running"]:
                self.actions.append(fn)
            else:
                core.run_now(self._guarded, fn)
        return cb

    def _guarded(self, fn):
        self.st["stop"] = False
        try:
            fn()
        except Stop as e:
            if e.args:
                self.set_status("Stopped", str(e))
        core.request_redraw()

    def run_actions(self):
        while self.actions:
            self.actions.pop(0)()

    def step(self):
        """Host step: starts the run when Start was clicked (blocks until it ends)."""
        if not self.st["want"]:
            return
        self.st["want"] = False
        self.run()

    def run(self):
        self.st.update({"running": True, "stop": False, "idle": 0, "tools_broken": False,
                        "box_mode": None, "box_gump": 0, "warned_barrel": False})
        self.set_status("Running", "")
        h = core.service("host")
        if h is not None:
            for n in h["names"]():          # a crafter runs alone
                if n != self.NAME and h["is_on"](n):
                    h["set_module"](n, False)
        core.request_redraw()
        try:
            self.pump()
            self.go_home()
            self.on_run()
            if self.cfg["hiding"]:
                API.UseSkill("Hiding")
                self.wait(1)
            self.loop()
        except Stop as e:
            self.set_status("Stopped", str(e) if e.args else "")
        except Exception as e:
            err("%s error: %s" % (self.NAME, e))
            self.set_status("Error", str(e))
        finally:
            self.st["running"] = False
            self.st["stop"] = False
            self.actions[:] = []
            if core.has_target():
                core.cancel_target()
            try:
                self.flush_trash()              # items kept for the trash at the end
            except Exception:
                pass
            self.save_totals()
            core.request_redraw()

    def on_run(self):
        """A run starts (before Hiding)."""
        pass

    def home_box(self):
        """(serial, name) of the main material container: crafting is done next to it."""
        if self.USES_INGOT_BOX or not self.BOX_TEXT:
            return shared["ingot_box"], "Ingot box"
        return self.cfg["chest"], self.BOX_TEXT

    def go_home(self):
        """Walks back next to the main material container (at the start, and
        after a trip to the trash barrel or another box)."""
        serial, what = self.home_box()
        if not item_ok(serial) or in_reach(serial):
            return
        if not walk_to(self, serial, what):
            self.halt("Can't reach the %s." % what)

    def loop(self):
        while True:
            self.pump()
            self.run_actions()
            if self.SCAN and not self.buttons:
                self.scan_menu()
                self.show_plan()
            val, goal = self.skill_value(), self.skill_goal()
            if val >= goal:
                msg("%s reached %.1f. Done." % (self.NAME, goal), 66)
                self.set_status("Done", "reached %.1f" % goal)
                return
            key = self.choose(val)
            if key is None:
                if not self.SCAN:
                    self.halt("No item with a button covers %.1f: fill in the buttons in "
                              "_%s.py (CANDIDATES)." % (val, self.NAME))
                self.halt("No usable item gives gains at %.1f." % val)
            self.st["pick"] = key
            self.check_tools()
            self.check_material(self.need_of(key))
            self.go_home()
            self.set_status("Running", "Making " + self.items[key]["name"])
            made = self.craft(key)
            self.dispose(key, made)
            self.wait(0.3)

    # ----- setup (target cursor) -----
    def ask(self, what):
        core.head("Target your " + what, core.HUE_INFO)
        return API.RequestTarget(15) or 0

    def ask_chest(self):
        s = self.ask(self.BOX_TEXT.lower())
        if s:
            self.cfg["chest"] = int(s)
            self.st["box_mode"] = None
            self.save_cfg()
            msg("%s set." % self.BOX_TEXT, 66)

    def ask_ingot_box(self):
        s = self.ask("ingot box (resource box)")
        if s:
            set_ingot_box(s)
            msg("Ingot box set (shared by every crafter).", 66)

    def ask_trash(self):
        s = self.ask("trash barrel")
        if s:
            set_trash_barrel(s)
            self.st["warned_barrel"] = False
            msg("Trash barrel set (shared by every crafter).", 66)

    def clear_trash(self):
        set_trash_barrel(0)
        msg("Trash barrel cleared: the nearest one within %d tiles is used." % TRASH_RANGE, 66)
        core.request_redraw()

    def clear_chest(self):
        self.cfg["chest"] = 0
        self.save_cfg()
        core.request_redraw()

    # ----- the window -----
    def fields(self):
        """Typed settings: (cfg key, label, 'f' float / 'i' int)."""
        f = [("target", "Target skill", "f"), ("restock", "Restock to", "i")]
        if self.USE_PCT:
            f += [("min_pct", "Min success %", "i"), ("max_pct", "Max success %", "i")]
        f.append(("keep_tools", "Keep tools", "i"))
        if self.BOX_TEXT and not self.USES_INGOT_BOX:
            f.append(("box_btn", "Box btn", "i"))
        return f

    def toggles(self):
        return [("Hide", self.cfg["hiding"], self._flip("hiding")),
                ("Make tools", self.cfg["make_tools"], self._flip("make_tools"))]

    def _flip(self, key):
        def cb():
            self.cfg[key] = 0 if self.cfg[key] else 1
            self.save_cfg()
            self.on_flip(key)
            core.request_redraw()
        return cb

    def on_flip(self, key):
        pass

    def pick_rows(self, ui):
        if self.BOX_TEXT and not self.USES_INGOT_BOX:
            on = item_ok(self.cfg["chest"])
            ui.pick_row("%s: %s" % (self.BOX_TEXT, "set" if on else "none"), on,
                        self.later(self.ask_chest), self.clear_chest)
        on = ingot_box_ok()
        ui.pick_row("Ingot box (all crafts): %s" % ("set" if on else "none"), on,
                    self.later(self.ask_ingot_box), None)
        on = trash_barrel_ok()
        ui.pick_row("Trash barrel (all crafts): %s" % ("set" if on else "nearest"), on,
                    self.later(self.ask_trash), self.clear_trash)

    def hints(self):
        out = []
        if self.HINT:
            out.append(self.HINT)
        if self.TOOL_KINDS:
            names = " / ".join(TOOL_RECIPES[k][0] for k in self.TOOL_KINDS)
            out.append("Tools: %s from Tinkering %.0f+ (you %.1f)" %
                       (names, TOOL_RECIPES[self.TOOL_KINDS[0]][2] + TOOL_MARGIN, tinker_skill()))
        return out

    def stat_cells(self):
        return [("time", "Time"), ("rate", "Rate / h"), ("eta", "ETA"),
                ("gains", "Gains"), ("crafts", "Crafts"), ("fail", "Fail"),
                ("used", "Used"), ("per", "Per 1.0"), ("need", "Need"),
                ("pack", "Pack"), ("taken", "Taken"), ("back", self.BACK_LABEL)]

    def back_value(self):
        return "EMPTY" if self.st["box_empty"] else (self.st["box_mode"] or "-")

    def menu_signature(self):
        return (self.st["running"], tuple(sorted(self.cfg.items())), shared["ingot_box"],
                item_ok(self.cfg["chest"]), ingot_box_ok(), shared["trash"], trash_barrel_ok())

    def buttons_row(self):
        run = self.st["running"]
        out = [("Stop" if run else "Start", self.toggle, (139, 46, 46) if run else (46, 139, 87)),
               ("Plan", self.show_plan)]
        if self.SCAN:
            out.append(("Rescan", self.later(self.rescan)))
        out.append(("Reset", self.reset_stats))
        return out

    def reset_stats(self):
        self.reset_session()
        msg("%s: session stats reset." % self.NAME, 66)

    def build_menu(self, ui):
        L = self.w["labels"]
        L.clear()
        self.w["boxes"].clear()
        P = ui.PAD
        inner = self.MENU_W - 2 * P
        L["status"] = ui.label(" ", P, ui.y, 12, C_GOOD, inner)
        ui.y += 17
        L["skill"] = ui.label(" ", P, ui.y, 13, ui.C_TEXT, inner)
        L["gained"] = ui.label(" ", P, ui.y, 13, ui.C_HEAD, inner, "right")
        ui.y += 19
        self.w["bar"] = ui.progress(P, ui.y, inner, 5, 0, 100, C_BAR_BG, C_BAR_FG)
        ui.y += 9
        L["pick"] = ui.label(" ", P, ui.y, 12, ui.C_HEAD, inner)
        ui.y += 17
        L["next"] = ui.label(" ", P, ui.y, 11, ui.C_DIM, inner)
        ui.y += 17
        cells = self.stat_cells()
        for (key, _), lbl in zip(cells, ui.cells([(name, "-") for _, name in cells], cols=3)):
            L[key] = lbl
        L["made"] = ui.label(" ", P, ui.y, 11, ui.C_DIM, inner)
        ui.y += 16
        L["life"] = ui.label(" ", P, ui.y, 11, ui.C_DIM, inner)
        ui.y += 19
        row = self.buttons_row()
        ui.grid(row, cols=len(row))
        ui.y += 2

        # settings: typed boxes, applied together
        ui.label("Settings", P, ui.y + 3, 12, ui.C_HEAD)
        ui.button("Apply", self.MENU_W - P - 70, ui.y, 70, 22, self.apply, (46, 139, 87))
        ui.y += 25
        fields = self.fields()
        half = (inner - ui.GAP) / 2.0
        bxw = 52
        for n, (key, text, kind) in enumerate(fields):
            x = P + (n % 2) * (half + ui.GAP)
            ui.box(x, ui.y, half - bxw - 2, 22, ui.C_ROW)
            ui.quiet(ui.label(text, x + 4, ui.y + 3, 12, ui.C_DIM, half - bxw - 8))
            ui.box(x + half - bxw, ui.y, bxw, 22, C_INPUT)
            val = fmt(self.cfg[key])
            tb = ui._add(ui._make("text box", lambda val=val: ui.G.CreateGumpTextBox(
                val, ui.S(bxw - 4), ui.S(22), False, ui.S(12))), x + half - bxw + 3, ui.y + 1)
            if kind == "i":
                try:
                    tb.NumbersOnly = True
                except:
                    pass
            self.w["boxes"][key] = (tb, kind)
            if n % 2 == 1 or n == len(fields) - 1:
                ui.y += 25
        tg = self.toggles()
        if tg:
            ui.toggles(tg, cols=min(3, len(tg)))
        self.pick_rows(ui)
        for h in self.hints():
            ui.label(h, P, ui.y, 10, ui.C_DIM, inner)
            ui.y += 14
        self.refresh_menu()

    def apply(self):
        new = dict(self.cfg)
        try:
            for key, (tb, kind) in self.w["boxes"].items():
                txt = str(tb.Text).strip()
                new[key] = float(txt) if kind == "f" else int(float(txt))
        except:
            err("Settings must be numbers.")
            return
        bad = self.validate(new)
        if bad:
            err(bad)
            return
        self.cfg.update(new)
        self.save_cfg()
        self.st["box_empty"] = False
        msg("%s settings saved." % self.NAME, 66)
        core.request_redraw()

    def validate(self, new):
        if not (0 < new["target"] <= 120):
            return "Target skill must be between 0 and 120."
        if self.USE_PCT and not (0 <= new["min_pct"] < new["max_pct"] <= 100):
            return "Success %: min must be below max, both 0 - 100."
        new["restock"] = max(10, min(2000, new["restock"]))
        new["keep_tools"] = max(1, min(10, new["keep_tools"]))
        new["box_btn"] = max(0, new["box_btn"])
        return None

    def _set(self, key, text):
        c = self.w["labels"].get(key)
        if c is not None:
            try:
                c.SetText(str(text))
            except:
                pass

    def refresh_menu(self):
        s = self.session
        st = self.st
        self._set("status", "%s%s" % (st["status"], (" - " + st["action"]) if st["action"] else ""))
        val, goal = self.skill_value(), self.skill_goal()
        self._set("skill", "%s %.1f / %.1f" % (self.SKILL, val, goal))
        self._set("gained", "%+.1f" % (s["gained"] / 10.0))
        try:
            self.w["bar"].SetProgress(val, goal if goal > 0 else 100)
        except:
            pass
        pick, nxt = self.pick_text(val)
        self._set("pick", pick)
        self._set("next", nxt)
        elapsed = now() - s["start"]
        gained = s["gained"] / 10.0
        rate = gained / (elapsed / 3600.0) if elapsed > 60 else 0.0
        left = max(0.0, goal - val)
        self._set("time", hms(elapsed))
        self._set("rate", "%.2f" % rate)
        self._set("eta", hms(left / rate * 3600) if rate > 0 else "-")
        self._set("gains", "%d" % s["gains"])
        crafts, ok = s["crafts"], s["ok"]
        self._set("crafts", "%d" % crafts)
        self._set("fail", "%d (%.0f%%)" % (crafts - ok, (100.0 * (crafts - ok) / crafts)
                                          if crafts else 0.0))
        used = max(0, s["mat"])
        per = (used / gained) if gained > 0 else 0.0
        self._set("used", "%d" % used)
        self._set("per", ("%.0f" % per) if per else "-")
        self._set("need", ("%.0f" % (per * left)) if per else "-")
        self._set("pack", "%d" % self.material_count())
        self._set("taken", "%d" % s["taken"])
        self._set("back", self.back_value())
        made = ", ".join("%s %d" % (n, c) for n, c in sorted(s["items"].items()))
        self._set("made", ("Made: " + made) if made else "Made: -")
        t = self.totals
        self._set("life", "Lifetime: %d crafts (%d OK), %d %s, +%.1f skill" %
                  (t["crafts"], t["ok"], max(0, t["mat"]), self.MAT, t["gained"] / 10.0))

    def main_info(self):
        return "%s | %s %.1f/%.1f" % ("RUN" if self.st["running"] else self.st["status"],
                                      self.SKILL, self.skill_value(), self.skill_goal())


# ============================================================================
# a crafting module's interface, built from its Trainer
# ============================================================================
def module_api(tr, aid):
    """Everything the host needs from a Crafting module: returns a dict the
    module copies into its globals."""
    return {
        "EXCLUSIVE": True,          # host: turning one crafter ON turns the others OFF
        "STEPS": [(130, tr.NAME, tr.step)],
        "ACTIONS": [(aid, tr.NAME, "Start / Stop", tr.toggle)],
        "DEFAULT_PINS": [],
        "MENU_W": tr.MENU_W,
        "build_menu": tr.build_menu,
        "refresh_menu": tr.refresh_menu,
        "menu_signature": tr.menu_signature,
        "main_info": tr.main_info,
        "on_stop": tr.stop,
    }


class _Lib(object):
    """core.service("crafting") - attribute access to this module's functions/data."""

    def __getattr__(self, name):
        try:
            return _G[name]
        except KeyError:
            raise AttributeError(name)


def load():
    shared["ingot_box"] = core.pget_int(INGOT_BOX_KEY, INGOT_BOX_DEFAULT) or INGOT_BOX_DEFAULT
    shared["trash"] = core.pget_int(TRASH_KEY, 0)
    # strict: only a gump that opened after using the tools and says "tinker" is
    # taken (answering a wrong one once got the client disconnected)
    TINKER["g"] = CraftGump("tinker", "Craft:TinkerGump", strict=True)
    core.services["crafting"] = _Lib()
