# ============================================================================
# _Tinkering.py - Tinkering trainer of Ultimate (Crafting)
# Port of Trainers\Tinkering.py on the Crafting service (_Crafting.py).
#
# No menu scan: a few iron-only items with fixed buttons cover 0 - 120 (the
# menu scan got the client disconnected). For your skill it makes the one with
# the fewest expected ingots per gain, like _Blacksmithy.py:
#   success chance  p = (skill - min) / 50
#   gain chance     G = (b + 0.5 * p * (1 - p)) / 2     b = (cap - skill) / cap / 2
#   ingots / try    C = p * ingots + (1 - p) * half the ingots (at least 1)
# That comes out as: Scissors to 45, Tongs to 65, Lockpick to ~93, Ring to
# ~113, then Wind Chimes to 120. Minimums are from the uoalive wiki (20 Oct 2026).
# Buttons are 1 + 20 * category / 2 + 20 * index on UOAlive; every item made is
# checked by name, and a button that makes something else stops the run.
#
# Needs: tinker's tools (made with Tinkering when "Make tools" is on), the
# shared Ingot box, a trash barrel within 5 tiles. Lockpicks are kept with
# "Keep picks" (moved to the Lockpick box when you get heavy), the rest is
# trashed. Stackable items (lockpicks, gears, clock parts) join a stack you
# already carry: have none of those in your backpack that you want to keep.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

C = core.service("crafting")
if C is None:
    raise Exception("load the Crafting service (_Crafting.py) first")

NAME = "Tinkering"

# (name, min skill, iron ingots, (category button, item button))
# Proven on UOAlive by the old trainer: Scissors, Tongs, Lockpick, Ring.
# Wind Chimes (Miscellaneous, 12th item) is from the ServUO menu order: if it
# makes something else the run stops and says so - fix its button here.
CANDIDATES = [
    ("Scissors", 5.0, 2, (41, 2)),          # Tools
    ("Tongs", 35.0, 1, (41, 242)),          # Tools
    ("Lockpick", 45.0, 1, (41, 342)),       # Tools
    ("Ring", 65.0, 3, (1, 2)),              # Jewelry
    ("Wind Chimes", 80.0, 15, (101, 222)),  # Miscellaneous (only past ~113)
]


class Tinker(C.Trainer):
    NAME = NAME
    SKILL = "Tinkering"
    OLD = "TinkerTrainer"
    MAT = "ingots"
    SCAN = False                       # fixed buttons, the menu is never read
    SPAN = 50.0
    USES_INGOT_BOX = True
    BOX_TEXT = None
    TOOL_KINDS = ["tinker"]
    TOOL_TEXT = "tinker's tools"
    CANDIDATES = CANDIDATES
    EXTRA_DEFAULTS = {"target": 120.0, "keep_tools": 3, "keep_picks": 1, "picks_box": 0}
    HINT = "Iron ingots only. Items picked for fewest ingots / gain"

    def make_gump(self):
        return C.TINKER["g"]

    def is_tool(self, it):
        return C.is_tinker_tool(it)

    def dispose(self, key, items):
        if key != "lockpick" or not self.cfg["keep_picks"]:
            self.keep_trash(items)
            return
        p = API.Player
        if p.Weight <= p.WeightMax - C.WEIGHT_MARGIN:
            return
        box = self.cfg["picks_box"]
        if not C.item_ok(box):
            self.halt("Nearly overweight: set the Lockpick box or turn Keep picks off.")
        if not C.walk_to(self, box, "Lockpick box"):
            self.halt("Nearly overweight and the Lockpick box can't be reached.")
        graphics = set(C.g_of(it) for it in items) or set([0x14FC])
        for it in C.pack_items():
            if C.g_of(it) in graphics:
                API.MoveItem(int(it.Serial), int(box))
                self.wait(1.1)

    # ----- window -----
    def toggles(self):
        return C.Trainer.toggles(self) + [("Keep picks", self.cfg["keep_picks"],
                                           self._flip("keep_picks"))]

    def ask_picks_box(self):
        s = self.ask("lockpick container")
        if s:
            self.cfg["picks_box"] = int(s)
            self.save_cfg()
            C.msg("Lockpick box set.", 66)

    def clear_picks_box(self):
        self.cfg["picks_box"] = 0
        self.save_cfg()
        core.request_redraw()

    def pick_rows(self, ui):
        on = C.item_ok(self.cfg["picks_box"])
        ui.pick_row("Lockpick box: %s" % ("set" if on else "none"), on,
                    self.later(self.ask_picks_box), self.clear_picks_box)
        C.Trainer.pick_rows(self, ui)

    def back_value(self):
        return "EMPTY" if self.st["box_empty"] else "ok"


T = Tinker()


def load():
    T.load()
    globals().update(C.module_api(T, "cr_tinker"))
