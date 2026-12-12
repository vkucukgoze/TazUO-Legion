# ============================================================================
# Ultimate - Tamer / Healer / Bard in one script
#
# The only script to start. Its master menu turns each module ON/OFF:
#   Tamer  - pet list, every pet command, Animal Lore / Taming / Veterinary,
#            manual pet spells, Combat Training, Mount
#   Healer - heals and cures you, your pets, your party and other players
#   Bard   - Provocation, Discordance, Peacemaking, mastery buffs, utility items
#
# All modules run in ONE loop with ONE priority list, so they never fight over
# the target cursor and the most urgent task always goes first:
#   instrument prompt > your clicks/hotkeys > Healer self (emergency, poison) >
#   pets (res, bandage, Gift of Renewal, cure, heal) > self heal > Bard provo/
#   disco/peace > Tamer keep-taming > self curse > party, others > Bard utility,
#   buffs > Healing Stone upkeep.
# Tasks that need different things (a bandage, a skill, a spell) still run at
# the same time.
#
# The modules (_panel_*.py, _Tamer.py, _Healer.py, _Bard.py) must stay next to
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
