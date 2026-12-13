"""NextUp bag cleanup (fix 9): what in your bags can go to a vendor, the auction house, the bank or a turn-in.

Pure functions over plain dicts plus one small file reader; no network, no clock, no writes. Advice only: it names items, it
never moves, sells, destroys or posts anything. It reads only what NextUp already has: the NextUp snapshot's bag list and quest
log, the GearSnap sets, completed quests and worn gear, the TSM prices, the guide text (in memory) and Wowhead Forever tooltip
files <id>.json that a person fetched earlier (tools/owned-tooltip-cache --bag-items). Its numbers are in constants.json under
"bags"; with no "bags" section the cleanup is off.

Rules are positive: an item is named only when a rule says what to do with it. Everything else stays, including any item whose
tooltip file is missing (it is counted and a Note says so).

Never named (checked first): anything worn, anything in any GearSnap saved set (Holy, Retribution, any name), the Hearthstone,
a class reagent from "class_reagents", an item that an active quest uses (a guide link or an objective with its name), food,
drink and potions of the current tier, and equippable gear that is in no set (left for the gear rows to judge).

  vendor or toss  completed-quest leftover (a Quest Item whose every guide-linked quest is done and none is active), grey junk,
                  a potion at least potion_outdated_levels below you when a better one of its kind is in the bags, and a trade
                  good that a vendor pays at least as much for as its TSM minimum buyout
  sell on the AH  a tradeable item (not bound, not a quest item, not gear) whose stack is worth ah_min_total_c or more and whose
                  TSM price beats the vendor price by ah_ratio; food, drink and potions only beyond keep_consumable_count
  bank / turn in  a quest item whose every active quest is for a dungeon you are not in; a spare bag; library books
"""
from __future__ import annotations

import html
import json
import math
import os
import re
from pathlib import Path

CACHE_ENV = "NEXTUP_BAG_CACHE"
GEAR_SLOTS = {"Head", "Neck", "Shoulder", "Back", "Chest", "Shirt", "Tabard", "Wrist", "Hands", "Waist", "Legs", "Feet", "Finger",
              "Trinket", "Main Hand", "Off Hand", "One-Hand", "Two-Hand", "Held In Off-hand", "Ranged", "Thrown", "Relic"}
LIBRARY_TEXT = "addition to any library's collection"
_BREAK = re.compile(r"<br\s*/?>|</t[dhr]>|</div>|</p>", re.I)
_TAG = re.compile(r"<[^>]+>")
_RESTORES = re.compile(r"Restores (\d+) to (\d+) (health|mana)\.")
_GUIDE_ITEM = re.compile(r"^(?:collect|use|get|bank|buy|equip)\s+(?:\d+\s+)?.+?##(\d+)(.*)$")
_GUIDE_Q = re.compile(r"\|\s*q\s+(\d+)")
_GUIDE_QUEST = re.compile(r"^(?:accept|turnin)\s+.+?##(\d+)")


# ---------------------------------------------------------------- where the tooltip files are

def default_cache() -> Path:
    """Per-user folder for the bag-item tooltips: ~/.cache/next-up/bag-tooltips (outside the repository, like the other caches)."""
    return Path.home() / ".cache" / "next-up" / "bag-tooltips"


def resolve_cache(flag) -> tuple[Path, str]:
    """(folder, where it came from): --bag-cache, else the NEXTUP_BAG_CACHE environment variable, else the default folder."""
    if flag:
        return Path(flag), "--bag-cache"
    env = os.environ.get(CACHE_ENV)
    if env:
        return Path(env), CACHE_ENV
    return default_cache(), "default folder"


def tooltip_dirs(*folders) -> list[Path]:
    """The given folders that exist and hold tooltip files, in the order given (the first file found for an item wins)."""
    out = []
    for f in folders:
        try:
            if f and Path(f).is_dir() and any(Path(f).glob("*.json")):
                out.append(Path(f))
        except OSError:
            continue
    return out


# ---------------------------------------------------------------- tooltips

def tooltip_lines(tip: str) -> list[str]:
    text = html.unescape(_TAG.sub("", _BREAK.sub("\n", tip or ""))).replace("\xa0", " ")
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


def _sell_price(tip: str) -> int:
    m = re.search(r"Sell Price:(.*?)(?:</div>|$)", tip or "", re.S)
    if not m:
        return 0
    mult = {"gold": 10000, "silver": 100, "copper": 1}
    return sum(int(n) * mult[kind] for kind, n in re.findall(r'money(gold|silver|copper)">(\d+)<', m.group(1)))


def parse_tooltip(doc: dict) -> dict:
    """What the cleanup rules need from one Wowhead Forever tooltip document (name, quality, tooltip html)."""
    tip = doc.get("tooltip") or ""
    lines = tooltip_lines(tip)
    text = "\n".join(lines)

    def number(rx):
        m = re.search(rx, text)
        return int(m.group(1)) if m else 0

    quest = "Quest Item" in lines
    restores = _RESTORES.search(text)
    seated = "Must remain seated" in text
    bag = next((int(m.group(1)) for ln in lines for m in [re.match(r"^(\d+) Slot ", ln)] if m), 0)
    return {
        "name": doc.get("name") or "", "quality": doc.get("quality"), "sell_c": _sell_price(tip), "quest": quest,
        "bound": quest or "Binds when picked up" in text or "Binds to" in text,
        "gear": any(ln in GEAR_SLOTS for ln in lines), "bag_slots": bag, "max_stack": number(r"Max Stack: (\d+)") or 1,
        "req": number(r"Requires Level (\d+)"), "seated": seated,
        "potion": ({"kind": restores.group(3), "avg": (int(restores.group(1)) + int(restores.group(2))) / 2}
                   if restores and not seated and "Cooldown" in text else None),
        "reagent": "Crafting Reagent" in lines or "Trade Goods" in lines,
        "library": LIBRARY_TEXT in text, "hearth": "Hearthstone Location" in text,
    }


def load_tooltips(ids, dirs) -> dict:
    """{item id: parse_tooltip(...)} for the ids that have a <id>.json in one of the folders."""
    out = {}
    for iid in ids:
        for d in dirs:
            try:
                doc = json.loads((Path(d) / f"{iid}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) and doc.get("tooltip"):
                out[iid] = parse_tooltip(doc)
                break
    return out


def price_map(records) -> dict:
    """{item id: record} from tools/ah-upgrades read_prices records; the cheapest minimum buyout wins a repeated id."""
    out: dict = {}
    for r in records or []:
        old = out.get(r["item_id"])
        if old is None or 0 < r["min_buyout_c"] < old["min_buyout_c"] or old["min_buyout_c"] <= 0:
            out[r["item_id"]] = r
    return out


def guide_item_links(text: str) -> dict:
    """{item id: {quest ids}} from the guide text, read in memory only. A step line "collect|use|get|bank|buy|equip Name##id" names
    an item; it belongs to the quest on its own "|q N" when it has one, else to every quest the step names (|q, accept, turnin)."""
    links: dict = {}
    step: list = []

    def close():
        quests = {int(q) for ln in step for q in _GUIDE_Q.findall(ln)} | {int(m.group(1)) for ln in step for m in [_GUIDE_QUEST.match(ln)] if m}
        for ln in step:
            m = _GUIDE_ITEM.match(ln)
            if m:
                own = {int(q) for q in _GUIDE_Q.findall(m.group(2))}
                if own or quests:
                    links.setdefault(int(m.group(1)), set()).update(own or quests)
        step.clear()

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line == "step":
            close()
        elif line:
            step.append(line)
    close()
    return links


# ---------------------------------------------------------------- the rules

def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _slots(count: int, info: dict) -> int:
    return max(1, math.ceil(count / max(info.get("max_stack") or 1, 1)))


def ah_unit(rec, cfg: dict) -> int:
    """Copper per item you can expect on the auction house: the TSM minimum buyout, but the recent market value when one
    cheap listing sits more than ah_outlier_ratio times above it (a lone overpriced listing is not a price)."""
    if not rec or rec["num_auctions"] <= 0 or rec["min_buyout_c"] <= 0:
        return 0
    mb, mv = rec["min_buyout_c"], rec.get("market_c") or 0
    return mv if mv and mb > cfg["ah_outlier_ratio"] * mv else mb


def triage(snap: dict, gs: dict, inputs: dict, c: dict, fmt) -> dict | None:
    """The cleanup for one save. inputs = {tooltips, prices, links}; fmt turns copper into text. None when constants have no
    "bags" section. Returns the four buckets (vendor, ah, bank, turnin), slot counts, what was kept and why, and "emit"."""
    cfg = c.get("bags")
    if not cfg:
        return None
    tips, prices, links = inputs["tooltips"], inputs.get("prices") or {}, inputs.get("links") or {}
    pl = snap["player"]
    level, klass, zone = pl.get("level") or 0, pl.get("class"), pl.get("zone")
    completed = set((gs or {}).get("completed") or ())
    quests = snap["quests"]
    active = {q["id"]: q for q in quests}

    keep: dict = {}  # item id -> why it is never named

    def protect(iid, why):
        if iid:
            keep.setdefault(iid, why)

    for b in snap["bags"]:
        if b["equipped"]:
            protect(b["id"], "worn")
    for g in snap["gear"]:
        protect(g.get("id"), "worn")
    for iid in ((gs or {}).get("slot_item_ids") or {}).values():
        protect(iid, "worn")
    for name, ids in ((gs or {}).get("sets") or {}).items():
        for iid in ids:
            protect(iid, f"saved set {name}")
    for iid in cfg.get("keep_item_ids") or []:
        protect(iid, "always kept")
    for iid in (cfg.get("class_reagents") or {}).get(klass or "", []):
        protect(iid, "class reagent")

    objective_names: dict = {}
    for q in quests:
        for o in q["objectives"]:
            objective_names.setdefault(_norm(o["name"]), []).append(q)

    def active_quests_for(b) -> list:
        found = {q["id"]: q for qid in links.get(b["id"], ()) for q in [active.get(qid)] if q}
        for q in objective_names.get(_norm(b["name"]), []):
            found[q["id"]] = q
        return list(found.values())

    # the best potion of each kind in the bags decides which are outdated
    best: dict = {}
    for b in snap["bags"]:
        info = tips.get(b["id"])
        if info and info["potion"] and not b["equipped"]:
            best[info["potion"]["kind"]] = max(best.get(info["potion"]["kind"], 0), info["potion"]["avg"])

    dungeons = {_norm(k): (k, (v or {}).get("zone")) for k, v in (c.get("dungeons") or {}).items()}
    out = {"vendor": [], "ah": [], "bank": [], "turnin": []}
    kept: dict = {}
    unjudged: list = []
    unsorted_gear = 0
    equipped_bags = sorted(tips[b["id"]]["bag_slots"] for b in snap["bags"] if b["equipped"] and tips.get(b["id"], {}).get("bag_slots"))

    def add(bucket, b, info, why, count=None, unit=None, action=None):
        n = b["count"] if count is None else count
        out[bucket].append({"id": b["id"], "name": b["name"], "count": n, "slots": _slots(n, info), "why": why,
                            "unit_c": unit, "total_c": unit * n if unit is not None else None, "action": action})

    for b in snap["bags"]:
        if b["equipped"]:
            continue
        iid = b["id"]
        if iid in keep:
            kept[keep[iid]] = kept.get(keep[iid], 0) + 1
            continue
        info = tips.get(iid)
        if info is None:
            unjudged.append(b["name"])
            continue
        mine = active_quests_for(b)
        if mine:
            homes = [dungeons.get(_norm(q["zone"])) for q in mine]
            away = all(h and _norm(zone) not in (_norm(h[0]), _norm(h[1])) for h in homes)
            if away and all(any(not o["done"] for o in q["objectives"]) for q in mine):
                add("bank", b, info, f"{homes[0][0]} quest: {mine[0]['title']}")
            else:
                kept["active quest"] = kept.get("active quest", 0) + 1
            continue
        if info["quest"]:
            ql = links.get(iid)
            if ql and ql <= completed:
                add("vendor", b, info, "quest done", action="toss")
            else:
                kept["quest item"] = kept.get("quest item", 0) + 1
            continue
        if info["library"]:
            add("turnin", b, info, "library book")
            continue
        if info["hearth"]:
            kept["Hearthstone"] = kept.get("Hearthstone", 0) + 1
            continue
        if info["bag_slots"]:
            if len(equipped_bags) >= 4 and info["bag_slots"] <= equipped_bags[0]:
                add("bank", b, info, f"spare {info['bag_slots']}-slot bag (your bags hold {equipped_bags[0]}+)")
            else:
                kept["bag"] = kept.get("bag", 0) + 1
            continue
        if info["gear"]:
            unsorted_gear += 1
            continue
        sell = info["sell_c"]
        rec = prices.get(iid)
        unit = ah_unit(rec, cfg)
        pot = info["potion"]
        if pot:
            if pot["avg"] < best.get(pot["kind"], 0) and info["req"] and info["req"] <= level - cfg["potion_outdated_levels"]:
                add("vendor", b, info, f"outdated {pot['kind']} potion", unit=sell, action="vendor")
                continue
        if pot or info["seated"]:  # current tier food, drink and potions: keep a working supply, the rest may go to the AH
            extra = b["count"] - cfg["keep_consumable_count"]
            if extra > 0 and unit * extra >= cfg["ah_min_total_c"] and unit > sell * cfg["ah_ratio"]:
                add("ah", b, info, "more than you need", count=extra, unit=unit)
            else:
                kept["food, drink, potions"] = kept.get("food, drink, potions", 0) + 1
            continue
        if info["quality"] == 0:
            add("vendor", b, info, "grey junk", unit=sell, action="vendor" if sell else "toss")
            continue
        if info["bound"]:
            kept["bound"] = kept.get("bound", 0) + 1
            continue
        if info["reagent"] and sell > 0 and unit and sell >= unit:
            add("vendor", b, info, "vendor beats AH", unit=sell, action="vendor")
        elif unit and unit * b["count"] >= cfg["ah_min_total_c"] and unit > sell * cfg["ah_ratio"]:
            add("ah", b, info, "AH beats vendor", unit=unit)

    out["vendor"].sort(key=lambda e: (-(e["total_c"] or 0), e["name"]))
    out["ah"].sort(key=lambda e: (-e["total_c"], e["name"]))
    slots = {k: sum(e["slots"] for e in v) for k, v in out.items()}
    slots["total"] = sum(slots.values())
    ah_total = sum(e["total_c"] for e in out["ah"])
    vendor_total = sum(e["total_c"] or 0 for e in out["vendor"])
    notes = []
    if unjudged:
        notes.append(f"bag cleanup left {len(unjudged)} of {len(snap['bags'])} bag items alone: no tooltip file "
                     f"(tools/owned-tooltip-cache --bag-items fetches them)")
    return {**out, "slots": slots, "ah_total_c": ah_total, "vendor_total_c": vendor_total, "kept": kept, "unjudged": unjudged,
            "gear_not_in_a_set": unsorted_gear, "notes": notes,
            "emit": slots["total"] >= cfg["min_slots"] or ah_total >= cfg["min_ah_c"]}


# ---------------------------------------------------------------- the row text

def _fit(head: str, parts: list, limit: int = 300) -> str:
    """"head: a, b, c" cut at limit characters with "and N more" (the data file clips each text at 320)."""
    shown = list(parts)
    while shown:
        more = len(parts) - len(shown)
        text = f"{head}: " + ", ".join(shown) + (f" and {more} more" if more else "")
        if len(text) <= limit:
            return text
        shown.pop()
    return f"{head}: {len(parts)} items"


def _name(e: dict) -> str:
    return e["name"] + (f" x{e['count']}" if e["count"] > 1 else "")


def row_text(t: dict, fmt, list_max: int) -> dict:
    """title, why, lines, extra for the P5 row: one line per bucket that has something in it."""
    lines = []
    if t["vendor"]:
        parts = [f"{_name(e)} ({fmt(e['total_c']) + ', ' if e['action'] == 'vendor' and e['total_c'] else ''}{e['why']})"
                 if e["action"] == "vendor" else f"{_name(e)} ({e['why']}: toss)" for e in t["vendor"]]
        lines.append(("vendor", _fit(f"Vendor or toss ({t['slots']['vendor']} slots, {fmt(t['vendor_total_c'])} from vendors)", parts[:list_max]
                                      + ([f"{len(parts) - list_max} more"] if len(parts) > list_max else []))))
    if t["ah"]:
        parts = [f"{_name(e)} ({fmt(e['unit_c'])} each)" if e["count"] > 1 else f"{e['name']} ({fmt(e['unit_c'])})" for e in t["ah"]]
        lines.append(("ah", _fit(f"Sell on the auction house ({t['slots']['ah']} slots, about {fmt(t['ah_total_c'])})",
                                 parts[:list_max] + ([f"{len(parts) - list_max} more"] if len(parts) > list_max else []))))
    if t["bank"]:
        parts = [f"{_name(e)} ({e['why']})" for e in t["bank"]]
        lines.append(("bank", _fit(f"Bank for later ({t['slots']['bank']} slots)", parts)))
    if t["turnin"]:
        names = [e["name"] for e in t["turnin"]]
        lines.append(("turnin", _fit(f"Turn in at the library ({t['slots']['turnin']} slots)", names)))
    title = f"Free about {t['slots']['total']} bag slots"
    if t["ah_total_c"]:
        title += f" ({fmt(t['ah_total_c'])} more if you auction)"
    return {"title": title, "lines": [{"key": f"bags:{k}", "text": v} for k, v in lines],
            "why": "; ".join(v for _k, v in lines),
            "extra": "Advice only: nothing is sold, destroyed or moved for you. Look each item over first."}
