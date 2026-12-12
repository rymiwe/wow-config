"""The shipped NextUp constants with the AH gain floor off, for fixture worlds whose AH gains are small on purpose.

Those tests check budget, slot, owned-item and window behaviour, not gain size. scripts/test-next-up-ah-floor.py tests the floor.
"""
from __future__ import annotations

import atexit
import json
import shutil
import tempfile
from pathlib import Path

SHIPPED = Path(__file__).resolve().parent.parent / "tools" / "next-up-data" / "constants.json"


def constants_path() -> str:
    c = json.loads(SHIPPED.read_text(encoding="utf-8"))
    c["ah_min_gain"] = 0
    c["ah_min_gain_pct"] = 0
    d = tempfile.mkdtemp(prefix="next-up-floor-off-")
    atexit.register(shutil.rmtree, d, True)
    path = Path(d) / "constants.json"
    path.write_text(json.dumps(c), encoding="utf-8")
    return str(path)
