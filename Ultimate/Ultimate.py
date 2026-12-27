# ============================================================================
# Ultimate - Tamer / Healer / Bard in one script
#
# The only script to start. Its master menu turns each module ON/OFF:
#   Tamer  - pet list, every pet command, Animal Lore / Taming / Veterinary,
#            manual pet spells, Combat Training, Mount
#   Healer - heals and cures you, your pets, your party and other players
#   Bard   - Provocation, Discordance, Peacemaking, mastery buffs, utility items
#   Melee  - auto-attack nearest enemy, Chivalry buffs, weapon specials,
#            Evasion / Confidence, trapped pouch
# Background services (no window, always running; their setup is shown in the
# Options of the gathering modules):
#   Travel     - runebook / runic atlas / rune travel: Recall, charges, Gate,
#                Sacred Journey, Mark; Home
#   Gathering  - shared library: item definitions, weights, moves between
#                you / pack animal / containers / ground, unloading to chests,
#                logs->boards, smelting, fish chopping, home trips
# Gathering (heading in the master menu):
#   Lumberjack, Mining, Fishing - the gathering loops (one runs at a time;
#                turning one ON starts it; an empty route asks for a book)
# Crafting (heading in the master menu; shared service _Crafting.py):
#   Tailoring, Carpentry, Blacksmithy, Tinkering, Bowcraft - skill trainers, one window
#                each with target, settings and stats. Start runs one alone:
#                every other module is turned OFF. Tools are made with
#                Tinkering when your Tinkering skill allows.
#
# All modules run in ONE loop with ONE priority list, so they never fight over
# the target cursor and the most urgent task always goes first:
#   instrument prompt > your clicks/hotkeys > Healer self (emergency, poison) >
#   Melee paralyze pouch > pets (res, bandage, Gift of Renewal, cure, heal) >
#   self heal > Melee Evasion/Confidence > Bard provo/disco/peace > Melee attack,
#   buffs, specials > Tamer keep-taming > self curse > party, others > Bard
#   utility, buffs > Healing Stone upkeep > Gathering item jobs > gathering loops.
#   (A Travel trip in progress is advanced first of all.)
# Tasks that need different things (a bandage, a skill, a spell) still run at
# the same time.
#
# The modules (_panel_*.py, _Tamer.py, _Healer.py, _Bard.py, _Melee.py, _Travel.py,
# _Gathering.py, _Lumberjack.py, _Mining.py, _Fishing.py, _Crafting.py,
# _Tailoring.py, _Carpentry.py, _Blacksmithy.py, _Tinkering.py, _Bowcraft.py) must stay next to
# this file; the leading "_" keeps them out of TazUO's script list.
# ============================================================================

import API

FOLDER = "Ultimate"           # folder under LegionScripts holding the modules


def _find_folder():
    import os
    cands = []
    try:
        cands.append(os.path.dirname(os.path.abspath(__file__)))
    except Exception:
        pass
    cands += [os.path.join(os.getcwd(), "LegionScripts", FOLDER),
              os.path.join(os.getcwd(), FOLDER)]
    for p in cands:
        if os.path.isfile(os.path.join(p, "_panel_core.py")):
            return p
    raise IOError("_panel_core.py not found (looked in: %s)" % ", ".join(cands))


def _load(path, name, inject):
    """Run a module file as a fresh module (not via import): edits apply on the
    next start, and the IntelliSense stub API.py is never imported."""
    import io
    import types
    mod = types.ModuleType(name)
    mod.__file__ = path
    mod.__dict__.update(inject)
    with io.open(path, "r", encoding="utf-8") as f:
        src = f.read()
    exec(compile(src, path, "exec"), mod.__dict__)
    return mod


_host = None
try:
    import os
    _dir = _find_folder()
    _tag = "Ultimate_%d" % id(API)
    _core = _load(os.path.join(_dir, "_panel_core.py"), "_panel_core_" + _tag, {"API": API})
    _host = _load(os.path.join(_dir, "_panel_host.py"), "_panel_host_" + _tag,
                  {"API": API, "core": _core})
except Exception as e:
    API.SysMsg("Ultimate modules could not be loaded: %s" % e, 33)
    _host = None

if _host is not None:
    _host.run(API, _dir, _load)
