"""NextUp readers: saved-variable files the game writes, and the installed guide addon's guide text.

Read-only. Nothing here writes a file, opens a connection, or touches the game. The guide text is only
ever parsed in memory at run time; no parsed guide table is saved by this module (see README: the guide
product's text is never committed or shipped).

Lua parsing reuses LuaReader from tools/ah-upgrades.
"""
from __future__ import annotations

import re
from importlib.machinery import SourceFileLoader
from pathlib import Path

_AH = None


class ParseError(ValueError):
    pass


def _ah():
    global _AH
    if _AH is None:
        _AH = SourceFileLoader("ah_upgrades_tool", str(Path(__file__).resolve().parent / "ah-upgrades")).load_module()
    return _AH


# ---------------------------------------------------------------- Lua files

def read_lua_text(text: str) -> dict:
    try:
        return _ah().LuaReader(text).parse_file()
    except (_ah().UserError, IndexError, ValueError, KeyError) as e:
        raise ParseError(f"Lua parse error: {e}") from e


def read_lua_file(path) -> dict:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise ParseError(f"{p}: {e}") from e
    try:
        return read_lua_text(text)
    except ParseError as e:
        raise ParseError(f"{p}: {e}") from e


def _seq(table) -> list:
    """A Lua array read as {1: a, 2: b} -> [a, b] in index order; a list is returned as is."""
    if isinstance(table, list):
        return list(table)
    if not isinstance(table, dict):
        return []
    return [table[k] for k in sorted(k for k in table if isinstance(k, int))]


def _item_id(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    m = re.search(r"Hitem:(\d+)", str(value))
    if m:
        return int(m.group(1))
    return int(value) if str(value).isdigit() else None


# ---------------------------------------------------------------- GearSnap

def parse_gearsnap(db: dict, character: str | None) -> dict | None:
    if not isinstance(db, dict):
        return None
    keys = [k for k, v in db.items() if isinstance(k, str) and isinstance(v, dict)]
    if character:
        hits = [k for k in keys if k == character or k.split(" - ")[0] == character]
    else:
        hits = keys
    if len(hits) != 1:
        return None
    key = hits[0]
    rec = db[key]
    sets = {}
    for name, items in (rec.get("sets") or {}).items():
        sets[name] = [_item_id(v) for v in _seq(items)]
    slots = rec.get("slots") or {}
    return {
        "key": key,
        "name": key.split(" - ")[0],
        "level": rec.get("level"),
        "class": rec.get("class"),
        "race": rec.get("race"),
        "faction": rec.get("faction"),
        "time": rec.get("time"),
        "completed": {int(v) for v in _seq(rec.get("completedQuests")) if isinstance(v, (int, float))},
        "sets": sets,
        "slot_item_ids": {s: _item_id(slots.get(s)) for s in range(1, 20)},
    }


def gearsnap_is_empty(gs: dict) -> bool:
    """A GearSnap record the game wrote before the character was loaded: no worn item and no set item at all."""
    return not any(gs["slot_item_ids"].values()) and not any(i for ids in gs["sets"].values() for i in ids)


# ---------------------------------------------------------------- NextUp snapshot

_COUNT = re.compile(r"^(\d+)/(\d+) (.+)$")


def _parse_objective(done: bool, text: str) -> dict:
    m = _COUNT.match(text)
    if m:
        return {"done": done, "text": text, "have": int(m.group(1)), "need": int(m.group(2)), "name": m.group(3)}
    return {"done": done, "text": text, "have": None, "need": None, "name": text}


SLOT_NAMES = {1: "Head", 2: "Neck", 3: "Shoulder", 4: "Shirt", 5: "Chest", 6: "Waist", 7: "Legs", 8: "Feet", 9: "Wrist",
              10: "Hands", 11: "Finger 1", 12: "Finger 2", 13: "Trinket 1", 14: "Trinket 2", 15: "Back", 16: "Main hand",
              17: "Off hand", 18: "Ranged", 19: "Tabard"}


def _int_or_none(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_nextup_snapshot(db) -> dict:
    """NextUpDB.snapshot, written by the NextUp addon (NextUpSnapshot.lua) while you play: who you are, what you wear and
    carry, and your quest log. Returns the shape the ranker reads; a file without a snapshot gives an empty one."""
    snap = (db or {}).get("snapshot") if isinstance(db, dict) else None
    snap = snap if isinstance(snap, dict) else {}
    pl = snap.get("player") if isinstance(snap.get("player"), dict) else {}
    bags = []
    for b in _seq(snap.get("bags")):
        iid = _item_id(b.get("id")) if isinstance(b, dict) else None
        if iid:
            bags.append({"id": iid, "name": str(b.get("name") or "?"), "count": _int_or_none(b.get("count")) or 1,
                         "equipped": b.get("equipped") is True})
    gear = []
    for g in _seq(snap.get("gear")):
        iid = _item_id(g.get("id")) if isinstance(g, dict) else None
        if iid:
            slot = _int_or_none(g.get("slot"))
            gear.append({"slot": SLOT_NAMES.get(slot, str(g.get("slot"))), "id": iid, "name": g.get("name"),
                         "stats": g.get("stats") or "", "dur": _int_or_none(g.get("dur")), "dur_max": _int_or_none(g.get("durMax"))})
    quests = []
    for q in _seq(snap.get("quests")):
        qid = _int_or_none(q.get("id")) if isinstance(q, dict) else None
        if qid:
            objs = [_parse_objective(o.get("done") is True, str(o.get("text") or "").strip())
                    for o in _seq(q.get("objectives")) if isinstance(o, dict)]
            quests.append({"id": qid, "title": str(q.get("title") or "?"), "level": _int_or_none(q.get("level")) or 0,
                           "zone": q.get("zone"), "objectives": objs})
    return {
        "time": _int_or_none(snap.get("time")),
        "player": {
            "name": pl.get("name"), "realm": pl.get("realm"), "level": pl.get("level"), "class": pl.get("class"),
            "race": pl.get("race"), "zone": pl.get("zone"), "subzone": pl.get("subzone"), "money": pl.get("money"),
            "xp": pl.get("xp"), "xp_max": pl.get("xpMax"),
        },
        "quests": quests,
        "bags": bags,
        "equipped_ids": [b["id"] for b in bags if b["equipped"]],
        "gear": gear,
    }


def snapshot_is_empty(snap: dict) -> bool:
    """No character in it: no name, or nothing worn, no bags, no money and no XP (an addon that has not saved one yet)."""
    pl = snap["player"]
    return not pl.get("name") or (not snap["gear"] and not snap["bags"] and not pl.get("money") and not pl.get("xp"))


# ---------------------------------------------------------------- Zygor saved variables

def parse_zygor_sv(db: dict, character: str) -> dict | None:
    chars = (db or {}).get("char") or {}
    cands = []
    for key, rec in chars.items():
        if not isinstance(rec, dict) or not isinstance(key, str):
            continue
        if key != character and not key.startswith(character + " "):
            continue
        hist = _seq(rec.get("guides_history"))
        if not hist:
            continue
        cands.append((rec.get("lastlogin") or 0, key))
    if not cands:
        return None
    key = max(cands)[1]
    rec = chars[key]
    history = []
    for h in _seq(rec.get("guides_history")):
        pair = _seq(h) if not isinstance(h, str) else []
        if pair:
            history.append({"guide": pair[0], "step": pair[1] if len(pair) > 1 else None})
    tabs = [{"title": t.get("title"), "step": t.get("step")} for t in _seq(rec.get("tabguides")) if isinstance(t, dict)]
    notes = [n.get("title") for n in _seq(rec.get("savednotifications")) if isinstance(n, dict) and n.get("title")]
    tpl = {k: v for k, v in (rec.get("timeperlevel") or {}).items() if isinstance(k, int) and isinstance(v, (int, float))}
    return {
        "char_key": key,
        "current_guide": history[0]["guide"] if history else None,
        "current_step": history[0]["step"] if history else None,
        "current_key": guide_key(history[0]["guide"]) if history else None,
        "history": history,
        "tabs": tabs,
        "notifications": notes,
        "timeperlevel": tpl,
        "lastlogin": rec.get("lastlogin"),
    }


# ---------------------------------------------------------------- Dungeon Journal

def parse_dungeon_journal(db: dict) -> dict:
    db = db or {}
    fps = {k for k, v in (db.get("flightPoints") or {}).items() if v is True and isinstance(k, str)}
    hs = db.get("hearthSpot") or {}
    runs = []
    for r in _seq((db.get("runLog") or {}).get("runs")):
        if isinstance(r, dict) and r.get("dungeon"):
            runs.append({"dungeon": r["dungeon"], "last_seen": r.get("lastSeen")})
    return {
        "flight_points": fps,
        "hearth": {"name": hs.get("name"), "map_id": hs.get("mapID")} if hs else None,
        "runs": runs,
    }


# ---------------------------------------------------------------- guide text

_REGISTER = re.compile(r'RegisterGuide\(\s*"((?:[^"\\]|\\.)*)"')
_NEXT = re.compile(r'next\s*=\s*"((?:[^"\\]|\\.)*)"')
_LEVELS = re.compile(r"\((\d+)-(\d+)\)\s*$")
_GOTO = re.compile(r"goto\s+(?P<zone>[^|,]+?)(?:/(?P<floor>\d+))?\s+(?P<x>\d+(?:\.\d+)?),(?P<y>\d+(?:\.\d+)?)")
_ACTION = re.compile(r"^(accept|turnin)\s+(.+?)##(\d+)(.*)$")
_TALK = re.compile(r"^talk\s+(.+?)(?:##(\d+))?\s*(\|.*)?$")


def _unescape(s: str) -> str:
    return s.replace("\\\\", "\\").replace('\\"', '"')


def guide_category(name: str) -> str:
    first = name.split("\\")[0].strip().lower()
    return first[:-7].strip() if first.endswith(" guides") else first


def guide_key(name: str) -> str:
    parts = name.split("\\")
    return f"{guide_category(name)}|{parts[-1].strip().lower()}"


def _goto(text: str):
    m = _GOTO.search(text)
    if not m:
        return None
    return m.group("zone").strip(), float(m.group("x")), float(m.group("y"))


def _parse_steps(body: str) -> list[dict]:
    steps, cur = [], None

    def close():
        if cur is None:
            return
        for a in cur["actions"]:
            if a["x"] is None and cur["goto"] is not None:
                a["zone"], a["x"], a["y"] = cur["goto"]
        steps.append({"n": len(steps) + 1, "actions": cur["actions"]})

    for raw in body.split("\n"):
        line = raw.strip()
        if line == "step":
            close()
            cur = {"actions": [], "npc": None, "npc_id": None, "npc_goto": None, "goto": None, "prev": None}
            continue
        if cur is None or not line:
            continue
        if line.startswith("|"):
            if line.startswith("|tip"):
                continue
            prev = cur["prev"]
            if prev is not None:
                if "only" in line and "if" in line:
                    prev["conditional"] = True
                g = _goto(line)
                if g and prev["x"] is None:
                    prev["zone"], prev["x"], prev["y"] = g
            continue
        m = _ACTION.match(line)
        if m:
            rest = m.group(4)
            g = _goto(rest) or cur["npc_goto"]
            act = {
                "kind": m.group(1), "quest_id": int(m.group(3)), "title": m.group(2).strip(),
                "npc": cur["npc"], "npc_id": cur["npc_id"],
                "zone": g[0] if g else None, "x": g[1] if g else None, "y": g[2] if g else None,
                "conditional": bool(re.search(r"\|\s*only\b", rest)),
            }
            cur["actions"].append(act)
            cur["prev"] = act
            continue
        m = _TALK.match(line)
        if m:
            cur["npc"], cur["npc_id"] = m.group(1).strip(), int(m.group(2)) if m.group(2) else None
            cur["npc_goto"] = _goto(m.group(3) or "")
            cur["prev"] = None
            continue
        if line.startswith("goto "):
            g = _goto(line)
            if g and cur["goto"] is None:
                cur["goto"] = g
            continue
        cur["prev"] = None
    close()
    return steps


def parse_guides(text: str) -> tuple[list[dict], list[str]]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    starts = [m for m in _REGISTER.finditer(text)]
    guides, warnings = [], []
    for i, m in enumerate(starts):
        name = _unescape(m.group(1))
        limit = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        open_ = text.find("[[", m.end(), limit)
        close_ = text.find("]]", open_ + 2, limit) if open_ >= 0 else -1
        if open_ < 0 or close_ < 0:
            warnings.append(f"guide {name.split(chr(92))[-1]!r}: no complete [[ ]] body, skipped")
            continue
        header = text[m.end():open_]
        title = name.split("\\")[-1].strip()
        lv = _LEVELS.search(title)
        nxt = _NEXT.search(header)
        guides.append({
            "name": name, "title": title, "category": guide_category(name), "key": guide_key(name),
            "level_min": int(lv.group(1)) if lv else None, "level_max": int(lv.group(2)) if lv else None,
            "next": _unescape(nxt.group(1)) if nxt else None,
            "steps": _parse_steps(text[open_ + 2:close_]),
        })
    return guides, warnings


def parse_nextup_done(db) -> dict:
    """fix 8: NextUp's own saved variables. NextUpDB.done maps a key ("item:8144", "quest:2001") to {t, reason}: a row the
    window hid in game because the game said it was done. Returns {key: unix time}."""
    done = (db or {}).get("done") if isinstance(db, dict) else None
    out = {}
    for key, rec in (done or {}).items():
        if isinstance(key, str) and isinstance(rec, dict) and isinstance(rec.get("t"), (int, float)):
            out[key] = int(rec["t"])
    return out
