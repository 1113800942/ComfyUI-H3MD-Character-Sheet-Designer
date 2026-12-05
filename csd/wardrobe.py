"""The wardrobe and props libraries: built-in costume pictures shipped with the package, plus clothing / prop
pictures the user saved from the References list, for reuse.

Built-in outfits live in libraries/costume/ and are never copied into input/; the node loads them from the package.
Each user-saved item is a copy of the picture in input/h3md_csd_wardrobe/ (so LoadImage reads it like any input
picture) plus one line in library.json: {id, name, slot, note, file}. No GPU, no model; a plain file list.
"""
from __future__ import annotations

import json
import os
import shutil
import time

from . import spec as S
from .version import ROUTE

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COSTUME_LIB = os.path.join(_HERE, "libraries", "costume")
COSTUME_INDEX = os.path.join(COSTUME_LIB, "costumes.json")

FOLDERS = {"wardrobe": "h3md_csd_wardrobe", "props": "h3md_csd_props"}
FOLDER = FOLDERS["wardrobe"]


def _root(kind: str = "wardrobe") -> str:
    import folder_paths
    d = os.path.join(folder_paths.get_input_directory(), FOLDERS[kind])
    os.makedirs(d, exist_ok=True)
    return d


def _index(kind: str = "wardrobe") -> str:
    return os.path.join(_root(kind), "library.json")


def _safe_id(pid: str) -> str | None:
    pid = os.path.basename(str(pid or "")).removesuffix(".jpg").removesuffix(".png")
    if pid.startswith("builtin:"):
        pid = pid.split(":", 1)[1]
    if not pid or not all(ch.isalnum() or ch in "-_" for ch in pid):
        return None
    return pid


def _costume_data() -> dict:
    try:
        with open(COSTUME_INDEX, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def find_costume(cid: str) -> dict | None:
    from . import atlas as A
    if A.is_atlas(cid):   # a PoseAtlas outfit (user 2026-12-05 12:59)
        return A.find_costume(cid)
    want = _safe_id(cid)
    if not want:
        return None
    for c in _costume_data().get("categories") or []:
        for im in c.get("images") or []:
            if im.get("id") == want:
                names = im.get("names") or {}
                c_names = c.get("names") or {}
                name = names.get("en") or names.get("zh") or f"{c_names.get('en') or c.get('key')} {want.split('_')[-1]}"
                return {
                    "id": want,
                    "category": c.get("key") or "",
                    "season": c.get("season") or "",
                    "gender": c.get("gender") or "",
                    "names": names or c_names,
                    "name": name,
                    "slot": im.get("slot") or "outfit",
                    "note": (im.get("note") or "").strip(),
                    "zh_pieces": (im.get("zh_pieces") or "").strip(),   # pieces in plain words, posed cells
                    "full": im.get("full") or "",
                    "thumb": im.get("thumb") or "",
                }
    return None


def costume_full_path(cid: str) -> str | None:
    from . import atlas as A
    if A.is_atlas(cid):
        return A.costume_full_path(cid)
    rec = find_costume(cid)
    if not rec or not rec.get("full"):
        return None
    p = os.path.normpath(os.path.join(COSTUME_LIB, rec["full"]))
    if not p.startswith(os.path.normpath(COSTUME_LIB) + os.sep) or not os.path.isfile(p):
        return None
    return p


def costume_thumb_path(cid: str) -> str | None:
    from . import atlas as A
    if A.is_atlas(cid):
        return A.costume_thumb_path(cid)
    rec = find_costume(cid)
    if not rec or not rec.get("thumb"):
        return None
    p = os.path.normpath(os.path.join(COSTUME_LIB, rec["thumb"]))
    if not p.startswith(os.path.normpath(COSTUME_LIB) + os.sep) or not os.path.isfile(p):
        return None
    return p


def builtin_costumes() -> list[dict]:
    """Starter outfits shipped with the package (read-only in the Wardrobe tab)."""
    items = []
    for c in _costume_data().get("categories") or []:
        c_names = c.get("names") or {}
        for im in c.get("images") or []:
            rec = find_costume(im.get("id") or "")
            if not rec:
                continue
            name = rec["name"]
            items.append({
                "id": f"builtin:{rec['id']}",
                "name": name,
                "slot": rec["slot"],
                "note": rec["note"],
                "file": "",
                "library": "costume",
                "lib_id": rec["id"],
                "category": rec["category"],
                "category_names": c_names,   # the Wardrobe tab's category chips (user 2026-12-05 02:43)
                "season": rec["season"],
                "gender": rec["gender"],
                "names": rec["names"] or c_names,
                "thumb": f"{ROUTE}/costume_thumb/{rec['id']}.jpg",
                "builtin": True,
            })
    from . import atlas as A   # PoseAtlas outfits, when installed (user 2026-12-05 12:59): whole outfits
    for cid in A.costume_ids():
        rec = A.find_costume(cid)
        items.append({"id": f"builtin:{cid}", "name": rec["name"], "slot": "outfit", "note": "", "file": "",
                      "library": "costume", "lib_id": cid, "category": rec["category"],
                      "category_names": rec["category_names"], "season": "", "gender": "", "names": rec["names"],
                      "thumb": f"{ROUTE}/costume_thumb/{cid}.jpg", "builtin": True, "atlas": True})
    return items


def _user_items(kind: str = "wardrobe") -> list[dict]:
    try:
        with open(_index(kind), encoding="utf-8") as f:
            items = json.load(f)
        root = _root(kind)
        out = []
        for i in items:
            if not isinstance(i, dict):
                continue
            if not os.path.isfile(os.path.join(root, os.path.basename(i.get("file", "")))):
                continue
            out.append({**i, "builtin": False})
        return out
    except (OSError, json.JSONDecodeError):
        return []


def list_items(kind: str = "wardrobe") -> list[dict]:
    items = builtin_costumes() if kind == "wardrobe" else []
    items.extend(_user_items(kind))
    return items


def _write(items: list[dict], kind: str = "wardrobe") -> None:
    # only persist user-saved items
    keep = [{k: v for k, v in i.items() if k != "builtin"} for i in items if not i.get("builtin")]
    tmp = _index(kind) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _index(kind))


def add_item(file: str, name: str, slot: str, note: str, kind: str = "wardrobe") -> dict:
    """Copy an input picture (as the panel stored it, e.g. "h3md_csd/dress.png") into the library."""
    import folder_paths
    src = os.path.normpath(os.path.join(folder_paths.get_input_directory(), file))
    if not src.startswith(os.path.normpath(folder_paths.get_input_directory()) + os.sep) or not os.path.isfile(src):
        raise ValueError(f"picture not found: {file}")
    slot = S.norm_slot(slot) if kind == "wardrobe" else "prop"
    name = (name or "").strip()[:60] or os.path.splitext(os.path.basename(src))[0]
    iid = time.strftime("%Y%m%d%H%M%S") + f"{int(time.time() * 1000) % 1000:03d}"
    ext = os.path.splitext(src)[1].lower() or ".png"
    dst = f"{iid}{ext}"
    shutil.copy2(src, os.path.join(_root(kind), dst))
    item = {"id": iid, "name": name, "slot": slot, "note": (note or "").strip()[:300], "file": f"{FOLDERS[kind]}/{dst}"}
    _write(_user_items(kind) + [item], kind)
    return item


def remove_item(iid: str, kind: str = "wardrobe") -> None:
    if str(iid).startswith("builtin:"):
        raise ValueError("built-in outfits cannot be deleted")
    items = _user_items(kind)
    keep = [i for i in items if i.get("id") != iid]
    for i in items:
        if i.get("id") == iid:
            try:
                os.remove(os.path.join(_root(kind), os.path.basename(i["file"])))
            except OSError:
                pass
    _write(keep, kind)
