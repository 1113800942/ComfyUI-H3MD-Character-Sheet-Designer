"""PoseAtlas (ComfyUI-PoseAtlas, MIT; its pictures belong to their authors) as one more group on the Poses page and
the Wardrobe page, only when it is installed on this computer (user 2026-12-05 12:54-12:59). Nothing of it is copied
into this package: the pictures are read from its own folder when a sheet runs.

Poses: the two whole-body solo series (Sexy, Standard), angles front / diagonal / side only (no duo, no upper body,
no high / low - user 12:58). Costumes: every outfit, added as a whole outfit (they are complete looks on an invisible
mannequin - user 12:58). Ids: "pa_" + the picture's file name stem (e.g. pa_full_sexy_P001_front, pa_SPR-0001)."""
from __future__ import annotations

import json
import os
from typing import Any

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # this package
POSE_SERIES = ("full_sexy", "full_std")
POSE_ANGLES = ("front", "diagonal", "side")
PREFIX = "pa_"
_cache: dict[str, Any] = {}


def atlas_dir() -> str | None:
    """web/atlas of an installed ComfyUI-PoseAtlas next to this package (any folder name with PoseAtlas in it)."""
    if "dir" in _cache:
        return _cache["dir"]
    found = None
    parent = os.path.dirname(_HERE)
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        names = []
    for n in names:
        if "poseatlas" in n.lower().replace("-", "").replace("_", ""):
            d = os.path.join(parent, n, "web", "atlas")
            if os.path.isfile(os.path.join(d, "index.json")):
                found = d
                break
    _cache["dir"] = found
    return found


def _index() -> dict:
    if "index" in _cache:
        return _cache["index"]
    d = atlas_dir()
    data: dict = {}
    if d:
        try:
            with open(os.path.join(d, "index.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            data = {}
    _cache["index"] = data
    return data


def _stem(rel: str) -> str:
    return os.path.splitext(os.path.basename(str(rel or "")))[0]


def _entries(collection: str) -> list[dict]:
    key = f"entries_{collection}"
    if key not in _cache:
        out = []
        for e in _index().get("entries") or []:
            if e.get("collection", "pose") != collection:
                continue
            if collection == "pose" and (e.get("series") not in POSE_SERIES or e.get("angle") not in POSE_ANGLES):
                continue
            out.append(e)
        _cache[key] = out
    return _cache[key]


def _by_id(collection: str) -> dict[str, dict]:
    key = f"by_{collection}"
    if key not in _cache:
        _cache[key] = {PREFIX + _stem(e.get("file")): e for e in _entries(collection)}
    return _cache[key]


def _inside(rel: str) -> str | None:
    d = atlas_dir()
    if not d or not rel:
        return None
    p = os.path.normpath(os.path.join(d, str(rel).replace("/", os.sep)))
    if not p.startswith(os.path.normpath(d) + os.sep) or not os.path.isfile(p):
        return None
    return p


def is_atlas(pid: str) -> bool:
    return str(pid or "").startswith(PREFIX)


# ----------------------------------------------------------------------------- poses
def _series_names(series: str) -> dict:
    for s in _index().get("series") or []:
        if s.get("key") == series:
            return s.get("short_tri") or {}
    return {}


def find_pose(pid: str) -> dict | None:
    e = _by_id("pose").get(str(pid or ""))
    if not e:
        return None
    ang = e.get("angle_name") or e.get("angle") or ""
    return {"id": pid, "category": f"pa_{e.get('series')}_{(e.get('category_tri') or {}).get('en') or e.get('category')}",
            "names": {"zh": f"{e.get('no')} {e.get('zh') or ''}・{ang}", "en": f"{e.get('no')} {e.get('en') or ''} ({e.get('angle')})"},
            "role": "variant", "full": e.get("file"), "thumb": e.get("thumb"),
            "words": (e.get("en") or "").strip(), "zh": (e.get("zh") or "").strip(), "zh_after": "", "status": "ready"}


def pose_catalog() -> tuple[list[dict], list[dict]]:
    """(categories, items) for the Poses page: one chip per series x category, e.g. "PoseAtlas 性感・站姿"."""
    cats, items, seen = [], [], set()
    for e in _entries("pose"):
        pid = PREFIX + _stem(e.get("file"))
        rec = find_pose(pid)
        if not rec:
            continue
        if rec["category"] not in seen:
            seen.add(rec["category"])
            sn, ct = _series_names(e.get("series")), e.get("category_tri") or {}
            cats.append({"key": rec["category"], "status": "ready", "atlas": True,
                         "names": {"zh": f"PoseAtlas {sn.get('zh', '')}・{ct.get('zh') or e.get('category')}",
                                   "en": f"PoseAtlas {sn.get('en', '')} · {ct.get('en') or e.get('category')}"}})
        items.append({"id": pid, "category": rec["category"], "names": rec["names"], "role": "variant"})
    return cats, items


def pose_full_path(pid: str) -> str | None:
    rec = find_pose(pid)
    return _inside(rec["full"]) if rec else None


def pose_thumb_path(pid: str) -> str | None:
    rec = find_pose(pid)
    return _inside(rec["thumb"]) if rec else None


# ----------------------------------------------------------------------------- costumes
def find_costume(cid: str) -> dict | None:
    e = _by_id("costume").get(str(cid or ""))
    if not e:
        return None
    ct = e.get("category_tri") or {}
    names = {"zh": f"{e.get('id')} {e.get('zh') or ''}", "en": f"{e.get('id')} {e.get('en') or ''}"}
    return {"id": cid, "category": f"pa_{e.get('category_key') or e.get('category')}", "season": "", "gender": "",
            "names": names, "name": names["en"], "slot": "outfit", "note": "", "zh_pieces": "",
            "full": e.get("file"), "thumb": e.get("thumb"),
            "category_names": {"zh": f"PoseAtlas {ct.get('zh') or e.get('category')}",
                               "en": f"PoseAtlas {ct.get('en') or e.get('category')}"}}


def costume_ids() -> list[str]:
    return list(_by_id("costume"))


def costume_full_path(cid: str) -> str | None:
    rec = find_costume(cid)
    return _inside(rec["full"]) if rec else None


def costume_thumb_path(cid: str) -> str | None:
    rec = find_costume(cid)
    return _inside(rec["thumb"]) if rec else None
