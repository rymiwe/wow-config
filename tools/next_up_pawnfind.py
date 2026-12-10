"""Find Pawn's ClassicHawsJon.lua in a World of Warcraft install, read-only.

Layouts tried under each game folder (both the flavor sub-folders and the flat one):
    <game>/_forever_/Interface/AddOns/Pawn/ClassicHawsJon.lua
    <game>/Interface/AddOns/Pawn/ClassicHawsJon.lua

Game folders come from --game-dir, else the NEXTUP_GAME_DIR environment variable, else every ancestor of the
running script's repo and of the saved-variables files given to next-up (a BLD checkout or a copy under the
game folder sits inside it). Nothing is written; the file is only reported so the caller can read it.
"""
from __future__ import annotations

import os
from pathlib import Path

PAWN_FILE = "ClassicHawsJon.lua"
FLAVORS = ("_forever_",)


def candidates_under(root: Path) -> list[Path]:
    out = [root / "_forever_" / "Interface" / "AddOns" / "Pawn" / PAWN_FILE,
           root / "Interface" / "AddOns" / "Pawn" / PAWN_FILE]
    return out


def find_pawn_lua(game_dir=None, near=()) -> tuple[Path | None, list[str]]:
    """(path or None, the places looked at)."""
    roots: list[Path] = []
    if game_dir:
        roots.append(Path(game_dir))
    elif os.environ.get("NEXTUP_GAME_DIR"):
        roots.append(Path(os.environ["NEXTUP_GAME_DIR"]))
    else:
        for start in [Path(__file__).resolve().parent, *[Path(p).resolve() for p in near if p]]:
            for anc in [start, *start.parents]:
                if anc not in roots:
                    roots.append(anc)
    looked: list[str] = []
    for root in roots:
        for c in candidates_under(root):
            looked.append(str(c))
            try:
                if c.is_file():
                    return c, looked
            except OSError:
                continue
    return None, looked
