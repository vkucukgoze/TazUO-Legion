# ============================================================================
# _Tailoring.py - Tailoring trainer of Ultimate (Crafting)
# Port of Trainers\Tailoring.py on the Crafting service (_Crafting.py).
#
# Items: a few fixed cloth-only items (CANDIDATES, buttons filled in by hand;
# no menu scan), picked from the uoalive wiki list (revision 3 Sep 2026). For
# your skill it makes the item with the fewest expected cloth per gain:
#   raw chance      p = (skill - min) / span         gains only while 0 <= p < 1
#   success chance  s = m + (1 - m) * p              m = chance at minimum skill
#   gain chance     G = (b + 0.5 * p * (1 - p)) / 2  b = (cap - skill) / cap / 2
#   cloth / try     C = s * (cloth - back) + (1 - s) * half the cloth
#                   back = half the cloth when the item is cut up with scissors
# ServUO tailoring: span 25, m = 50%. Your real success rate is checked and
# the model that fits best is used (span 25 or 50, m 50% or 0%). It learns:
# no gains -> dropped above that skill, "required skill" -> waits 1.0 skill,
# no cloth back when cut -> trashed instead.
#
# Needs: sewing kits (made with Tinkering when "Make tools" is on), a Salvage
# bag in the backpack (items are salvaged together with "Salvage All" every
# 'Salvage at' items / before a restock) or else scissors to cut items one by
# one, scissors for bolts, cloth in the backpack and/or a
# Cloth box (the cloth resource box - its gump's button 110 withdraws cloth -
# or a plain container with cloth / bolts, picked on the menu's 'Cloth box'
# row), a trash barrel for uncuttable items.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")
import math

C = core.service("crafting")
if C is None:
    raise Exception("load the Crafting service (_Crafting.py) first")

NAME = "Tailoring"

# FIXED ITEMS (no menu scan): the few items that cover 0 - ~119 by fewest
# cloth per gain. (name, min skill, cloth, (category button, item button)).
# Buttons on UOAlive: category N (from the top, 1 = first) -> 1 + 20 * (N - 1),
# item M in that category's list -> 2 + 20 * (M - 1). None = not filled in yet:
# that item is skipped. An item that comes out as something else stops the run.
CANDIDATES = [
    # positions read in game 2026-12-14 (category / item, LAST TEN not counted)
    ("Skullcap", 0.0, 2, (21, 2)),                    # Hats 2 / 1               0 - 25
    ("Short Pants", 24.8, 6, (41, 382)),              # Shirts and Pants 3 / 20 25 - 50
    ("Jin-Baori", 30.0, 10, (41, 362)),               # Shirts and Pants 3 / 19 50 - 54
    ("Fur Boots", 50.0, 12, (81, 22)),                # Footwear 5 / 2          54 - 67.5
    ("Kasa", 60.0, 12, (21, 282)),                    # Hats 2 / 15           67.5 - 74.6
    ("Oil Cloth", 74.6, 1, (61, 302)),                # Miscellaneous 4 / 16  74.6 - 99.6
    # Kilt recorded 2026-12-16: button 142 (162 made Gargish Cloth Wing Armor)
    ("Gargish Cloth Kilt", 82.9, 6, (121, 142)),      # Cloth Armor 7 / 8     99.6 - 104
    ("Gargish Cloth Arms", 87.1, 8, (121, 82)),       # Cloth Armor 7 / 5      104 - 107
    # Leggings recorded 2026-12-16: button 122
    ("Gargish Cloth Leggings", 91.2, 10, (121, 122)), # Cloth Armor 7 / 7      107 - 111
    ("Gargish Cloth Chest", 94.0, 12, (121, 102)),    # Cloth Armor 7 / 6      111 - 119
]

# The full wiki list, kept for reference (not used).
WIKI_ITEMS = [
    # hats
    ("Skullcap", 0.0, 2), ("Bandana", 0.0, 2), ("Floppy Hat", 6.2, 11), ("Cap", 6.2, 11),
    ("Wide-Brim Hat", 6.2, 12), ("Straw Hat", 6.2, 10), ("Tall Straw Hat", 6.7, 13),
    ("Wizard's Hat", 7.2, 15), ("Bonnet", 6.2, 11), ("Feathered Hat", 6.2, 12),
    ("Tricorne Hat", 6.2, 12), ("Jester Hat", 7.2, 15), ("Flower Garland", 10.0, 5),
    ("Cloth Ninja Hood", 80.0, 13), ("Kasa", 60.0, 12), ("Orc Mask", 75.0, 12),
    ("Bear Mask", 77.5, 15), ("Deer Mask", 77.5, 15), ("Tribal Mask", 82.5, 12),
    # shirts and pants
    ("Doublet", 0.0, 8), ("Shirt", 20.7, 8), ("Fancy Shirt", 24.8, 8), ("Tunic", 0.0, 12),
    ("Surcoat", 8.2, 14), ("Plain Dress", 12.4, 10), ("Fancy Dress", 33.1, 12),
    ("Cloak", 41.4, 14), ("Robe", 53.9, 16), ("Jester Suit", 8.2, 24), ("Fur Cape", 35.0, 13),
    ("Gilded Dress", 37.5, 16), ("Formal Shirt", 26.0, 16), ("Cloth Ninja Jacket", 75.0, 12),
    ("Kamishimo", 75.0, 15), ("Hakama-Shita", 40.0, 14), ("Male Kimono", 50.0, 16),
    ("Female Kimono", 50.0, 16), ("Jin-Baori", 30.0, 10), ("Short Pants", 24.8, 6),
    ("Long Pants", 24.8, 8), ("Kilt", 20.7, 8), ("Skirt", 29.0, 10), ("Fur Sarong", 35.0, 12),
    ("Hakama", 50.0, 16), ("Tattsuke-Hakama", 50.0, 16), ("Elven Shirt", 80.0, 10),
    ("Elven Pants", 80.0, 12), ("Elven Robe", 80.0, 30), ("Female Elven Robe", 80.0, 30),
    ("Gargish Robe", 53.9, 16), ("Gargish Fancy Robe", 75.0, 18),
    # miscellaneous
    ("Body Sash", 4.1, 4), ("Gargish Sash", 4.1, 4), ("Half Apron", 20.7, 6),
    ("Gargish Half Apron", 20.7, 6), ("Obi", 20.0, 6), ("Full Apron", 29.0, 10),
    ("Oil Cloth", 74.6, 1), ("Goza", 55.0, 25),
    # footwear
    ("Waraji And Tabi", 20.0, 6), ("Fur Boots", 50.0, 12), ("Ninja Tabi", 70.0, 10),
    # cloth armor
    ("Gargish Cloth Kilt", 82.9, 6), ("Gargish Cloth Arms", 87.1, 8),
    ("Gargish Cloth Leggings", 91.2, 10), ("Gargish Cloth Chest", 94.0, 12),
    ("Gargish Cloth Wing Armor", 65.0, 12),
]

# Success models tried against your real success rate: (span, chance at min).
MODELS = [(25.0, 0.5), (50.0, 0.5), (25.0, 0.0), (50.0, 0.0)]

OTHER_NAMES = """Bone Armor|Bone Arms|Bone Gloves|Bone Helmet|Bone Leggings|Cuffs of the Archmage|
Orc Helm|Dragon Turtle Bustier|Female Leather Armor|Leather Bustier|Leather Shorts|Leather Skirt|
Studded Armor|Studded Bustier|Tiger Pelt Bustier|Tiger Pelt Long Skirt|Tiger Pelt Skirt|Boots|
Elven Boots|Gargish Leather Talons|Jester Shoes|Krampus Minion Boots|Krampus Minion Talons|
Sandals|Shoes|Thigh Boots|Assassin's Cowl|Chefs Toque|Chef's Toque|Cowl of the Mace and Shield|
Krampus Minion Hat|Mage's Hood|Mage's Hood Of Scholarly Insight|Dragon Turtle Arms|
Dragon Turtle Chest|Dragon Turtle Helm|Dragon Turtle Leggings|Gargish Leather Arms|
Gargish Leather Chest|Gargish Leather Kilt|Gargish Leather Leggings|Gargish Leather Wing Armor|
Leaf Arms|Leaf Gloves|Leaf Gorget|Leaf Leggings|Leaf Tonlet|Leaf Tunic|Leather Cap|Leather Do|
Leather Gloves|Leather Gorget|Leather Haidate|Leather Hiro Sode|Leather Jingasa|Leather Leggings|
Leather Mempo|Leather Ninja Belt|Leather Ninja Hood|Leather Ninja Jacket|Leather Ninja Mitts|
Leather Ninja Pants|Leather Sleeves|Leather Suneate|Leather Tunic|Song Woven Mantle|
Spell Woven Britches|Stitcher's Mittens|Tiger Pelt Chest|Tiger Pelt Collar|Tiger Pelt Helm|
Tiger Pelt Leggings|Tiger Pelt Shorts|Abyssal Cloth|Powder Charge|Brocade Goza|Cured Thread|
Crimson Dagger Belt|Crimson Mace Belt|Crimson Sword Belt|Dagger Belt|Elegant Collar|
Elegant Collar of Fortune|Elven Quiver|Leather Container Engraving Tool|Mace Belt|Quiver of Blight|
Quiver of Fire|Quiver of Ice|Quiver of Lightning|Square Brocade Goza|Square Goza|Sword Belt|
Washed Thread|Checkered Kilt|Dragon Robe|Dragon Dress|Evening Gown|Fancy Kilt|Flowered Dress|
Gilded Kilt|Robe of Rite|Woodland Belt|Eldritch Vambraces|Hide Gloves|Hide Gorget|Hide Pants|
Hide Pauldrons|Hide Tunic|Studded Do|Studded Gloves|Studded Gorget|Studded Haidate|
Studded Hiro Sode|Studded Leggings|Studded Mempo|Studded Sleeves|Studded Suneate|Studded Tunic"""

CLOTH_GRAPHICS = (0x1765, 0x1766, 0x1767, 0x1768)
CLOTH_NAMES = ("cloth", "cut cloth", "folded cloth", "uncut cloth", "pieces of cloth")
BOLT_GRAPHICS = tuple(range(0x0F95, 0x0F9D))
SEWING_KIT_GRAPHICS = (0x0F9D,)
SCISSORS_GRAPHICS = (0x0F9E, 0x0F9F)
# Cloth resource box: using it opens the resource gump 0x28B3BAE3; button 110
# withdraws cloth (recorded in game 2026-12-16). A plain container still works.
CLOTH_BOX_BUTTON = 110
# Items that can't be cut back are held in the backpack and trashed together
# when nearly overweight, or when the backpack nearly reaches its item limit
# (125 items, counting what's inside bags in it; a stack counts as one).
PACK_ITEM_LIMIT = 125
PACK_ITEM_MARGIN = 10                  # trash at 115 items: room for the next craft


class Tailor(C.Trainer):
    NAME = NAME
    SKILL = "Tailoring"
    GUMP_WORD = "tailor"
    OLD = "TailorTrainer"
    MAT = "cloth"
    SCAN = False                       # fixed buttons (CANDIDATES), the menu is never read
    USE_PCT = False
    BOX_TEXT = "Cloth box"
    TOOL_KINDS = ["sewing"]
    TOOL_TEXT = "sewing kits"
    BACK_LABEL = "Cut back"
    CANDIDATES = CANDIDATES
    OTHER_NAMES = OTHER_NAMES
    EXTRA_DEFAULTS = {"cut": 1, "span": 25.0, "cam": 0.5, "box_btn": CLOTH_BOX_BUTTON,
                      "salvage_bag": C.Trainer.SALVAGE_BAG_DEFAULT, "salvage_at": 10}
    HINT = "Cloth box: the cloth resource box, or a container with cloth / bolts"

    def __init__(self):
        C.Trainer.__init__(self)
        self.nocut = {}                 # key -> 1 when cutting it gives no cloth back
        self.fit = {"n": 0, "ll": [0.0] * len(MODELS)}
        self.st["scissors"] = True

    def load(self):
        C.Trainer.load(self)
        self.cfg["box_btn"] = CLOTH_BOX_BUTTON      # fixed: not shown in the window
        if (self.cfg["span"], self.cfg["cam"]) not in MODELS:
            self.cfg["span"], self.cfg["cam"] = MODELS[0]

    def parse_learned(self, kind, key, v):
        if kind == "nocut":
            self.nocut[key] = 1
        else:
            C.Trainer.parse_learned(self, kind, key, v)

    def learned_parts(self):
        return C.Trainer.learned_parts(self) + ["nocut:%s:1" % key for key in self.nocut]

    def rescan(self):
        self.nocut.clear()
        C.Trainer.rescan(self)

    # ----- items -----
    def is_material(self, it):
        if C.g_of(it) in CLOTH_GRAPHICS:
            return True
        n = C.norm("".join(ch for ch in C.name_of(it) if not ch.isdigit()))
        return n in CLOTH_NAMES

    def is_bolt(self, it):
        n = C.name_of(it)
        return C.g_of(it) in BOLT_GRAPHICS or "bolt of cloth" in n or "bolts of cloth" in n

    def is_tool(self, it):
        return C.g_of(it) in SEWING_KIT_GRAPHICS or "sewing kit" in C.name_of(it)

    def is_scissors(self, it):
        return C.g_of(it) in SCISSORS_GRAPHICS or "scissors" in C.name_of(it)

    def is_supply(self, it):
        return C.Trainer.is_supply(self, it) or self.is_bolt(it) or self.is_scissors(it)

    def is_box_source(self, it):
        return self.is_material(it) or self.is_bolt(it)

    def find_scissors(self):
        for it in C.pack_items():
            if self.is_scissors(it):
                return it
        return None

    # ----- item choice -----
    def raw_p(self, key, skill):
        return max(0.0, min(1.0, (skill - self.items[key]["min"]) / float(self.cfg["span"])))

    def success_of(self, p):
        return self.cfg["cam"] + (1.0 - self.cfg["cam"]) * p

    def item_range(self, key):
        it = self.items[key]
        lo = max(it["min"], self.learn_min.get(key, -999.0))
        hi = min(it["min"] + self.cfg["span"], self.learn_max.get(key, 999.0))
        return lo, hi

    def refund_of(self, key):
        """Cloth back when the item is cut up (ServUO: half, items of 2+ cloth)."""
        c = self.items[key]["cost"]
        can_cut = self.st.get("scissors", True) or self.st.get("bag", False)
        if not (self.cfg["cut"] and can_cut) or key in self.nocut or c < 2:
            return 0
        return c // 2

    def evaluate(self, key, skill, cap):
        lo, hi = self.item_range(key)
        if skill < lo or skill >= hi:
            return None
        p = self.raw_p(key, skill)
        s = self.success_of(p)
        c = self.items[key]["cost"]
        cost = s * (c - self.refund_of(key)) + (1 - s) * max(1, c // 2)
        return cost / self.gain_chance(p, skill, cap), s, cost

    def model_sig(self):
        return (self.cfg["span"], self.cfg["cam"], self.cfg["cut"], len(self.nocut))

    def _check_cutters(self):
        self.st["scissors"] = self.find_scissors() is not None
        self.st["bag"] = bool(self.salvage_bag())

    def choose(self, skill):
        self._check_cutters()
        return C.Trainer.choose(self, skill)

    def show_plan(self):
        self._check_cutters()
        how = "salvage bag" if self.st["bag"] else ("scissors" if self.st["scissors"] else "")
        C.msg("Tailoring model: span %d, %d%% at min, cutting %s" %
              (int(self.cfg["span"]), int(self.cfg["cam"] * 100),
               ("on (%s)" % how) if (self.cfg["cut"] and how) else "off"), 66)
        C.Trainer.show_plan(self)

    def after_craft(self, key, skill, made):
        """Scores each success model against this craft; switches when another fits clearly better."""
        ok = bool(made)
        m = self.items[key]["min"]
        for i, (span, cam) in enumerate(MODELS):
            p = max(0.0, min(1.0, (skill - m) / span))
            s = max(0.02, min(0.98, cam + (1 - cam) * p))
            self.fit["ll"][i] += math.log(s if ok else 1 - s)
        self.fit["n"] += 1
        if self.fit["n"] < 40 or self.fit["n"] % 10:
            return
        cur = MODELS.index((self.cfg["span"], self.cfg["cam"]))
        best = max(range(len(MODELS)), key=lambda i: self.fit["ll"][i])
        if best != cur and self.fit["ll"][best] - self.fit["ll"][cur] > 3.0:
            self.cfg["span"], self.cfg["cam"] = MODELS[best]
            self.save_cfg()
            C.msg("Success rate fits span %d, %d%% at min better: switched." %
                  (int(self.cfg["span"]), int(self.cfg["cam"] * 100)), 66)

    # ----- after a craft -----
    def use_scissors_on(self, serial):
        """Cuts one item. Returns cloth gained, or None if the scissors couldn't be used."""
        sc = self.find_scissors()
        if sc is None:
            return None
        have = self.material_count()
        if API.HasTarget():
            API.CancelTarget()
        API.UseObject(int(sc.Serial))
        if not API.WaitForTarget("any", 3):
            return None
        API.Target(int(serial))
        end = C.now() + 1.5
        self.wait(0.3)
        while C.now() < end and C.item_ok(serial) and self.material_count() <= have:
            self.wait(0.1)
        self.wait(0.3)
        if API.HasTarget():
            API.CancelTarget()
        return max(0, self.material_count() - have)

    def dispose(self, key, items):
        if not items:
            return
        if self.cfg["cut"] and self.refund_of(key) > 0 and self.bag_add(key, items):
            return                              # salvaged in batches by the bag
        if self.cfg["cut"] and self.refund_of(key) > 0:
            self.set_status("Running", "Cutting back into cloth")
            left = []
            for it in items:
                serial = int(it.Serial)
                if not C.item_ok(serial):
                    continue
                got = self.use_scissors_on(serial)
                if got is None:
                    left.append(it)
                    continue
                self.session["refund"] += got
                self.session["mat"] -= got
                self.totals["refund"] += got
                self.totals["mat"] -= got
                if got <= 0:
                    self.nocut[key] = 1
                    self.save_learned()
                    C.msg("%s gives no cloth when cut: trashed from now on." %
                          self.items[key]["name"], 33)
                    if C.item_ok(serial):
                        left.append(it)
            items = left
        self.keep_trash(items)

    def trash(self, items):
        """Items that give no cloth back stay in the backpack and are trashed
        together once nearly overweight or the backpack nearly holds its item
        limit, instead of a trip to the barrel after every craft."""
        held = set(s for s in self.st.get("held", ()) if C.item_ok(s))
        for it in items:
            if it is not None and C.item_ok(it.Serial):
                held.add(int(it.Serial))
        self.st["held"] = held
        if held and (self.near_overweight() or self.pack_nearly_full()):
            self.flush_trash()

    def pack_nearly_full(self):
        """True when the backpack (bags in it included) is near its item limit."""
        return len(C.pack_items()) >= PACK_ITEM_LIMIT - PACK_ITEM_MARGIN

    def flush_trash(self):
        """Trashes every held item; any the barrel didn't take stay held."""
        items = [API.FindItem(s) for s in self.st.get("held", ())]
        C.Trainer.trash(self, [it for it in items if it is not None])
        in_pack = set(int(i.Serial) for i in C.pack_items())
        self.st["held"] = set(s for s in self.st.get("held", ()) if s in in_pack)

    def back_value(self):
        return "%d" % self.session["refund"]

    # ----- cloth -----
    def cut_bolts(self, need):
        for it in [i for i in C.pack_items() if self.is_bolt(i)]:
            if self.material_count() >= need:
                return
            if self.find_scissors() is None:
                C.err("Bolts of cloth need scissors to be cut.")
                return
            self.set_status("Running", "Cutting bolts")
            self.use_scissors_on(int(it.Serial))

    def salvage_left(self, left, got):
        """Items the bag gave no cloth for: learned (when the bag worked at all), then trashed."""
        if got > 0:
            for key in set(k for s, k in left):
                if key not in self.nocut:
                    self.nocut[key] = 1
                    C.msg("%s gives no cloth when salvaged: trashed from now on." %
                          self.items[key]["name"], 33)
            self.save_learned()
        else:
            C.err("Tailoring: the salvage bag gave no cloth back.")
        C.Trainer.salvage_left(self, left, got)

    def before_restock(self, need):
        self.flush_salvage()
        self.cut_bolts(need)

    def after_take(self, goal):
        self.cut_bolts(goal)

    def on_run(self):
        if self.cfg["cut"] and self.find_scissors() is None:
            C.msg("Tailoring: no scissors in your backpack - items can't be cut back into cloth.", 33)

    # ----- window -----
    def fields(self):
        """No 'Box btn' box: the Cloth box is picked with its own row."""
        return [f for f in C.Trainer.fields(self) if f[0] != "box_btn"] + \
            [("salvage_at", "Salvage at", "i")]

    def validate(self, new):
        bad = C.Trainer.validate(self, new)
        new["salvage_at"] = max(1, min(50, new["salvage_at"]))
        return bad

    def pick_rows(self, ui):
        C.Trainer.pick_rows(self, ui)
        self.salvage_pick_row(ui)

    def toggles(self):
        return C.Trainer.toggles(self) + [("Cut", self.cfg["cut"], self._flip("cut"))]


T = Tailor()


def load():
    T.load()
    globals().update(C.module_api(T, "cr_tailor"))
