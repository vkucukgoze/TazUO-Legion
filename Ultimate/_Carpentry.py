# ============================================================================
# _Carpentry.py - Carpentry trainer of Ultimate (Crafting)
# Port of Trainers\Carpentry.py on the Crafting service (_Crafting.py).
#
# Items: a few fixed boards-only items (CANDIDATES, buttons filled in by
# hand; no menu scan), picked from the uoalive wiki list. For your skill it
# makes the item with the fewest expected boards per gain:
#   success chance  p = (skill - min) / 25
#   gain chance     G = (b + 0.5 * p * (1 - p)) / 2  b = (cap - skill) / cap / 2
#   boards / try    C = p * boards + (1 - p) * half the boards
# Items outside Min % .. Max % success are skipped. It learns like Blacksmithy.
# With the defaults: barrel staves, barrel lid, dartboard, boxes / crates /
# shelves, sign hanger, ballot box, fukiya, bokuto / quarter staff,
# shepherd's crook, black staff. 'Plan' prints the exact path.
#
# Needs: carpentry tools (saws are made with Tinkering when "Make tools" is
# on), plain boards in the backpack or a Board box (a container with boards,
# or the resource box, whose button 107 withdraws boards), a trash
# barrel within 5 tiles (every item made is trashed). Keep the crafting
# menu's wood on plain boards.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

C = core.service("crafting")
if C is None:
    raise Exception("load the Crafting service (_Crafting.py) first")

NAME = "Carpentry"

# FIXED ITEMS (no menu scan): the few items that cover 0 - ~120 by fewest
# boards per gain. (name, min skill, boards, (category button, item button)).
# Buttons on UOAlive: category N (from the top, 1 = first) -> 1 + 20 * (N - 1),
# item M in that category's list -> 2 + 20 * (M - 1). None = not filled in yet:
# that item is skipped. An item that comes out as something else stops the run.
CANDIDATES = [
    # positions read in game 2026-12-14 (category / item, LAST TEN not counted)
    ("Barrel Staves", 0.0, 5, (1, 2)),              # Other 1 / 1           0 - 16
    ("Barrel Lid", 11.0, 4, (1, 22)),               # Other 1 / 2          16 - 28
    ("Dartboard", 15.7, 5, (121, 342)),             # Misc. Add-Ons 7 / 18 28 - 40.7
    ("Plain Wooden Shelf", 40.0, 15, (121, 602)),   # Misc. Add-Ons 7 / 31 40.7 - 42
    ("Dark Wooden Sign Hanger", 42.1, 5, (1, 582)), # Other 1 / 30         42 - 52
    ("Ballot Box", 47.3, 5, (121, 362)),            # Misc. Add-Ons 7 / 19 52 - 69
    ("Fukiya", 60.0, 8, (61, 82)),                  # Weapons 4 / 5        69 - 79
    ("Quarter Staff", 73.6, 6, (61, 22)),           # Weapons 4 / 2        79 - 86
    ("Gnarled Staff", 78.9, 7, (61, 42)),           # Weapons 4 / 3        86 - 100
    ("Black Staff", 81.5, 9, (61, 302)),            # Weapons 4 / 16      100 - 105
    ("Rustic Bench", 94.7, 35, (121, 562)),         # Misc. Add-Ons 7 / 29 105 - ~120
]

# The full wiki list, kept for reference (not used).
WIKI_ITEMS = [
    # other
    ("Barrel Staves", 0.0, 5), ("Barrel Lid", 11.0, 4),
    ("Short Music Stand", 78.9, 15), ("Tall Music Stand", 81.5, 20), ("Easel", 86.8, 20),
    ("Dark Wooden Sign Hanger", 42.1, 5), ("Light Wooden Sign Hanger", 42.1, 5),
    # containers
    ("Small Crate", 10.0, 8), ("Wooden Box", 21.0, 10), ("Medium Crate", 31.5, 15),
    ("Wooden Shelf", 31.5, 25), ("Large Crate", 47.3, 18), ("Wooden Chest", 73.6, 20),
    ("Decorative Box", 80.0, 25), ("Rarewood Chest", 80.0, 30),
    ("Plain Wooden Chest", 90.0, 30), ("Ornate Wooden Chest", 90.0, 30),
    ("Gilded Wooden Chest", 90.0, 30), ("Wooden Footlocker", 90.0, 30),
    ("Finished Wooden Chest", 90.0, 30),
    # furniture
    ("Foot Stool", 11.0, 9), ("Stool", 11.0, 9), ("Straw Chair", 21.0, 13),
    ("Wooden Chair", 21.0, 13), ("Trinsic-Style Chair", 42.1, 15),
    ("Vesper-Style Chair", 42.1, 15), ("Small Table", 42.1, 17),
    ("Wooden Bench", 52.6, 17), ("Wooden Throne", 52.6, 17),
    ("Writing Table", 63.1, 17), ("Large Table", 63.1, 23),
    ("Magincia-Style Throne", 73.6, 19), ("Elven Podium", 80.0, 20),
    ("Reading Chair", 80.0, 30), ("Yew-Wood Table", 84.2, 27),
    # misc. add-ons (deeds)
    ("Dartboard", 15.7, 5), ("Plain Wooden Shelf", 40.0, 15), ("Fancy Wooden Shelf", 40.0, 15),
    ("Ballot Box", 47.3, 5), ("Wooden Table", 80.0, 20), ("Rustic Bench", 94.7, 35),
    # armor
    ("Wooden Shield", 52.6, 9),
    # weapons
    ("Fukiya", 60.0, 8), ("Club", 65.0, 10), ("Bokuto", 70.0, 6), ("Quarter Staff", 73.6, 6),
    ("Gnarled Staff", 78.9, 7), ("Shepherd's Crook", 78.9, 7), ("Tetsubo", 80.0, 10),
    ("Black Staff", 81.5, 9),
]

OTHER_NAMES = """Board|Red Hanging Lantern|White Hanging Lantern|Shoji Screen|Bamboo Screen|
Fishing Pole|Wooden Container Engraving Tool|Runed Switch|Runed Prism|Arcanist Statue|
Warrior Statue|Squirrel Statue|Giant Replica Acorn|Mounted Dread Horn|Acid Proof Rope|
Gargish Banner|Incubator|Chicken Coop|Exodus Altar|Glazed Resin|Siege Deployment Kit|
Varnished Resin|Mounted Skull of the Matriarch|Mounted Skull of the Broodmother|
Keg|Armoire|Red Armoire|Elegant Armoire|Maple Armoire|Cherry Armoire|
Tall Cabinet|Short Cabinet|Arcane Bookshelf|Ornate Elven Chest|Elven Wash Basin|Elven Dresser|
Elven Armoire|Academic Bookcase|Gargish Chest|
Empty Liquor Barrel|Elegant Low Table|Plain Low Table|Ornate Table|Hardwood Table|
Ornate Elven Chair|Cozy Elven Chair|Ter-Mur Style Chair|Ter-Mur Style Table|Upholstered Chair|
Aud-Char|Bamboo Flute|Cello|Cowbell|Drum|Lap Harp|Lute|Snake Charmer Flute|Standing Harp|
Tambourine|Trumpet|Wall Mounted Bell|Bulletin Board|Parrot Perch|
Arcane Circle|Tall Elven Bed|Elven Bed|Elven Loveseat|Alchemist Table|Small Bed|Large Bed|
Pentagram|Abatoir|Gargish Couch|Gargish Short Table|Long Table|Ter-Mur Style Dresser|
Fancy Loveseat|Fancy Couch|Plush Loveseat|Plant Tapestry|Metal Table|Long Metal Table|
Long Wooden Table|Display Case|Small Elegant Aquarium|Wall Mounted Aquarium|
Large Elegant Aquarium|Kindlehart Loveseat|Kindlehart Unity Tapestry|Dressform|
Elven Spinning Wheel|Elven Oven|Spinning Wheel|Loom|Stone Oven|Flour Mill|Water Trough|
Anvil|Elven Forge|Large Forge|Small Forge|Soul Forge|Pickpocket Dip|Training Dummy|
Bramble Coat|Darkwood Chest|Darkwood Crown|Darkwood Gauntlets|Darkwood Gorget|
Darkwood Leggings|Darkwood Pauldrons|Gargish Wooden Shield|Ironwood Crown|Pirate Shield|
Raven Helm|Vulture Helm|Winged Helm|Woodland Arms|Woodland Chest|Woodland Gauntlets|
Woodland Gorget|Woodland Leggings|Ancient Wild Staff|Arcanist's Wild Staff|
Gargish Gnarled Staff|Kotl Black Rod|Hardened Wild Staff|Phantom Staff|Serpentstone Staff|
Thorned Wild Staff|Wild Staff"""

BOARD_ID = 0x1BD7
LOG_ID = 0x1BDD
# Board box: using it opens the resource gump 0x28B3BAE3; button 107 withdraws boards.
BOARD_BOX_DEFAULT = 0x40B47EDF
BOARD_BOX_BUTTON = 107
# saw, dovetail saw, hammer, planes, draw knife, froe, inshave, scorp art; names too
TOOL_GRAPHICS = (0x1034, 0x1035, 0x1028, 0x1029, 0x102A, 0x102B, 0x102C, 0x102D,
                 0x1030, 0x1031, 0x1032, 0x1033, 0x10E4, 0x10E5, 0x10E6, 0x10E7)
TOOL_WORDS = ("saw", "hammer", "plane", "draw knife", "froe", "inshave", "scorp")
NOT_TOOL_WORDS = ("war hammer", "hammer pick", "smith", "sledge", "warhammer")


class Carp(C.Trainer):
    NAME = NAME
    SKILL = "Carpentry"
    GUMP_WORD = "carpentry"
    OLD = "CarpTrainer"
    MAT = "boards"
    SCAN = False                       # fixed buttons (CANDIDATES), the menu is never read
    # items whose made item has another name than the menu entry (seen in game)
    MADE_AS = {"dark_wooden_sign_hanger": ("Wooden Signpost",)}
    SPAN = 25.0
    BOX_TEXT = "Board box"
    TOOL_KINDS = ["saw", "dovetail"]
    TOOL_TEXT = "carpentry tools"
    CANDIDATES = CANDIDATES
    OTHER_NAMES = OTHER_NAMES
    EXTRA_DEFAULTS = {"chest": BOARD_BOX_DEFAULT, "box_btn": BOARD_BOX_BUTTON}
    HINT = "Boards only. Items picked for fewest boards / gain"

    def load(self):
        C.Trainer.load(self)
        # settings saved before the board box was known pointed at the ingot box
        if int(self.cfg["chest"]) in (0, C.INGOT_BOX_DEFAULT):
            self.cfg["chest"] = BOARD_BOX_DEFAULT
        self.cfg["box_btn"] = BOARD_BOX_BUTTON      # fixed: not shown in the window

    def fields(self):
        return [f for f in C.Trainer.fields(self) if f[0] != "box_btn"]

    def is_tool(self, it):
        n = C.name_of(it)
        if any(w in n for w in NOT_TOOL_WORDS):
            return False
        return C.g_of(it) in TOOL_GRAPHICS or any(w in n for w in TOOL_WORDS)

    def is_material(self, it):
        try:
            return C.g_of(it) == BOARD_ID and int(it.Hue) == 0
        except:
            return False

    def is_supply(self, it):
        return C.Trainer.is_supply(self, it) or C.g_of(it) in (BOARD_ID, LOG_ID)


T = Carp()


def load():
    T.load()
    globals().update(C.module_api(T, "cr_carp"))
