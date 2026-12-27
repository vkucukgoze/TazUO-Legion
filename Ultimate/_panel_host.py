# ============================================================================
# _panel_host.py - the ONE main loop + all gumps, started by Ultimate.py
#
#   run(API, folder, loader)
#
# * Loads every module (_Tamer, _Healer, _Bard, _Melee). The master menu turns each one
#   ON/OFF: an OFF module has no tasks in the loop, no hotkeys, no windows.
# * All tasks of the ON modules are ONE list sorted by priority. Every pass:
#     cursor prompts (core.tick) -> your clicks/hotkeys -> tasks, top to bottom.
#   A task starts when the channels it needs are free, so a more urgent task
#   always gets a free channel first, and tasks on different channels (pet
#   bandage + provocation + a heal spell) still run at the same time.
# * Windows:
#     Ultimate  - master menu: module ON/OFF, All ON/OFF, scale, status.
#                 Closing it stops the script.
#     <module>  - its main menu: global ON/OFF (Healer, Bard), the buttons you
#                 picked, an info line, "Options". Closing it turns the module OFF.
#     Options   - the module's full menu, "Main menu" (pick its buttons) and
#                 "Keys" (hotkeys). Closing it only hides it.
#     Crafting  - a module with build_menu() (Tailoring, Carpentry, Blacksmithy,
#                 Tinkering) draws its whole window itself instead. Its run is
#                 blocking: it turns the other modules OFF and calls pump_ui()
#                 (services["host"]["pump"]) to keep the windows alive.
# * Only one Ultimate may run (shared-var lock).
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
core = globals().get("core")
import os

MASTER_NAME    = "Ultimate"
# (name, file, master-menu heading, ON the first time). Order matters: Travel and
# Gathering must load before the gathering modules that use them.
MODULES        = [("Tamer", "_Tamer", "", True), ("Healer", "_Healer", "", True),
                  ("Bard", "_Bard", "", True), ("Melee", "_Melee", "", True),
                  ("Travel", "_Travel", "", True),         # background service, no window
                  ("Gathering", "_Gathering", "", True),   # background service, no window
                  ("Lumberjack", "_Lumberjack", "Gathering", False),
                  ("Mining", "_Mining", "Gathering", False),
                  ("Fishing", "_Fishing", "Gathering", False),
                  ("Crafting", "_Crafting", "", True),     # background service, no window
                  ("Tailoring", "_Tailoring", "Crafting", False),
                  ("Carpentry", "_Carpentry", "Crafting", False),
                  ("Blacksmithy", "_Blacksmithy", "Crafting", False),
                  ("Tinkering", "_Tinkering", "Crafting", False),
                  ("Bowcraft", "_Bowcraft", "Crafting", False)]

LOOP_SLEEP_S   = 0.1
UI_REFRESH_MS  = 400
POS_CHECK_MS   = 1000
LOCK_KEY       = "Panel:Lock:Ultimate"
LOCK_STALE_MS  = 3000
ROWS_PER_PAGE  = 12

# Layout units are drawn BASE times larger, so 12-unit text is 18px at 100%
# (style "A Midnight"). The scale setting is stored
# under a new key, so an old 150-175% setting does not blow the new size up.
BASE           = 18.0 / 12.0     # 100% = 18px text (the 90% of the first pass)
SCALE_KEY      = "ScaleV3"
SCALE_MIN, SCALE_MAX, SCALE_STEP = 60, 160, 10
SCALE_DEFAULT  = 100
MASTER_W       = 200
MAIN_W         = 190
OPT_W          = 300
SIDE_W         = 240
GUMP_X, GUMP_Y = 300, 200

BG, BG_ALPHA   = "#0F1216", 1.0
C_BORDER       = "#2C3542"
C_TITLE        = "#FFFFFF"
C_TEXT         = "#F2F4F7"
C_HEAD         = "#5AB0FF"
C_DIM          = "#AEB9C7"
C_ROW          = "#1A1F26"
C_SEL          = "#1F4A33"
C_BTN          = "#2B3440"
C_BTN_BORDER   = "#46566B"
C_BTN_TEXT     = "#FFFFFF"
ON_RGB         = (46, 139, 87)
OFF_RGB        = (139, 46, 46)
ARM_RGB        = (184, 116, 26)
TAB_RGB        = (47, 93, 138)
CHAR_W         = 0.56          # rough width of one character, in font sizes

TAB_MENU, TAB_KEYS = "Main menu", "Keys"


# ----------------------------- UI helper given to modules -------------------
_ui_warned = set()


def _hex(c):
    """(r, g, b) -> "#RRGGBB"; strings pass through."""
    if isinstance(c, tuple):
        return "#%02X%02X%02X" % (int(c[0]), int(c[1]), int(c[2]))
    return c


class _Missing(object):
    """Stands in for a control TazUO refused to create: every call is a no-op,
    so modules can keep calling SetText / SetProgress on it."""
    IsDisposed = True

    def __getattr__(self, name):
        return lambda *a, **k: None


class Ui(object):
    PAD, GAP = 8, 4
    ON, OFF, ARM = ON_RGB, OFF_RGB, ARM_RGB
    C_TEXT, C_DIM, C_HEAD, C_ROW, C_SEL, C_TITLE = C_TEXT, C_DIM, C_HEAD, C_ROW, C_SEL, C_TITLE

    def __init__(self, scale, hotkeys, width):
        self.scale = scale
        self.hotkeys = hotkeys
        self.W = width
        self.controls = []
        self.y = 8
        self.G = API.Gumps

    def S(self, v):
        return int(round(v * self.scale / 100.0 * BASE))

    def _make(self, what, factory):
        """TazUO sometimes hands back None for a new control (seen at startup).
        Try twice; on failure report it once and return None (the caller skips it)."""
        for _ in range(2):
            try:
                c = factory()
            except Exception:
                c = None
            if c is not None:
                return c
        if what not in _ui_warned:
            _ui_warned.add(what)
            try:
                API.SysMsg("Ultimate: TazUO did not create %s - skipped it" % what, 43)
            except:
                pass
        return None

    def _add(self, c, x, y, w=None, h=None):
        if c is None:
            return _Missing()
        try:
            if w is None:
                c.SetPos(self.S(x), self.S(y))
            else:
                c.SetRect(self.S(x), self.S(y), self.S(w), self.S(h))
        except Exception:
            return _Missing()
        self.controls.append(c)
        return c

    def click(self, ctl, cb):
        if isinstance(ctl, _Missing):
            return ctl
        try:
            self.G.AddControlOnClick(ctl, cb)
        except:
            pass
        return ctl

    def label(self, text, x, y, size=12, color=None, w=None, align="left"):
        """TTF text. With w: aligned ("left"/"center"/"right") inside w units."""
        text = str(text) or " "             # never an empty label
        color = color or C_TEXT
        if w is not None:                   # one line: cut what cannot fit (no wrapping)
            text = text[:max(1, int(w / (size * 0.5)))]
        if w is None:
            c = self._make("label '%s'" % text[:20],
                           lambda: self.G.CreateGumpTTFLabel(text, self.S(size), color))
        else:
            c = self._make("label '%s'" % text[:20],
                           lambda: self.G.CreateGumpTTFLabel(text, self.S(size), color,
                                                             aligned=align, maxWidth=self.S(w)))
        if c is None:                       # plain UO label as a fallback
            c = self._make("plain label '%s'" % text[:20],
                           lambda: self.G.CreateGumpLabel(text, 996))
            return self._add(c, x, y)
        if w is None:
            return self._add(c, x, y)
        return self._add(c, x, y, w, size + 4)

    def quiet(self, c):
        """Clicks pass through this label to what is under it."""
        try:
            c.SetAcceptMouseInput(False)
        except:
            pass
        return c

    def cell(self, name, value, x, y, w, h=20):
        """Row cell: name left (dim), value right (bright). Returns the value label."""
        self.box(x, y, w, h, C_ROW)
        ty = y + (h - 12) / 2.0 - 1
        self.quiet(self.label(name, x + 4, ty, 12, C_DIM, w - 8))
        return self.quiet(self.label(value, x + 4, ty, 12, C_TEXT, w - 8, "right"))

    def cells(self, pairs, cols=3, h=20):
        """[(name, value)] packed `cols` per row; returns the value labels in order."""
        out = []
        inner = self.W - 2 * self.PAD
        cw = (inner - (cols - 1) * self.GAP) / float(cols)
        for n, (name, value) in enumerate(pairs):
            out.append(self.cell(name, value, self.PAD + (n % cols) * (cw + self.GAP),
                                 self.y, cw, h))
            if n % cols == cols - 1 or n == len(pairs) - 1:
                self.y += h + 2
        if pairs:
            self.y += 2
        return out

    def box(self, x, y, w, h, color):
        color = _hex(color)
        return self._add(self._make("box", lambda: self.G.CreateGumpColorBox(1.0, color)),
                         x, y, w, h)

    def progress(self, x, y, w, h, value=100, maximum=100, bg="#3A1010", fg="#3FA845"):
        bar = self._make("progress bar", lambda: self.G.CreateGumpSimpleProgressBar(
            self.S(w), max(2, self.S(h)), bg, fg, value, maximum))
        return self._add(bar, x, y)

    def button(self, text, x, y, w, h, cb, rgb=None, action_id=None):
        """A drawn button: border + colored face + large TTF text. Long text
        shrinks to fit instead of wrapping."""
        text = str(text) or " "
        self.box(x, y, w, h, C_BTN_BORDER)
        b = self.box(x + 0.6, y + 0.6, w - 1.2, h - 1.2, rgb or C_BTN)
        if isinstance(b, _Missing):
            return b
        size = 12.0
        room = w - 5.0
        if len(text) * CHAR_W * size > room:
            size = max(8.0, room / (len(text) * CHAR_W))
        px = self.S(size)
        lbl = self._make("button text '%s'" % text[:20], lambda: self.G.CreateGumpTTFLabel(
            text, px, C_BTN_TEXT, aligned="center", maxWidth=self.S(w)))
        if lbl is not None:
            try:
                lbl.SetAcceptMouseInput(False)      # the click goes to the face
            except:
                pass
            self._add(lbl, x, y + (h - size) / 2.0 - 1.5, w, size + 4)
        if action_id and self.hotkeys.get(action_id):
            try:
                b.SetTooltip("Hotkey: %s" % self.hotkeys[action_id])
            except:
                pass
        self.click(b, cb)
        return b

    # ---- layout helpers (advance self.y) ----
    # Rows are 20-22 units with 2-3 unit gaps (compact "A Midnight" layout).
    def heading(self, text):
        self.label(text, self.PAD, self.y, 12, C_HEAD)
        self.y += 17

    def text_row(self, text, color=None):
        lbl = self.label(text, self.PAD, self.y, 11, color or C_DIM)
        self.y += 16
        return lbl

    def grid(self, items, cols=3, h=22):
        if not items:
            return
        gap = 3
        bw = (self.W - 2 * self.PAD - gap * (cols - 1)) / float(cols)
        for i, it in enumerate(items):
            text, cb = it[0], it[1]
            rgb = it[2] if len(it) > 2 else None
            aid = it[3] if len(it) > 3 else None
            c, r = i % cols, i // cols
            self.button(text, self.PAD + c * (bw + gap), self.y + r * (h + gap),
                        bw, h, cb, rgb, aid)
        self.y += ((len(items) + cols - 1) // cols) * (h + gap) + 2

    @staticmethod
    def toggle_item(label, on, cb, aid=None):
        """A grid item "<label>: ON/OFF" coloured ON/OFF."""
        return ("%s: %s" % (label, "ON" if on else "OFF"), cb, ON_RGB if on else OFF_RGB, aid)

    def toggles(self, items, cols=2):
        out = []
        for it in items:
            out.append(self.toggle_item(it[0], it[1], it[2], it[3] if len(it) > 3 else None))
        self.grid(out, cols)

    def stepper_at(self, name, value, minus_cb, plus_cb, x, w, h=22):
        """One stepper in w units at x: [name .. value][-][+] (does not move y)."""
        bw = 22
        cw = w - 2 * bw - 4
        self.cell(name, value, x, self.y, cw, h)
        self.button("-", x + cw + 2, self.y, bw, h, minus_cb)
        self.button("+", x + w - bw, self.y, bw, h, plus_cb)

    def steppers(self, items, cols=2, h=22):
        """[(name, value, minus_cb, plus_cb)] packed `cols` per row."""
        inner = self.W - 2 * self.PAD
        cw = (inner - (cols - 1) * self.GAP) / float(cols)
        for n, it in enumerate(items):
            self.stepper_at(it[0], it[1], it[2], it[3], self.PAD + (n % cols) * (cw + self.GAP),
                            cw, h)
            if n % cols == cols - 1 or n == len(items) - 1:
                self.y += h + 3
        if items:
            self.y += 2

    def stepper(self, text, minus_cb, plus_cb):
        """Full-width stepper: [text][-][+]."""
        bw = 22
        w = self.W - 2 * self.PAD - 2 * bw - 4
        self.box(self.PAD, self.y, w, 22, C_ROW)
        self.quiet(self.label(text, self.PAD + 4, self.y + 4, 12, C_TEXT, w - 8))
        self.button("-", self.PAD + w + 2, self.y, bw, 22, minus_cb)
        self.button("+", self.W - self.PAD - bw, self.y, bw, 22, plus_cb)
        self.y += 25

    def pick_row(self, text, selected, pick_cb, clear_cb, pick_text="Set"):
        """[text (green when set)][Set][X] - a target picker row."""
        sw = 40
        xw = 24 if clear_cb is not None else -2       # no X button: Set sits at the right edge
        w = self.W - 2 * self.PAD - sw - xw - 4
        self.box(self.PAD, self.y, w, 22, C_SEL if selected else C_ROW)
        self.quiet(self.label(text, self.PAD + 4, self.y + 4, 12, C_TEXT, w - 8))
        self.button(pick_text, self.PAD + w + 2, self.y, sw, 22, pick_cb)
        if clear_cb is not None:
            self.button("X", self.W - self.PAD - xw, self.y, xw, 22, clear_cb,
                        OFF_RGB if selected else None)
        self.y += 25

    def number_field(self, text, value, on_set, box_w=56):
        """Label + typed number box + Set button. on_set(int) gets the typed
        value when Set is clicked (bad input: a warning, nothing changes)."""
        bw = 40
        lw = self.W - 2 * self.PAD - box_w - bw - 4
        self.box(self.PAD, self.y, lw, 22, C_ROW)
        self.quiet(self.label(text, self.PAD + 4, self.y + 4, 12, C_DIM, lw - 8))
        self.box(self.PAD + lw + 2, self.y, box_w, 22, "#080A0D")   # input field
        tb = self._add(self._make("number box", lambda: self.G.CreateGumpTextBox(
            str(value), self.S(box_w), self.S(22), False, self.S(12))),
            self.PAD + lw + 5, self.y + 1)
        try:
            tb.NumbersOnly = True
        except:
            pass

        def _set():
            try:
                v = int(str(tb.Text or "").strip())
            except:
                API.SysMsg("Type a whole number", 33)
                return
            on_set(v)

        self.button("Set", self.W - self.PAD - bw, self.y, bw, 22, _set)
        self.y += 25
        return tb


# ----------------------------- state ----------------------------------------
G = {"scale": SCALE_DEFAULT, "pos": (GUMP_X, GUMP_Y), "gump": None, "sig": None,
     "status": None, "token": "", "steps": [], "compact": False}
M = {}                 # module name -> its state (see _new_module)
ORDER = []             # module names in master-menu order
BACKGROUND = {}        # name -> module with BACKGROUND = True: always ON, no window, not in the menu
ACTIONS = {}           # action id -> (aid, group, label, cb, module name)
hotkeys = {}           # action id -> key (every module, ON or OFF)
_bound = set()         # keys registered with TazUO right now


def _k(name, suffix):
    return "Panel:%s:%s" % (name, suffix)


def _new_module(name, eng, i):
    return {"name": name, "eng": eng, "on": False, "master_aid": "",
            "pos": (GUMP_X + 180 + (i // 5) * 200, GUMP_Y + (i % 5) * 150),
            "opt_pos": None, "opt_open": False,
            "tab": name, "pins": [], "page_group": "", "page": 0,
            "main": None, "opt": None, "sig_main": None, "sig_opt": None,
            "main_status": None, "main_info": None, "opt_status": None, "opt_busy": None,
            # side window (e.g. gains): module has SIDE_TITLE + build_side(ui)
            "side": None, "side_pos": None, "side_open": True, "sig_side": None}


def _mod_actions(name):
    return [a for a in ACTIONS.values() if a[4] == name]


# ----------------------------- lock (one Ultimate at a time) ----------------
def _lock_read():
    try:
        v = API.GetSharedVar(LOCK_KEY)
        if not v:
            return None
        token, ms = str(v).split("|")
        return token, int(ms)
    except:
        return None


def _lock_taken_by_other():
    cur = _lock_read()
    return bool(cur) and cur[0] != G["token"] and core.now_ms() - cur[1] < LOCK_STALE_MS


def _lock_beat():
    try:
        API.SetSharedVar(LOCK_KEY, "%s|%d" % (G["token"], core.now_ms()))
    except:
        pass


def _lock_release():
    cur = _lock_read()
    if cur and cur[0] == G["token"]:
        try:
            API.RemoveSharedVar(LOCK_KEY)
        except:
            pass


# ----------------------------- hotkeys --------------------------------------
HK_KEY = "Panel:Hotkeys"            # "action=key;..." for every module
HK_OLD_TAMER = "TamerPanel:Hotkeys"
HK_MIGRATED = "Panel:HotkeysMigrated"


def _hk_parse(text):
    out = {}
    for part in (text or "").split(";"):
        if "=" in part:
            a, k = part.split("=", 1)
            if a and k:
                out[a] = k
    return out


def _hk_save():
    saved = _hk_parse(core.pget(HK_KEY, ""))
    mine = set(hotkeys.values())
    for a, k in list(saved.items()):
        if a in ACTIONS or k in mine:
            del saved[a]
    saved.update(hotkeys)
    core.pset(HK_KEY, ";".join("%s=%s" % (a, k) for a, k in saved.items()))


def _hk_bind(aid):
    key = hotkeys.get(aid)
    act = ACTIONS.get(aid)
    if not key or act is None or key in _bound:
        return
    try:
        API.OnHotKey(key, act[3])
        _bound.add(key)
    except Exception as e:
        core.say("Could not bind %s: %s" % (key, e), core.HUE_ERR)


def _hk_unbind(key):
    if not key:
        return
    try:
        API.OnHotKey(key)
    except:
        pass
    _bound.discard(key)


def bind_module(name):
    for a in _mod_actions(name):
        _hk_bind(a[0])


def unbind_module(name):
    for a in _mod_actions(name):
        _hk_unbind(hotkeys.get(a[0]))


def load_hotkeys():
    saved = _hk_parse(core.pget(HK_KEY, ""))
    if not core.pget_bool(HK_MIGRATED, False):
        for a, k in _hk_parse(core.pget(HK_OLD_TAMER, "")).items():
            saved.setdefault(a, k)
        for name in ORDER:
            for a, k in (getattr(M[name]["eng"], "MIGRATE_HOTKEYS", None) or {}).items():
                if k and k not in saved.values():
                    saved.setdefault(a, k)
        core.pset(HK_MIGRATED, "1")
        core.pset(HK_KEY, ";".join("%s=%s" % (a, k) for a, k in saved.items()))
    hotkeys.clear()
    used = set()
    for a, k in saved.items():
        if a in ACTIONS and k not in used:
            hotkeys[a] = k
            used.add(k)


def unbind_all():
    for k in list(_bound):
        _hk_unbind(k)


def hk_set(aid):
    """Runs from the queue: opens TazUO's key capture window."""
    label = ACTIONS[aid][2]
    key = ""
    try:
        key = API.RequestHotkey("Hotkey for '%s' (close to cancel)" % label, 30) or ""
    except Exception as e:
        core.say("Hotkey capture failed: %s" % e, core.HUE_ERR)
    if not key:
        core.set_status("Hotkey unchanged")
        core.request_redraw()
        return
    for other, k in list(hotkeys.items()):
        if k == key and other != aid:
            del hotkeys[other]
            core.head("%s removed from %s" % (key, ACTIONS[other][2]), core.HUE_WARN)
    old = hotkeys.pop(aid, None)
    _hk_unbind(old)
    _hk_unbind(key)
    hotkeys[aid] = key
    if M[ACTIONS[aid][4]]["on"]:
        _hk_bind(aid)
    core.head("%s -> %s" % (key, label), core.HUE_OK)
    _hk_save()
    core.request_redraw()


def hk_clear(aid):
    key = hotkeys.pop(aid, None)
    if key:
        _hk_unbind(key)
        _hk_save()
        core.set_status("Cleared %s" % key)
    core.request_redraw()


def hk_clear_module(name):
    for a in _mod_actions(name):
        _hk_unbind(hotkeys.pop(a[0], None))
    _hk_save()
    core.set_status("All %s hotkeys cleared" % name)
    core.request_redraw()


# ----------------------------- modules ON/OFF -------------------------------
def _rebuild_steps():
    steps = []
    for eng in BACKGROUND.values():
        steps.extend(getattr(eng, "STEPS", []))
    for name in ORDER:
        if M[name]["on"]:
            steps.extend(getattr(M[name]["eng"], "STEPS", []))
    steps.sort(key=lambda s: s[0])
    G["steps"] = steps


def _rivals(name):
    """Modules that can't be ON together with `name`: in the same group, both
    EXCLUSIVE (the crafting trainers: one at a time)."""
    m = M[name]
    if not getattr(m["eng"], "EXCLUSIVE", False):
        return []
    return [n for n in ORDER if n != name and M[n].get("group") == m.get("group")
            and getattr(M[n]["eng"], "EXCLUSIVE", False)]


def set_module(name, on):
    m = M[name]
    if m["on"] == bool(on):
        return
    if on:
        for other in _rivals(name):         # one crafter at a time
            if M[other]["on"]:
                set_module(other, False)
    m["on"] = bool(on)
    core.pset(_k(MASTER_NAME, "On:" + name), "1" if on else "0")
    if on:
        bind_module(name)
        try:
            if hasattr(m["eng"], "on_start"):
                m["eng"].on_start()
        except:
            pass
    else:
        unbind_module(name)
        try:
            if hasattr(m["eng"], "on_stop"):
                m["eng"].on_stop()
        except:
            pass
    _rebuild_steps()
    core.head("%s: %s" % (name, "ON" if on else "OFF"), core.HUE_OK if on else core.HUE_WARN)
    core.request_redraw()       # windows open/close in update_gumps (not inside a click)


def toggle_module(name):
    set_module(name, not M[name]["on"])


def all_modules(on):
    for name in ORDER:
        set_module(name, on)


# ----------------------------- pins (buttons on a module's main menu) -------
def load_pins(m):
    raw = core.pget(_k(m["name"], "Pins"), "")
    if raw == "":
        pins = list(getattr(m["eng"], "DEFAULT_PINS", []) or [])
    elif raw == "-":
        pins = []
    else:
        pins = [p for p in raw.split(",") if p]
    m["pins"] = [p for p in pins if p in ACTIONS]


def _save_pins(m):
    core.pset(_k(m["name"], "Pins"), ",".join(m["pins"]) if m["pins"] else "-")


def toggle_pin(m, aid):
    if aid in m["pins"]:
        m["pins"].remove(aid)
    else:
        m["pins"].append(aid)
    _save_pins(m)
    core.request_redraw()


def reset_pins(m):
    m["pins"] = [p for p in (getattr(m["eng"], "DEFAULT_PINS", []) or []) if p in ACTIONS]
    _save_pins(m)
    core.request_redraw()


def _pins_in_order(m):
    return [a[0] for a in _mod_actions(m["name"])
            if a[0] in m["pins"] and a[0] != m["master_aid"]]


def _state(m, aid):
    eng = m["eng"]
    if not hasattr(eng, "action_state"):
        return None
    try:
        return eng.action_state(aid)
    except:
        return None


def _master_on(m):
    mm = getattr(m["eng"], "MASTER", None)
    if not mm:
        return None
    try:
        return bool(mm[0]())
    except:
        return None


# ----------------------------- gump plumbing --------------------------------
def _open(g):
    try:
        return g is not None and not g.IsDisposed
    except:
        return False


def _gpos(g):
    try:
        return (int(g.GetX()), int(g.GetY()))
    except:
        return None


def _save_pos():
    p = _gpos(G["gump"]) if _open(G["gump"]) else None
    if p and p != G["pos"]:
        G["pos"] = p
        core.pset(_k(MASTER_NAME, "Pos"), "%d,%d" % p)
    for name in ORDER:
        m = M[name]
        p = _gpos(m["main"]) if _open(m["main"]) else None
        if p and p != m["pos"]:
            m["pos"] = p
            core.pset(_k(name, "Pos"), "%d,%d" % p)
        p = _gpos(m["opt"]) if _open(m["opt"]) else None
        if p and p != m["opt_pos"]:
            m["opt_pos"] = p
            core.pset(_k(name, "OptPos"), "%d,%d" % p)
        p = _gpos(m["side"]) if _open(m["side"]) else None
        if p and p != m["side_pos"]:
            m["side_pos"] = p
            core.pset(_k(name, "SidePos"), "%d,%d" % p)


def _dispose(holder, key):
    g = holder[key]
    holder[key] = None
    if g is not None:
        core.own_gumps.discard(core.gump_serial(g))
    if _open(g):
        try:
            g.Dispose()
        except:
            pass


def _show(ui, pos, width):
    Gm = API.Gumps
    g = ui._make("window", lambda: Gm.CreateGump(True, True, False))
    if g is None:
        return None                 # tried again on the next refresh
    w, h = ui.S(width), ui.S(ui.y)
    g.SetRect(pos[0], pos[1], w, h)
    edge = ui._make("border", lambda: Gm.CreateGumpColorBox(1.0, C_BORDER))
    if edge is not None:
        edge.SetRect(0, 0, w, h)
        g.Add(edge)
    bg = ui._make("background", lambda: Gm.CreateGumpColorBox(BG_ALPHA, BG))
    if bg is not None:
        bg.SetRect(1, 1, w - 2, h - 2)
        g.Add(bg)
    for c in ui.controls:
        g.Add(c)
    try:
        Gm.AddGumpOnMoved(g, _save_pos)
    except:
        pass
    Gm.AddGump(g)
    s = core.gump_serial(g)
    if s:
        core.own_gumps.add(s)       # never taken for a server gump (see _panel_core)
    return g


def change_scale(d):
    new = max(SCALE_MIN, min(SCALE_MAX, G["scale"] + d * SCALE_STEP))
    if new != G["scale"]:
        G["scale"] = new
        core.pset(_k(MASTER_NAME, SCALE_KEY), new)
        core.set_status("Scale: %d%%" % new)
        core.request_redraw()


# ----------------------------- master menu ----------------------------------
def _sig_master():
    return (G["scale"], G["compact"], tuple(M[n]["on"] for n in ORDER))


def toggle_compact():
    G["compact"] = not G["compact"]
    core.pset(_k(MASTER_NAME, "Compact"), "1" if G["compact"] else "0")
    core.request_redraw()       # rebuilt in update_gumps (not inside a click)


def build_master():
    _save_pos()
    _dispose(G, "gump")
    ui = Ui(G["scale"], hotkeys, MASTER_W)
    inner = MASTER_W - 2 * ui.PAD
    ui.label(MASTER_NAME, ui.PAD, ui.y, 15, C_TITLE)
    # shrink / grow the menu (compact = module buttons only)
    ui.button("+" if G["compact"] else "_", MASTER_W - ui.PAD - 22, ui.y, 22, 20,
              toggle_compact)
    ui.y += 24
    if G["compact"]:
        # shrunk: just the module buttons, two per row, green = ON
        ui.grid([(n, (lambda n=n: toggle_module(n)), ON_RGB if M[n]["on"] else OFF_RGB)
                 for n in ORDER], cols=2)
        G["status"] = None
        ui.y += 4
        G["gump"] = _show(ui, G["pos"], MASTER_W)
        G["sig"] = _sig_master()
        return
    groups = []
    for n in ORDER:
        if M[n]["group"] not in groups:
            groups.append(M[n]["group"])
    for grp in groups:
        if grp:
            ui.heading(grp)
        ui.toggles([(n, M[n]["on"], (lambda n=n: toggle_module(n)))
                    for n in ORDER if M[n]["group"] == grp], cols=2)
    # [All ON][All OFF]  [-] 100% [+]   (window scale)
    y = ui.y + 2
    sw = 22
    aw = (inner - 2 * sw - 34 - 3 * ui.GAP) / 2.0
    ui.button("All ON", ui.PAD, y, aw, 22, lambda: all_modules(True), ON_RGB)
    ui.button("All OFF", ui.PAD + aw + ui.GAP, y, aw, 22, lambda: all_modules(False), OFF_RGB)
    x = ui.PAD + 2 * (aw + ui.GAP)
    ui.button("-", x, y, sw, 22, lambda: change_scale(-1))
    ui.quiet(ui.label("%d%%" % G["scale"], x + sw, y + 4, 11, C_DIM, 34, "center"))
    ui.button("+", MASTER_W - ui.PAD - sw, y, sw, 22, lambda: change_scale(1))
    ui.y = y + 25
    G["status"] = ui.label(core.status["text"][:28], ui.PAD, ui.y, 11, C_DIM)
    ui.y += 16 + ui.PAD - 2
    G["gump"] = _show(ui, G["pos"], MASTER_W)
    G["sig"] = _sig_master()


# ----------------------------- a module's main menu -------------------------
def toggle_options(m):
    m["opt_open"] = not m["opt_open"]
    core.pset(_k(m["name"], "OptOpen"), "1" if m["opt_open"] else "0")
    core.request_redraw()       # opened/closed in update_gumps (not inside a click)


def toggle_side(m):
    m["side_open"] = not m["side_open"]
    core.pset(_k(m["name"], "SideOpen"), "1" if m["side_open"] else "0")
    core.request_redraw()


def _has_side(m):
    return hasattr(m["eng"], "build_side")


def _sig_side(m):
    try:
        sig = m["eng"].side_signature() if hasattr(m["eng"], "side_signature") else None
    except:
        sig = None
    return (G["scale"], sig)


def build_side(m):
    """A module's second window (e.g. Lumberjack gains), apart from its Options."""
    _save_pos()
    _dispose(m, "side")
    ui = Ui(G["scale"], hotkeys, SIDE_W)
    ui.label(getattr(m["eng"], "SIDE_TITLE", m["name"]), ui.PAD, ui.y, 15, C_TITLE)
    ui.y += 24
    try:
        m["eng"].build_side(ui)
    except Exception as e:
        ui.text_row("error: %s" % e)
    ui.y += ui.PAD - 4
    pos = m["side_pos"] or (m["pos"][0] + MAIN_W + 10, m["pos"][1])
    m["side"] = _show(ui, pos, SIDE_W)
    m["sig_side"] = _sig_side(m)


def _main_info(m):
    try:
        return str(m["eng"].main_info())[:32]
    except:
        return ""


def _sig_main(m):
    pins = _pins_in_order(m)
    menu = None
    if hasattr(m["eng"], "menu_signature"):
        try:
            menu = m["eng"].menu_signature()
        except:
            menu = None
    return (G["scale"], tuple(pins), _master_on(m), m["opt_open"], m["side_open"],
            tuple(_state(m, a) for a in pins),
            tuple(hotkeys.get(a, "") for a in pins + [m["master_aid"]]), menu)


def build_menu_window(m):
    """A module that draws its own main menu (the Crafting trainers): one
    window with everything, no pins / Options."""
    eng = m["eng"]
    width = getattr(eng, "MENU_W", MAIN_W)
    ui = Ui(G["scale"], hotkeys, width)
    ui.label(m["name"], ui.PAD, ui.y, 15, C_TITLE)
    ui.y += 24
    try:
        eng.build_menu(ui)
    except Exception as e:
        ui.text_row("Menu error: %s" % e, "#FF6060")
    ui.y += ui.PAD - 2
    m["main_info"] = None
    m["main_status"] = None
    m["main"] = _show(ui, m["pos"], width)
    m["sig_main"] = _sig_main(m)


def build_main(m):
    _save_pos()
    _dispose(m, "main")
    if hasattr(m["eng"], "build_menu"):
        return build_menu_window(m)
    ui = Ui(G["scale"], hotkeys, MAIN_W)
    ui.label(m["name"], ui.PAD, ui.y, 15, C_TITLE)
    ui.button("Options", MAIN_W - ui.PAD - 64, ui.y, 64, 20, (lambda: toggle_options(m)),
              TAB_RGB if m["opt_open"] else None)
    ui.y += 24
    mm = getattr(m["eng"], "MASTER", None)
    if mm:
        on = _master_on(m)
        side = _has_side(m)
        sw = 56 if side else 0              # room for the side-window button
        ui.button("%s: %s" % (m["name"], "ON" if on else "OFF"), ui.PAD, ui.y,
                  MAIN_W - 2 * ui.PAD - sw, 24, mm[1], ON_RGB if on else OFF_RGB, m["master_aid"])
        if side:
            ui.button(getattr(m["eng"], "SIDE_BUTTON", "More"), MAIN_W - ui.PAD - sw + 3,
                      ui.y, sw - 3, 24, (lambda: toggle_side(m)),
                      TAB_RGB if m["side_open"] else None)
        ui.y += 27
    items = []
    for aid in _pins_in_order(m):
        text, cb = ACTIONS[aid][2], ACTIONS[aid][3]
        s = _state(m, aid)
        rgb = None
        if s == "arm":
            text, rgb = "CONFIRM?", ARM_RGB
        elif s is True:
            rgb = ON_RGB
        elif s is False:
            rgb = OFF_RGB
        items.append((text.replace(" ON/OFF", ""), cb, rgb, aid))
    ui.grid(items, cols=2)
    m["main_info"] = None
    if hasattr(m["eng"], "main_info"):
        m["main_info"] = ui.label(_main_info(m), ui.PAD, ui.y, 11, C_TEXT)
        ui.y += 15
    m["main_status"] = ui.label(core.status["text"][:30], ui.PAD, ui.y, 11, C_DIM)
    ui.y += 16 + ui.PAD - 2
    m["main"] = _show(ui, m["pos"], MAIN_W)
    m["sig_main"] = _sig_main(m)


# ----------------------------- a module's Options ---------------------------
def set_tab(m, t):
    m["tab"] = t
    m["page"] = 0
    core.pset(_k(m["name"], "Tab"), t)
    core.request_redraw()


def _set_page_group(m, g):
    m["page_group"] = g
    m["page"] = 0
    core.request_redraw()


def _turn_page(m, d):
    m["page"] = max(0, m["page"] + d)
    core.request_redraw()


def _paged_rows(ui, m):
    acts = _mod_actions(m["name"])
    groups = []
    for a in acts:
        if a[1] not in groups:
            groups.append(a[1])
    if m["page_group"] not in groups and groups:
        m["page_group"] = groups[0]
    if len(groups) > 1:
        ui.grid([(g, (lambda g=g: _set_page_group(m, g)),
                  TAB_RGB if g == m["page_group"] else None) for g in groups], cols=3)
    rows = [a for a in acts if a[1] == m["page_group"]]
    pages = max(1, (len(rows) + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE)
    m["page"] = min(m["page"], pages - 1)
    return rows[m["page"] * ROWS_PER_PAGE:(m["page"] + 1) * ROWS_PER_PAGE], pages


def _pager(ui, m, pages):
    if pages > 1:
        ui.grid([("< Prev", lambda: _turn_page(m, -1)),
                 ("Page %d/%d" % (m["page"] + 1, pages), lambda: None),
                 ("Next >", lambda: _turn_page(m, 1))], cols=3)


def _draw_keys(ui, m):
    rows, pages = _paged_rows(ui, m)
    ui.text_row("Set = press a key in the capture window")
    sw, xw = 40, 24
    w = OPT_W - 2 * ui.PAD - sw - xw - 4
    for a in rows:
        aid, text = a[0], a[2]
        key = hotkeys.get(aid, "")
        ui.box(ui.PAD, ui.y, w, 20, C_SEL if key else C_ROW)
        ui.quiet(ui.label(str(text)[:22], ui.PAD + 4, ui.y + 3, 12, C_DIM, w - 8))
        ui.quiet(ui.label(key or "-", ui.PAD + 4, ui.y + 3, 12, C_TITLE if key else C_DIM,
                          w - 8, "right"))
        ui.button("Set", ui.PAD + w + 2, ui.y, sw, 20, core.queue(hk_set, aid))
        ui.button("X", OPT_W - ui.PAD - xw, ui.y, xw, 20, (lambda a=aid: hk_clear(a)),
                  OFF_RGB if key else None)
        ui.y += 22
    ui.y += 2
    _pager(ui, m, pages)
    ui.grid([("Clear ALL %s keys" % m["name"], (lambda: hk_clear_module(m["name"])), OFF_RGB)],
            cols=1)


def _draw_menu_picker(ui, m):
    rows, pages = _paged_rows(ui, m)
    ui.text_row("Main menu buttons: green = shown, red = hidden")
    items = []
    for a in rows:
        aid, text = a[0], a[2]
        if aid == m["master_aid"]:
            continue                    # always on the main menu as the big button
        shown = aid in m["pins"]
        items.append((str(text), (lambda a=aid: toggle_pin(m, a)), ON_RGB if shown else OFF_RGB))
    ui.grid(items, cols=2, h=20)
    _pager(ui, m, pages)
    ui.grid([("Reset to default", (lambda: reset_pins(m)), None)], cols=1)


def _sig_opt(m):
    es = ()
    if m["tab"] == m["name"]:
        try:
            es = m["eng"].tab_signature()
        except:
            es = ()
    return (m["tab"], G["scale"], m["page_group"], m["page"], tuple(m["pins"]),
            tuple(sorted(hotkeys.items())), es)


def build_opt(m):
    _save_pos()
    _dispose(m, "opt")
    ui = Ui(G["scale"], hotkeys, OPT_W)
    ui.label("%s Options" % m["name"], ui.PAD, ui.y, 15, C_TITLE)
    ui.button("Close", OPT_W - ui.PAD - 56, ui.y, 56, 20, (lambda: toggle_options(m)))
    ui.y += 24
    tabs = [m["name"], TAB_MENU, TAB_KEYS]
    ui.grid([(t, (lambda t=t: set_tab(m, t)), TAB_RGB if t == m["tab"] else None)
             for t in tabs], cols=3)
    if m["tab"] == TAB_KEYS:
        _draw_keys(ui, m)
    elif m["tab"] == TAB_MENU:
        _draw_menu_picker(ui, m)
    else:
        try:
            m["eng"].build_tab(ui)
        except Exception as e:
            ui.text_row("Tab error: %s" % e, "#FF6060")
    ui.y += 2
    m["opt_status"] = ui.text_row(core.status["text"][:44])
    m["opt_busy"] = ui.text_row("Busy: idle")
    ui.y += ui.PAD - 4
    if not m["opt_pos"]:
        m["opt_pos"] = (m["pos"][0] + int(MAIN_W * G["scale"] / 100.0 * BASE) + 8, m["pos"][1])
    m["opt"] = _show(ui, m["opt_pos"], OPT_W)
    m["sig_opt"] = _sig_opt(m)


# ----------------------------- refresh --------------------------------------
def refresh_gumps():
    txt = core.status["text"]
    try:
        if G["status"] is not None:
            G["status"].SetText(txt[:26])
    except:
        pass
    for name in ORDER:
        m = M[name]
        if not m["on"]:
            continue
        if _open(m["main"]) and hasattr(m["eng"], "refresh_menu"):
            try:
                m["eng"].refresh_menu()
            except:
                pass
        if _open(m["side"]) and hasattr(m["eng"], "refresh_side"):
            try:
                m["eng"].refresh_side()
            except:
                pass
        try:
            if m["main_status"] is not None:
                m["main_status"].SetText(txt[:30])
            if m["main_info"] is not None:
                m["main_info"].SetText(_main_info(m))
        except:
            pass
        if _open(m["opt"]):
            if m["tab"] == name and hasattr(m["eng"], "refresh_tab"):
                try:
                    m["eng"].refresh_tab()
                except:
                    pass
            try:
                m["opt_status"].SetText(txt[:44])
                m["opt_busy"].SetText(("Busy: " + core.busy_text())[:44])
            except:
                pass


def update_gumps():
    want = core._redraw["want"]
    core._redraw["want"] = False
    if not _open(G["gump"]) or _sig_master() != G["sig"]:
        build_master()
    for name in ORDER:
        m = M[name]
        if not m["on"]:
            if m["main"] is not None or m["opt"] is not None or m["side"] is not None:
                _save_pos()
                _dispose(m, "opt")
                _dispose(m, "main")
                _dispose(m, "side")
            continue
        if not _open(m["main"]) or _sig_main(m) != m["sig_main"]:
            build_main(m)
        if _has_side(m) and m["side_open"]:
            if not _open(m["side"]) or _sig_side(m) != m["sig_side"]:
                build_side(m)
        elif m["side"] is not None:
            _save_pos()
            _dispose(m, "side")
        if m["opt_open"]:
            if want or not _open(m["opt"]) or _sig_opt(m) != m["sig_opt"]:
                build_opt(m)
        elif m["opt"] is not None:
            _save_pos()
            _dispose(m, "opt")
    refresh_gumps()


def _check_closed_by_user():
    """A window that vanished without us disposing it was closed by you."""
    for name in ORDER:
        m = M[name]
        if m["on"] and m["main"] is not None and not _open(m["main"]):
            m["main"] = None
            set_module(name, False)             # closing a module's menu turns it off
        if m["opt"] is not None and not _open(m["opt"]):
            m["opt"] = None
            m["opt_open"] = False
            core.pset(_k(name, "OptOpen"), "0")
            m["sig_main"] = None
        if m["side"] is not None and not _open(m["side"]):
            m["side"] = None
            m["side_open"] = False
            core.pset(_k(name, "SideOpen"), "0")
            m["sig_main"] = None


# ----------------------------- blocking modules -----------------------------
_pump = {"ui": 0, "pos": 0, "lock": 0}


def pump_ui():
    """For a module that runs a blocking job (a Crafting trainer): keeps clicks,
    every window and the one-Ultimate lock alive while the main loop waits.
    Returns False when Ultimate must stop (master menu closed, script
    stopped, another Ultimate took over)."""
    if API.StopRequested:
        return False
    try:
        API.ProcessCallbacks()
    except:
        pass
    if G["gump"] is not None and not _open(G["gump"]):
        return False                            # you closed the master menu
    _check_closed_by_user()
    now = core.now_ms()
    if now - _pump["lock"] >= 1000:
        _pump["lock"] = now
        if _lock_taken_by_other():
            return False
        _lock_beat()
    if now - _pump["pos"] >= POS_CHECK_MS:
        _pump["pos"] = now
        _save_pos()
    if now - _pump["ui"] >= UI_REFRESH_MS or core._redraw["want"]:
        _pump["ui"] = now
        update_gumps()
    return True


# ----------------------------- main -----------------------------------------
def _pos_from(key, default):
    p = core.pget(key, "")
    if "," in p:
        try:
            x, y = p.split(",", 1)
            return (int(x), int(y))
        except:
            pass
    return default


def run(api, folder, loader):
    global API
    API = api
    core.API = api
    G["token"] = "%d" % (core.now_ms() % 100000000)
    if _lock_taken_by_other():
        api.SysMsg("Ultimate is already running - stop it first.", 33)
        return
    _lock_beat()

    core.load_pets()
    # Lets a module turn others ON (a gathering module needs Travel + Gathering).
    # pump / names: for the blocking Crafting trainers (keep the windows alive,
    # turn every other module OFF when one starts).
    core.services["host"] = {"set_module": lambda n, on: set_module(n, on) if n in M else None,
                             "is_on": lambda n: n in BACKGROUND or (n in M and M[n]["on"]),
                             "names": lambda: list(ORDER),
                             "pump": pump_ui}
    for i, (name, modfile, group, first_on) in enumerate(MODULES):
        path = os.path.join(folder, modfile + ".py")
        try:
            eng = loader(path, "%s_%s" % (modfile, G["token"]), {"API": api, "core": core})
        except Exception as e:
            api.SysMsg("Could not load %s (%s.py): %s" % (name, modfile, e), 33)
            continue
        try:
            eng.load()
        except Exception as e:
            core.say("%s load error: %s" % (name, e), core.HUE_ERR)
        if getattr(eng, "BACKGROUND", False):
            # a shared service (Travel, Gathering): runs always, other modules show its setup
            BACKGROUND[name] = eng
            try:
                if hasattr(eng, "on_start"):
                    eng.on_start()
            except Exception as e:
                core.say("%s start error: %s" % (name, e), core.HUE_ERR)
            continue
        ORDER.append(name)
        M[name] = _new_module(name, eng, i)
        M[name]["group"] = group
        M[name]["first_on"] = first_on
        for act in getattr(eng, "ACTIONS", []):
            ACTIONS[act[0]] = (act[0], act[1], act[2], act[3], name)
        mm = getattr(eng, "MASTER", None)
        if mm:
            for act in getattr(eng, "ACTIONS", []):
                if act[3] is mm[1]:
                    M[name]["master_aid"] = act[0]
                    break
    if not ORDER:
        _lock_release()
        return

    G["scale"] = max(SCALE_MIN, min(SCALE_MAX,
                     int(round(core.pget_int(_k(MASTER_NAME, SCALE_KEY), SCALE_DEFAULT)
                               / float(SCALE_STEP))) * SCALE_STEP))
    G["pos"] = _pos_from(_k(MASTER_NAME, "Pos"), G["pos"])
    G["compact"] = core.pget_bool(_k(MASTER_NAME, "Compact"), False)
    load_hotkeys()
    for name in ORDER:
        m = M[name]
        m["pos"] = _pos_from(_k(name, "Pos"), m["pos"])
        m["opt_pos"] = _pos_from(_k(name, "OptPos"), None)
        t = core.pget(_k(name, "Tab"), "")
        m["tab"] = t if t in (name, TAB_MENU, TAB_KEYS) else name
        m["opt_open"] = core.pget_bool(_k(name, "OptOpen"), False)
        m["side_pos"] = _pos_from(_k(name, "SidePos"), None)
        m["side_open"] = core.pget_bool(_k(name, "SideOpen"), True)
        load_pins(m)
        if core.pget_bool(_k(MASTER_NAME, "On:" + name), m["first_on"]) and \
                not any(M[r]["on"] for r in _rivals(name)):   # saved ON twice: first one wins
            m["on"] = True
            bind_module(name)
        else:
            try:
                if hasattr(m["eng"], "on_stop"):
                    m["eng"].on_stop()      # e.g. Bard: no instrument-prompt hook while OFF
            except:
                pass
    _rebuild_steps()

    def _on_stop():
        _shutdown()
    try:
        API.OnStop(_on_stop)
    except:
        pass

    on_now = [n for n in ORDER if M[n]["on"]]
    core.head("Ultimate ready: %s" % (", ".join(on_now) if on_now else "all modules OFF"),
              core.HUE_INFO)
    last_ui = last_pos = last_lock = 0
    built = False
    try:
        while not API.StopRequested:
            try:
                API.ProcessCallbacks()
            except:
                pass
            if built and G["gump"] is not None and not _open(G["gump"]):
                break                                   # you closed the master menu
            if built:
                _check_closed_by_user()
            now = core.now_ms()
            if now - last_lock >= 1000:
                last_lock = now
                if _lock_taken_by_other():
                    core.say("Another Ultimate started - stopping this one", core.HUE_ERR)
                    break
                _lock_beat()

            core.tick()

            # Your clicks / hotkeys win: they run right away, cancel any target
            # automation is waiting on, and ignore automation's timers. One that
            # hits a real server limit (spell still casting, skill timer) stays
            # at the front and is tried again next tick; automation waits meanwhile.
            while core._queue:
                it = core._queue[0]
                if not it["t"]:
                    it["t"] = now
                waited = now - it["t"]
                core._user["on"] = True
                core._user["retry"] = False
                core._user["force"] = waited >= core.USER_WAIT_MS
                try:
                    it["fn"]()
                except Exception as e:
                    core.say("Action error: %s" % e, core.HUE_ERR)
                finally:
                    core._user["on"] = False
                if core._user["retry"]:
                    if waited < core.USER_GIVE_UP_MS:
                        core.set_status("Waiting: %s" % core.busy_text())
                        break
                    core.head("Busy (%s) - action dropped" % core.busy_text(), core.HUE_WARN)
                if core._queue and core._queue[0] is it:
                    core._queue.pop(0)

            # Every task of the ON modules, most urgent first (one list).
            if not core._queue and core.player_can_act():
                for prio, label, fn in G["steps"]:
                    try:
                        fn()
                    except Exception as e:
                        core.say("%s error: %s" % (label, e), core.HUE_ERR)

            if now - last_pos >= POS_CHECK_MS:
                last_pos = now
                _save_pos()
            if now - last_ui >= UI_REFRESH_MS or core._redraw["want"]:
                last_ui = now
                update_gumps()
                built = True
            API.Pause(LOOP_SLEEP_S)
    finally:
        _shutdown()


_done = {"v": False}


def _shutdown():
    if _done["v"]:
        return
    _done["v"] = True
    unbind_all()
    for name in ORDER:
        try:
            if hasattr(M[name]["eng"], "on_stop"):
                M[name]["eng"].on_stop()
        except:
            pass
    for eng in BACKGROUND.values():
        try:
            if hasattr(eng, "on_stop"):
                eng.on_stop()
        except:
            pass
    if core._pending["p"] is not None:
        core.cancel_target()
    _save_pos()
    for name in ORDER:
        _dispose(M[name], "opt")
        _dispose(M[name], "main")
        _dispose(M[name], "side")
    _dispose(G, "gump")
    _lock_release()
