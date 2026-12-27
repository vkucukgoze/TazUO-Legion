## Remove Traps Turbo Trainer
## This scripts resolves the Remove Traps mini-game automatically.
##
## Copyright Caporale Simone - 2024
##
## This version of the script is inspired from the UOAlive Discord Thread of Thomasthorun (Thanks).
## I copied some ideas like the clicloc search for the gump and the gump size calculation.
## I call it "Turbo Trainer" because it tries to match the actual path with known solutions to speed up the resolution.
##
## My benchmarks:
##  Trap 3x3:  average 27 seconds on 356 tries
##  Trap 4x4:  average 33 seconds om 100 tries
##  Trap 5x5:  average 35 seconds om 245 tries
## (https://github.com/caporalesimone)

# Script by ThomasThorun(https://github.com/ThomasThorun). The Turbo Solver was SimonSoft (https://github.com/caporalesimone/) idea.

# Translated to TazUO Iron Python/GUI by Daennabis. Most of the code remains the same with minor changes for python.

import re
import sys  # for debug
import time
import API

#######################################################################
#                         USER OPTIONS                                #
#######################################################################

# pause will change the delay timer used to grab the trap gump,
# if you are getting dc'd a lot from the script, make the value higher
# pause is in secs so the default of .1 = a tenth of a second.
pause = 0.10

#######################################################################
#######################################################################

# SETUP AND KNOWN SOLUTIONS
DEBUG = False
STORE_UNKNOWN_SOLUTIONS_ON_FILE = False

# window, style "A Midnight", compact: solid background, 12-unit text = 18px at 100%,
# per-window scale (-/+ top right, saved per character).
BG, C_BORDER, C_ROW, C_INPUT = "#0F1216", "#2C3542", "#1A1F26", "#080A0D"
C_TITLE, C_TEXT, C_HEAD, C_DIM, C_GOOD, C_WARN = \
    "#FFFFFF", "#F2F4F7", "#5AB0FF", "#AEB9C7", "#6FD39A", "#F0B050"
C_BTN, C_BTN_BORDER, C_BTN_TEXT = "#2B3440", "#46566B", "#FFFFFF"
C_ON, C_OFF, C_ARM = "#2E8B57", "#8B2E2E", "#B8741A"
C_BAR_BG, C_BAR_FG = "#2A2F36", "#3FA9F5"
SCALE_MIN, SCALE_MAX, SCALE_STEP = 60, 160, 10
KEY_SCALE = "RemoveTrapTurbo:Scale"
BASE = 18.0 / 12.0    # 100% = 18px text
UI = {"scale": 100, "rebuild": False, "ui": None}


def S(v):
    """Layout is written in units; S() turns units into pixels at the window scale."""
    return int(round(v * int(UI["scale"]) / 100.0 * BASE))


def _load_scale():
    try:
        v = API.GetPersistentVar(KEY_SCALE, "", API.PersistentVar.Char)
        s = int(float(v)) if v not in (None, "") else 100
    except:
        s = 100
    s = SCALE_MIN + int(round((s - SCALE_MIN) / float(SCALE_STEP))) * SCALE_STEP
    UI["scale"] = max(SCALE_MIN, min(SCALE_MAX, s))


def _change_scale(step):
    new = max(SCALE_MIN, min(SCALE_MAX, int(UI["scale"]) + step * SCALE_STEP))
    if new == int(UI["scale"]):
        return
    UI["scale"] = new
    try:
        API.SavePersistentVar(KEY_SCALE, str(new), API.PersistentVar.Char)
    except:
        pass
    UI["rebuild"] = True    # _pump() rebuilds; never dispose a window inside its own click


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


def _cell(g, name, x, y, w, h=20):
    """A row cell: name left (dim), value right (bright); returns the value label."""
    _fill(g, x, y, w, h, C_ROW)
    _label(g, name, x + 4, y + (h - 12) / 2.0 - 1, 12, C_DIM, w - 8)
    return _label(g, "-", x + 4, y + (h - 12) / 2.0 - 1, 12, C_TEXT, w - 8, "right")


def _pump():
    """Run button callbacks and a pending rescale; called from every wait."""
    try:
        API.ProcessCallbacks()
    except:
        pass
    if UI["rebuild"]:
        UI["rebuild"] = False
        ui = UI["ui"]
        if ui is not None and ui.IsValid:
            ui.rebuild()


def _wait(seconds):
    """Pause that keeps the window's buttons responsive."""
    end = time.time() + seconds
    while True:
        _pump()
        left = end - time.time()
        if left <= 0:
            return
        API.Pause(min(0.05, left))


class Dir:
    Invalid = 0
    Up = 1
    Right = 2
    Down = 3
    Left = 4


class MoveResult:
    Disarmed = 0
    WrongTry = 1
    ValidTry = 2
    SomethingWentWrong = 3


# CIRCUIT UI
class CircuitUI:
    IsValid = False

    # style "A Midnight", compact: board left (keeps its hue colors), stats right,
    # skill line + bar under both. Layout in units, S() scales it.
    W = 342
    PAD = 8
    CELL = 26

    def __init__(self, gump_id):
        gump = API.GetGump(gump_id)

        if not gump:
            return

        self.IsValid = True
        # Everything shown is also kept here so a rescale can redraw it.
        self.cells = [{"hue": 1, "text": "?", "thue": None, "alpha": None} for _ in range(25)]
        self.texts = {}
        self.size_text = ""
        self.pos = None
        self.gump1 = None
        self._build()
        UI["ui"] = self

    def _build(self):
        G = API.Gumps
        w, pad, cell = self.W, self.PAD, self.CELL
        inner = w - 2 * pad

        g = G.CreateGump(True, True)
        self.gump1 = g
        edge = G.CreateGumpColorBox(1.0, C_BORDER)
        g.Add(edge)
        bg = G.CreateGumpColorBox(1.0, BG)
        g.Add(bg)

        y = pad
        _label(g, "Remove Trap Turbo", pad, y, 15, C_TITLE)
        self.l_size = _label(g, self.size_text, w - pad - 144, y + 2, 12, C_HEAD, 54, "right")
        # scale control, top right:  [-] 100% [+]
        _button(g, "-", w - pad - 84, y, 22, 20, lambda: _change_scale(-1))
        _label(g, "%d%%" % int(UI["scale"]), w - pad - 60, y + 2, 11, C_DIM, 36, "center")
        _button(g, "+", w - pad - 22, y, 22, 20, lambda: _change_scale(1))
        y += 24

        # board, left
        bw = 5 * cell + 4
        _fill(g, pad, y, bw, bw, C_ROW)
        bx, by = pad + 2, y + 2

        #    0,  1,   2,  3,  4
        #    5,  6,   7,  8,  9
        #    10, 11, 12, 13, 14
        #    15, 16, 17, 18, 19
        #    20, 21, 22, 23, 24
        self.textlist = []
        self.boxlist = []
        for yy in range(0, 5):
            for x in range(0, 5):
                b = G.CreateGumpColorBox(1, "#FFFFFF")
                b.SetRect(S(bx + x * cell + 1), S(by + yy * cell + 1), S(cell - 2), S(cell - 2))
                b.Hue = 1
                self.boxlist.append(b)
                g.Add(b)
                t = G.CreateGumpTTFLabel("?", S(15), "#FFFFFF", aligned="center", maxWidth=S(cell))
                t.SetRect(S(bx + x * cell), S(by + yy * cell + (cell - 15) / 2.0 - 1.5),
                          S(cell), S(19))
                try:
                    t.SetAcceptMouseInput(False)
                except:
                    pass
                self.textlist.append(t)
                g.Add(t)

        # stats, right
        rx = pad + bw + 6
        rw = w - pad - rx
        hw = (rw - 4) / 2.0
        self.vals = {}
        ry = y
        self.vals["attempt"] = _cell(g, "Attempt", rx, ry, hw)
        self.vals["move"] = _cell(g, "Move", rx + hw + 4, ry, hw)
        ry += 22
        for key, name in (("path", "Path"), ("ttime", "Elapsed"), ("tdisarm", "Last disarm"),
                          ("mean", "Avg disarm"), ("skill", "Time to max")):
            self.vals[key] = _cell(g, name, rx, ry, rw)
            ry += 22
        y = max(y + bw, ry - 2) + 4

        # skill line + bar, full width
        sk = API.GetSkill("Remove Trap")
        _label(g, "Remove Trap", pad, y, 12, C_HEAD)
        self.l_skillfraction = _label(g, f"{float(sk.Value):.1f} / {sk.Cap}",
                                      pad, y, 12, C_TEXT, inner, "right")
        y += 17
        self.skillbar = G.CreateGumpSimpleProgressBar(
            S(inner), max(4, S(5)), C_BAR_BG, C_BAR_FG, int(sk.Value), int(sk.Cap))
        self.skillbar.SetPos(S(pad), S(y))
        g.Add(self.skillbar)
        y += 5 + pad

        edge.SetRect(0, 0, S(w), S(y))
        bg.SetRect(1, 1, S(w) - 2, S(y) - 2)
        if self.pos is None:
            vp = API.GetViewportBounds()
            self.pos = (vp.X + max(0, (vp.Width - S(w)) // 2),
                        vp.Y + max(0, (vp.Height - S(y)) // 2))
        g.SetRect(int(self.pos[0]), int(self.pos[1]), S(w), S(y))   # screen position is not scaled

        # redraw what was shown before a rescale
        for i in range(25):
            self._apply(i)
        for key, text in self.texts.items():
            self.vals[key].SetText(text)

        g.LayerOrder = g.LayerOrder.__class__.Over
        API.Gumps.AddGump(g)

    def rebuild(self):
        old = self.gump1
        try:
            self.pos = (int(old.GetX()), int(old.GetY()))
        except:
            pass
        try:
            if old is not None and not old.IsDisposed:
                old.Dispose()
        except:
            pass
        self._build()

    def _apply(self, index):
        c = self.cells[index]
        if c["hue"] is not None:
            self.boxlist[index].Hue = c["hue"]
        if c["text"] is not None:
            self.textlist[index].SetText(c["text"])
        if c["thue"] is not None:
            self.textlist[index].Hue = c["thue"]
        if c["alpha"] is not None:
            self.boxlist[index].Alpha = c["alpha"]

    def _settext(self, key, text):
        self.texts[key] = text
        self.vals[key].SetText(text)

    def updateBox(self, index, BHue=None, text=None, THue=None, BAlpha=None):
        """
        Updates Box and Text

        Args:
            index (int): Box/Text index.
            BHue (int): Box hue from color picker.
            text (str): Desired Text
            THue (int): Text hue from color picker.
        """

        if not self.IsValid:
            return

        c = self.cells[index]
        if BHue is not None:
            c["hue"] = BHue
            self.boxlist[index].Hue = BHue
        if text is not None:
            c["text"] = text
            self.textlist[index].SetText(text)
        if THue is not None:
            c["thue"] = THue
            self.textlist[index].Hue = THue
        if BAlpha is not None:
            c["alpha"] = BAlpha
            self.boxlist[index].Alpha = BAlpha

    def updateText(
        self,
        size=None,
        attempt=None,
        path=None,
        move=None,
        skilltime=None,
        timeelapsed=None,
        disarm_count=None,
        disarm_time=None,
        mean=None,
    ):
        """
        Updates Box and Text

        Args:
            size (int): Size of the table - 3x3...
            attempt (int): Attempt #
            path (int): Set of validated moves.
            move (int): Next Move
            skill (int): Not sure yet
            timeelapsed (int): Total time elapsed.
            disarm_count (int): Number of last trap that was disarmed.
            disarm_time (int): Time it took to disarm last trap.
            mean (int): Avg time taken to disarm all traps.
        """

        if not self.IsValid:
            return

        if size is not None:
            self.size_text = str(size) + " x " + str(size)
            self.l_size.SetText(self.size_text)
        if attempt is not None:
            self._settext("attempt", str(attempt))
        if path is not None:
            self._settext("path", str(path))
        if move is not None:
            self._settext("move", str(move))
        if skilltime is not None:
            h = round(float(skilltime) // 3600)
            m = round((float(skilltime) % 3600) // 60)
            s = round(float(skilltime) % 60)
            self._settext("skill", str(h) + "h " + str(m) + "m " + str(s) + "s")
        if timeelapsed is not None:
            h = timeelapsed // 3600
            m = (timeelapsed % 3600) // 60
            s = timeelapsed % 60
            self._settext("ttime", str(h) + "h " + str(m) + "m " + str(s) + "s")
        if (disarm_count and disarm_time) is not None:
            self._settext("tdisarm", "#" + str(disarm_count) + " in " + str(disarm_time) + "s")
        if mean is not None:
            self._settext("mean", f"{mean:.2f}s")
        self.l_skillfraction.SetText(
            f"{float(API.GetSkill('Remove Trap').Value):.1f}"
            + " / "
            + str(API.GetSkill("Remove Trap").Cap)
        )
        self.skillbar.SetProgress(
            API.GetSkill("Remove Trap").Value, API.GetSkill("Remove Trap").Cap
        )

    def reset(self, size):
        if not self.IsValid:
            return

        if size == 5:
            for i in range(25):
                self.updateBox(i, BHue=1, text="?", THue=931)
        if size == 4:
            for i in range(25):
                self.updateBox(i, BHue=1, text="?", THue=931)
            for i in range(0, 5):
                self.updateBox(20 + 1 * i, None, "", BAlpha=0)
                self.updateBox(4 + 5 * i, None, "", BAlpha=0)
        if size == 3:
            for i in range(25):
                self.updateBox(i, BHue=1, text="?", THue=931)
            for i in range(0, 5):
                for i2 in range(0, 2):
                    self.updateBox(15 + 5 * i2 + 1 * i, None, "", BAlpha=0)
                    self.updateBox(3 + 1 * i2 + 5 * i, None, "", BAlpha=0)


# Solutions
known_solutions_3x3 = [
    [Dir.Down, Dir.Right, Dir.Right, Dir.Down],
    [Dir.Down, Dir.Right, Dir.Down, Dir.Right],
    [Dir.Down, Dir.Down, Dir.Right, Dir.Right],
    [Dir.Down, Dir.Down, Dir.Right, Dir.Up, Dir.Up, Dir.Right, Dir.Down, Dir.Down],
    [Dir.Right, Dir.Right, Dir.Down, Dir.Down],
    [Dir.Right, Dir.Down, Dir.Left, Dir.Down, Dir.Right, Dir.Right],
    [Dir.Right, Dir.Down, Dir.Right, Dir.Down],
    [Dir.Right, Dir.Down, Dir.Down, Dir.Right],
]

known_solutions_4x4 = [
    [Dir.Down, Dir.Right, Dir.Down, Dir.Right, Dir.Right, Dir.Down],
    [Dir.Down, Dir.Right, Dir.Right, Dir.Up, Dir.Right, Dir.Down, Dir.Down, Dir.Down],
    [Dir.Down, Dir.Right, Dir.Right, Dir.Right, Dir.Down, Dir.Down],
    [
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Up,
        Dir.Up,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [Dir.Down, Dir.Down, Dir.Right, Dir.Up, Dir.Right, Dir.Right, Dir.Down, Dir.Down],
    [Dir.Down, Dir.Down, Dir.Down, Dir.Right, Dir.Right, Dir.Right],
    [Dir.Right, Dir.Down, Dir.Right, Dir.Right, Dir.Down, Dir.Down],
    [
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Right,
    ],
    [
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Right,
    ],
    [Dir.Right, Dir.Right, Dir.Down, Dir.Right, Dir.Down, Dir.Down],
    [Dir.Right, Dir.Right, Dir.Right, Dir.Down, Dir.Down, Dir.Down],
    [
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Left,
        Dir.Left,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Down,
    ],
]

known_solutions_5x5 = [
    [
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Right,
    ],
    [
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Up,
        Dir.Left,
        Dir.Left,
        Dir.Up,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Right,
    ],
    [
        Dir.Down,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Up,
        Dir.Up,
        Dir.Up,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [
        Dir.Down,
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Down,
    ],
    [
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Up,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Up,
        Dir.Up,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
    ],
    [
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
    ],
    [
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Down,
        Dir.Down,
    ],
    [
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Down,
        Dir.Left,
        Dir.Left,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
    ],
    [
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Down,
        Dir.Left,
        Dir.Left,
        Dir.Left,
        Dir.Left,
        Dir.Down,
        Dir.Down,
        Dir.Right,
        Dir.Right,
        Dir.Right,
        Dir.Right,
    ],
]


def debug_here(msg="", line=None):
    if DEBUG:
        frame = sys._getframe(1)
        func = frame.f_code.co_name
        shown_line = line if line else "?"
        API.SysMsg(f"[DEBUG] {func}() @ Line {shown_line} — {msg}")


# OPENING THE TRAP GUMP AND GETTING GRID SIZE
def dir_to_str(direction):  # Unicode doesn't work for some reason
    debug_here("")
    if direction == Dir.Up:
        return "^"
    if direction == Dir.Right:
        return ">"
    if direction == Dir.Down:
        return "v"
    if direction == Dir.Left:
        return "<"
    else:
        return "Unknown"


def dir_list_to_str(directions):
    debug_here("")
    return "".join([dir_to_str(d) for d in directions])


def dir_to_box(direction):
    if direction == Dir.Up:
        return -5
    if direction == Dir.Right:
        return 1
    if direction == Dir.Down:
        return 5
    if direction == Dir.Left:
        return -1
    else:
        return 0


def open_trap(serial):
    debug_here("", 100)
    while True:
        API.UseSkill("Remove Trap")
        if API.WaitForTarget("Neutral", 1):
            break
        _wait(1)
    API.Target(serial)

    return wait_for_remove_trap_gump()


def wait_for_remove_trap_gump():
    debug_here("", 112)
    trap_open_time = time.time()
    while True:
        current_time = time.time()
        gump_id = API.HasGump()  # Grab the first gump
        if API.GumpContains("Trap", gump_id):  # verify this is trap gump
            if DEBUG:
                API.SysMsg("Gump found: " + str(gump_id))
            return gump_id
        if current_time - trap_open_time > 5:  # Timer to break loop
            API.SysMsg("Gump not found.", 33)
            return 0
        _wait(pause)


def calculate_trap_size(gump_id):
    debug_here("", 129)
    raw = API.GetGump(gump_id).PacketGumpText
    # if DEBUG: API.SysMsg(str(raw))
    diamond_count = len(re.findall(r"9720", raw))  # Gray Diamond ID

    if diamond_count <= 7:
        return 3
    elif diamond_count < 23:
        return 4
    else:
        return 5


# CORE GAME LOGIC + MOVE EXECUTION
def play_game(gump_id, size, trap_serial, ui):
    debug_here("", 136)
    path = []
    failedDirections = []
    currentbox = 0

    if size == 5:
        ui.updateBox(currentbox, 69, "S", 1)
        ui.updateBox(24, 69, "E", 1)
    if size == 4:
        for i in range(0, 5):
            ui.updateBox(20 + 1 * i, None, "", BAlpha=0)
            ui.updateBox(4 + 5 * i, None, "", BAlpha=0)
        ui.updateBox(currentbox, 69, "S", 1)
        ui.updateBox(18, 69, "E", 1)
    if size == 3:
        for i in range(0, 5):
            for i2 in range(0, 2):
                ui.updateBox(15 + 5 * i2 + 1 * i, None, "", BAlpha=0)
                ui.updateBox(3 + 1 * i2 + 5 * i, None, "", BAlpha=0)
        ui.updateBox(currentbox, 69, "S", 1)
        ui.updateBox(12, 69, "E", 1)
    attempt = (
        MoveResult.ValidTry
    )  # First try is always valid/This shows the status of the current attempt
    TryDirection = Dir.Invalid
    for SafeCounter in range(0, 50):
        ui.updateText(attempt=str(SafeCounter))
        solutionFitness, foundSolution = calculate_path_fitness(size, path)
        if DEBUG:
            API.SysMsg(
                "Fitness: "
                + str(solutionFitness)
                + " Found Solution: "
                + str(foundSolution)
            )
        if solutionFitness > 0:
            if DEBUG:
                API.SysMsg(
                    "Found a match in solution database with "
                    + str(solutionFitness)
                    + "% match",
                    33,
                )
            # Continue with the missing steps of the solution
            for i in range(len(path), len(foundSolution)):
                TryDirection = foundSolution[i]
                attempt = move_to(gump_id, TryDirection, ui)
                currentbox = currentbox + dir_to_box(TryDirection)
                ui.updateBox(currentbox, 68, "")

                # Check if the step is valid. Expected result should be always valid.
                if (
                    attempt == MoveResult.WrongTry
                    or attempt == MoveResult.SomethingWentWrong
                ):
                    ui.updateBox(currentbox, 1000, "")
                    currentbox = currentbox - dir_to_box(TryDirection)
                    API.SysMsg("The found solution is not valid!!", 33)
                    break  # The found solution isn't valid.

        else:
            if attempt == MoveResult.WrongTry:
                for step in path:
                    check = move_to(gump_id, step, ui)
                    if check == (MoveResult.WrongTry or MoveResult.SomethingWentWrong):
                        return False  # Something went wrong
            TryDirection = next_direction(size, path, failedDirections)
            if DEBUG:
                API.SysMsg("Try: " + dir_to_str(TryDirection), 431)

            attempt = move_to(gump_id, TryDirection, ui)
            currentbox = currentbox + dir_to_box(TryDirection)

        pathString = dir_list_to_str(path)
        ui.updateText(path=pathString)
        if DEBUG:
            API.SysMsg(
                "Path: " + pathString + " | Next: " + dir_to_str(TryDirection), 438
            )

        if attempt == MoveResult.Disarmed:
            path.append(TryDirection)
            # if STORE_UNKNOWN_SOLUTIONS_ON_FILE == True: store_solution(size, path)
            currentbox = 0
            ui.reset(size)
            return True
        if attempt == MoveResult.WrongTry:
            if DEBUG:
                API.SysMsg("Wrong: " + dir_to_str(TryDirection), 447)
            failedDirections.append(TryDirection)
            ui.updateBox(currentbox, 33, "X", 1)
            currentbox = currentbox - dir_to_box(TryDirection)
            if open_trap(trap_serial) != gump_id:
                return False
            continue
        if attempt == MoveResult.ValidTry:
            path.append(TryDirection)
            failedDirections.clear()
            ui.updateBox(currentbox, 68, "")
            continue
        if attempt == MoveResult.SomethingWentWrong:
            return False
    API.SysMsg("Failed: Too many tries.", 33)
    return True


def move_to(gump_id, direction, ui):
    debug_here("", 193)
    API.ClearJournal()
    ui.updateText(move=dir_to_str(direction))
    # API.SysMsg("Moving: " + dir_to_str(direction), 149)
    API.ReplyGump(direction, gump_id)
    for i in range(50):
        if API.InJournal("successfully disarm"):
            if DEBUG:
                API.SysMsg("Returned 0: Succesfully Disarmed")
            return 0  # Disarmed
        if API.InJournal("fail to disarm the trap"):
            if DEBUG:
                API.SysMsg("Returned 1: Wrong Try")
            return 1  # Wrong Try
        if bool(API.HasGump(gump_id)):
            if DEBUG:
                API.SysMsg("Returned 2: Valid Try")
            return 2  # Valid Try
        _wait(0.25)
    wait_for_remove_trap_gump()

    API.CloseGump(gump_id)
    if DEBUG:
        API.SysMsg("Something went wrong. Line 484")
    return 3  # Something went wrong


def next_direction(size, prev, failed):
    debug_here("", 203)
    row, col = 0, 0
    for step in prev:
        if step == Dir.Up:
            row -= 1
        elif step == Dir.Down:
            row += 1
        elif step == Dir.Left:
            col -= 1
        elif step == Dir.Right:
            col += 1

        if row < 0 or row >= size or col < 0 or col >= size:
            API.SysMsg("NextDirection failed: out of bounds", 33)
            return Dir.Invalid

    last = prev[-1] if prev else Dir.Invalid
    options = []
    if col < size - 1 and last != Dir.Left:
        options.append(Dir.Right)
    if row < size - 1 and last != Dir.Up:
        options.append(Dir.Down)
    if col > 0 and last != Dir.Right:
        options.append(Dir.Left)
    if row > 0 and last != Dir.Down:
        options.append(Dir.Up)

    options = [d for d in options if d not in failed]
    if not options:
        return Dir.Invalid
    if len(options) == 2:
        if Dir.Up in options and Dir.Down in options:
            return Dir.Down
        if Dir.Left in options and Dir.Right in options:
            return Dir.Right

    return calculate_best_next(size, prev, options)


# FITNESS MATCHING AND DIRECT SOLUTION
def calculate_path_fitness(size, path):
    debug_here("", 254)
    pathSolution = []
    available_solutions = []
    if size == 3:
        available_solutions = known_solutions_3x3
    elif size == 4:
        available_solutions = known_solutions_4x4
    elif size == 5:
        available_solutions = known_solutions_5x5

    cntMatch = 0
    strPath = dir_list_to_str(path)

    for solution in available_solutions:
        strSolution = dir_list_to_str(solution)
        if strSolution.startswith(strPath):
            cntMatch += 1
            pathSolution = solution

    if cntMatch == 0:
        return 0, []
    if cntMatch > 1:
        return 0, []

    fitness = len(path) / len(pathSolution) * 100
    if DEBUG:
        API.SysMsg(
            str(fitness) + "% match. Steps: " + dir_list_to_str(pathSolution), 91
        )
    return fitness, pathSolution


def calculate_best_next(size, current_path, options):
    debug_here("", 258)
    if len(current_path) < 2:
        return options[0]

    if size == 3:
        known = known_solutions_3x3
    elif size == 4:
        known = known_solutions_4x4
    elif size == 5:
        known = known_solutions_5x5
    else:
        return Dir.Invalid

    path_str = dir_list_to_str(current_path)

    for solution in known:
        if dir_list_to_str(solution).startswith(path_str):
            if len(solution) > len(current_path):
                next_dir = solution[len(current_path)]
                if next_dir in options:
                    return next_dir
            break

    return options[0]


# # LOGGING UNKNOWN SOLUTIONS
# def store_solution(size, path):
#     debug_here("",285)
#     path_str = f"{size}:{dir_list_to_str(path)}"
#     data_dir = os.path.join(API.RootPath(), "Data")
#     path_file = os.path.join(data_dir, "RemoveTraps.txt")

#     # Avoid duplicates
#     if os.path.exists(path_file):
#         with open(path_file, "r") as f:
#             if path_str in f.read():
#                 return

#     with open(path_file, "a") as f:
#         f.write(path_str + "\n")


# MAIN LOOP
def run():
    debug_here("", 307)
    _load_scale()
    trap_serial = API.RequestTarget(10)
    API.SysMsg("Select the trap to disarm.")

    ui = None
    counter = 0
    start_time = time.time()
    starting_skill = API.GetSkill("Remove Trap").Value
    skill_time_remaining = None
    while True:
        debug_here("", 315)
        trap_time = time.time()

        gump_id = open_trap(trap_serial)
        if not gump_id:
            continue

        size = calculate_trap_size(gump_id)
        if ui is None:
            ui = CircuitUI(gump_id)
        ui.updateText(size=calculate_trap_size(gump_id))  # Clear unused squares
        play_game(gump_id, size, trap_serial, ui)

        elapsed = time.time() - trap_time
        total_time = time.time() - start_time

        counter += 1  # Trap counter
        avg = round(total_time / counter, 2)

        # Skill and skill rate calculations
        current_skill = API.GetSkill("Remove Trap").Value
        gain_rate = (current_skill - starting_skill) / int(total_time)
        if gain_rate != 0:
            skill_time_remaining = (
                API.GetSkill("Remove Trap").Cap - current_skill
            ) / gain_rate

        ui.updateText(
            None,
            None,
            None,
            None,
            skill_time_remaining,
            int(total_time),
            counter,
            int(elapsed),
            avg,
        )


run()
