# Just press play near some blue's

import time
import random
import API

DELAY = 13

customerMessages = [
    "You look rich...",
    "They seem wealthy.",
    "They definitely have deep pockets.",
    "Must be nice to have that kind of money.",
    "You can just tell they come from money.",
    "They're living pretty comfortably, huh?",
    "Looks like they aren't hurting for cash.",
    "They've got that high-roller look.",
    "You look like a million coins.",
    "They give off major luxury vibes.",
    "Must be rolling in it.",
    "They clearly aren't checking the price tags."
]

nextScan = time.time()
nextMsg = 0

beggedHash = set()
beggedMobs = {}

# ----------------------------- window ----------------------------------------
# style "A Midnight", compact: solid background, 12-unit text = 18px at 100%,
# per-window scale (-/+ top right, saved per character).
BG, C_BORDER, C_ROW, C_INPUT = "#0F1216", "#2C3542", "#1A1F26", "#080A0D"
C_TITLE, C_TEXT, C_HEAD, C_DIM, C_GOOD, C_WARN = \
    "#FFFFFF", "#F2F4F7", "#5AB0FF", "#AEB9C7", "#6FD39A", "#F0B050"
C_BTN, C_BTN_BORDER, C_BTN_TEXT = "#2B3440", "#46566B", "#FFFFFF"
C_ON, C_OFF, C_ARM = "#2E8B57", "#8B2E2E", "#B8741A"
C_BAR_BG, C_BAR_FG = "#2A2F36", "#3FA9F5"

SCALE_MIN, SCALE_MAX, SCALE_STEP = 60, 160, 10
KEY_SCALE = "BeggingTrainer:Scale"
KEY_POS = "BeggingTrainer:Pos"
W = 300
PAD = 8
BASE = 18.0 / 12.0    # 100% = 18px text
UI = {"g": None, "scale": 100, "pos": (300, 300), "rebuild": False}


def pget(key, default):
    try:
        v = API.GetPersistentVar(key, "", API.PersistentVar.Char)
        return default if v in (None, "") else v
    except:
        return default


def pset(key, val):
    try:
        API.SavePersistentVar(key, str(val), API.PersistentVar.Char)
    except:
        pass


def S(v):
    """Layout is written in units; S() turns units into pixels at the window scale."""
    return int(round(v * int(UI["scale"]) / 100.0 * BASE))


def _fill(g, x, y, w, h, color):
    b = API.Gumps.CreateGumpColorBox(1.0, color)
    b.SetRect(S(x), S(y), S(w), S(h))
    g.Add(b)
    return b


def _label(g, text, x, y, size=12, color=C_TEXT, w=None, align="left"):
    if w is None:
        c = API.Gumps.CreateGumpTTFLabel(str(text) or " ", S(size), color)
        c.SetPos(S(x), S(y))
    else:
        c = API.Gumps.CreateGumpTTFLabel(str(text) or " ", S(size), color,
                                         aligned=align, maxWidth=S(w))
        c.SetRect(S(x), S(y), S(w), S(size + 4))
    try:
        c.SetAcceptMouseInput(False)
    except:
        pass
    g.Add(c)
    return c


def _button(g, text, x, y, w, h, cb, color=None):
    _fill(g, x, y, w, h, C_BTN_BORDER)
    face = _fill(g, x + 0.6, y + 0.6, w - 1.2, h - 1.2, color or C_BTN)
    _label(g, text, x, y + (h - 12) / 2.0 - 1.5, 12, C_BTN_TEXT, w, "center")
    API.Gumps.AddControlOnClick(face, cb)
    return face


def change_scale(step):
    new = max(SCALE_MIN, min(SCALE_MAX, int(UI["scale"]) + step * SCALE_STEP))
    if new == int(UI["scale"]):
        return
    UI["scale"] = new
    pset(KEY_SCALE, new)
    UI["rebuild"] = True            # pump() rebuilds; never dispose a window inside its own click


def load_ui():
    try:
        s = int(float(pget(KEY_SCALE, "100")))
    except:
        s = 100
    s = SCALE_MIN + int(round((s - SCALE_MIN) / float(SCALE_STEP))) * SCALE_STEP
    UI["scale"] = max(SCALE_MIN, min(SCALE_MAX, s))
    p = pget(KEY_POS, "")
    if "," in p:
        try:
            x, y = p.split(",", 1)
            UI["pos"] = (int(x), int(y))
        except:
            pass


def window_open():
    g = UI["g"]
    try:
        return g is not None and not g.IsDisposed
    except:
        return False


def save_pos():
    if window_open():
        try:
            p = (int(UI["g"].GetX()), int(UI["g"].GetY()))
            if p != UI["pos"]:
                UI["pos"] = p
                pset(KEY_POS, "%d,%d" % p)
        except:
            pass


class InfoGump:
    gump : API.ApiUiGump
    label : API.ApiUiTextBox

    def __init__(self):
        self.gump = None
        self.label = None
        self.text = "Get close to a beggable target"

    def create(self):
        G = API.Gumps
        g = G.CreateGump(True, True, False)
        edge = G.CreateGumpColorBox(1.0, C_BORDER)
        g.Add(edge)
        bg = G.CreateGumpColorBox(1.0, BG)
        g.Add(bg)
        inner = W - 2 * PAD
        y = PAD
        _label(g, "Begging Trainer", PAD, y, 15, C_TITLE)
        # scale control, top right:  [-] 100% [+]
        _button(g, "-", W - PAD - 84, y, 22, 20, lambda: change_scale(-1))
        _label(g, "%d%%" % int(UI["scale"]), W - PAD - 60, y + 2, 11, C_DIM, 36, "center")
        _button(g, "+", W - PAD - 22, y, 22, 20, lambda: change_scale(1))
        y += 24
        _fill(g, PAD, y, inner, 20, C_ROW)
        self.label = _label(g, self.text, PAD + 4, y + 3, 12, C_GOOD, inner - 8)
        y += 20 + PAD
        edge.SetRect(0, 0, S(W), S(y))
        bg.SetRect(1, 1, S(W) - 2, S(y) - 2)
        g.SetRect(int(UI["pos"][0]), int(UI["pos"][1]), S(W), S(y))   # screen position is not scaled
        G.AddGump(g)
        self.gump = g
        UI["g"] = g

    def rebuild(self):
        save_pos()
        old = self.gump
        UI["g"] = None
        try:
            if old is not None and not old.IsDisposed:
                old.Dispose()
        except:
            pass
        self.create()

    def update_status(self, text):
        self.text = text
        try:
            self.label.SetText(text)
        except Exception:
            try:
                self.label.Text = text
            except Exception:
                pass

load_ui()
infoGump : InfoGump = InfoGump()
infoGump.create()
_nextPos = [0.0]


def pump():
    try:
        API.ProcessCallbacks()
    except:
        pass
    if UI["rebuild"]:
        UI["rebuild"] = False
        infoGump.rebuild()
    if time.time() >= _nextPos[0]:
        _nextPos[0] = time.time() + 1.0
        save_pos()


def wait(seconds):
    end = time.time() + seconds
    while True:
        pump()
        left = end - time.time()
        if left <= 0 or API.StopRequested:
            return
        API.Pause(min(0.05, left))


def beg(mob):
    global nextScan
    global beggedHash
    global beggedMobs
    global infoGump

    if time.time() < nextScan or mob.Distance > 2:
        return

    API.UseSkill("Begging")
    API.WaitForTarget()
    if API.HasTarget():
        API.Target(mob)
        nextScan = time.time() + DELAY
        beggedHash.add(mob.Serial)
        beggedMobs[mob.Serial] = time.time()
        mob.SetOutlineColor("#883333")


while not API.StopRequested:
    pump()
    now = time.time()
    if time.time() >= nextScan:
        infoGump.update_status("Searching for rich clients...")
        mobs = API.NearestMobiles([API.Notoriety.Innocent], 15)
        sendMessages = False
        if nextMsg < now:
            sendMessages = True
            nextMsg = now + 3

        if mobs:
            for m in mobs:
                if m.Serial not in beggedHash:
                    if sendMessages:
                        API.HeadMsg(random.choice(customerMessages), m.Serial, 32)
                        m.SetOutlineColor("#229933")
                    if m.Distance < 3:
                        beg(m)
                        break
                    else:
                        API.PathfindEntity(m, 2, True, 5)
                        beg(m)
                        break
    else:
        infoGump.update_status(f"Waiting {(nextScan - time.time()):.1f} more seconds to try again...")

    clear = time.time() - 60
    pop = []

    if beggedHash:
        for mobSerial, timestamp in beggedMobs.items():
            if timestamp < clear:
                pop.append(mobSerial)

        for mobSerial in pop:
            beggedMobs.pop(mobSerial)
            beggedHash.remove(mobSerial)

    wait(0.5)

