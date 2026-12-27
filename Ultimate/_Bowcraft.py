# ============================================================================
# _Bowcraft.py - Bowcraft & Fletching trainer of Ultimate (Crafting)
# Built on the Crafting service (_Crafting.py), like _Carpentry.py.
# Item list: uoalive wiki "Bowcraft & Fletching" (page last edited 20 May 2026).
# The wiki's Training section is NOT used: the items are picked here.
#
# Only items that take plain boards (no logs, feathers, gems or other
# ingredients) are candidates. For your skill the item with the fewest
# expected boards per gain is made:
#   success chance  p = (skill - min) / 50
#   gain chance     G = (b + 0.5 * p * (1 - p)) / 2     b = (cap - skill) / cap / 2
#   boards / try    C = p * boards + (1 - p) * half the boards (at least 1)
# Result with the wiki numbers: Kindling / Shaft (1 board, skill 0) until ~30,
# then the 7 - 20 board bows. Fukiya Dart is not a candidate (kept in OTHER_NAMES
# so the menu scan still counts its position). The 7 - 20 board bows are never
# the cheapest, so they are only a fallback if the 1-board items stop giving
# gains (the learning drops an item above the skill where it gives none).
#
# Items come from the Crafting menu, which is read by a guided scan (no
# blind button presses): the trainer opens the menu and YOU click its
# categories top to bottom, as in Blacksmithy / Tinkering. Rescan to redo it.
#
# Needs: fletcher's tools (made with Tinkering when "Make tools" is on, the
# same as Blacksmithy's tools; or bought from a bowyer), tinker's tools and
# iron ingots for that, plain boards in the backpack or the Board box (a
# container with boards, or the resource box whose button 107 withdraws
# boards), a trash barrel within 5
# tiles (every item made is trashed).
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

C = core.service("crafting")
if C is None:
    raise Exception("load the Crafting service (_Crafting.py) first")

NAME = "Bowcraft"

# (name, min skill, plain boards, (category button, item button)).
# No buttons here: the guided menu scan fills them in (names are read from the
# gump). Only items made from boards alone are listed; Arrow (feather, shaft),
# Elven Fletching, Faerie Fire and the other ingredient items are left out.
CANDIDATES = [
    ("Kindling", 0.0, 1),                   # 1 board
    ("Shaft", 0.0, 1),                      # 1 board
    ("Bow", 30.0, 7),
    ("Crossbow", 60.0, 7),
    ("Composite Bow", 70.0, 7),
    ("Heavy Crossbow", 80.0, 10),
    ("Magical Shortbow", 85.0, 15),
    ("Repeating Crossbow", 90.0, 10),
    ("Yumi", 90.0, 10),
    ("Elven Composite Longbow", 95.0, 20),
]

# Every other entry of the uoalive wiki list, so the menu scan counts the
# positions right (an unknown entry before an item would shift its button).
OTHER_NAMES = """Arrow|Elven Fletching|Faerie Fire|Fukiya Dart|Assassin's Shortbow|Barbed Longbow|
Blight Gripped Longbow|Frozen Longbow|Lightweight Shortbow|Longbow of Might|
Mischief Maker|Mystical Shortbow|Ranger's Shortbow|Silvani's Feywood Bow|
Slayer Longbow|The Night Reaper"""

BOARD_ID = 0x1BD7
LOG_ID = 0x1BDD
# Board box: using it opens the resource gump 0x28B3BAE3; button 107 withdraws boards.
BOARD_BOX_DEFAULT = 0x40B47EDF
BOARD_BOX_BUTTON = 107
TOOL_WORDS = ("fletcher", "bowyer")      # "Fletcher's Tools", "Bowyer's Tools"
# Kindling and Shaft are not made at this skill or above: Bows take over there
ONE_BOARD_MAX = {"kindling": 30.0, "shaft": 30.0}

class Bowcraft(C.Trainer):
    NAME = NAME
    SKILL = "Bowcraft"
    GUMP_WORD = "bowcraft"
    OLD = ""
    MAT = "boards"
    SCAN = True                        # guided menu scan: you click the categories
    SPAN = 50.0
    BOX_TEXT = "Board box"
    TOOL_KINDS = ["fletcher"]          # made with Tinkering (_Crafting.py TOOL_RECIPES)
    TOOL_TEXT = "fletcher's tools"
    CANDIDATES = CANDIDATES
    OTHER_NAMES = OTHER_NAMES
    EXTRA_DEFAULTS = {"chest": BOARD_BOX_DEFAULT, "box_btn": BOARD_BOX_BUTTON, "target": 120.0}
    HINT = "Plain boards only. Items picked for fewest boards / gain"

    def load(self):
        C.Trainer.load(self)
        # settings saved before the board box was known pointed at the ingot box
        if int(self.cfg["chest"]) in (0, C.INGOT_BOX_DEFAULT):
            self.cfg["chest"] = BOARD_BOX_DEFAULT
        self.cfg["box_btn"] = BOARD_BOX_BUTTON      # fixed: not shown in the window

    def fields(self):
        return [f for f in C.Trainer.fields(self) if f[0] != "box_btn"]

    def item_range(self, key):
        lo, hi = C.Trainer.item_range(self, key)
        if key in ONE_BOARD_MAX:
            hi = min(hi, ONE_BOARD_MAX[key])
        return lo, hi

    def is_tool(self, it):
        n = C.name_of(it)
        return any(w in n for w in TOOL_WORDS)

    def is_material(self, it):
        try:
            return C.g_of(it) == BOARD_ID and int(it.Hue) == 0
        except:
            return False

    def is_supply(self, it):
        return C.Trainer.is_supply(self, it) or C.g_of(it) in (BOARD_ID, LOG_ID)


T = Bowcraft()


def load():
    T.load()
    globals().update(C.module_api(T, "cr_bow"))
