"""NextUp gear numbers: ask tools/ah-upgrades for dungeon, quest and auction gains, as plain dicts.

Offline and read-only. The numbers are exactly what `tools/ah-upgrades` prints; this only reshapes them
for the ranker. Every input path is optional: with none of them the ranker simply reports what it did
not evaluate.
"""
from __future__ import annotations

import contextlib
import re
import io
import os
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

import next_up_baseline as baseline
import next_up_geartext as geartext

HERE = Path(__file__).resolve().parent


def _ah():
    return SourceFileLoader("ah_upgrades_tool", str(HERE / "ah-upgrades")).load_module()


def _sources():
    return SourceFileLoader("ah_upgrades_sources_tool", str(HERE / "ah_upgrades_sources.py")).load_module()


def baseline_snapshot(ah, *, gearsnap: Path, character: str, bags: list, set_name: str, weights: Path,
                      forever_data: Path, items_cache: Path | None, item_csv: Path | None, out_dir: Path,
                      gear_rows: list | None = None, owned_cache: Path | None = None):
    """Write a GearSnap-shaped file whose slots hold the best owned item per slot. (path, key, notes)."""
    db = ah.LuaReader(Path(gearsnap).read_text(encoding="utf-8", errors="replace")).parse_file().get("GearSnapDB") or {}
    key = character if character in db else None
    if key is None:
        hits = sorted(k for k in db if isinstance(k, str) and k.startswith(character + " - "))
        key = hits[0] if len(hits) == 1 else None
    if key is None:
        return None, None, [], items_cache
    snap = db[key]
    if owned_cache and items_cache:
        items_cache = merge_owned_cache(items_cache, owned_cache, Path(out_dir) / "items-cache-owned")
    items_cache, suffix_bonus, gt_notes = apply_gear_text(
        ah, snap, bags, gear_rows, items_cache, forever_data, item_csv, Path(out_dir) / "items-cache-geartext")
    items = baseline.ItemSources(ah, _sources(), items_cache, forever_data, item_csv)
    items.suffix_bonus = suffix_bonus
    w = ah.read_weights([Path(weights)])[0]
    level = int(snap.get("level") or 0)
    cls = str(snap.get("class") or "PALADIN").upper()
    pick, notes = baseline.compute(ah, snap, bags, set_name, items, w, level, cls)
    path = Path(out_dir) / "baseline-GearSnap.lua"
    path.write_text(baseline.render_snapshot(key, snap, pick, set_name), encoding="utf-8")
    return path, key, gt_notes + notes, items_cache


def merge_owned_cache(items_cache: Path, owned_cache: Path, out_dir: Path) -> Path:
    """Temp items-cache = --items-cache plus the owned-item tooltip files that it lacks (fix 4).

    Files already in --items-cache win. Returns items_cache unchanged when the owned cache has nothing new.
    """
    add = [p for p in sorted(Path(owned_cache).glob("*.json")) if not (Path(items_cache) / p.name).exists()]
    if not add:
        return items_cache
    out_dir.mkdir(parents=True, exist_ok=True)
    geartext.copy_cache_files(items_cache, out_dir)
    for p in add:
        (out_dir / p.name).write_bytes(p.read_bytes())
    return out_dir


def owned_items(ah, snap, bags) -> dict[int, dict]:
    """id -> {"names": full names seen, "bonuses": bonus ids seen on links} across worn slots, sets and bags."""
    owned: dict[int, dict] = {}

    def add(iid, name, bonus):
        o = owned.setdefault(iid, {"names": set(), "bonuses": set()})
        if name:
            o["names"].add(name)
        for b in bonus or ():
            o["bonuses"].add(int(b))

    groups = [snap.get("slots") or {}] + list((snap.get("sets") or {}).values())
    for slots in groups:
        if not isinstance(slots, dict):
            continue
        for v in slots.values():
            lp = baseline.link_parts(ah, v)
            if lp:
                add(lp[0], lp[2], lp[1])
    for b in bags or []:
        add(b["id"], b["name"], [])
    return owned


def apply_gear_text(ah, snap, bags, gear_rows, items_cache, forever_data, item_csv, out_dir):
    if not gear_rows:
        return items_cache, {}, []
    probe = baseline.ItemSources(ah, _sources(), items_cache, forever_data, item_csv)
    return geartext.build_overlay_cache(probe, gear_rows, owned_items(ah, snap, bags), out_dir, items_cache,
                                        kinds=GEAR_TEXT_KINDS)


GEAR_TEXT_KINDS = ("suffix", "plain")  # fix 2: suffix items (bug 1) and plain items with incomplete cached rows (bug 2)


REQ_CACHE_ENV = "NEXTUP_REQ_CACHE"


def default_req_cache() -> Path:
    """Per-user folder for the required-level tooltips (fix 7b): ~/.cache/next-up/req-tooltips, the same relative place on the
    box and on BLD (Path.home() is the user's profile on Windows). Outside the repository: tooltips are not committed."""
    return Path.home() / ".cache" / "next-up" / "req-tooltips"


def resolve_req_cache(flag) -> tuple[Path, str]:
    """(folder, where it came from): --req-cache, else the NEXTUP_REQ_CACHE environment variable, else the default folder."""
    if flag:
        return Path(flag), "--req-cache"
    env = os.environ.get(REQ_CACHE_ENV)
    if env:
        return Path(env), REQ_CACHE_ENV
    return default_req_cache(), "default folder"


def req_cache_has_files(folder) -> bool:
    try:
        return Path(folder).is_dir() and any(Path(folder).glob("*.json"))
    except OSError:
        return False


def shown_path(path) -> str:
    """The folder with the user's home folder written as ~, so notes read the same on every machine."""
    p = str(path)
    home = str(Path.home())
    return "~" + p[len(home):] if home and p.startswith(home) else p


def req_cache_skip_note(folder, how) -> str:
    return (f"the required level check for dungeon drops was skipped: no tooltip files in {shown_path(folder)} ({how}), so every "
            f"drop counts whatever level it needs. Fill that folder (tools/owned-tooltip-cache --dungeon-loot), or give "
            f"--req-cache DIR or set {REQ_CACHE_ENV}.")


def req_cache_gap_note(unknown: int, total: int, folder) -> str:
    return (f"{unknown} of {total} dungeon drops have no required level in {shown_path(folder)}; those count whatever level they "
            f"need (tools/owned-tooltip-cache --dungeon-loot tries to fetch them).")


def _tooltip_req_level(req_cache, item_id):
    """Required level from a Wowhead Forever tooltip file <id>.json in req_cache, read only for this field (fix 7).

    The committed ForeverDB item text has no required level, and putting Wowhead tooltips into --items-cache would also
    change the item stats used for scoring, so this reads the level and nothing else. 0 = not known."""
    if not req_cache or item_id is None:
        return 0
    path = Path(req_cache) / f"{item_id}.json"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    m = re.search(r"Requires Level (?:<!--rlvl-->)?(\d+)", text)
    return int(m.group(1)) if m else 0


def gear_inputs(*, gearsnap: Path, character: str, set_name: str, weights: Path, forever_data: Path, now: int,
                prices: Path | None = None, realm: str = "Normal-Horde", items_cache: Path | None = None,
                item_csv: Path | None = None, bags: list | None = None, gear_rows: list | None = None,
                owned_cache: Path | None = None, holy_weights: Path | None = None, holy_set: str = "Holy",
                req_cache: Path | None = None) -> dict:
    """Gear numbers for the target spec (weights, set_name), and with holy_weights the same for Holy under out["holy"]:
    each spec gets its own baseline (best owned item per slot for that spec's weights and saved set)."""
    ah = _ah()
    with tempfile.TemporaryDirectory(prefix="next-up-baseline-") as tmp_dir:
        args = dict(gearsnap=gearsnap, character=character, forever_data=forever_data, now=now, prices=prices, realm=realm,
                    items_cache=items_cache, item_csv=item_csv, bags=bags, gear_rows=gear_rows, owned_cache=owned_cache,
                    req_cache=req_cache)
        out = _gear_inputs(ah, set_name=set_name, weights=weights, tmp_dir=Path(tmp_dir), **args)
        if holy_weights:
            sub = Path(tmp_dir) / "holy"
            sub.mkdir()
            holy = _gear_inputs(ah, set_name=holy_set, weights=holy_weights, tmp_dir=sub, **args)
            holy["notes"] = [n for n in holy["notes"] if n not in out["notes"]]
            out["holy"] = holy
        if req_cache is not None:
            seen: dict = {}
            for sub in (out, out.get("holy") or {}):
                for d in sub.get("dungeons") or []:
                    for x in d.get("drops") or []:
                        seen[(d["name"], x["name"])] = seen.get((d["name"], x["name"]), True) and not x["req"]
            unknown = sum(1 for v in seen.values() if v)
            if unknown:
                out["notes"].append(req_cache_gap_note(unknown, len(seen), req_cache))
        return out


def _gear_inputs(ah, *, gearsnap, character, set_name, weights, forever_data, now, prices, realm, items_cache,
                 item_csv, bags, tmp_dir, gear_rows=None, owned_cache=None, req_cache=None) -> dict:
    base_notes: list[str] = []
    if bags is not None:
        bpath, _key, base_notes, items_cache = baseline_snapshot(
            ah, gearsnap=gearsnap, character=character, bags=bags, set_name=set_name, weights=weights,
            forever_data=forever_data, items_cache=items_cache, item_csv=item_csv, out_dir=tmp_dir,
            gear_rows=gear_rows, owned_cache=owned_cache)
        if bpath is not None:
            gearsnap = bpath
    base = ["--character", character, "--forever-data", str(forever_data), "--gearsnap", str(gearsnap), "--set", set_name,
            "--weights", str(weights), "--now", str(now), "--top", "5"]
    if items_cache:
        base += ["--items-cache", str(items_cache)]
    if item_csv:
        base += ["--item-csv", str(item_csv)]
    notes: list[str] = []
    err = io.StringIO()
    cap: dict = {}
    with contextlib.redirect_stderr(err):
        ah.run_sources(ah.parse_args(["--rank", "combined"] + base), cap)
    profile = cap["ctx"]["weights"][0]["profile"]
    dungeons = []
    # fix 7: "soon_rows" are the dungeons in ah-upgrades' window that its own rankable rule (min <= you + 3) leaves out;
    # the ranker applies the per-spec upper bound itself, so both lists are passed on. "drops" is every scored loot row
    # (not deduplicated like "items"), with its required level, so the ranker can count only drops you can equip soon.
    for r in cap["dungeons"]["rows"] + list(cap["dungeons"].get("soon_rows") or []):
        items = [{"name": it.get("name"), "slot": it.get("slot"), "gains": it.get("gains"), "drop_pct": it.get("drop_pct")}
                 for it in r.get("items") or []]
        drops = [{"name": x.get("name"), "drop_pct": x.get("drop_pct"),
                  "req": x.get("req") or _tooltip_req_level(req_cache, x.get("id")), "gains": x.get("gains")}
                 for x in r.get("drops") or []]
        dungeons.append({"name": r["name"], "level_min": r["level_min"], "level_max": r["level_max"],
                         "expected": r["expected"], "items": items, "drops": drops})
    qgains = [(q.get("best_reward") or {}).get("gains", {}).get(profile, 0.0) for q in cap["quests"]["rows"]]
    out = {"profile": profile, "dungeons": dungeons, "best_quest_gain": max(qgains, default=0.0), "ah": None,
           "ah_unknown_baseline": 0, "price_time": None, "notes": notes}
    if prices and items_cache and item_csv:
        a2 = ah.parse_args(["--rank", "slot", "--prices", str(prices), "--realm", realm] + base)
        try:
            with contextlib.redirect_stderr(err):
                res = ah.run(a2)
        except ah.UserError as e:
            notes.append(f"AH picks skipped: {e}")
        else:
            ranked = res["ranked"][profile]
            out["ah"] = [{"id": r.get("id"), "name": r["name"], "slot": r["slot"], "gain": r["gain"], "price_c": r["price"],
                          "gpg": r["gpg"], "replaces": r["replaces"], "baseline": r["baseline"]} for r in ranked["shown"]]
            out["ah_unknown_baseline"] = ranked["unknown_baseline_items"]
            out["price_time"] = res["snapshot"]
    notes.extend(n for n in base_notes if n not in notes)
    seen = set()
    for line in err.getvalue().splitlines():
        if line.strip() and line not in seen:
            seen.add(line)
            notes.append(line.strip())
    return out
