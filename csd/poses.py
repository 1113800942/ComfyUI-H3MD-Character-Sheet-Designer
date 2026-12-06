"""Bundled pose library for the sheet: our own Qwen-generated dress-form references,
shipped in libraries/pose/. A published build does not need PoseAtlas or any other pose pack.

The picked pose goes in the way the user's Qwen editor workflow does it: the picture is loaded
as one more numbered reference, and the prompt says "in the pose of the figure in <imageN>".
Each pose is a single picture (not a multi-angle set); whole-body views of that pose reuse it,
and the cell's view is stated in the prompt (including "seen from behind" on a back view).
"""
from __future__ import annotations

import json
import os
from typing import Any

from .version import ROUTE

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(_HERE, "libraries", "pose")
INDEX = os.path.join(LIB, "poses.json")

# Upright standing categories. The others get "not standing upright" in the prompt: without it a
# side view of a kneeling pose came back standing (test 2026-12-03 01:30).
STANDING_CATS = frozenset({"standing", "leaning-forward"})


def _data() -> dict:
    try:
        with open(INDEX, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _safe_id(pid: str) -> str | None:
    pid = os.path.basename(str(pid or "")).removesuffix(".jpg").removesuffix(".png")
    if not pid or not all(ch.isalnum() or ch in "-_" for ch in pid):
        return None
    return pid


def find(pid: str) -> dict | None:
    """The catalog item for this pose id, or None."""
    from . import atlas as A
    if A.is_atlas(pid):   # a PoseAtlas pose (user 2026-12-05 12:59)
        return A.find_pose(pid)
    want = _safe_id(pid)
    if not want:
        return None
    for c in _data().get("categories") or []:
        for im in c.get("images") or []:
            if im.get("id") == want:
                names = im.get("names") or {}
                c_names = c.get("names") or {}
                if not names:
                    tail = want.split("_")[-1]
                    names = {
                        "en": f"{c_names.get('en') or c.get('key')} {tail}",
                        "zh": f"{c_names.get('zh') or c.get('key')} {tail}",
                    }
                return {
                    "id": want,
                    "category": c.get("key") or "",
                    "names": names,
                    "role": im.get("role") or "variant",
                    "full": im.get("full") or "",
                    "thumb": im.get("thumb") or "",
                    "words": (im.get("words") or "").strip(),
                    "zh": (im.get("zh") or "").strip(),
                    "zh_after": (im.get("zh_after") or "").strip(),   # closing words of the sentence (user's way)
                    "status": c.get("status") or "ready",
                }
    for c in _data().get("categories") or []:   # an old "<category>_preview" id: the picture now has a number
        for im in c.get("images") or []:          # (user 2026-12-05 21:44)
            if im.get("old_id") == want and im.get("id"):
                return find(im["id"])
    return None


def catalog() -> dict[str, Any]:
    """For the panel's Poses page: every bundled pose with its thumbnail route."""
    data = _data()
    items, cats = [], []
    for c in data.get("categories") or []:
        key = c.get("key") or ""
        cats.append({"key": key, "names": c.get("names") or {}, "status": c.get("status") or "ready"})
        for im in c.get("images") or []:
            rec = find(im.get("id") or "")
            if not rec:
                continue
            items.append({
                "id": rec["id"],
                "category": rec["category"],
                "names": rec["names"],
                "role": rec["role"],
                "thumb": f"{ROUTE}/pose_thumb/{rec['id']}.jpg",
            })
    from . import atlas as A   # PoseAtlas, when installed on this computer (user 2026-12-05 12:59)
    a_cats, a_items = A.pose_catalog()
    cats += a_cats
    items += [dict(it, thumb=f"{ROUTE}/pose_thumb/{it['id']}.jpg") for it in a_items]
    return {"installed": bool(items), "bundled": True, "items": items, "categories": cats}


# Used in the prompt next to "in the pose of the figure in <imageN>". A bare catalog
# name like "Lying 12" is ignored and the cell comes out standing; say the action.
CATEGORY_WORDS = {
    "standing": "standing upright in this exact stance",
    "sitting": "sitting down, not standing",
    "side-sit": "sitting sideways, not standing",
    "squatting": "squatting, knees bent, not standing upright",
    "kneeling": "kneeling, not standing upright",
    "kneeling-all-fours": "on all fours, not standing upright",
    "leaning-forward": "leaning forward in this exact stance",
    "leaning-back": "leaning back, not standing upright on both feet",
    "lying": "lying down, the body horizontal, not standing or sitting",
    "twisting": "in this twisting pose, matching the figure's limb positions, not a plain upright stance",
    "special": "in this exact distinctive pose, matching the figure's limb positions, not a plain standing pose",
    "cute": "in this exact pose, matching the figure's limb positions, not a plain standing pose",
}


def pose_words(pid: str) -> str:
    """The pose in words, for the prompt: the pose's own description from poses.json ("standing facing the camera
    with both hands on the hips, elbows pointing out ..."), else the category's general wording. With the general
    wording alone the pose picture was not followed (tests 2026-12-04)."""
    p = find(pid) or {}
    if p.get("words"):
        return p["words"]
    return CATEGORY_WORDS.get(p.get("category") or "") or "in this exact pose, matching the figure's limb positions"


def pose_sentence(pid: str) -> str:
    """The pose in the plain Chinese words of the body-swap sentence (poses.json "zh", written looking at the
    picture). A pose without one yet falls back to the general wording plus its English words (not tested)."""
    p = find(pid) or {}
    if p.get("zh"):
        return p["zh"]
    return "摆出同样的姿势 (" + pose_words(pid) + ")"


def pose_after(pid: str) -> str:
    """The pose's closing words after 真实肌肤 in the user's sentence (poses.json "zh_after", e.g. 衣物的背后朝上)."""
    return (find(pid) or {}).get("zh_after", "")


def is_standing(pid: str) -> bool:
    p = find(pid) or {}
    if p.get("words"):   # several categories mix standing and other poses (twisting, special, cute, leaning-back)
        return p["words"].startswith("standing")
    return p.get("category") in STANDING_CATS


def full_path(pid: str) -> str | None:
    from . import atlas as A
    if A.is_atlas(pid):
        return A.pose_full_path(pid)
    rec = find(pid)
    if not rec or not rec.get("full"):
        return None
    p = os.path.normpath(os.path.join(LIB, rec["full"]))
    if not p.startswith(os.path.normpath(LIB) + os.sep) or not os.path.isfile(p):
        return None
    return p


def thumb_path(pid: str) -> str | None:
    from . import atlas as A
    if A.is_atlas(pid):
        return A.pose_thumb_path(pid)
    rec = find(pid)
    if not rec or not rec.get("thumb"):
        return None
    p = os.path.normpath(os.path.join(LIB, rec["thumb"]))
    if not p.startswith(os.path.normpath(LIB) + os.sep) or not os.path.isfile(p):
        return None
    return p
