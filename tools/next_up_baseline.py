"""NextUp baseline: the best item the target spec can use in each slot, from worn items, bags and that spec's set.

GearSnap stores the saved equipment sets as plain item ids, so a random-suffix item in a set (for example
"Twilight Cape of the Bandit") loses its suffix. The AI Quest Helper bag list keeps the full name, and the
tooltip cache has one file per suffix variant (<id>_b<bonus>.json). When the bag name equals a variant's
tooltip title, that variant is used.

Rules:
  - per slot, the baseline is the best-scoring owned item for the target spec (Zygor weights, armor multiplier);
  - if the saved set's item for a slot has no stats in the caches, the slot is left as saved (an unknown item
    is never replaced by a guess), and a note says so;
  - rings: the two best owned rings; weapons: the better of the best two-hander and the best one-hander plus
    off-hand, so a two-hander never gets an off-hand added to its baseline.
The result is written as a temporary GearSnap-shaped file whose slots and target set hold the chosen items,
which tools/ah-upgrades then reads with --set. Nothing under the game folder is written.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LINK_RE = re.compile(r"\|H(item:[^|]+)\|h\[([^\]]*)\]")
SCORED = [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17]


def tooltip_title(html: str | None) -> str | None:
    m = re.search(r"<!--nstart-->(.*?)<!--nend-->", html or "", re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else None


class ItemSources:
    """Item stats and slot metadata: the Wowhead tooltip cache when given, else the committed ForeverDB cache."""

    def __init__(self, ah, sources, items_cache, forever_data, item_csv):
        self.ah = ah
        self.cache = ah.ItemCache(Path(items_cache)) if items_cache else None
        self.store = sources.ForeverItemStore(Path(forever_data), self.cache, ah.parse_tooltip)
        self.csv = ah.read_item_csv(Path(item_csv)) if item_csv else {}
        self.suffix_bonus: dict[int, int] = {}  # fix 2: id -> bonus id of the AIQH gear-text suffix record
        self.variants: dict[int, list[int]] = {}
        if items_cache:
            for p in Path(items_cache).glob("*_b*.json"):
                m = re.fullmatch(r"(\d+)_b(\d+)\.json", p.name)
                if m:
                    self.variants.setdefault(int(m.group(1)), []).append(int(m.group(2)))

    def meta(self, iid):
        return self.store.meta(iid) or self.csv.get(iid)

    def rec(self, iid, bonus=()):
        return self.store.get(iid, tuple(bonus))

    def bonus_for_name(self, iid, name):
        if not name or not self.cache:
            return None
        for b in sorted(self.variants.get(iid, [])):
            p = self.cache.dir / f"{iid}_b{b}.json"
            try:
                title = tooltip_title(json.loads(p.read_text(encoding="utf-8")).get("tooltip"))
            except (OSError, ValueError):
                continue
            if title == name:
                return b
        return None


def link_parts(ah, value):
    if isinstance(value, str):
        m = LINK_RE.search(value)
        if m:
            pr = ah.parse_link("|H" + m.group(1) + "|h")
            if pr:
                return pr[0], list(pr[1]), m.group(2)
        if value.isdigit():
            return int(value), [], None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return int(value), [], None
    return None


def make_link(e) -> str:
    parts = [str(e["id"])] + [""] * 11  # itemID, then 11 fields before numBonusIDs (index 12)
    if e["bonus"]:
        parts.append(str(len(e["bonus"])))
        parts += [str(b) for b in e["bonus"]]
    return f"|Hitem:{':'.join(parts)}|h[{e['name']}]|h"


def lua_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Baseline:
    def __init__(self, ah, items: ItemSources, w, level, cls):
        self.ah, self.items, self.w, self.level = ah, items, w, level
        self.prof = ah.CLASS_PROFICIENCY[cls]

    def usable(self, iid) -> bool:
        meta = self.items.meta(iid)
        if not meta:
            return True  # unknown meta: decided by where it is saved
        c, sub, inv = meta
        return c in self.prof and sub in self.prof[c] and inv in self.ah.INV_SLOTS

    def targets(self, iid, hint):
        meta = self.items.meta(iid)
        if meta and meta[2] in self.ah.INV_SLOTS:
            if meta[2] == self.ah.INV_TWO_HAND:
                return ("HAND_2",)
            return tuple(self.ah.INV_SLOTS[meta[2]])
        if hint in (11, 12):
            return (11, 12)
        return (hint,)

    def entry(self, iid, bonus, name, source, hint):
        rec, _how = self.items.rec(iid, bonus)
        meta = self.items.meta(iid)
        known = bool(rec and rec.get("stats"))
        score = None
        if known:
            score = self.ah.score(rec["stats"], self.w)
            if meta:
                score *= self.ah.armor_score_multiplier(self.w, self.level, meta[0], meta[1], meta[2])
        return {"id": iid, "bonus": list(bonus), "name": name or (rec or {}).get("name") or f"item {iid}",
                "source": source, "known": known, "score": score, "hint": hint}

    def resolve(self, value, slot, source, bag_names):
        lp = link_parts(self.ah, value)
        if not lp:
            return None
        iid, bonus, lname = lp
        name = lname or bag_names.get(iid)
        if not bonus and bag_names.get(iid):
            b = self.items.bonus_for_name(iid, bag_names[iid])
            if b:
                bonus, name = [b], bag_names[iid]
        if not bonus and iid in self.items.suffix_bonus and bag_names.get(iid, name) == name:
            bonus = [self.items.suffix_bonus[iid]]
        return self.entry(iid, bonus, name, source, slot)


def compute(ah, snap_rec, bags, set_name, items: ItemSources, w, level, cls):
    """Return (pick: slot -> entry | 'empty' | None, report: list[str])."""
    bl = Baseline(ah, items, w, level, cls)
    sets = snap_rec.get("sets") or {}
    set_slots = sets.get(set_name) or {}
    worn = snap_rec.get("slots") or {}
    bag_names: dict[int, str] = {}
    for b in bags:
        bag_names.setdefault(b["id"], b["name"])

    pool = []
    for slot, v in worn.items():
        e = bl.resolve(v, slot, "worn", bag_names)
        if e:
            pool.append(e)
    for slot, v in set_slots.items():
        e = bl.resolve(v, slot, f"{set_name} set", bag_names)
        if e:
            pool.append(e)
    for b in bags:
        bonus = []
        bb = items.bonus_for_name(b["id"], b["name"])
        if bb:
            bonus = [bb]
        elif b["id"] in items.suffix_bonus:
            bonus = [items.suffix_bonus[b["id"]]]
        pool.append(bl.entry(b["id"], bonus, b["name"], "bags", None))
    pool = [e for e in pool if bl.usable(e["id"])]

    base_slots = set_slots if set_slots else worn
    defaults = {}
    for slot in range(1, 20):
        if slot not in base_slots:
            defaults[slot] = None
        elif base_slots[slot] is False or base_slots[slot] is None:
            defaults[slot] = "empty"
        else:
            defaults[slot] = bl.resolve(base_slots[slot], slot, f"{set_name} set" if set_slots else "worn", bag_names)

    def pool_for(targets):
        return [e for e in pool if bl.targets(e["id"], e["hint"]) == targets and e["known"]]

    def distinct(cands):
        seen, out = set(), []
        for e in sorted(cands, key=lambda e: -e["score"]):
            k = (e["id"], tuple(e["bonus"]))
            if k not in seen:
                seen.add(k)
                out.append(e)
        return out

    def known(x):
        return x in ("empty", None) or x["known"]

    pick, report = {}, []
    handled = set()
    for slot in SCORED:
        if slot in handled:
            continue
        if slot in (11, 12):
            handled |= {11, 12}
            ds = [defaults.get(11), defaults.get(12)]
            if all(known(x) for x in ds):
                ranked = distinct(pool_for((11, 12)))
                pick[11] = ranked[0] if ranked else "empty"
                pick[12] = ranked[1] if len(ranked) > 1 else "empty"
            else:
                pick[11], pick[12] = ds
                report.append("rings: a saved set ring has no stats in the caches; ring baseline left as saved")
            continue
        if slot in (16, 17):
            handled |= {16, 17}
            d16, d17 = defaults.get(16), defaults.get(17)
            if not (known(d16) and known(d17)):
                pick[16], pick[17] = d16, d17
                report.append("weapons: a saved set weapon has no stats in the caches; weapon baseline left as saved")
                continue

            def sc(x):
                return 0.0 if x in ("empty", None) else x["score"]

            d_two = d16 not in ("empty", None) and bl.targets(d16["id"], 16) == ("HAND_2",)
            options = [(sc(d16) + (0.0 if d_two else sc(d17)), d16, "empty" if d_two else d17)]
            two = distinct(pool_for(("HAND_2",)))
            one = distinct(pool_for((16,)))
            off = distinct(pool_for((17,)))
            if two:
                options.append((two[0]["score"], two[0], "empty"))
            if one or off:
                options.append(((one[0]["score"] if one else 0.0) + (off[0]["score"] if off else 0.0),
                                one[0] if one else "empty", off[0] if off else "empty"))
            _s, pick[16], pick[17] = max(options, key=lambda o: o[0])
            continue
        d = defaults.get(slot)
        cands = distinct(pool_for((slot,)))
        if d in ("empty", None):
            pick[slot] = cands[0] if cands else d
        elif not d["known"]:
            pick[slot] = d
            if cands and any((c["id"], c["bonus"]) != (d["id"], d["bonus"]) for c in cands):
                report.append(f"slot {slot}: saved {set_name} item {d['id']} {d['name']} has no stats in the caches; "
                              "baseline left as saved")
        else:
            pick[slot] = max(cands + [d], key=lambda e: e["score"])
    return pick, report


def render_snapshot(key: str, snap_rec: dict, pick: dict, set_name: str) -> str:
    lines = ["GearSnapDB = {", f"[{lua_str(key)}] = {{"]
    for k in ("level", "time"):
        if snap_rec.get(k) is not None:
            lines.append(f"[{lua_str(k)}] = {int(snap_rec[k])},")
    for k in ("class", "race", "faction"):
        if snap_rec.get(k):
            lines.append(f"[{lua_str(k)}] = {lua_str(str(snap_rec[k]))},")
    comp = snap_rec.get("completedQuests")
    if isinstance(comp, dict):
        comp = [comp[i] for i in sorted(comp)]
    if comp:
        lines.append('["completedQuests"] = {')
        lines += [f"{int(q)}," for q in comp]
        lines.append("},")
    slots = []
    for s in range(1, 20):
        e = pick.get(s)
        slots.append("false," if s not in pick or e is None or e == "empty" else lua_str(make_link(e)) + ",")
    lines.append('["slots"] = {')
    lines += slots
    lines.append("},")
    lines.append('["sets"] = {')
    lines.append(f"[{lua_str(set_name)}] = {{")
    lines += slots
    lines.append("},")
    lines.append("},")
    lines += ["}", "}", ""]
    return "\n".join(lines)
