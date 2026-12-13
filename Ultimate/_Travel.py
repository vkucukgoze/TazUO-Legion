# ============================================================================
# _Travel.py - Travel module of Ultimate (driven by _panel_host)
#
# Every way to travel with a runebook, a runic atlas or a loose rune:
#   Runebook / Runic Atlas : Recall (spell), Recall (charges), Gate Travel,
#                            Sacred Journey - to any slot (atlas: 48, with pages)
#   Rune in your backpack  : Recall / Gate Travel / Sacred Journey (cast on it),
#                            Mark a rune
#   Moongate               : walk into / use the gate you just opened
# Saved spots: Home + 3 favourites + "Repeat last", all on hotkeys / main menu.
#
# Nothing here blocks: a trip is a small state machine (open book -> flip page
# -> pick rune -> press button -> watch for arrival) advanced by one STEP each
# loop. The trip holds the core "spell" channel, so no other module casts
# while you travel.
#
# Other modules use it through the core:
#     t = core.service("travel")
#     if t and t["ready"]():
#         t["go"](book_serial, slot, "recall", on_done=fn, on_fail=fn)
#     t["go_rune"](rune_serial, "recall"); t["mark"](rune_serial)
#     t["go_saved"]("home"); t["busy"](); t["cancel"]()
#     t["can_travel"]("gate") -> (ok, reason)
# on_done() is called on arrival, on_fail(reason) when the trip gave up.
# Slots are 1-based (1-16 runebook, 1-48 atlas).
#
# CHECK IN GAME (shard dependent, all changeable below):
#   runebook gump 89, atlas gump 498, runebook button layout ("offset" =
#   Recall 50+n / Sacred Journey 75+n, what your Razor lumberjack used;
#   "classic" = 2+6n+type, what Unverified\RunebookRecaller used), and the
#   atlas Gate / Sacred Journey / Charges buttons (only Recall = 4 was used
#   by a working script).
# ============================================================================

API = globals().get("API")     # injected by Ultimate.py; LegionScripts\API.py is only an IntelliSense stub
core = globals().get("core")   # the shared _panel_core, injected by _panel_host

NAME = "Travel"
BACKGROUND = True     # no window of its own: always ON; gatherers show draw_setup()

# ----------------------------- shard settings -------------------------------
RUNEBOOK_GUMP   = 89           # 0x59
ATLAS_GUMP      = 498          # 0x1F2
RUNEBOOK_SLOTS  = 16
ATLAS_SLOTS     = 48
ATLAS_PAGE_SIZE = 16

# Runebook buttons. n = slot index starting at 0.
RB_OFFSET = {"charges": 10, "recall": 50, "sj": 75, "gate": 100}   # base + n
RB_CLASSIC_TYPE = {"charges": 0, "recall": 3, "gate": 4, "sj": 5}  # 2 + 6n + type
DEFAULT_LAYOUT = "offset"

# Runic atlas buttons.
ATLAS_RUNE_BASE   = 100        # slot 1 = 100 ... slot 48 = 147
ATLAS_NEXT_PAGE   = 1150
ATLAS_ACTION = {"recall": 4, "charges": 5, "gate": 6, "sj": 7}     # only 4 verified

ATLAS_GRAPHICS = (0x9C16, 0x9C17, 0x9C18, 0x9C19)   # hint only; the gump decides
MOONGATES      = (0x0F6C, 0x0DDA, 0x1FD4, 0x1FE7)

# ----------------------------- timing / rules -------------------------------
GUMP_TIMEOUT_MS = 5000
REGUMP_DELAY_MS = 300
CAST_TIMEOUT_MS = 9000          # button pressed -> arrival / gate seen
MARK_WAIT_MS    = 2500
RETRY_DELAY_MS  = 1500
MAX_ATTEMPTS    = 3
TRIP_HOLD_MS    = 20000         # spell channel held while a trip runs
RECOVERY_MS     = 1600

METHODS = [("recall", "Recall"), ("charges", "Charges"), ("gate", "Gate"), ("sj", "Sacred J.")]
METHOD_NAME = dict(METHODS)
SPELL = {"recall": "Recall", "gate": "Gate Travel", "sj": "Sacred Journey", "mark": "Mark"}
MANA = {"recall": 11, "gate": 40, "sj": 10, "mark": 20, "charges": 0}
SJ_TITHING = 15

# Journal lines (lower case). FATAL ones end the trip, the rest are retried.
FAIL_FATAL = ["location is blocked", "is empty", "not marked", "no charges",
              "insufficient mana", "more reagents", "not have enough", "too encumbered",
              "cannot recall", "can't recall", "cannot teleport", "cannot gate",
              "cannot travel", "not allowed", "you cannot do that", "can't do that here",
              "tithing points", "needs time to recharge"]
FAIL_RETRY = ["fizzles", "concentration is disturbed", "not yet recovered",
              "already casting", "you are frozen"]
FAIL_ALL = FAIL_FATAL + FAIL_RETRY

# ----------------------------- persistence ----------------------------------
K = "Travel:"
KEY_BOOKS, KEY_SEL, KEY_METHOD, KEY_LAST = K + "Books", K + "Sel", K + "Method", K + "Last"
KEY_NAMES = K + "Names:%d"
SAVED = ("home", "fav1", "fav2", "fav3")
SAVED_LABEL = {"home": "Home", "fav1": "Fav 1", "fav2": "Fav 2", "fav3": "Fav 3"}

MAX_BOOK_ROWS = 6

# books: serial -> {"serial", "kind": "book"|"atlas"|"?", "layout", "name"}
books = {}
book_order = []
names = {}            # serial -> {slot: name}
saved = {}            # "home" -> dest dict
st = {"on": True, "sel": 0, "method": "recall", "layout": DEFAULT_LAYOUT, "page": 0, "last": None,
      "trip": None, "msg": "Idle"}
_w = {"trip": None}


# ============================================================================
# helpers
# ============================================================================
def _say(text, hue=None):
    st["msg"] = text
    core.head(text, core.HUE_INFO if hue is None else hue)


def _player_pos():
    p = API.Player
    try:
        m = API.GetMap()
    except:
        m = -1
    return (int(p.X), int(p.Y), m)


def _item(serial):
    try:
        return API.FindItem(int(serial))
    except:
        return None


def _item_name(serial):
    it = _item(serial)
    if it is None:
        return "0x%08X" % int(serial)
    try:
        if it.Name:
            return str(it.Name)
    except:
        pass
    try:
        return (API.ItemNameAndProps(int(serial), False) or "").split("\n")[0] or "book"
    except:
        return "book"


def _has_gump(gid):
    try:
        return bool(API.HasGump(gid))
    except:
        return False


def _close_gump(gid):
    try:
        if API.HasGump(gid):
            API.CloseGump(gid)
    except:
        pass


def _slots(book):
    return ATLAS_SLOTS if book.get("kind") == "atlas" else RUNEBOOK_SLOTS


def _book(serial, create=True):
    serial = int(serial)
    b = books.get(serial)
    if b is None and create:
        it = _item(serial)
        kind = "?"
        try:
            if it is not None and int(it.Graphic) in ATLAS_GRAPHICS:
                kind = "atlas"
        except:
            pass
        b = {"serial": serial, "kind": kind, "layout": st.get("layout", DEFAULT_LAYOUT),
             "name": _item_name(serial) if it is not None else "0x%08X" % serial}
    return b


def _rune_name(serial, slot):
    return names.get(int(serial), {}).get(int(slot), "")


def _gate_nearby(rng=3):
    try:
        for it in API.GetItemsOnGround(rng) or []:
            if int(it.Graphic) in MOONGATES:
                return it
    except:
        pass
    return None


# ----------------------------- persistence ----------------------------------
def _enc(text):
    return str(text).replace("|", "/").replace(";", ",").replace("=", "-")


def _save_books():
    core.pset(KEY_BOOKS, ";".join("%d|%s|%s|%s" % (s, books[s]["kind"], books[s]["layout"],
                                                   _enc(books[s]["name"])) for s in book_order))


def _load_books():
    books.clear()
    del book_order[:]
    for part in core.pget(KEY_BOOKS, "").split(";"):
        f = part.split("|")
        if len(f) < 4:
            continue
        try:
            s = int(f[0])
        except:
            continue
        books[s] = {"serial": s, "kind": f[1] or "?",
                    "layout": f[2] if f[2] in ("offset", "classic") else DEFAULT_LAYOUT,
                    "name": f[3]}
        book_order.append(s)
        _load_names(s)


def _save_names(serial):
    d = names.get(serial, {})
    core.pset(KEY_NAMES % serial, "|".join("%d=%s" % (k, _enc(v)) for k, v in sorted(d.items())))


def _load_names(serial):
    d = {}
    for part in core.pget(KEY_NAMES % serial, "").split("|"):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                d[int(k)] = v
            except:
                pass
    names[serial] = d


def _dest_str(d):
    if not d:
        return ""
    if d["kind"] == "rune":
        return "rune|%d|%s" % (d["serial"], d["method"])
    return "book|%d|%d|%s" % (d["serial"], d["slot"], d["method"])


def _dest_parse(text):
    f = (text or "").split("|")
    try:
        if f[0] == "rune" and len(f) >= 3:
            return {"kind": "rune", "serial": int(f[1]), "method": f[2]}
        if f[0] == "book" and len(f) >= 4:
            return {"kind": "book", "serial": int(f[1]), "slot": int(f[2]), "method": f[3]}
    except:
        pass
    return None


def _dest_text(d):
    if not d:
        return "(not set)"
    m = METHOD_NAME.get(d["method"], d["method"])
    if d["kind"] == "rune":
        return "%s: rune %s" % (m, _item_name(d["serial"])[:12])
    b = books.get(d["serial"])
    nm = _rune_name(d["serial"], d["slot"])
    where = nm[:12] if nm else "#%d" % d["slot"]
    return "%s: %s %s" % (m, (b["name"] if b else "book")[:10], where)


# ============================================================================
# checks
# ============================================================================
def can_travel(method):
    """(ok, reason). Mana / tithing only; skills are left to the server."""
    try:
        p = API.Player
        if p.IsDead:
            return False, "You are dead"
        need = MANA.get(method, 0)
        if p.Mana < need:
            return False, "Not enough mana for %s (%d)" % (METHOD_NAME.get(method, method), need)
        if method == "sj" and int(getattr(p, "TithingPoints", SJ_TITHING) or 0) < SJ_TITHING:
            return False, "Not enough tithing points for Sacred Journey"
    except:
        pass
    return True, ""


def busy():
    return st["trip"] is not None


def ready():
    return st["on"]


# ============================================================================
# trips
# ============================================================================
def _new_trip(kind, method, on_done, on_fail, label):
    return {"kind": kind, "method": method, "on_done": on_done, "on_fail": on_fail,
            "label": label, "stage": "", "at": 0, "deadline": 0, "pressed": 0,
            "attempts": 0, "seq": [], "start": None, "book": None, "slot": 0, "rune": 0}


def _channel_ok():
    """The spell channel is free (your click: only a real cast in progress blocks)."""
    if core.is_casting() or not core.free("spell"):
        if core._user["on"]:
            core._user["retry"] = True
        return False
    return True


def _refuse(reason, on_fail):
    _say(reason, core.HUE_WARN)
    if on_fail:
        try:
            on_fail(reason)
        except:
            pass
    return False


def go(book_serial, slot, method=None, on_done=None, on_fail=None, label=None):
    """Travel with a runebook / runic atlas slot. Returns True if started."""
    method = method or st["method"]
    if not st["on"]:
        return _refuse("Travel module is OFF", on_fail)
    if busy():
        return _refuse("Already travelling", on_fail)
    ok, why = can_travel(method)
    if not ok:
        return _refuse(why, on_fail)
    b = books.get(int(book_serial)) or _book(book_serial)
    slot = int(slot)
    if slot < 1 or slot > (ATLAS_SLOTS if b["kind"] in ("atlas", "?") else RUNEBOOK_SLOTS):
        return _refuse("Invalid slot %d" % slot, on_fail)
    if _item(b["serial"]) is None:
        return _refuse("Book not found (%s)" % b["name"], on_fail)
    if not _channel_ok():
        return False
    t = _new_trip("book", method, on_done, on_fail,
                  label or "%s %s #%d" % (METHOD_NAME.get(method, method), b["name"][:12], slot))
    t["book"], t["slot"] = b, slot
    st["trip"] = t
    st["last"] = {"kind": "book", "serial": b["serial"], "slot": slot, "method": method}
    core.pset(KEY_LAST, _dest_str(st["last"]))
    core.hold("spell", TRIP_HOLD_MS)
    return _open_book(t)                # False: on_fail was already called


def go_rune(rune_serial, method=None, on_done=None, on_fail=None, label=None):
    """Recall / Gate Travel / Sacred Journey cast on a rune item."""
    method = method or st["method"]
    if method == "charges":
        method = "recall"
    if not st["on"]:
        return _refuse("Travel module is OFF", on_fail)
    if busy():
        return _refuse("Already travelling", on_fail)
    ok, why = can_travel(method)
    if not ok:
        return _refuse(why, on_fail)
    if not _channel_ok():
        return False
    t = _new_trip("rune", method, on_done, on_fail,
                  label or "%s rune" % METHOD_NAME.get(method, method))
    t["rune"] = int(rune_serial)
    st["trip"] = t
    st["last"] = {"kind": "rune", "serial": int(rune_serial), "method": method}
    core.pset(KEY_LAST, _dest_str(st["last"]))
    return _cast_on_rune(t)


def mark(rune_serial, on_done=None, on_fail=None):
    """Mark a rune where you stand."""
    if not st["on"]:
        return _refuse("Travel module is OFF", on_fail)
    if busy():
        return _refuse("Already travelling", on_fail)
    ok, why = can_travel("mark")
    if not ok:
        return _refuse(why, on_fail)
    if not _channel_ok():
        return False
    t = _new_trip("mark", "mark", on_done, on_fail, "Mark rune")
    t["rune"] = int(rune_serial)
    st["trip"] = t
    return _cast_on_rune(t)


def read_names_of(book_serial, on_done=None):
    """Opens a runebook and stores its rune names (no travel)."""
    if busy():
        return _refuse("Busy travelling", None)
    b = books.get(int(book_serial)) or _book(book_serial)
    t = _new_trip("scan", "", on_done, None, "Read names: %s" % b["name"][:12])
    t["book"] = b
    st["trip"] = t
    return _open_book(t)


def go_dest(d, on_done=None, on_fail=None):
    if not d:
        return _refuse("Nothing saved there", on_fail)
    if d["kind"] == "rune":
        return go_rune(d["serial"], d["method"], on_done, on_fail)
    return go(d["serial"], d["slot"], d["method"], on_done, on_fail)


def go_saved(name, on_done=None, on_fail=None):
    return go_dest(saved.get(name), on_done, on_fail)


def cancel(reason="Trip cancelled"):
    t = st["trip"]
    if t is None:
        return
    _close_gump(RUNEBOOK_GUMP)
    _close_gump(ATLAS_GUMP)
    _end(t, False, reason)


# ----------------------------- trip internals -------------------------------
def _open_book(t):
    t["attempts"] += 1
    _close_gump(RUNEBOOK_GUMP)
    _close_gump(ATLAS_GUMP)
    try:
        API.UseObject(int(t["book"]["serial"]))
    except Exception as e:
        _end(t, False, "Could not open book: %s" % e)
        return False
    n = core.now_ms()
    t["stage"], t["at"], t["deadline"] = "gump", n + 150, n + GUMP_TIMEOUT_MS
    t["seq"] = []
    return True
    core.set_status("%s: opening book" % t["label"])


def _cast_on_rune(t):
    spell = SPELL[t["method"]]

    def _done():
        t["stage"] = "watch"
        t["pressed"] = core.now_ms()
        t["deadline"] = t["pressed"] + (MARK_WAIT_MS if t["kind"] == "mark" else CAST_TIMEOUT_MS)
        core.hold("spell", TRIP_HOLD_MS)

    def _fail():
        if st["trip"] is t:
            _end(t, False, "%s: no target cursor" % spell)

    t["attempts"] += 1
    t["start"] = _player_pos()
    t["stage"] = "cast"
    t["deadline"] = core.now_ms() + core.TARGET_TIMEOUT_MS + 6000
    if core.cast(spell, t["rune"], on_done=_done, on_fail=_fail, label=t["label"]):
        return True
    st["trip"] = None
    return False


def _open_gump_kind():
    if _has_gump(ATLAS_GUMP):
        return ATLAS_GUMP, "atlas"
    if _has_gump(RUNEBOOK_GUMP):
        return RUNEBOOK_GUMP, "book"
    return 0, ""


def _gump_text(gid):
    out = []
    try:
        g = API.GetGump(gid)
        for attr in ("PacketGumpText", "PacketGumpLayout", "Layout"):
            v = getattr(g, attr, None)
            if v:
                out.append(str(v))
    except:
        pass
    return "\n".join(out)


def _detect_layout(text):
    """Button ids in the gump layout tell which runebook it is (if the layout is readable)."""
    import re
    ids = set()
    for m in re.finditer(r"button\s+-?\d+\s+-?\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+(\d+)", text or "", re.I):
        ids.add(int(m.group(1)))
    if 50 in ids and 75 in ids:
        return "offset"
    if 5 in ids and 11 in ids:
        return "classic"
    return ""


def _parse_runebook_names(text):
    """Runebook PacketGumpText: lines 2..17 are slots 1-16 (Unverified\\RuneBookParser)."""
    lines = [l.strip() for l in (text or "").split("\n")]
    out = {}
    for i in range(RUNEBOOK_SLOTS):
        idx = 2 + i
        if idx < len(lines):
            nm = lines[idx]
            if nm and nm.lower() != "empty" and not nm.isdigit():
                out[i + 1] = nm
    return out


def _book_sequence(t, kind):
    b, slot, method = t["book"], t["slot"], t["method"]
    n = slot - 1
    if kind == "atlas":
        btn = ATLAS_ACTION.get(method)
        if btn is None:
            return None
        return [ATLAS_NEXT_PAGE] * (n // ATLAS_PAGE_SIZE) + [ATLAS_RUNE_BASE + n, btn]
    if slot > RUNEBOOK_SLOTS:
        return None
    if b["layout"] == "classic":
        return [2 + 6 * n + RB_CLASSIC_TYPE[method]]
    return [RB_OFFSET[method] + n]


def _on_book_gump(t, gid, kind):
    b = t["book"]
    changed = False
    if b["kind"] != kind:
        b["kind"] = kind
        changed = True
    text = _gump_text(gid)
    if kind == "book":
        lay = _detect_layout(text)
        if lay and lay != b["layout"]:
            b["layout"] = lay
            changed = True
    if changed and b["serial"] in books:
        _save_books()
        core.request_redraw()

    if t["kind"] == "scan":
        if kind == "book":
            found = _parse_runebook_names(text)
            names[b["serial"]] = found
            _save_names(b["serial"])
            _close_gump(gid)
            core.request_redraw()
            _end(t, True, "%d rune names read" % len(found))
        else:
            _close_gump(gid)
            _end(t, True, "Atlas found (names are read from runebooks only)")
        return

    if not t["seq"]:
        seq = _book_sequence(t, kind)
        if not seq:
            _close_gump(gid)
            _end(t, False, "Slot %d / %s not possible with this %s" %
                 (t["slot"], METHOD_NAME.get(t["method"]), "atlas" if kind == "atlas" else "runebook"))
            return
        t["seq"] = seq
        t["start"] = _player_pos()
    btn = t["seq"].pop(0)
    try:
        API.ReplyGump(btn, gid)
    except Exception as e:
        _end(t, False, "Book button failed: %s" % e)
        return
    n = core.now_ms()
    if t["seq"]:
        t["stage"], t["at"], t["deadline"] = "gump", n + REGUMP_DELAY_MS, n + GUMP_TIMEOUT_MS
    else:
        t["stage"], t["pressed"], t["deadline"] = "watch", n, n + CAST_TIMEOUT_MS
        core.set_status("%s: casting" % t["label"])


def _arrived(t):
    if t["method"] == "gate":
        return _gate_nearby() is not None
    if t["start"] is None:
        return False
    return _player_pos() != t["start"]


def _end(t, ok, msg):
    if st["trip"] is t:
        st["trip"] = None
    if t["kind"] != "scan":             # a name scan never held the spell channel
        core.release("spell")
    if ok and t["kind"] != "scan":
        core.hold_reset("spell", RECOVERY_MS)
    _say(msg, core.HUE_OK if ok else core.HUE_WARN)
    cb = t["on_done"] if ok else t["on_fail"]
    if cb:
        try:
            if ok:
                cb()
            else:
                cb(msg)
        except Exception as e:
            core.say("Travel callback error: %s" % e, core.HUE_ERR)


def _retry_or_fail(t, reason):
    if t["attempts"] < MAX_ATTEMPTS and t["kind"] in ("book", "rune", "mark"):
        core.set_status("%s - retrying (%d/%d)" % (reason, t["attempts"] + 1, MAX_ATTEMPTS))
        core.release("spell")           # else the rune retry waits for the 20 s trip hold
        t["stage"], t["at"] = "retry", core.now_ms() + RETRY_DELAY_MS
        return
    _end(t, False, "%s: %s" % (t["label"], reason))


def step_trip():
    t = st["trip"]
    if t is None:
        return False
    n = core.now_ms()
    stage = t["stage"]

    if stage == "retry":
        if n >= t["at"]:
            if t["kind"] == "book":
                core.hold("spell", TRIP_HOLD_MS)
                _open_book(t)
            elif core.free("spell", "cursor") and not core.is_casting():
                if not _cast_on_rune(t):
                    st["trip"] = t
                    t["stage"], t["at"] = "retry", n + 500
        return True

    if stage == "gump":
        if n < t["at"]:
            return True
        gid, kind = _open_gump_kind()
        if gid:
            _on_book_gump(t, gid, kind)
        elif n >= t["deadline"]:
            _retry_or_fail(t, "book did not open")
        return True

    if stage == "cast":                       # rune spell: core is clicking the rune
        if n >= t["deadline"]:
            _end(t, False, "%s: no cast" % t["label"])
        return True

    if stage == "watch":
        lines = t["pressed"]
        if t["kind"] != "mark" and _arrived(t):
            _end(t, True, "Arrived: %s" % t["label"] if t["method"] != "gate"
                 else "Gate open: %s" % t["label"])
            return True
        if core.journal_since(FAIL_FATAL, lines):
            _close_gump(RUNEBOOK_GUMP)
            _close_gump(ATLAS_GUMP)
            _end(t, False, "%s: %s" % (t["label"], _fail_line(lines)))
            return True
        if core.journal_since(FAIL_RETRY, lines):
            _retry_or_fail(t, _fail_line(lines))
            return True
        if n >= t["deadline"]:
            if t["kind"] == "mark":
                _end(t, True, "Rune marked")
            else:
                _retry_or_fail(t, "no arrival seen")
        return True
    return True


def _fail_line(since):
    for line in core.journal_text_since(since):
        low = line.lower()
        for x in FAIL_ALL:
            if x in low:
                return line.strip()[:40]
    return "failed"


# ============================================================================
# user actions
# ============================================================================
def set_method(m):
    st["method"] = m
    core.pset(KEY_METHOD, m)
    h = saved.get("home")
    if h:                               # Home follows the chosen method
        h["method"] = "recall" if (m == "charges" and h["kind"] == "rune") else m
        core.pset(K + "home", _dest_str(h))
    core.set_status("Travel method: %s" % METHOD_NAME[m])
    core.request_redraw()


def select_book(serial):
    st["sel"] = int(serial)
    st["page"] = 0
    core.pset(KEY_SEL, st["sel"])
    core.request_redraw()


def set_page(p):
    st["page"] = p
    core.request_redraw()


def add_book():
    core.head("Target a runebook or runic atlas", core.HUE_INFO)
    serial = API.RequestTarget(15)
    if not serial:
        return
    serial = int(serial)
    if serial not in books:
        books[serial] = _book(serial)
        book_order.append(serial)
        names.setdefault(serial, {})
        _save_books()
    select_book(serial)
    core.head("Added: %s" % books[serial]["name"], core.HUE_OK)
    core.run_now(_scan_selected)          # reads names + book type right away


def remove_book():
    s = st["sel"]
    if s not in books:
        core.head("Select a book first", core.HUE_WARN)
        return
    del books[s]
    book_order.remove(s)
    names.pop(s, None)
    core.pset(KEY_NAMES % s, "")
    _save_books()
    st["sel"] = book_order[0] if book_order else 0
    core.pset(KEY_SEL, st["sel"])
    core.request_redraw()


def toggle_kind():
    b = books.get(st["sel"])
    if b is None:
        return
    b["kind"] = "atlas" if b["kind"] != "atlas" else "book"
    st["page"] = 0
    _save_books()
    core.request_redraw()


def toggle_layout():
    b = books.get(st["sel"])
    if b is None:
        return
    b["layout"] = "classic" if b["layout"] == "offset" else "offset"
    _save_books()
    core.head("Runebook buttons: %s" % _layout_text(b["layout"]), core.HUE_INFO)
    core.request_redraw()


def _layout_text(lay):
    return "2+6n (classic)" if lay == "classic" else "50+n/75+n"


def _scan_selected():
    if st["sel"] not in books:
        core.head("Select a book first", core.HUE_WARN)
        return
    read_names_of(st["sel"])


def travel_slot(slot):
    if st["sel"] not in books:
        core.head("Select a book first", core.HUE_WARN)
        return
    go(st["sel"], slot)


def rune_pick(method):
    core.head("Target the rune for %s" % METHOD_NAME.get(method, method), core.HUE_INFO)
    serial = API.RequestTarget(15)
    if serial:
        core.run_now(go_rune, int(serial), method)   # own entry: a busy retry won't re-ask


def mark_pick():
    core.head("Target the rune to Mark", core.HUE_INFO)
    serial = API.RequestTarget(15)
    if serial:
        core.run_now(mark, int(serial))


def enter_gate():
    g = _gate_nearby(6)
    if g is None:
        core.head("No moongate nearby", core.HUE_WARN)
        return
    try:
        if int(g.Distance) <= 1:
            API.UseObject(g.Serial)
        else:
            API.Pathfind(int(g.X), int(g.Y), distance=0)
        core.set_status("Entering gate")
    except Exception as e:
        core.say("Enter gate failed: %s" % e, core.HUE_ERR)


def go_last():
    go_dest(st["last"])


def save_last_as(name):
    if not st["last"]:
        core.head("Travel somewhere first", core.HUE_WARN)
        return
    saved[name] = dict(st["last"])
    core.pset(K + name, _dest_str(saved[name]))
    core.head("%s = %s" % (SAVED_LABEL[name], _dest_text(saved[name])), core.HUE_OK)
    core.request_redraw()


def cancel_user():
    if busy():
        cancel()
    else:
        core.set_status("No trip running")


# ----------------------------- setup shown by other modules -----------------
RUNE_GRAPHICS = (0x1F14, 0x1F15, 0x1F16, 0x1F17)


def _set_saved(name, d):
    saved[name] = d
    core.pset(K + name, _dest_str(d))
    core.request_redraw()


def pick_home():
    """Queue-safe: target a rune (Home = that rune) or a runebook / atlas (Home = a slot)."""
    core.head("Target your HOME rune, runebook or runic atlas", core.HUE_INFO)
    s = API.RequestTarget(15)
    if not s:
        return
    s = int(s)
    it = _item(s)
    if it is not None and int(it.Graphic) in RUNE_GRAPHICS:
        m = "recall" if st["method"] == "charges" else st["method"]
        _set_saved("home", {"kind": "rune", "serial": s, "method": m})
    else:
        if s not in books:
            books[s] = _book(s)
            book_order.append(s)
            names.setdefault(s, {})
            _save_books()
        _set_saved("home", {"kind": "book", "serial": s, "slot": 1, "method": st["method"]})
    core.head("Home = %s" % _dest_text(saved["home"]), core.HUE_OK)


def home_slot(d):
    h = saved.get("home")
    if not h or h["kind"] != "book":
        return
    h["slot"] = max(1, min(_slots(_book(h["serial"])), h["slot"] + d))
    _set_saved("home", h)


def toggle_default_layout():
    lay = "classic" if st["layout"] == "offset" else "offset"
    st["layout"] = lay
    core.pset(K + "Layout", lay)
    for b in books.values():            # every runebook uses it
        b["layout"] = lay
    _save_books()
    core.head("Runebook buttons: %s" % _layout_text(lay), core.HUE_INFO)
    core.request_redraw()


def setup_signature():
    return (st["method"], st["layout"], _dest_str(saved.get("home")))


def draw_setup(ui):
    """Travel settings, drawn inside a gathering module's Options."""
    ui.heading("Travel")
    ui.grid([(label, (lambda m=m: set_method(m)), ui.ON if st["method"] == m else None)
             for m, label in METHODS], cols=4)
    h = saved.get("home")
    bw = 46
    ui.box(ui.PAD, ui.y, ui.W - 2 * ui.PAD - bw - 4, 22, ui.C_SEL if h else ui.C_ROW)
    ui.label(("Home: %s" % _dest_text(h).split(": ", 1)[-1])[:32], ui.PAD + 4, ui.y + 4, 11)
    ui.button("Set", ui.W - ui.PAD - bw, ui.y, bw, 22, core.queue(pick_home))
    ui.y += 25
    if h and h["kind"] == "book":
        ui.stepper("Home slot %d" % h["slot"], lambda: home_slot(-1), lambda: home_slot(1))
    ui.grid([("Btns: %s" % _layout_text(st["layout"]), toggle_default_layout),
             ("Go Home", core.queue(go_saved, "home")),
             ("Cancel Trip", cancel_user, ui.OFF)], cols=3)


# ============================================================================
# module interface
# ============================================================================
STEPS = [(1, "Travel: trip", step_trip)]

Q = core.queue
ACTIONS = [
    ("tr_home",     "Saved",  "Go Home",       Q(go_saved, "home")),
    ("tr_fav1",     "Saved",  "Fav 1",         Q(go_saved, "fav1")),
    ("tr_fav2",     "Saved",  "Fav 2",         Q(go_saved, "fav2")),
    ("tr_fav3",     "Saved",  "Fav 3",         Q(go_saved, "fav3")),
    ("tr_last",     "Saved",  "Repeat Last",   Q(go_last)),
    ("tr_cancel",   "Saved",  "Cancel Trip",   cancel_user),

    ("tr_recall",   "Method", "Recall",        lambda: set_method("recall")),
    ("tr_charges",  "Method", "Charges",       lambda: set_method("charges")),
    ("tr_gate",     "Method", "Gate",          lambda: set_method("gate")),
    ("tr_sj",       "Method", "Sacred J.",     lambda: set_method("sj")),

    ("tr_r_recall", "Rune",   "Recall Rune",   Q(rune_pick, "recall")),
    ("tr_r_gate",   "Rune",   "Gate Rune",     Q(rune_pick, "gate")),
    ("tr_r_sj",     "Rune",   "SJ Rune",       Q(rune_pick, "sj")),
    ("tr_mark",     "Rune",   "Mark Rune",     Q(mark_pick)),
    ("tr_enter",    "Rune",   "Enter Gate",    Q(enter_gate)),

    ("tr_add",      "Books",  "Add Book",      Q(add_book)),
    ("tr_names",    "Books",  "Read Names",    Q(_scan_selected)),
]

DEFAULT_PINS = ["tr_home", "tr_fav1", "tr_fav2", "tr_last", "tr_r_recall", "tr_enter"]

SERVICE = {"go": go, "go_rune": go_rune, "mark": mark, "go_saved": go_saved,
           "go_dest": go_dest, "busy": busy, "cancel": cancel, "can_travel": can_travel,
           "ready": ready, "read_names": read_names_of, "METHODS": [m for m, _ in METHODS],
           "last": lambda: dict(st["last"]) if st["last"] else None,
           "method": lambda: st["method"],
           "draw_setup": lambda ui: draw_setup(ui), "setup_signature": lambda: setup_signature(),
           "saved": lambda name: dict(saved[name]) if name in saved else None}


def load():
    _load_books()
    st["sel"] = core.pget_int(KEY_SEL, 0)
    if st["sel"] not in books:
        st["sel"] = book_order[0] if book_order else 0
    m = core.pget(KEY_METHOD, "recall")
    st["method"] = m if m in METHOD_NAME else "recall"
    lay = core.pget(K + "Layout", DEFAULT_LAYOUT)
    st["layout"] = lay if lay in ("offset", "classic") else DEFAULT_LAYOUT
    st["last"] = _dest_parse(core.pget(KEY_LAST, ""))
    for name in SAVED:
        d = _dest_parse(core.pget(K + name, ""))
        if d:
            saved[name] = d
    core.services["travel"] = SERVICE


def on_start():
    st["on"] = True


def on_stop():
    st["on"] = False
    if busy():
        cancel("Travel stopped")


def main_info():
    t = st["trip"]
    if t is not None:
        return "%s..." % t["label"]
    return "%s | Home: %s" % (METHOD_NAME[st["method"]],
                              _dest_text(saved.get("home")).split(": ", 1)[-1])


def action_state(aid):
    if aid.startswith("tr_") and aid[3:] in METHOD_NAME:
        return st["method"] == aid[3:]
    if aid == "tr_cancel":
        return True if busy() else None
    return None


def tab_signature():
    b = books.get(st["sel"])
    return (tuple(book_order), st["sel"], st["method"], st["page"],
            tuple((s, books[s]["kind"], books[s]["layout"]) for s in book_order),
            tuple(sorted(names.get(st["sel"], {}).items())),
            tuple(_dest_str(saved.get(n)) for n in SAVED), _dest_str(st["last"]),
            b["kind"] if b else "")


def build_tab(ui):
    ui.heading("Method (books and runes)")
    ui.grid([(label, (lambda m=m: set_method(m)), ui.ON if st["method"] == m else None,
              "tr_" + m) for m, label in METHODS], cols=4)

    # ---- saved spots ----
    ui.heading("Saved spots")
    ui.grid([("%s: %s" % (SAVED_LABEL[n], _dest_text(saved.get(n)).split(": ", 1)[-1][:14]),
              Q(go_saved, n), None, "tr_" + n) for n in SAVED], cols=2)
    ui.text_row("Last: %s" % _dest_text(st["last"])[:40])
    ui.grid([("Save last as:", lambda: None)] +
            [(SAVED_LABEL[n], (lambda n=n: save_last_as(n))) for n in SAVED], cols=5)

    # ---- books ----
    ui.heading("Books  (click to select)")
    if not book_order:
        ui.text_row("No books yet - Add Book")
    for s in book_order[:MAX_BOOK_ROWS]:
        b = books[s]
        sel = s == st["sel"]
        row = ui.box(ui.PAD, ui.y, ui.W - 2 * ui.PAD, 20, ui.C_SEL if sel else ui.C_ROW)
        kind = {"atlas": "Atlas", "book": "Book"}.get(b["kind"], "?")
        lbl = ui.label("%s  [%s]" % (b["name"][:26], kind), ui.PAD + 4, ui.y + 3, 12)
        for c in (row, lbl):
            ui.click(c, (lambda s=s: select_book(s)))
        ui.y += 22
    if len(book_order) > MAX_BOOK_ROWS:
        ui.text_row("(%d more - remove some to see them)" % (len(book_order) - MAX_BOOK_ROWS))
    ui.y += 2
    b = books.get(st["sel"])
    items = [("Add Book", Q(add_book), None, "tr_add"),
             ("Remove", remove_book, ui.OFF if b else None),
             ("Read Names", Q(_scan_selected), None, "tr_names")]
    if b:
        items.append(("Type: %s" % ("Atlas" if b["kind"] == "atlas" else "Runebook"), toggle_kind))
        if b["kind"] != "atlas":
            items.append(("Btns: %s" % _layout_text(b["layout"])[:9], toggle_layout))
    ui.grid(items, cols=3)

    # ---- runes of the selected book ----
    if b:
        total = _slots(b)
        first = 1
        if total > ATLAS_PAGE_SIZE:
            pages = total // ATLAS_PAGE_SIZE
            st["page"] = min(st["page"], pages - 1)
            ui.grid([("%d-%d" % (p * ATLAS_PAGE_SIZE + 1, (p + 1) * ATLAS_PAGE_SIZE),
                      (lambda p=p: set_page(p)), ui.ON if p == st["page"] else None)
                     for p in range(pages)], cols=3)
            first = st["page"] * ATLAS_PAGE_SIZE + 1
        ui.heading("%s - click a rune to travel" % b["name"][:24])
        last = st["last"] or {}
        runes = []
        for slot in range(first, first + ATLAS_PAGE_SIZE):
            nm = _rune_name(b["serial"], slot)
            text = ("%d %s" % (slot, nm))[:10] if nm else "#%d" % slot
            here = last.get("kind") == "book" and last.get("serial") == b["serial"] \
                and last.get("slot") == slot
            runes.append((text, Q(travel_slot, slot), ui.ARM if here else None))
        ui.grid(runes, cols=4)

    # ---- loose runes / gate ----
    ui.heading("Runes in your backpack")
    ui.grid([(a[2], a[3], None, a[0]) for a in ACTIONS if a[1] == "Rune"], cols=3)
    ui.grid([("Cancel Trip", cancel_user, ui.OFF, "tr_cancel")], cols=1)
    _w["trip"] = ui.text_row("Trip: idle")
    refresh_tab()


def refresh_tab():
    t = st["trip"]
    txt = "Trip: %s (%s)" % (t["label"], t["stage"]) if t else "Trip: idle - %s" % st["msg"]
    try:
        if _w["trip"] is not None:
            _w["trip"].SetText(txt[:44])
    except:
        pass
