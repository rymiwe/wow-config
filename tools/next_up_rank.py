"""NextUp ranker: turn parsed saves, guide text and optional gear numbers into a short ordered list.

Pure functions over plain dicts (no files, no clock, no network). Advice only: it names what to do next;
it never touches the game. Constants (travel minutes, weights, row caps) live in
tools/next-up-data/constants.json, not here.

Classes, fixed order (a free, instant thing is never outranked by a clever long trip):
  P0 fix now      repair, wearing the wrong saved set
  P1 turn-ins     ready quests whose turn-in is within one same-continent trip
  P2 next zone    the zone with the best level fit and quest volume (ready turn-ins only say where a questline starts)
  P3 shop         auction upgrades within budget
  P4 dungeon      one dungeon that clearly beats the rest in level range, or one row listing the dungeons in range
  P5 bags         one housekeeping row: what in the bags can go to a vendor, the auction house, the bank or a turn-in (fix 9);
                  last in order, but its place in the top list is reserved so a long list of quests never cuts it
Inside P1, P2 and P4: score = value / cost_minutes (spec section 4.3).
"""
from __future__ import annotations

import re
from datetime import datetime

import next_up_bags as bags_mod

CLASS_ORDER = ["P0", "P1", "P2", "P3", "P4", "P5"]
OBJ_TURNIN = re.compile(r"\bto (?P<npc>[^.]+?)(?: at (?P<place>[^.]+?))? in (?:the )?(?P<zone>[^.]+?)\.?\s*$")


# ---------------------------------------------------------------- small helpers

def norm_zone(zone) -> str:
    z = (zone or "").lower().replace("\u2019", "'").strip()
    return z[4:] if z.startswith("the ") else z


def zone_continent(zone, c: dict):
    if not zone:
        return None
    table = {norm_zone(k): v for k, v in c["zone_continent"].items()}
    return table.get(norm_zone(zone))


def fp_in_zone(fp: str, zone) -> bool:
    z = norm_zone(zone)
    if not z:
        return False
    city, _, region = fp.lower().partition(",")
    for cand in (norm_zone(city), norm_zone(region)):
        if not cand:
            continue
        if cand == z:
            return True
        if len(cand) >= 4 and len(z) >= 4 and (z.startswith(cand) or cand.startswith(z)):
            return True
    return False


def travel_minutes(frm, to, flight_points, c: dict) -> float:
    t = c["travel_minutes"]
    if not to:
        return t["unknown_zone"]
    if norm_zone(frm) == norm_zone(to):
        base = t["same_zone"]
    else:
        cf, ct = zone_continent(frm, c), zone_continent(to, c)
        if cf and ct:
            base = t["same_continent"] if cf == ct else t["other_continent"]
        else:
            return t["unknown_zone"]
    if any(fp_in_zone(fp, to) for fp in (flight_points or ())):
        base -= t["flight_point_bonus"]
    return max(base, t["floor"])


def age_label(age_s: float, c: dict) -> str:
    if age_s < c["stale_amber_minutes"] * 60:
        return "fresh"
    if age_s < c["stale_red_hours"] * 3600:
        return "aging"
    return "stale"


def money(copper: int) -> str:
    g, rest = divmod(int(copper), 10000)
    s, cc = divmod(rest, 100)
    return " ".join(p for p in (f"{g}g" if g else "", f"{s}s" if s else "", f"{cc}c" if cc or not (g or s) else "") if p)


def coords(zone, x, y, place=None) -> str:
    if zone and x is not None and y is not None:
        return f"{zone} {x:.1f}, {y:.1f}"
    if zone and place:
        return f"{zone} ({place})"
    return zone or "location unknown"


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _row(cls, kind, title, where, why, score, detail=None, notice=None) -> dict:
    return {"cls": cls, "kind": kind, "title": title, "where": where, "why": why, "score": score,
            "detail": detail or {}, "notice": notice}


def ah_pick_clears_floor(p: dict, c: dict) -> bool:
    """An AH pick is worth a P3 line only when its gain clears ah_min_gain Pawn points and, over a worn item that scores
    above zero, ah_min_gain_pct of that item's score. An empty or zero-score slot has only the point floor."""
    if p["gain"] < c["ah_min_gain"]:
        return False
    base = p.get("baseline") or 0.0
    return base <= 0 or p["gain"] / base >= c["ah_min_gain_pct"]


# ---------------------------------------------------------------- quest resolution

def _with_ui(row: dict, **ui) -> dict:
    """fix 8: what the in-game window needs to act on a row (act) and to hide it when done (done), plus its own key and,
    for lists, one clickable line per entry. Empty parts are left out."""
    row["ui"] = {k: v for k, v in ui.items() if v not in (None, [], {}, "")}
    return row


def _dungeon_act(d: dict) -> dict:
    """The click on a dungeon: track its pending quest, else open the map at its entrance."""
    act = {"kind": "dungeon", "quests": [q["id"] for q in d["pq"]], "label": d["name"]}
    if d.get("dz"):
        act["zone"] = d["dz"]
    return act


def _dungeon_done(d: dict):
    return {"quests": [q["id"] for q in d["pq"]]} if d["pq"] else None


def _guide_level_distance(g: dict | None, level: int) -> int:
    if not g or g.get("level_min") is None:
        return 99
    if g["level_min"] <= level <= g["level_max"]:
        return 0
    return min(abs(level - g["level_min"]), abs(level - g["level_max"]))


def _turnin_from_text(q: dict):
    for o in q.get("objectives") or []:
        m = OBJ_TURNIN.search(o["text"])
        if m:
            return {"npc": m.group("npc").strip(), "place": (m.group("place") or "").strip() or None,
                    "zone": m.group("zone").strip()}
    return None


def resolve_turnin(q: dict, index: dict, guides_by_title: dict, level: int):
    entries = list((index.get(q["id"]) or {}).get("turnin") or [])
    best = None
    if entries:
        order = {id(e): i for i, e in enumerate(entries)}
        best = sorted(entries, key=lambda e: (e["zone"] is None, _guide_level_distance(guides_by_title.get(e["guide"]), level),
                                              order[id(e)]))[0]
    base = {"id": q["id"], "title": q["title"], "state": None}
    if best and best["zone"]:
        return {**base, "npc": best["npc"], "zone": best["zone"], "x": best["x"], "y": best["y"], "place": None,
                "source": "guide", "guide": best["guide"], "step": best["step"]}
    text = _turnin_from_text(q)
    if text:
        return {**base, "npc": text["npc"] or (best or {}).get("npc"), "zone": text["zone"], "x": None, "y": None,
                "place": text["place"], "source": "quest log", "guide": None, "step": None}
    if best:
        return {**base, "npc": best["npc"], "zone": None, "x": None, "y": None, "place": None,
                "source": "guide (no coordinates)", "guide": best["guide"], "step": best["step"]}
    return None


# ---------------------------------------------------------------- guides matched to the log

def _guide_zone(title: str) -> str:
    t = re.sub(r"\s*\(\d+-\d+\)\s*$", "", title)
    return t.split("&")[0].strip()


def match_guides(quests, guides, completed, c: dict, level: int) -> list[dict]:
    log_ids = {q["id"] for q in quests}
    out = []
    for order, g in enumerate(guides):
        ids, accepts = set(), set()
        for step in g["steps"]:
            for a in step["actions"]:
                ids.add(a["quest_id"])
                if a["kind"] == "accept" and not a["conditional"]:
                    accepts.add(a["quest_id"])
        matched = ids & log_ids
        if not matched or not ids:
            continue
        progress = len(ids & completed) / len(ids)
        if progress >= c["guide_max_progress"]:
            continue
        zone = _guide_zone(g["title"])
        out.append({"title": g["title"], "key": g["key"], "zone": zone, "continent": zone_continent(zone, c),
                    "matched": len(matched), "progress": round(progress, 3), "open": sorted(accepts - completed - log_ids),
                    "dist": _guide_level_distance(g, level), "order": order})
    out.sort(key=lambda m: (-m["matched"], m["dist"], m["order"]))
    return out


# ---------------------------------------------------------------- the ranker

def rank_actions(b: dict, c: dict, now: int, top: int = 5) -> dict:
    gs, aiqh = b.get("gearsnap") or {}, b["aiqh"]
    pl = aiqh["player"]
    level = pl.get("level") or gs.get("level") or 0
    zone = pl.get("zone")
    fps = set((b.get("fdj") or {}).get("flight_points") or ())
    completed = set(gs.get("completed") or ())
    guides = b.get("guides") or []
    guides_by_title = {g["title"]: g for g in guides}
    gear = b.get("gear")
    zsv = b.get("zygor")
    # fix 8: keys the window logged as done in game (NextUpDB.done) after the save this advice is built on are left out
    done_log = b.get("nextup_done") or {}
    done_after = aiqh.get("time") or (now - 24 * 3600)

    def logged(key: str) -> bool:
        t = done_log.get(key)
        return t is not None and t >= done_after

    quests = [q for q in aiqh["quests"] if not logged(f"quest:{q['id']}")]
    vq, vo = c["value"]["quest_cleared"], c["value"]["quest_open"]
    step_min = c["minutes_per_quest_step"]
    caps = c["rows_per_class"]
    suppressed, notes, notices = [], [], []
    rows: list[dict] = []

    # ---- P0: repair
    worn = [g for g in aiqh["gear"] if g["id"]]
    low = [g for g in worn if g["dur_max"] and g["dur"] is not None and g["dur"] * 100 / g["dur_max"] < c["durability_repair_below_pct"]]
    if low:
        parts = [f"{g['slot']} {g['dur']}/{g['dur_max']} ({round(g['dur'] * 100 / g['dur_max'])}%)" for g in low]
        rows.append(_with_ui(_row("P0", "repair", "Repair your gear", "any repair vendor", ", ".join(parts), None,
                                  {"slots": [g["slot"] for g in low]}), key="repair"))

    # ---- P0: wearing the wrong saved set
    sets = gs.get("sets") or {}
    solo = c["solo_set"]
    worn_ids = {g["id"] for g in worn}
    if worn_ids and solo in sets:
        frac = {name: len(worn_ids & {i for i in ids if i}) / len(worn_ids) for name, ids in sets.items()}
        best_name = max(frac, key=lambda n: (frac[n], n))
        if best_name != solo and frac[best_name] >= c["p0_set_swap_min_worn_fraction"]:
            missing = [i for i in sets[solo] if i and i not in worn_ids]
            bag_names = {bg["id"]: bg["name"] for bg in aiqh["bags"] if not bg["equipped"]}
            in_bags = [i for i in missing if i in bag_names]
            if len(in_bags) >= c["p0_set_swap_min_in_bags"]:
                names = [bag_names[i] for i in in_bags]
                shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
                rows.append(_with_ui(_row(
                    "P0", "equip-set", f"Equip your {solo} set", "your bags",
                    f"you are wearing {best_name} gear; {len(in_bags)} of the {len(missing)} {solo} pieces you are not "
                    f"wearing are in your bags ({shown}). Check first: you may have swapped on purpose.",
                    None, {"worn_set": best_name, "in_bags": in_bags, "missing": len(missing)}), key="equip-set"))

    # ---- ready turn-ins
    ready, unresolved = [], []
    for q in quests:
        st = "ready" if q["objectives"] and all(o["done"] for o in q["objectives"]) else (
            "ready-inferred" if not q["objectives"] else "open")
        if st == "open":
            continue
        r = resolve_turnin(q, b.get("index") or {}, guides_by_title, level)
        if r is None:
            unresolved.append(q["title"])
            continue
        r["state"] = st
        ready.append(r)
    if unresolved:
        notes.append("ready but no turn-in location in the guide or the quest text: " + ", ".join(unresolved))

    groups: dict = {}
    for r in ready:
        groups.setdefault(r["zone"], []).append(r)

    # ---- P1: same-continent turn-ins, one row per zone
    p1, leftovers = [], []
    for z, items in groups.items():
        tm = travel_minutes(zone, z, fps, c)
        if z and tm <= c["p1_max_travel_minutes"]:
            n = len(items)
            p1.append((n * vq / (tm + step_min * n), z, items, tm))
        else:
            leftovers.extend(items)
    p1.sort(key=lambda t: (-t[0], str(t[1])))
    for score, z, items, tm in p1[:caps["P1"]]:
        first = next((i for i in items if i["x"] is not None), items[0])
        inferred = [i["title"] for i in items if i["state"] == "ready-inferred"]
        where_txt = coords(z, first["x"], first["y"], first["place"])
        why = ("same zone" if norm_zone(z) == norm_zone(zone) else "same continent") + f", about {tm:g} min"
        if inferred:
            why += "; the log lists no objectives for " + ", ".join(inferred) + " (inferred ready)"
        ids = [i["id"] for i in items]
        rows.append(_with_ui(
            _row("P1", "turn-in", "Turn in " + ", ".join(i["title"] for i in items), where_txt, why, round(score, 4),
                 {"quests": items, "travel_min": tm}),
            key=f"turnin:{z}", act={"kind": "quest", "quests": ids, "label": ", ".join(i["title"] for i in items), "where": where_txt},
            done={"quests": ids}))
    for score, z, items, tm in p1[caps["P1"]:]:
        suppressed.append(f"turn-ins {z}: beyond the P1 row cap ({caps['P1']})")

    # ---- P2: the best zone to go to next (fix 6). A zone is ranked by the zone itself: how well its level range fits
    # the player, and how many quests are there to do (in the log or available). Ready turn-ins are breadcrumbs: they
    # only add a little when they start a questline in a zone that has quests, and are listed as "starts with".
    matched = match_guides(quests, guides, completed, c, level)
    recommended = matched[:c["guide_recommend_count"]]
    zc = c["zone"]
    log_open = {q["id"] for q in quests if q["id"] not in {r["id"] for r in ready}}
    crumbs_by_zone: dict = {}
    crumb_items: dict = {}
    for r in ready:
        crumbs_by_zone.setdefault(norm_zone(r["zone"]), []).append(r["title"])
        crumb_items.setdefault(norm_zone(r["zone"]), []).append(r)
    cands = []
    for order, g in enumerate(guides):
        if g.get("level_min") is None:
            continue
        dist = _guide_level_distance(g, level)
        fit = max(0.0, 1.0 - dist * zc["fit_drop_per_level"])
        if fit <= 0:
            continue
        ids, accepts = set(), set()
        for step in g["steps"]:
            for a_ in step["actions"]:
                ids.add(a_["quest_id"])
                if a_["kind"] == "accept" and not a_["conditional"]:
                    accepts.add(a_["quest_id"])
        if not ids or len(ids & completed) / len(ids) >= c["guide_max_progress"]:
            continue
        have = accepts & log_open
        avail = accepts - completed - {q["id"] for q in quests}
        volume = len(have) + len(avail)
        if volume < zc["min_quests"]:
            continue
        gzone = _guide_zone(g["title"])
        parts = [p.strip() for p in re.sub(r"\s*\(\d+-\d+\)\s*$", "", g["title"]).split("&")]
        if any(logged(f"zone:{p_}") for p_ in parts):
            continue  # fix 8: you arrived there (logged by the window after this save)
        crumbs = [t for p_ in parts for t in crumbs_by_zone.get(norm_zone(p_), [])]
        value = fit * volume * vo + (min(len(crumbs), zc["breadcrumb_cap"]) * zc["breadcrumb_value"] if avail else 0.0)
        tm = travel_minutes(zone, gzone, fps, c)
        name = re.sub(r"\s*\(\d+-\d+\)\s*$", "", g["title"])
        rng = f"{g['level_min']}-{g['level_max']}"
        if dist == 0:
            fit_txt = f"level {level} is inside {rng}"
        else:
            fit_txt = f"{plural(dist, 'level')} {'below' if level < g['level_min'] else 'above'} the {rng} range"
        # fix 8: where the zone row's click sets a waypoint: the first breadcrumb turn-in in that zone that has coordinates,
        # else the guide's first step with coordinates inside that zone (a step elsewhere is a travel stop, not the zone),
        # else only the map of the zone
        act = None
        first_crumb = next((r for p_ in parts for r in crumb_items.get(norm_zone(p_), []) if r["x"] is not None), None)
        if first_crumb:
            act = {"kind": "waypoint", "zone": first_crumb["zone"], "x": first_crumb["x"], "y": first_crumb["y"],
                   "label": first_crumb["title"]}
        else:
            step_a = next((a_ for step in g["steps"] for a_ in step["actions"]
                           if a_.get("x") is not None and a_.get("zone") and norm_zone(a_["zone"]) in {norm_zone(p_) for p_ in parts}),
                          None)
            if step_a:
                act = {"kind": "waypoint", "zone": step_a["zone"], "x": step_a["x"], "y": step_a["y"], "label": f"start of {name}"}
            else:
                act = {"kind": "map", "zone": parts[0], "label": name}
        cands.append((value / (tm + step_min * volume), name, rng, fit_txt, len(have), len(avail), crumbs, tm, gzone, g["title"],
                      act, parts))
    cands.sort(key=lambda t: (-t[0], t[9]))
    notice = None
    if zsv and zsv.get("current_guide") and recommended:
        if zsv.get("current_key") not in {m["key"] for m in recommended}:
            names = [f"{m['title']} ({plural(m['matched'], 'quest')})" for m in recommended]
            notice = (f"Zygor is on {zsv['current_guide']}, which does not match your quest log; the log matches "
                      + " and ".join(names) + ".")
            notices.append(notice)
    for i, (score, name, rng, fit_txt, n_have, n_avail, crumbs, tm, gzone, gtitle, zact, zparts) in enumerate(cands):
        if i >= caps["P2"]:
            if i < caps["P2"] + 2:
                suppressed.append(f"zone {gtitle}: beyond the P2 row cap ({caps['P2']})")
            elif i == caps["P2"] + 2:
                suppressed.append(f"{len(cands) - i} more zones: beyond the P2 row cap ({caps['P2']})")
            continue
        why = (f"{plural(n_have + n_avail, 'quest')} there ({n_have} in your log, {n_avail} to pick up); {fit_txt}; "
               f"about {tm:g} min to get there")
        if crumbs:
            why += "; starts with: " + ", ".join(crumbs[:3]) + (f" and {len(crumbs) - 3} more" if len(crumbs) > 3 else "")
        rows.append(_with_ui(
            _row("P2", "zone", f"Next zone: {name} ({rng})", name, why, round(score, 4),
                 {"zone": name, "range": rng, "have": n_have, "available": n_avail, "breadcrumbs": crumbs,
                  "travel_min": tm}, notice=notice),
            key=f"zone:{name}", act=zact, done={"zones": zparts}))

    # ---- P3: auction upgrades, one list per spec (fix 6). Each list was scored against that spec's own baseline.
    if gear and gear.get("ah") is not None and pl.get("money") is not None:
        budget = pl["money"] - c["gold_reserve_c"]
        earlier: dict = {}  # item name -> spec label of the first list that has it
        combined_c = 0
        shop = []
        for label, g in (("Ret", gear), ("Holy", gear.get("holy"))):
            if not g or g.get("ah") is None:
                continue
            picks, spent = [], 0
            if budget > 0:
                seen_slots = set()
                for p in sorted(g["ah"], key=lambda p: (-p["gpg"], p["price_c"], p["name"])):
                    if p.get("id") is not None and logged(f"item:{p['id']}"):
                        continue  # fix 8: you got it in game (logged by the window after this save)
                    if not ah_pick_clears_floor(p, c):
                        continue
                    if p["slot"] in seen_slots or spent + p["price_c"] > budget:
                        continue
                    seen_slots.add(p["slot"])
                    picks.append(p)
                    spent += p["price_c"]
                    if len(picks) >= c["ah_top_picks"]:
                        break
            if not picks:
                continue
            cav = []
            if g.get("ah_unknown_baseline"):
                cav.append(f"{g['ah_unknown_baseline']} candidates have no known baseline and show no gain")
            pick_txt = [f"{p['name']} {money(p['price_c'])} (+{p['gain']:.2f} over {p['replaces']})" for p in picks]
            why = "; ".join(pick_txt)
            if cav:
                why += ". Caveat: " + ", ".join(cav)
            shared = [p for p in picks if p["name"] in earlier]
            combined_c += sum(p["price_c"] for p in picks if p["name"] not in earlier)
            for p in picks:
                earlier.setdefault(p["name"], label)
            detail = {"spec": label, "picks": picks, "budget_c": budget, "total_c": spent}
            if shared:
                first = earlier[shared[0]["name"]]
                why += (f". {', '.join(p['name'] for p in shared)} is also in the {first} list "
                        f"(counted once in the combined spend)")
            if shop:
                detail["combined_c"] = combined_c
                why += f". Both lists together cost about {money(combined_c)}"
                if combined_c > budget:
                    why += f", over your budget of {money(max(budget, 0))}"
            extra = why[len("; ".join(pick_txt)):]
            extra = extra[2:] if extra.startswith(". ") else extra
            item_lines = []
            for p, txt in zip(picks, pick_txt):
                if p.get("id") is None:
                    item_lines.append({"key": f"item:{p['name']}", "text": txt})
                else:
                    item_lines.append({"key": f"item:{p['id']}", "text": txt, "act": {"kind": "auction", "item": p["id"], "name": p["name"]},
                                       "done": {"item": p["id"]}})
            shop.append(_with_ui(_row("P3", "shop", f"{label} auction picks: buy {len(picks)}, about {money(spent)}",
                                      "auction house", why, picks[0]["gpg"], detail),
                                 key=f"shop:{label}", lines=item_lines, extra=extra))
        rows += shop
    elif gear and gear.get("ah") is not None:
        notes.append("AH picks skipped: the snapshot has no gold amount")

    # ---- P4: dungeons (fix 6, level rule fix 7). Compare the dungeons you could run, on the quests you have for them and
    # the gear their drops give for either spec. Fix 7 (Ryan 11:08 PM): no lower level bound (a low dungeon qualifies on its
    # upgrades alone); upper bound per spec: Holy (healer) up to your level + 4, Ret up to +1; only drops with required
    # level <= your level + 1 count. A single dungeon gets its own row only when it clearly beats the rest.
    best_quest = gear.get("best_quest_gain") if gear else None
    if gear is not None:
        specs = [("Ret", gear)] + ([("Holy", gear["holy"])] if gear.get("holy") else [])
        above = {"Ret": c["dungeon_upper"]["ret_levels_above"], "Holy": c["dungeon_upper"]["holy_levels_above"]}
        drop_max_req = level + c["dungeon_upper"]["drop_req_levels_above"]
        known = {norm_zone(k): k for k in c["dungeons"]}
        dinfo: dict = {}
        for label, g in specs:
            for d in g.get("dungeons") or []:
                key = norm_zone(d["name"])
                e = dinfo.setdefault(key, {"name": d["name"], "level_min": d.get("level_min"), "level_max": d.get("level_max"),
                                           "gains": {}, "items": {}, "late": {}})
                profile = g.get("profile")
                if d.get("drops") is not None:
                    ok = [x for x in d["drops"] if (x.get("req") or 0) <= drop_max_req]
                    gain = sum((x.get("drop_pct") or 0) / 100 * max((x.get("gains") or {}).get(profile, 0), 0) for x in ok)
                    late = len(ok) < len([x for x in d["drops"] if (x.get("gains") or {}).get(profile, 0) > 0])
                    top_item = max(ok, default=None, key=lambda x: (x.get("gains") or {}).get(profile, 0))
                else:  # fixtures and old data without per-drop rows: the expected gain as given, no required level known
                    gain = (d.get("expected") or {}).get(profile) or 0.0
                    late = False
                    top_item = max(d.get("items") or [], default=None,
                                   key=lambda it, p=profile: (it.get("gains") or {}).get(p, 0))
                e["gains"][label] = round(gain, 3)
                e["late"][label] = late
                e["items"][label] = top_item
                known.setdefault(key, d["name"])
        pending: dict = {}
        gap = c.get("dungeon_quest_min_level_gap", 5)
        for q in quests:
            nz = norm_zone(q["zone"])
            if (nz in known and level - gap <= q["level"] <= level + c.get("dungeon_quest_max_levels_above", 3)
                    and any(not o["done"] for o in q["objectives"])):
                pending.setdefault(nz, []).append(q)
        runs = {}
        for r in (b.get("fdj") or {}).get("runs") or []:
            k = norm_zone(r["dungeon"])
            runs[k] = max(runs.get(k, 0), r["last_seen"] or 0)
        cands = []
        for key in sorted(set(dinfo) | set(pending)):
            e = dinfo.get(key) or {"name": known[key], "level_min": None, "level_max": None, "gains": {}, "items": {}, "late": {}}
            name, pq, last = e["name"], pending.get(key, []), runs.get(key)
            lmin = e["level_min"]
            labels = [lab for lab, _g in specs]
            roles = [lab for lab in labels if lmin is None or lmin <= level + above[lab]]
            if not roles:
                suppressed.append(f"dungeon {name}: above your level for both specs (min level {lmin}, you are {level}; "
                                  f"Holy allows +{above['Holy']}, Ret +{above['Ret']})")
                continue
            if not pq and last and now - last < c["p4_hide_if_run_within_hours"] * 3600:
                suppressed.append(f"dungeon {name}: ran within the last {c['p4_hide_if_run_within_hours']} h and no pending quest")
                continue
            gains = {lab: (e["gains"].get(lab, 0.0) if lab in roles else 0.0) for lab in labels}
            if not pq and not any(v > 0 for v in gains.values()) and any(e["late"].get(lab) for lab in roles):
                suppressed.append(f"dungeon {name}: its upgrades all need level {drop_max_req + 1} or more")
                continue
            role = max(roles, key=lambda lab: (gains[lab], lab == "Ret")) if any(gains[lab] > 0 for lab in roles) else None
            gain = max(gains.values(), default=0.0)
            dz = (c["dungeons"].get(name) or {}).get("zone")
            tm = travel_minutes(zone, dz, fps, c)
            value = gain / c["value"]["gear_gain_divisor"] + c["value"]["dungeon_quest_in_log"] * len(pq)
            cands.append({"name": name, "e": e, "pq": pq, "last": last, "gain": gain, "gains": gains, "roles": roles,
                          "role": role, "dz": dz, "tm": tm, "value": value, "score": value / (tm + c["dungeon_run_minutes"]),
                          "fit": 0})
        cands.sort(key=lambda d: (-d["score"], d["name"]))
        if cands and cands[0]["value"] > 0:
            lead = cands[0]
            second = cands[1]["score"] if len(cands) > 1 else 0.0
            clear = (lead["value"] >= c["dungeon"]["clear_min_value"] and lead["score"] >= c["dungeon"]["clear_ratio"] * second)
            if clear and not lead["pq"] and best_quest is not None and lead["gain"] <= best_quest:
                suppressed.append(f"dungeon {lead['name']}: expected gain {lead['gain']:.1f} does not beat the best quest chain {best_quest:.1f}")
                clear = False

            def role_txt(d) -> str:
                return {"Holy": "heal it", "Ret": "run it as Ret"}.get(d["role"], "")

            def note(d) -> str:
                gains = [f"{lab} +{d['gains'][lab]:.1f}" for lab in ("Ret", "Holy") if d["gains"].get(lab, 0) > 0]
                q = f"{len(d['pq'])} quest{'s' if len(d['pq']) != 1 else ''} in your log" if d["pq"] else "no quests in your log"
                txt = f"{q}; " + (", ".join(gains) + " per run" if gains else "no drop upgrades")
                return txt + (f"; {role_txt(d)}" if role_txt(d) else "")

            detail = {"dungeons": [d["name"] for d in cands], "scores": {d["name"]: round(d["score"], 4) for d in cands},
                      "roles": {d["name"]: d["roles"] for d in cands}}
            if clear:
                bits = []
                for q in lead["pq"]:
                    for o in q["objectives"]:
                        if not o["done"]:
                            bits.append(f"{o['have']} of {o['need']} {o['name']}" if o["need"] else o["text"])
                why = []
                if bits:
                    why.append("; ".join(bits) + " (your log)")
                for lab in ("Ret", "Holy"):
                    g = lead["gains"].get(lab, 0)
                    if g > 0:
                        it = lead["e"]["items"].get(lab)
                        txt = f"expected +{g:.1f} per run for {lab}"
                        if it and max((it.get("gains") or {}).values(), default=0) > 0:
                            txt += f" ({it['name']}" + (f" at {it['drop_pct']:g}%)" if it.get("drop_pct") else ")")
                        why.append(txt)
                if role_txt(lead):
                    why.append(f"suggested: {role_txt(lead)}")
                if len(lead["roles"]) == 1 and len(specs) > 1:
                    why.append(f"{lead['roles'][0]} only: min level {lead['e']['level_min']}, you are {level}")
                if len(cands) > 1:
                    why.append("clearly ahead of " + ", ".join(d["name"] for d in cands[1:4]))
                if lead["last"]:
                    why.append("last run " + datetime.fromtimestamp(lead["last"]).strftime("%Y-%m-%d"))
                detail.update({"dungeon": lead["name"], "quests": [q["id"] for q in lead["pq"]], "travel_min": lead["tm"]})
                rows.append(_with_ui(
                    _row("P4", "dungeon", f"Run {lead['name']}",
                         f"{lead['name']} (entrance: {lead['dz']})" if lead["dz"] else lead["name"],
                         "; ".join(w for w in why if w), round(lead["score"], 4), detail),
                    key=f"dungeon:{lead['name']}", act=_dungeon_act(lead), done=_dungeon_done(lead)))
            else:
                shown = cands[:c["dungeon"]["list_max"]]
                title = "Dungeons in range: " + ", ".join(d["name"] for d in shown)
                if len(cands) > len(shown):
                    title += f" and {len(cands) - len(shown)} more"
                texts = [f"{d['name']} ({d['e']['level_min']}-{d['e']['level_max']}): {note(d)}"
                         if d["e"]["level_min"] is not None else f"{d['name']}: {note(d)}" for d in shown]
                why = "; ".join(texts)
                dlines = []
                for d, txt in zip(shown, texts):
                    ln = {"key": f"dungeon:{d['name']}", "text": txt, "act": _dungeon_act(d)}
                    if _dungeon_done(d):
                        ln["done"] = _dungeon_done(d)
                    dlines.append(ln)
                rows.append(_with_ui(_row("P4", "dungeons", title, "dungeon entrances",
                                          why + ". None clearly beats the others", round(lead["score"], 4), detail),
                                     key="dungeons", lines=dlines, extra="None clearly beats the others"))

    # ---- P5: bag cleanup (fix 9). Only with tooltip files for the bag items (b["bags"]) and a "bags" section in the constants.
    bag_tri = bags_mod.triage(aiqh, gs, b["bags"], c, money) if b.get("bags") else None
    if bag_tri:
        notes += bag_tri["notes"]
        if bag_tri["emit"]:
            txt = bags_mod.row_text(bag_tri, money, c["bags"]["list_max"])
            detail = {k: bag_tri[k] for k in ("vendor", "ah", "bank", "turnin", "slots", "ah_total_c", "kept")}
            rows.append(_with_ui(_row("P5", "bags", txt["title"], "your bags", txt["why"], None, detail),
                                 key="bags", lines=txt["lines"], extra=txt["extra"]))

    # ---- order, cut, report
    def sort_key(item):
        i, r = item
        return (CLASS_ORDER.index(r["cls"]), 0 if r["cls"] == "P0" else -(r["score"] or 0), i)
    ordered = [r for _i, r in sorted(enumerate(rows), key=sort_key)]
    bag_rows = [r for r in ordered if r["cls"] == "P5"]
    others = [r for r in ordered if r["cls"] != "P5"]
    room = max(top - len(bag_rows), 1) if top >= 2 else top  # fix 9: the bags row keeps its place in the top list
    shown, hidden = others[:room] + bag_rows, others[room:]
    for i, r in enumerate(shown, 1):
        r["rank"] = i

    not_eval = []
    if gear is None:
        not_eval += ["AH picks (no gear and price inputs given)", "dungeon expected gain (no gear inputs given)"]
    elif gear.get("ah") is None:
        not_eval.append("AH picks (need --prices, --items-cache and --item-csv)")
    if zsv is None:
        not_eval.append("Zygor pointer notice (Zygor saved variables not given)")
    not_eval += ["dungeon quests you can still pick up (the Forever data does not link quests to dungeons; only the ones in your log count)",
                 "unspent talent point (not in the saved files)", "spells to train (no spell table yet)",
                 "quest XP (skipped in v1)", "vendor and trainer costs (no data)"]

    aiqh_t = aiqh.get("time")
    fresh = {}
    for name, t in (("aiqh", aiqh_t), ("gearsnap", gs.get("time")), ("prices", (gear or {}).get("price_time"))):
        if t:
            age = max(0, now - t)
            fresh[name] = {"time": t, "age_s": age, "label": age_label(age, c)}
    if gear and gear.get("notes"):
        notes += list(gear["notes"])
    if gear and gear.get("scale_note"):
        notes.append(gear["scale_note"])
    return {
        "schema": 1, "character": pl.get("name") or gs.get("name"), "level": level, "now": now, "zone": zone,
        "rows": shown, "hidden": hidden, "suppressed": suppressed, "notices": notices, "notes": notes,
        "not_evaluated": not_eval, "freshness": fresh,
        "empty_message": "Nothing urgent. Keep following Zygor." if not ordered else None,
    }


def render_text(res: dict, aiqh_time_text: str | None = None) -> str:
    out = []
    fr = res["freshness"].get("aiqh")
    head = f"Next up for {res['character']} (L{res['level']})"
    if fr:
        stamp = datetime.fromtimestamp(fr["time"]).strftime("%H:%M")
        mins = fr["age_s"] // 60
        head += f"    advice from the {stamp} save, {mins} min old ({fr['label']}" + (
            "; run the watcher)" if fr["label"] == "stale" else ")")
    out.append(head)
    for name, label in (("gearsnap", "GearSnap"), ("prices", "AH prices")):
        f = res["freshness"].get(name)
        if f:
            out.append(f"  {label}: {f['age_s'] // 60} min old ({f['label']})")
    out.append("")
    if res["empty_message"]:
        out.append(res["empty_message"])
    for r in res["rows"]:
        score = f"  score {r['score']}" if r["score"] is not None else ""
        out.append(f"{r['rank']:>2}  [{r['cls']}] {r['title']}{score}")
        out.append(f"      where: {r['where']}")
        out.append(f"      why:   {r['why']}")
        if r.get("notice"):
            out.append(f"      note:  {r['notice']}")
    if res["hidden"]:
        out.append("")
        out.append(f"{plural(len(res['hidden']), 'more row')} not shown: " + "; ".join(r["title"] for r in res["hidden"]))
    if res["notices"] and not any(r.get("notice") for r in res["rows"]):
        out.append("")
        out += [f"Notice: {n}" for n in res["notices"]]
    if res["suppressed"]:
        out.append("")
        out.append("Left out: " + "; ".join(res["suppressed"]))
    if res["notes"]:
        out.append("")
        out += [f"Note: {n}" for n in res["notes"]]
    out.append("")
    out.append("Not evaluated in v1: " + "; ".join(res["not_evaluated"]))
    return "\n".join(out) + "\n"
