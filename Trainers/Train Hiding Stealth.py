import API
import time

# Hiding & Stealth Trainer (TazUO port of the UOAlive Razor script)
#
# - Hiding below STEALTH_MIN_HIDING: trains Hiding only.
# - From there on: hide, then Stealth, each as soon as the skill timer allows.
# - Hiding capped: stays hidden after a good Stealth and goes straight for the next.
# - Stealth capped: trains Hiding only until it is capped too.
#
# --- ARMOR ---
# Heavier armor makes Stealth harder. The script wears / takes off armor from
# your backpack so that about 60% of the tries succeed (50-70% is left alone).
# Keep some studded, bone, ring, chain or plate pieces in the backpack for that.
# Armor with the Mage Armor property does not count for Stealth.
# ---------------------------------------

MAX_HIDING = 120.0
MAX_STEALTH = 120.0
STEALTH_MIN_HIDING = 100.0
AUTO_ARMOR = True        # False = never touch your armor
TARGET_RATE = 0.60       # share of Stealth tries that should succeed
SKILL_COOLDOWN = 10.05   # server skill timer in seconds, counted from the last use
RETRY_DELAY = 0.25       # used a skill too early: try again after this long
MOVE_DELAY = 0.9         # pause between two armor moves
ADVISORY_EVERY = 10

TOO_EARLY = "to use another skill"
HIDE_OK = "You have hidden yourself well"
HIDE_BLOCKED = ["You can't seem to hide right now", "You are busy doing something else"]
HIDE_FAIL = ["You fail to hide", "You can't seem to hide"]
STEALTH_OK = ["You begin to move quietly", "Now counting stealth steps"]
STEALTH_FAIL = ["You fail in your attempt to move", "You must hide first",
                "You are not hidden well enough", "You cannot use this"]
TOO_HEAVY = "wearing this much armor"

# Stealth penalty per armor type and body slot (stock server rules). Leather has
# none there; the 0.5 only makes it the last choice when nothing heavier is left.
SLOTS = ("Neck", "Gloves", "Helmet", "Arms", "Pants", "Torso")
SLOT_BY_LAYER = {10: "Neck", 7: "Gloves", 6: "Helmet", 19: "Arms", 4: "Pants", 13: "Torso"}
PENALTY = {
    "leather": (0.5, 0.5, 0.5, 0.5, 0.5, 0.5),
    "studded": (2, 2, 0, 4, 6, 10),
    "bone":    (0, 5, 10, 10, 15, 25),
    "ring":    (0, 5, 0, 10, 15, 25),
    "chain":   (0, 0, 10, 0, 15, 25),
    "plate":   (5, 5, 10, 10, 15, 25),
    "dragon":  (0, 5, 10, 10, 15, 25),
}
# Words in the client's own item names, first match wins ("" = no penalty).
MATERIAL_WORDS = (
    ("elven plate", ""), ("elven arm plate", ""), ("woodland", ""),
    ("stud", "studded"), ("hide ", "studded"),
    ("bone", "bone"), ("orc helm", "bone"),
    ("ringmail", "ring"), ("chainmail", "chain"), ("mail hatsuburi", "chain"),
    ("dragon ", "dragon"), ("plate", "plate"),
    ("close helm", "plate"), ("close_helm", "plate"), ("norse helm", "plate"),
    ("bascinet", "plate"), ("winged helm", "plate"), ("raven helm", "plate"),
    ("vulture helm", "plate"), ("kabuto", "plate"), ("circlet", "plate"),
    ("leather", "leather"),
)

ready_at = 0.0          # when the server accepts the next skill
recent = []             # Stealth results since the last armor change
penalty_cache = {}      # serial -> penalty
unusable = set()        # pieces you cannot wear, slots that would not empty
armor = {"shift": 0.0, "limit": 41.0, "worn": 0.0, "most": 0.0, "told": None,
         "limit_known": False}


def skill_value(name):
    s = API.GetSkill(name)
    return s.Value if s else 0.0


def skill_target(name, max_val):
    # Stop at the lower of the script's max and the character's real cap.
    s = API.GetSkill(name)
    if s and s.Cap > 0:
        return min(max_val, s.Cap)
    return max_val


def hidden():
    return bool(API.Player.IsHidden)


def wait_for(check, seconds):
    end = time.time() + seconds
    while not API.StopRequested:
        if check():
            return True
        if time.time() >= end:
            return False
        API.Pause(0.1)
    return False


def reveal():
    if hidden():
        API.Msg("Boo!")
        wait_for(lambda: not hidden(), 1.0)


def wait_ready():
    """Wait until the server accepts a skill again."""
    while not API.StopRequested:
        left = ready_at - time.time()
        if left <= 0:
            return
        API.Pause(min(left, 0.5))


def use_skill(name, answers):
    """Use a skill the moment it is allowed. Returns the server's answer or None."""
    global ready_at
    texts = answers + [TOO_EARLY]
    while not API.StopRequested:
        wait_ready()
        if API.StopRequested:
            break
        API.ClearJournal()
        before = skill_value(name)
        sent = time.time()
        API.UseSkill(name)
        wait_for(lambda: API.InJournalAny(texts), 1.5)
        if API.InJournal(TOO_EARLY):
            # A refused try does not restart the timer, so just try again.
            ready_at = time.time() + RETRY_DELAY
            continue
        ready_at = sent + SKILL_COOLDOWN
        API.Pause(0.1)
        after = skill_value(name)
        if after > before:
            API.SysMsg("[GAINED %s] +%.1f -> New Total: %.1f" % (name.upper(), after - before, after), 63)
        for text in answers:
            if API.InJournal(text):
                return text
        return None
    return None


def use_hiding():
    """Use Hiding once. Returns True if now hidden."""
    global ready_at
    answer = use_skill("Hiding", [HIDE_OK] + HIDE_BLOCKED + HIDE_FAIL)
    if answer in HIDE_BLOCKED:
        ready_at = time.time() + 2.0      # the server sets no timer for these
        return False
    if answer in HIDE_FAIL:
        return False
    return wait_for(hidden, 1.0)


# ---------------------------------------------------------
# ARMOR
# ---------------------------------------------------------
def slot_and_material(item):
    data = item.GetItemData()
    if not data:
        return None, None
    slot = SLOT_BY_LAYER.get(int(data.Layer))
    name = str(data.Name or "").lower()
    if name.startswith("gargoyle") and not API.Player.IsGargoyle:
        return slot, None
    if name == "helmet":
        return slot, "plate"
    for word, material in MATERIAL_WORDS:
        if word in name:
            return slot, material
    return slot, None


def penalty_of(item, slot, material):
    if not material:
        return 0.0
    serial = int(item.Serial)
    if serial not in penalty_cache:
        props = str(item.NameAndProps(True, 2) or "").lower()
        value = float(PENALTY[material][SLOTS.index(slot)])
        if "mage armor" in props:
            value = 0.0
        if not props:
            return value                  # tooltip not here yet: ask again next time
        penalty_cache[serial] = value
    return penalty_cache[serial]


def look_at_armor():
    """Returns ({slot: (serial, penalty)}, {slot: {penalty: serial}}): worn, in the pack."""
    worn = {}
    pack = dict((slot, {}) for slot in SLOTS)
    for slot in SLOTS:
        item = API.FindLayer(slot)
        if item:
            worn[slot] = (int(item.Serial), penalty_of(item, slot, slot_and_material(item)[1]))
    for item in API.ItemsInContainer(API.Backpack, True) or []:
        if int(item.Serial) in unusable:
            continue
        slot, material = slot_and_material(item)
        if slot and material:
            pack[slot].setdefault(penalty_of(item, slot, material), int(item.Serial))
    return worn, pack


def best_set(worn, pack, goal, limit):
    """The set closest to the wanted penalty, with as few changes as possible.
    Returns (penalty, {slot: serial to wear, or 0 to take off})."""
    sets = {0.0: {}}
    for slot in SLOTS:
        serial, now = worn.get(slot, (0, 0.0))
        options = [(now, None)]
        if slot not in unusable:
            if now > 0:
                options.append((0.0, 0))
            options += [(p, s) for p, s in pack[slot].items() if p > 0 and p != now]
        grown = {}
        for total, changes in sets.items():
            for value, change in options:
                new = dict(changes)
                if change is not None:
                    new[slot] = change
                key = total + value
                if key not in grown or len(new) < len(grown[key]):
                    grown[key] = new
        sets = grown
    allowed = [t for t in sets if t <= limit] or [min(sets)]
    best = min(allowed, key=lambda t: abs(t - goal) + 0.05 * len(sets[t]))
    armor["most"] = max(allowed)
    return best, sets[best]


def on_slot(slot):
    item = API.FindLayer(slot)
    return int(item.Serial) if item else 0


def move_piece(action, done):
    """Move one piece, retrying once if the server was not ready for it."""
    for attempt in range(2):
        if API.StopRequested:
            return False
        action()
        ok = wait_for(done, 1.5)
        API.Pause(MOVE_DELAY)
        if ok:
            return True
    return False


def wear(changes):
    """Carry out the changes. Returns the number of pieces moved."""
    moved = 0
    for slot in SLOTS:
        if slot not in changes or API.StopRequested:
            continue
        old, new = on_slot(slot), changes[slot]
        if old:
            if not move_piece(lambda: API.MoveItem(old, API.Backpack), lambda: on_slot(slot) != old):
                if not API.StopRequested:
                    unusable.add(slot)
                    API.SysMsg("[ARMOR] Could not take off the %s piece, leaving it on." % slot, 33)
                continue
            moved += 1
        if new:
            if move_piece(lambda: API.EquipItem(new), lambda: on_slot(slot) == new):
                moved += 1
            elif not API.StopRequested:
                unusable.add(new)
                item = API.FindItem(new)
                API.SysMsg("[ARMOR] Cannot wear %s, skipping it." % (item.Name if item else "a piece"), 33)
                if old and API.FindItem(old):
                    move_piece(lambda: API.EquipItem(old), lambda: on_slot(slot) == old)
    return moved


def suit_armor():
    """Wear what fits the current Stealth level. Runs while the skill timer counts down."""
    if not AUTO_ARMOR:
        return
    # Stock rule: success = (Stealth + 20 - 2 * penalty) / 80, solved for the penalty.
    goal = (skill_value("Stealth") + 20.0 - 80.0 * TARGET_RATE) / 2.0 + armor["shift"]
    worn, pack = look_at_armor()
    now = sum(p for s, p in worn.values())
    armor["worn"] = now
    total, changes = best_set(worn, pack, goal, armor["limit"])
    if now <= armor["limit"]:
        if abs(now - goal) <= 4.0:
            armor["told"] = None
            return
        if abs(now - goal) - abs(total - goal) < 1.5:
            if goal > now and armor["told"] != "heavier" and now < armor["limit"] - 4.0:
                armor["told"] = "heavier"
                API.SysMsg("[ARMOR] Stealth is getting too easy: put heavier armor in your backpack.", 33)
            return
    if not changes:
        return
    API.SysMsg("[ARMOR] Changing %d piece(s): Stealth penalty %.0f -> %.0f" % (len(changes), now, total), 88)
    if wear(changes):
        del recent[:]
        armor["worn"] = sum(p for s, p in look_at_armor()[0].values())


def learn_from(success):
    """The shard's own armor rules may differ, so follow the real success rate."""
    recent.append(success)
    n = len(recent)
    rate = sum(1 for r in recent if r) / float(n)
    too_easy = (n >= 8 and rate == 1.0) or (n >= 20 and rate > 0.75)
    too_hard = (n >= 8 and rate == 0.0) or (n >= 20 and rate < 0.40)
    if too_easy and armor["most"] > armor["worn"]:
        armor["shift"] = min(20.0, armor["shift"] + 4.0)
    elif too_easy and not armor["limit_known"] and armor["worn"] > armor["limit"] - 5.0:
        armor["limit"] += 4.0             # still easy at the stock maximum: allow more
    elif too_hard and armor["worn"] > 0:
        armor["shift"] = max(-20.0, armor["shift"] - 4.0)
    if too_easy or too_hard or n >= 20:
        del recent[:]


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------
API.SysMsg("==========================================", 88)
API.SysMsg("[Macro Started] Hiding & Stealth Trainer Active", 68)
API.SysMsg("==========================================", 88)

stealth_attempts = 0
stealth_successes = 0

while not API.StopRequested:
    hiding_val = skill_value("Hiding")
    stealth_val = skill_value("Stealth")
    hiding_done = hiding_val >= skill_target("Hiding", MAX_HIDING)
    stealth_done = stealth_val >= skill_target("Stealth", MAX_STEALTH)

    if hiding_done and stealth_done:
        API.SysMsg("==========================================", 68)
        API.SysMsg("Hiding and Stealth training complete!", 33)
        API.SysMsg("==========================================", 68)
        break

    # MODE 1: HIDING ONLY (Stealth capped, or Hiding still too low)
    if stealth_done or hiding_val < STEALTH_MIN_HIDING:
        reveal()
        use_hiding()
        continue

    # MODE 2: HIDING + STEALTH, one skill use per round
    suit_armor()
    wait_ready()
    if API.StopRequested:
        break
    if not hidden():
        use_hiding()
        continue

    answer = use_skill("Stealth", STEALTH_OK + [TOO_HEAVY] + STEALTH_FAIL)
    if answer == TOO_HEAVY:
        if armor["worn"] <= 0:
            API.SysMsg("[ARMOR] The server says your armor is too heavy: take some off by hand.", 33)
        armor["limit"] = max(0.0, armor["worn"] - 1.0)
        armor["limit_known"] = True
        wait_for(lambda: not hidden(), 1.0)
        continue
    if answer is None or answer == "You must hide first":
        continue

    success = answer in STEALTH_OK
    learn_from(success)
    stealth_attempts += 1
    if success:
        stealth_successes += 1
    pct = (stealth_successes * 100.0) / stealth_attempts
    API.SysMsg("[Stealth Tracker] Attempt %d/%d | Current Avg: %.0f%%" % (stealth_attempts, ADVISORY_EVERY, pct), 88)
    if stealth_attempts >= ADVISORY_EVERY:
        stealth_attempts = 0
        stealth_successes = 0

    if not success:
        wait_for(lambda: not hidden(), 1.0)   # a failed try reveals you
    elif not hiding_done:
        reveal()                              # hide again: that trains Hiding too
