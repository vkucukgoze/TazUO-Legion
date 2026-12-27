import API
import time

# Arms Lore Trainer: press play, click a weapon or armor piece in your backpack.
# Uses Arms Lore on it until the skill reaches your cap.

SKILL = "Arms Lore"
PICK = "a weapon or armor piece"
COOLDOWN = 1.0        # seconds between uses, counted from the last use
RETRY_DELAY = 0.25    # used it too early: try again after this long

TOO_EARLY = "to use another skill"
BAD_ITEM = ["neither weapon nor armor", "too far away", "cannot be seen", "see it well enough"]


def ask_item():
    API.SysMsg(SKILL + ": target " + PICK + ".", 88)
    return API.RequestTarget(30)


def capped():
    s = API.GetSkill(SKILL)
    return bool(s) and s.Cap > 0 and s.Value >= s.Cap


item = 0
while not API.StopRequested:
    if capped():
        API.SysMsg(SKILL + " training complete!", 68)
        break

    if not item or not API.FindItem(item):
        item = ask_item()
        if not item:
            API.SysMsg(SKILL + ": no item picked, stopping.", 33)
            break
        continue

    if API.HasTarget():
        API.CancelTarget()
    API.ClearJournal()
    used = time.time()
    API.UseSkill(SKILL)

    # Wait for the cursor, or for the server to say it is too early.
    while not API.StopRequested and time.time() < used + 2.0:
        if API.HasTarget() or API.InJournal(TOO_EARLY):
            break
        API.Pause(0.05)

    if not API.HasTarget():
        API.Pause(RETRY_DELAY)
        continue

    API.Target(item)
    API.Pause(max(0.3, used + COOLDOWN - time.time()))
    if API.InJournalAny(BAD_ITEM):
        item = 0          # ask for another one
