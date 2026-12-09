"""Dungeon / quest / combined upgrade-source rankings for tools/ah-upgrades.

Reads committed Forever caches under --forever-data (offline). Does not touch the network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

EPS = 1e-9

# Imported-compatible pieces are passed in from ah-upgrades to avoid circular imports.


def default_forever_data() -> Path:
    return Path(__file__).resolve().parent / "ah-upgrades-data"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class ForeverItemStore:
    """Resolve item stats: Wowhead Forever overlay JSON, then items-gear.json, then --items-cache."""

    def __init__(self, forever_dir: Path, item_cache, parse_tooltip):
        self.dir = forever_dir
        self.overlay = forever_dir / "items"
        gear_path = forever_dir / "items-gear.json"
        self.gear = load_json(gear_path).get("items", {}) if gear_path.exists() else {}
        self.item_cache = item_cache
        self.parse_tooltip = parse_tooltip
        self.memo = {}

    def meta(self, item_id: int):
        """(ClassID, SubclassID, InventoryType) or None."""
        o = self.overlay / f"{item_id}.json"
        if o.exists():
            d = json.loads(o.read_text(encoding="utf-8"))
            if d.get("ClassID") is not None:
                return int(d["ClassID"]), int(d["SubclassID"]), int(d["InventoryType"])
        g = self.gear.get(str(item_id))
        if g:
            return int(g["ClassID"]), int(g["SubclassID"]), int(g["InventoryType"])
        return None

    def get(self, item_id: int, bonus_ids=()):
        key = (item_id, tuple(bonus_ids))
        if key in self.memo:
            return self.memo[key]
        # Prefer external AH tooltip cache when present (exact bonus variants for AH ranks).
        if self.item_cache is not None:
            rec, how = self.item_cache.get(item_id, bonus_ids)
            if rec is not None:
                self.memo[key] = (rec, how or "items-cache")
                return self.memo[key]
        # ForeverDB Gear.lua is the committed item-stat source for dungeon/quest views.
        g = self.gear.get(str(item_id))
        if g:
            parsed = self.parse_tooltip(g["tooltip"])
            parsed["name"] = g.get("name", "")
            self.memo[key] = (parsed, "foreverdb-gear")
            return self.memo[key]
        # Optional capped Wowhead Forever overlay (usually absent in the shipped cache).
        o = self.overlay / f"{item_id}.json"
        if o.exists():
            d = json.loads(o.read_text(encoding="utf-8"))
            parsed = self.parse_tooltip(d["tooltip"])
            parsed["name"] = d.get("name", "")
            self.memo[key] = (parsed, "wowhead-forever")
            return self.memo[key]
        self.memo[key] = (None, None)
        return self.memo[key]


def resolve_identity(snap_rec, args):
    """level, class, race, faction, completed set|None, notes."""
    notes = []
    level = args.level
    cls = args.cls.upper()
    race = (args.race or "").upper() or None
    faction = (args.faction or "").capitalize() or None
    completed = None
    if snap_rec:
        if level is None and snap_rec.get("level") is not None:
            level = int(snap_rec["level"])
        if snap_rec.get("class"):
            cls = str(snap_rec["class"]).upper()
        if snap_rec.get("race") and not args.race:
            race = str(snap_rec["race"]).upper()
        if snap_rec.get("faction") and not args.faction:
            faction = str(snap_rec["faction"]).capitalize()
        if "completedQuests" in snap_rec:
            raw = snap_rec["completedQuests"]
            # Lua arrays become {1: id, 2: id, ...} in LuaReader; JSON tests may use a list.
            if isinstance(raw, dict):
                completed = {int(v) for v in raw.values()}
            else:
                completed = {int(x) for x in raw}
        else:
            notes.append("completion unknown: GearSnap snapshot has no completedQuests field")
    else:
        notes.append("no GearSnap record")
    if race is None:
        race = "SCOURGE"
        notes.append("race assumed Scourge (Undead); pass --race or save race in GearSnap")
    if faction is None:
        faction = "Horde"
        notes.append("faction assumed Horde; pass --faction or save faction in GearSnap")
    if level is None:
        raise ValueError("level unknown: pass --level or a GearSnap record with level")
    return int(level), cls, race, faction, completed, notes


def side_ok(quest_side: str, faction: str) -> bool:
    if not quest_side:
        return True
    if faction.lower().startswith("h"):
        return quest_side == "h"
    if faction.lower().startswith("a"):
        return quest_side == "a"
    return True


def mask_ok(mask, bit: int | None) -> bool:
    if mask is None or mask == 0:
        return True  # unknown / unrestricted
    if bit is None:
        return True
    return bool(mask & bit)


def best_item_gain(item_ids, store, weights, base, worn, prof, inv_slots, inv_not, score, slot_baseline, replaces_text, slot_label):
    """Best choice among item ids: (gain_by_profile, detail) or None."""
    best = None
    for iid in item_ids:
        meta = store.meta(iid)
        rec, _how = store.get(iid)
        if meta is None or rec is None:
            continue
        c, sub, inv = meta
        if c not in prof or sub not in prof[c]:
            continue
        if inv in inv_not or inv not in inv_slots:
            continue
        target = inv_slots[inv]
        gains = {}
        detail = None
        ok = True
        for w in weights:
            b = slot_baseline(target, base[w["profile"]])
            if b is None:
                ok = False
                break
            g = score(rec["stats"], w) - b
            gains[w["profile"]] = round(g, 3)
        if not ok:
            continue
        primary = weights[0]["profile"]
        if gains.get(primary, 0) <= EPS and all(v <= EPS for v in gains.values()):
            continue
        detail = {
            "id": iid,
            "name": rec["name"],
            "slot": slot_label(target),
            "target": target,
            "replaces": replaces_text(target, base[primary], worn),
            "gains": gains,
            "req": rec.get("required_level", 0),
        }
        if best is None or gains[primary] > best[0][primary]:
            best = (gains, detail)
    return best


def rank_dungeons(ctx) -> dict:
    dungeons = load_json(ctx["forever_dir"] / "dungeons.json")["dungeons"]
    level = ctx["level"]
    store = ctx["store"]
    rows = []
    gaps = []
    for d in dungeons:
        if not d.get("horde_reachable"):
            continue
        if level < d["level_min"] or level > d["level_max"]:
            continue
        expected = {w["profile"]: 0.0 for w in ctx["weights"]}
        top_items = []
        unknown_drops = 0
        classic_only = 0
        scored_rows = 0
        seen_best = {}  # item_id -> best gains for top-3 listing
        for boss in d["bosses"]:
            for loot in boss["loot"]:
                if loot.get("drop_unknown"):
                    unknown_drops += 1
                    continue
                if loot.get("drop_source") == "c":
                    classic_only += 1  # still used, labeled
                p = (loot["drop_pct"] or 0) / 100.0
                if p <= 0:
                    unknown_drops += 1
                    continue
                hit = best_item_gain(
                    [loot["item_id"]], store, ctx["weights"], ctx["base"], ctx["worn"],
                    ctx["prof"], ctx["inv_slots"], ctx["inv_not"], ctx["score"],
                    ctx["slot_baseline"], ctx["replaces_text"], ctx["slot_label"],
                )
                if not hit:
                    continue
                gains, detail = hit
                scored_rows += 1
                for profile, g in gains.items():
                    if g > EPS:
                        expected[profile] += p * g
                detail = dict(detail)
                detail["drop_pct"] = loot["drop_pct"]
                detail["drop_source"] = loot["drop_source"]
                detail["boss"] = boss["name"]
                cur = seen_best.get(detail["id"])
                primary = ctx["weights"][0]["profile"]
                if cur is None or detail["gains"][primary] > cur["gains"][primary]:
                    seen_best[detail["id"]] = detail
        top_items = sorted(
            seen_best.values(),
            key=lambda x: (-x["gains"][ctx["weights"][0]["profile"]], -x.get("drop_pct", 0), x["id"]),
        )[:3]
        primary = ctx["weights"][0]["profile"]
        rows.append({
            "id": d["id"],
            "name": d["name"],
            "level_min": d["level_min"],
            "level_max": d["level_max"],
            "zone_side": d.get("zone_side"),
            "expected": {k: round(v, 3) for k, v in expected.items()},
            "top_items": top_items,
            "unknown_drop_rows": unknown_drops,
            "classic_labeled_rows": classic_only,
            "scored_loot_rows": scored_rows,
        })
        if unknown_drops:
            gaps.append(f"{d['name']}: {unknown_drops} loot rows with unknown drop % (pct 0) skipped")
    rows.sort(key=lambda r: (-r["expected"][ctx["weights"][0]["profile"]], r["id"]))
    return {"rows": rows, "gaps": gaps, "source": "tools/ah-upgrades-data/dungeons.json"}


def rank_quests(ctx) -> dict:
    doc = load_json(ctx["forever_dir"] / "quests.json")
    class_bits = doc.get("class_bits", {})
    race_bits = doc.get("race_bits", {})
    cls_bit = class_bits.get(ctx["cls"])
    race_bit = race_bits.get(ctx["race"])
    if race_bit is None and ctx["race"] in ("UNDEAD", "SCOURGE"):
        race_bit = race_bits.get("UNDEAD") or race_bits.get("SCOURGE") or 16
    rows = []
    gaps = []
    completion_unknown = ctx["completed"] is None
    skipped_unknown_level = 0
    for q in doc["quests"]:
        q_level = int(q.get("level") or 0)
        q_min = int(q.get("min_level") or 0)
        # No Forever/Questie level: cannot prove the quest is available; leave it out.
        if q_level <= 0 and q_min <= 0:
            skipped_unknown_level += 1
            continue
        if q_min and ctx["level"] < q_min:
            continue
        # Soft level band: skip quests far above the character (more than 5 levels).
        if q_level and q_level > ctx["level"] + 5:
            continue
        if not side_ok(q.get("side") or "", ctx["faction"]):
            continue
        if q.get("races_mask") is not None and not mask_ok(q["races_mask"], race_bit):
            continue
        if q.get("classes_mask") is not None and not mask_ok(q["classes_mask"], cls_bit):
            continue
        status = "available"
        if ctx["completed"] is not None:
            if q["id"] in ctx["completed"]:
                continue
        else:
            status = "completion unknown"
        reward_ids = list(q.get("rewards_choice") or []) + list(q.get("rewards_given") or [])
        if not reward_ids:
            continue
        hit = best_item_gain(
            reward_ids, ctx["store"], ctx["weights"], ctx["base"], ctx["worn"],
            ctx["prof"], ctx["inv_slots"], ctx["inv_not"], ctx["score"],
            ctx["slot_baseline"], ctx["replaces_text"], ctx["slot_label"],
        )
        if not hit:
            continue
        gains, detail = hit
        primary = ctx["weights"][0]["profile"]
        if gains.get(primary, 0) <= EPS:
            continue
        rows.append({
            "id": q["id"],
            "title": q.get("title") or f"quest {q['id']}",
            "level": q.get("level"),
            "min_level": q.get("min_level"),
            "zone": q.get("zone") or "?",
            "chain_length": q.get("chain_length") or 1,
            "elite_or_group": bool(q.get("elite_or_group")),
            "group_size": q.get("group_size"),
            "side": q.get("side") or "",
            "reward_source": q.get("reward_source") or "",
            "forever_new": bool(q.get("forever_new")),
            "status": status,
            "best_reward": detail,
            "gains": gains,
            "race_filter": "mask" if q.get("races_mask") is not None else "side-only",
            "class_filter": "mask" if q.get("classes_mask") is not None else "unrestricted",
        })
    rows.sort(key=lambda r: (-r["gains"][ctx["weights"][0]["profile"]], r["id"]))
    if completion_unknown:
        gaps.append("all quests flagged completion unknown (no completedQuests in snapshot)")
    if skipped_unknown_level:
        gaps.append(
            f"{skipped_unknown_level} quests omitted: no Forever/Questie level (availability unknown)"
        )
    return {"rows": rows, "gaps": gaps, "completion_unknown": completion_unknown,
            "source": "tools/ah-upgrades-data/quests.json"}


def render_dungeons(ctx, ranked, hdr) -> dict:
    files = {}
    for w in ctx["weights"]:
        lines = list(hdr) + [""]
        lines += [f"## Dungeons ({w['profile']}): expected score gain per run", ""]
        lines += [
            "| rank | dungeon | levels | expected gain | top items (slot / gain / drop %) | notes |",
            "|---|---|---|---|---|---|",
        ]
        for i, r in enumerate(ranked["rows"], 1):
            tops = []
            for t in r["top_items"]:
                g = t["gains"].get(w["profile"], 0)
                tops.append(
                    f"{t['name']} ({t['slot']}, {g:+.2f}, {t.get('drop_pct', '?')}%"
                    f"{'' if t.get('drop_source') == 'f' else ', src=' + str(t.get('drop_source'))})"
                )
            note = []
            if r["unknown_drop_rows"]:
                note.append(f"{r['unknown_drop_rows']} unknown drop%")
            if r["classic_labeled_rows"]:
                note.append(f"{r['classic_labeled_rows']} classic-labeled")
            lines.append(
                f"| {i} | {r['name']} | {r['level_min']}-{r['level_max']} | "
                f"{r['expected'].get(w['profile'], 0):+.3f} | "
                + ("; ".join(tops) if tops else "-")
                + f" | {', '.join(note) or '-'} |"
            )
        if ranked["gaps"]:
            lines += ["", "Gaps:"] + [f"- {g}" for g in ranked["gaps"][:20]]
        files[f"dungeons-{w['profile']}.md"] = "\n".join(lines) + "\n"
    return files


def render_quests(ctx, ranked, hdr) -> dict:
    files = {}
    for w in ctx["weights"]:
        lines = list(hdr) + [""]
        lines += [f"## Quests ({w['profile']}): best choice-reward score gain", ""]
        lines += [
            "| rank | quest | zone | level | chain | effort | reward | replaces | gain | status |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for i, r in enumerate(ranked["rows"][: ctx["top"]], 1):
            br = r["best_reward"]
            effort = []
            if r["elite_or_group"]:
                effort.append(f"group {r['group_size'] or '?'}")
            effort.append(f"chain {r['chain_length']}")
            lines.append(
                f"| {i} | {r['id']} {r['title']} | {r['zone']} | {r['level']} | "
                f"{r['chain_length']} | {', '.join(effort)} | "
                f"{br['name']} ({br['slot']}) | {br['replaces']} | "
                f"{r['gains'].get(w['profile'], 0):+.2f} | {r['status']} |"
            )
        if ranked["gaps"]:
            lines += ["", "Gaps:"] + [f"- {g}" for g in ranked["gaps"]]
        files[f"quests-{w['profile']}.md"] = "\n".join(lines) + "\n"
    return files


def render_combined(ctx, dungeon_ranked, quest_ranked, ah_budget_rows, hdr) -> dict:
    """Top 5 next actions across AH (<=1g), dungeons, quests. Ranked by primary profile gain."""
    primary = ctx["weights"][0]["profile"]
    candidates = []
    for r in ah_budget_rows:
        candidates.append({
            "kind": "ah",
            "label": f"AH buy {r['name']}",
            "gain": r["gain"],
            "detail": f"{r['slot']} replaces {r['replaces']} for {r.get('price_txt', r.get('price'))}",
            "gains": {primary: r["gain"]},
        })
    for r in dungeon_ranked["rows"]:
        candidates.append({
            "kind": "dungeon",
            "label": f"Run {r['name']}",
            "gain": r["expected"].get(primary, 0),
            "detail": f"levels {r['level_min']}-{r['level_max']}; expected gain/run",
            "gains": r["expected"],
        })
    for r in quest_ranked["rows"]:
        candidates.append({
            "kind": "quest",
            "label": f"Quest {r['id']} {r['title']}",
            "gain": r["gains"].get(primary, 0),
            "detail": f"{r['zone']}; chain {r['chain_length']}; {r['status']}",
            "gains": r["gains"],
        })
    candidates = [c for c in candidates if c["gain"] > EPS]
    candidates.sort(key=lambda c: (-c["gain"], c["kind"], c["label"]))
    top = candidates[:5]
    lines = list(hdr) + ["", "## Combined top 5 next best things to do", ""]
    lines += ["| rank | kind | action | primary gain | other profiles | detail |",
              "|---|---|---|---|---|---|"]
    for i, c in enumerate(top, 1):
        others = ", ".join(
            f"{p} {c['gains'].get(p, 0):+.3f}"
            for p in [w["profile"] for w in ctx["weights"][1:]]
        ) or "-"
        lines.append(
            f"| {i} | {c['kind']} | {c['label']} | {c['gain']:+.3f} | {others} | {c['detail']} |"
        )
    if not top:
        lines.append("| - | - | none | - | - | no positive-gain actions in AH/dungeons/quests |")
    return {"combined-top5.md": "\n".join(lines) + "\n"}


def sources_header(ctx) -> list:
    lines = [
        f"Forever data: {ctx['forever_dir']}",
        f"Character: {ctx['cls']} level {ctx['level']}; race {ctx['race']}; faction {ctx['faction']}",
        f"Equipped baseline: {ctx['snap_note']}",
        "Profiles: " + ", ".join(f"{w['profile']} ({w['confidence']})" for w in ctx["weights"]),
    ]
    for n in ctx["identity_notes"]:
        lines.append(f"Note: {n}")
    for n in ctx.get("base_notes") or []:
        lines.append(f"Note: {n}")
    return lines
