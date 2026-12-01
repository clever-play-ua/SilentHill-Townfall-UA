"""
game_config.py
----------------
The ONE place that knows where the game is installed. Every script that
needs to write into the game folder (003_build_and_deploy.py,
004_font_patch.py) imports GAME_ROOT from here instead of hardcoding its
own copy - having two independent hardcoded paths was a real bug caught
during a pre-handoff review (they could silently drift apart if someone
edited one and forgot the other).

**If you're picking up this project on a new machine: this is the only
line you need to change.**

Can also be set via the TOWNFALL_GAME_ROOT environment variable, which
takes priority over the hardcoded default below - useful for CI or if you
don't want to edit tracked source for a purely local path.
"""
import os
from pathlib import Path

_env_override = os.environ.get("TOWNFALL_GAME_ROOT")

# EDIT ME if the game moves, or set the TOWNFALL_GAME_ROOT environment
# variable instead (takes priority over this).
GAME_ROOT = Path(_env_override) if _env_override else Path(
    r"F:\Games\Townfall_GOG"
)

GAME_EXE = GAME_ROOT / "Townfall" / "Binaries" / "Win64" / "Townfall-Win64-Shipping.exe"
GAME_MODS_DIR = GAME_ROOT / "Townfall" / "Content" / "Paks" / "~mods"


def check() -> None:
    """Raises a clear, actionable error if GAME_ROOT doesn't look right -
    call this at the start of any script that depends on it, instead of
    letting a wrong path fail confusingly three steps later (e.g. repak
    silently packing 0 files, or a deploy silently writing into a
    directory tree that isn't actually the game)."""
    if not GAME_ROOT.exists():
        raise FileNotFoundError(
            f"GAME_ROOT does not exist: {GAME_ROOT}\n"
            f"Edit GAME_ROOT in game_config.py (or set the TOWNFALL_GAME_ROOT "
            f"environment variable) to point at your actual Townfall install."
        )
    if not GAME_EXE.exists():
        raise FileNotFoundError(
            f"GAME_ROOT exists ({GAME_ROOT}) but the game exe isn't where expected: {GAME_EXE}\n"
            f"Is GAME_ROOT pointing at the folder that directly CONTAINS 'Townfall\\Binaries\\...', "
            f"not the Townfall subfolder itself?"
        )
