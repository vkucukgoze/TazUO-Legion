# ============================================================================
# _Blacksmithy.py - Blacksmithy trainer of Ultimate (Crafting)
# Port of Trainers\Blacksmithy.py on the Crafting service (_Crafting.py).
#
# Items: a few fixed iron-only items (CANDIDATES, buttons filled in by hand;
# no menu scan), picked from the uoalive wiki list (revision 20 May 2026).
# For your skill it makes the item with the fewest expected ingots per gain:
#   success chance  p = (skill - min) / 50
#   gain chance     G = (b + 0.5 * p * (1 - p)) / 2     b = (cap - skill) / cap / 2
#   ingots / try    C = p * (ingots - refund) + (1 - p) * half the ingots
#                   refund = half the ingots when the item is smelted back
# Items outside Min % .. Max % success are skipped. It learns: an item that
# keeps giving no gains is dropped above that skill; one the server says you
# can't make yet waits for 1.0 more skill.
#
# Needs: an anvil and a forge next to you, smith's hammers / tongs (made with
# Tinkering when "Make tools" is on), the shared Ingot box. Every item made is
# smelted back (or trashed when Smelt is off or fails). With a Salvage bag in
# the backpack, items are dropped in it and salvaged together ("Salvage All")
# every 'Salvage at' items / before a restock, after walking to the Smithy
# (set with 'Here' while standing at a forge). No bag: smelted one by one.
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py
core = globals().get("core")

C = core.service("crafting")
if C is None:
    raise Exception("load the Crafting service (_Crafting.py) first")

NAME = "Blacksmithy"

# FIXED ITEMS (no menu scan): the few items that cover 0 - 120 by fewest
# ingots per gain. (name, min skill, ingots, (category button, item button)).
# Buttons on UOAlive: category N (from the top, 1 = first) -> 1 + 20 * (N - 1),
# item M in that category's list -> 2 + 20 * (M - 1). None = not filled in yet:
# that item is skipped. An item that comes out as something else stops the run.
CANDIDATES = [
    # positions read in game 2026-12-14 (category / item, LAST TEN not counted)
    ("Dagger", -0.4, 3, (61, 82)),       # Bladed 4 / 5        0 - 47
    ("Mace", 14.5, 6, (121, 22)),        # Bashing 7 / 2      47 - 55
    ("Shuriken", 45.0, 5, (61, 322)),    # Bladed 4 / 17      55 - 85
    ("Boomerang", 75.0, 5, (161, 2)),    # Throwing 9 / 1     85 - 120
]

# The full wiki list, kept for reference (not used).
WIKI_ITEMS = [
    # metal armor
    ("Ringmail Gloves", 12.0, 10), ("Ringmail Leggings", 19.4, 16),
    ("Ringmail Sleeves", 16.9, 14), ("Ringmail Tunic", 21.9, 18),
    ("Chainmail Coif", 14.5, 10), ("Chainmail Leggings", 36.7, 18),
    ("Chainmail Tunic", 39.1, 20), ("Female Plate", 44.1, 20),
    ("Platemail Arms", 66.3, 18), ("Platemail Gloves", 58.9, 12),
    ("Platemail Gorget", 56.4, 10), ("Platemail Legs", 68.8, 20),
    ("Platemail Tunic", 75.0, 25), ("Platemail Do", 87.0, 28),
    ("Platemail Haidate", 65.0, 20), ("Platemail Hiro Sode", 80.0, 16),
    ("Platemail Mempo", 80.0, 18), ("Platemail Suneate", 65.0, 20),
    # helmets
    ("Bascinet", 8.3, 15), ("Chainmail Hatsuburi", 30.0, 20), ("Circlet", 62.1, 6),
    ("Close Helmet", 37.9, 15), ("Helmet", 37.9, 15), ("Norse Helm", 37.9, 15),
    ("Plate Helm", 62.6, 15), ("Royal Circlet", 70.0, 6),
    ("Heavy Platemail Jingasa", 45.0, 20), ("Light Platemail Jingasa", 45.0, 20),
    ("Small Platemail Jingasa", 45.0, 20), ("Platemail Hatsuburi", 45.0, 20),
    ("Decorative Platemail Kabuto", 90.0, 25), ("Platemail Battle Kabuto", 90.0, 25),
    ("Standard Platemail Kabuto", 90.0, 25),
    # shields
    ("Buckler", -25.0, 10), ("Bronze Shield", -15.2, 12), ("Metal Shield", -14.2, 14),
    ("Metal Kite Shield", 4.6, 16), ("Heater Shield", 24.3, 18),
    ("Tear Kite Shield", 0.0, 8), ("Small Plate Shield", 0.0, 12),
    ("Medium Plate Shield", 0.0, 14), ("Large Plate Shield", 0.0, 18),
    ("Chaos Shield", 85.0, 25), ("Order Shield", 85.0, 25),
    # bladed
    ("Dagger", -0.4, 3), ("Cutlass", 24.3, 8), ("Katana", 44.1, 8), ("Kryss", 36.7, 8),
    ("Scimitar", 31.7, 10), ("Broadsword", 35.4, 10), ("Longsword", 28.0, 12),
    ("Viking Sword", 24.3, 14), ("Bone Harvester", 33.0, 10), ("Crescent Blade", 45.0, 14),
    ("Kama", 40.0, 14), ("Sai", 50.0, 12), ("Tekagi", 55.0, 12), ("Wakizashi", 50.0, 8),
    ("Daisho", 60.0, 15), ("No-Dachi", 75.0, 18), ("Lajatang", 80.0, 25),
    ("Bloodblade", 44.1, 8), ("Elven Machete", 70.0, 14), ("Elven Spellblade", 70.0, 14),
    ("Leafblade", 70.0, 12), ("Rune Blade", 70.0, 15), ("Radiant Scimitar", 75.0, 15),
    ("Assassin Spike", 70.0, 9), ("War Cleaver", 70.0, 18), ("Shuriken", 45.0, 5),
    # axes
    ("Axe", 34.2, 14), ("Battle Axe", 30.5, 14), ("Double Axe", 29.3, 12),
    ("Executioner's Axe", 34.2, 14), ("Large Battle Axe", 28.0, 12),
    ("Two Handed Axe", 33.0, 16), ("War Axe", 39.1, 16), ("Ornate Axe", 70.0, 18),
    # polearms
    ("Bardiche", 31.7, 18), ("Bladed Staff", 40.0, 12), ("Double Bladed Staff", 45.0, 16),
    ("Dual Pointed Spear", 47.0, 12), ("Halberd", 39.1, 20), ("Lance", 48.0, 20),
    ("Pike", 47.0, 12), ("Scythe", 39.0, 14), ("Short Spear", 45.3, 6),
    ("Spear", 49.0, 12), ("War Fork", 42.9, 12),
    # bashing
    ("Diamond Mace", 70.0, 20), ("Hammer Pick", 34.2, 16), ("Mace", 14.5, 6),
    ("Maul", 19.4, 10), ("Scepter", 21.6, 10), ("War Hammer", 34.2, 16),
    ("War Mace", 28.0, 14),
    # throwing
    ("Boomerang", 75.0, 5), ("Cyclone", 75.0, 9), ("Soul Glaive", 75.0, 9),
]

OTHER_NAMES = """Britches of Warding|Dragon Barding Deed|Gargish Amulet|Gargish Platemail Arms|
Gargish Platemail Chest|Gargish Platemail Kilt|Gargish Platemail Leggings|Dual Short Axes|
Gargish Axe|Gargish Battle Axe|Guardian Axe|Heavy Ornate Axe|Singing Axe|Thundering Axe|
Disc Mace|Emerald Mace|Gargish Maul|Gargish Tessen|Gargish War Hammer|Ruby Mace|Sapphire Mace|
Shard Thrasher|Silver-Etched Mace|Tessen|Adventurer's Machete|Bone Machete|Butcher's War Cleaver|
Charged Assassin Spike|Cold Forged Blade|Corrupted Rune Blade|Darkglow Scimitar|Diseased Machete|
Dread Sword|Fiery Spellblade|Gargish Bone Harvester|Gargish Dagger|Gargish Daisho|Gargish Katana|
Gargish Kryss|Gargish Talwar|Gargish Tekagi|Icy Scimitar|Icy Spellblade|Knight's War Cleaver|
Leafblade of Ease|Luckblade|Luminous Rune Blade|Machete of Defense|Mage's Rune Blade|
Magekiller Assassin Spike|Magekiller Leafblade|Orcish Machete|Overseer Sundered Blade|
Rune Blade of Knowledge|Rune Carving Knife|Runesabre|Serrated War Cleaver|Spellblade of Defense|
True Assassin Spike|True Leafblade|True Radiant Scimitar|True Spellblade|True War Cleaver|
Twinkling Scimitar|Wounding Assassin Spike|Cannonball|Grapeshot|Carronade|Culverin|
Gemmed Circlet|Crushed Glass|Dragon Breastplate|Dragon Gloves|Dragon Helm|Dragon Leggings|
Dragon Sleeves|Gloves of Feudal Grip|Metal Keg|Powdered Iron|Gargish Bardiche|Gargish Lance|
Gargish Pike|Gargish Scythe|Gargish War Fork|Gargish Chaos Shield|Gargish Kite Shield|
Gargish Order Shield|Shortblade"""

# smith's hammer, tongs, sledge hammer art; names are checked too
TOOL_GRAPHICS = (0x13E3, 0x13E4, 0x0FBB, 0x0FBC, 0x0FB4, 0x0FB5)
TOOL_WORDS = ("smith's hammer", "smith hammer", "tongs", "sledge", "hephaestus")
SMELT_BUTTONS = (1 + 6 + 20 * 1, 14)    # 27 on UOAlive; 14 is the OSI/RunUO id


class Smith(C.Trainer):
    NAME = NAME
    SKILL = "Blacksmithy"
    GUMP_WORD = "blacksmith"
    OLD = "SmithTrainer"
    MAT = "ingots"
    SCAN = False                       # fixed buttons (CANDIDATES), the menu is never read
    SPAN = 50.0
    USES_INGOT_BOX = True
    BOX_TEXT = None
    TOOL_KINDS = ["tongs", "smith_hammer"]
    TOOL_TEXT = "smith's hammers / tongs"
    BACK_LABEL = "Smelted"
    CANDIDATES = CANDIDATES
    OTHER_NAMES = OTHER_NAMES
    EXTRA_DEFAULTS = {"restock": 300, "smelt": 1, "smelt_btn": 0,
                      "salvage_bag": C.Trainer.SALVAGE_BAG_DEFAULT, "salvage_at": 10,
                      "smithy_x": 0, "smithy_y": 0}
    HINT = "Stand at an anvil and a forge. Items picked for fewest ingots / gain"

    def is_tool(self, it):
        n = C.name_of(it)
        if "war hammer" in n:
            return False
        return C.g_of(it) in TOOL_GRAPHICS or any(w in n for w in TOOL_WORDS)

    def evaluate(self, key, skill, cap):
        lo, hi = self.item_range(key)
        if skill < lo or skill >= hi:
            return None
        p = self.raw_p(key, skill)
        ing = self.items[key]["cost"]
        refund = ing // 2 if self.cfg["smelt"] else 0
        cost = p * (ing - refund) + (1 - p) * max(1, ing // 2)
        return cost / self.gain_chance(p, skill, cap), p, cost

    def model_sig(self):
        return self.cfg["smelt"]

    def craft_text_check(self, key, text):
        if ("anvil" in text and "forge" in text) or API.InJournal("anvil and a forge"):
            self.halt("You must stand near an anvil and a forge.")

    def toggles(self):
        return C.Trainer.toggles(self) + [("Smelt", self.cfg["smelt"], self._flip("smelt"))]

    def on_flip(self, key):
        if key == "smelt" and self.cfg["smelt"]:
            self.cfg["smelt_btn"] = 0           # find the button again
            self.save_cfg()

    def back_value(self):
        return "%d" % self.session["refund"]

    # ----- salvage bag + smithy -----
    def smithy_set(self):
        return bool(self.cfg["smithy_x"] or self.cfg["smithy_y"])

    def before_salvage(self):
        """Salvaging ingots needs a forge: walk to the Smithy first (when set)."""
        if self.smithy_set() and not self.walk_to_spot(self.cfg["smithy_x"],
                                                       self.cfg["smithy_y"], "Smithy"):
            self.halt("Can't reach the Smithy.")

    def before_restock(self, need):
        self.flush_salvage()

    def salvage_left(self, left, got):
        if got <= 0 and (API.InJournal("forge") or not self.smithy_set()):
            self.halt("The salvage bag smelted nothing: stand near a forge, "
                      "or set the Smithy ('Here' while standing at it).")
        C.Trainer.salvage_left(self, left, got)

    def set_smithy_here(self):
        p = API.Player
        self.cfg["smithy_x"], self.cfg["smithy_y"] = int(p.X), int(p.Y)
        self.save_cfg()
        C.msg("Smithy set at %d, %d." % (int(p.X), int(p.Y)), 66)
        core.request_redraw()

    def clear_smithy(self):
        self.cfg["smithy_x"] = self.cfg["smithy_y"] = 0
        self.save_cfg()
        core.request_redraw()

    def fields(self):
        return C.Trainer.fields(self) + [("salvage_at", "Salvage at", "i")]

    def validate(self, new):
        bad = C.Trainer.validate(self, new)
        new["salvage_at"] = max(1, min(50, new["salvage_at"]))
        return bad

    def pick_rows(self, ui):
        C.Trainer.pick_rows(self, ui)
        self.salvage_pick_row(ui)
        on = self.smithy_set()
        ui.pick_row("Smithy: %s" % (("%d, %d" % (self.cfg["smithy_x"], self.cfg["smithy_y"]))
                                    if on else "none (salvage where you stand)"), on,
                    self.set_smithy_here, self.clear_smithy, "Here")

    def dispose(self, key, items):
        if not items:
            return
        if self.cfg["smelt"] and self.bag_add(key, items):
            return                              # salvaged in batches by the bag
        if self.cfg["smelt"]:
            self.set_status("Running", "Smelting")
            if self.smelt(items):
                return
            C.err("Smelting didn't work: turned off, items go to the trash.")
            self.cfg["smelt"] = 0
            self.save_cfg()
            core.request_redraw()
        self.keep_trash(items)

    def smelt(self, items):
        """Smelts crafted items back into ingots. False if smelting doesn't work."""
        for it in items:
            if not C.item_ok(it.Serial):
                continue
            buttons = [int(self.cfg["smelt_btn"])] if self.cfg["smelt_btn"] else list(SMELT_BUTTONS)
            done = False
            for b in buttons:
                self.pump()
                gid = self.gump.open(self, self.tool())
                if not gid:
                    return False
                have = C.ingots()
                if API.HasTarget():
                    API.CancelTarget()
                if not core.reply_gump(b, gid):     # no such button: never pressed
                    continue
                if not API.WaitForTarget("any", 3):
                    self.gump.wait_for(self, 2)
                    continue
                API.Target(int(it.Serial))
                self.wait(0.4)
                self.gump.wait_for(self, 4)
                self.wait(0.3)
                got = C.ingots() - have
                if got > 0 or not C.item_ok(it.Serial):
                    if not self.cfg["smelt_btn"]:
                        self.cfg["smelt_btn"] = b
                        self.save_cfg()
                        C.msg("Smelt button: %d" % b, 66)
                    got = max(0, got)
                    self.session["refund"] += got
                    self.session["mat"] -= got
                    self.totals["refund"] += got
                    self.totals["mat"] -= got
                    done = True
                elif API.HasTarget():
                    API.CancelTarget()
                break
            if not done:
                return False
        return True


T = Smith()


def load():
    T.load()
    globals().update(C.module_api(T, "cr_smith"))
