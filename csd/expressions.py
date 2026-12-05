"""Expressions on a sheet cell: the H3MD Expression recipes (LivePortrait sliders), applied to the cut-out cell
before its HD redraw; the recipe's English muscle line and the user's own words go into the HD prompt.

Engine: ./expr/face_engine, a copy of H3MD Expression's own face engine (the user's AGPL package; LivePortrait
network code and YuNet detector are MIT, see ./expr/THIRD_PARTY_NOTICES.md). Weights are downloaded on first use
to models/liveportrait (shared with H3MD Expression, so they are usually there already).

Recipes a cell can carry ({"expr": key, "strength": k, "tune": {...}, "extra": words}):
  "<id>/<A|B>"   a built-in style from ./expr/presets/expressions.json
  "my/<name>"    the H3MD Expression user library (models/h3md_expressions/<name>.json), kinds photo and clip
  "csd/<name>"   an expression saved from this panel (models/h3md_expressions/csd_styles/<name>.json; kept in its
                 own folder so H3MD Expression never meets a format it does not read)
"""
from __future__ import annotations

import json
import os
import re

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PRESETS = os.path.join(HERE, "expr", "presets", "expressions.json")
THUMBS = os.path.join(HERE, "expr", "presets", "thumbs")
SLIDERS = ("pitch", "yaw", "roll", "blink", "eyebrow", "wink", "pupil_x", "pupil_y", "aaa", "eee", "woo", "smile")
HEAD = ("pitch", "yaw", "roll")
# The fine-tuning controls of H3MD Expression Studio (h3md_expression_studio.py TUNE_GROUPS), all of them
# (user 2026-12-05 05:09: pucker and the others were missing): (key, en, zh, min, max, step), grouped by face part.
TUNE_GROUPS = [
    ("Brows", "眉毛", [("brow_raise", "Raise", "抬眉", 0, 15, 0.5), ("brow_knit", "Knit / frown", "皱眉", 0, 15, 0.5)]),
    ("Eyes", "眼睛", [("eyes_narrow", "Narrow (- wide)", "眯眼（负=睁大）", -5, 20, 0.5),
                     ("look_x", "Look left/right", "眼看左右", -15, 15, 0.5),
                     ("look_y", "Look up/down", "眼看上下", -15, 15, 0.5)]),
    ("Cheeks", "脸颊", [("cheek_raise", "Raise cheeks", "提脸颊", 0, 3, 0.05)]),
    ("Mouth", "嘴巴", [("mouth_corners", "Corners up/down", "嘴角上扬/下撇", -1.5, 1.5, 0.05),
                      ("mouth_corner_screen_left", "Corner, screen-left only", "只动左边嘴角", -1.5, 1.5, 0.05),
                      ("mouth_corner_screen_right", "Corner, screen-right only", "只动右边嘴角", -1.5, 1.5, 0.05),
                      ("lips_press", "Press lips", "抿嘴", 0, 2, 0.05), ("lips_stretch", "Stretch lips", "咧嘴", 0, 15, 0.5),
                      ("pucker", "Pucker", "嘟嘴", 0, 15, 0.5), ("mouth_open", "Open", "张嘴", -20, 80, 1),
                      ("smile", "Full smile (whole face)", "整脸笑", -1, 1.3, 0.05)]),
    ("Head", "头部", [("head_pitch", "Nod", "点头", -15, 15, 0.5), ("head_yaw", "Turn", "转头", -15, 15, 0.5),
                     ("head_roll", "Tilt", "歪头", -15, 15, 0.5)]),
]
TUNE_KEYS = tuple(k for _, _, items in TUNE_GROUPS for k, *_ in items)
LEGACY_TUNE = ("eyebrow", "eyes")   # the four sliders before (eyebrow, eyes, smile, mouth_open): still read


def presets() -> list[dict]:
    with open(PRESETS, encoding="utf-8") as f:
        return json.load(f)["expressions"]


def library_dir() -> str:
    try:
        import folder_paths
        try:
            base = os.path.dirname(os.path.normpath(folder_paths.get_folder_paths("refmods")[0]))
        except Exception:
            base = folder_paths.models_dir
    except Exception:
        base = HERE
    return os.path.join(base, "h3md_expressions")


def csd_dir() -> str:
    d = os.path.join(library_dir(), "csd_styles")
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_\-]+", "_", (name or "").strip()).strip("_")[:60]
    if not n:
        raise ValueError("give the expression a name (letters, digits, _ or -)")
    return n


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def catalog() -> list[dict]:
    """Everything the panel can offer: built-in styles, the user's photo / clip recipes, our own saved ones."""
    out = []
    for e in presets():
        for st in e["styles"]:
            letter = st["name"].split()[0]
            thumb = f"{e['id']}_{letter}.jpg"
            zh = st["name"].split(" ", 1)[1] if " " in st["name"] else e["zh"]
            many = len(e["styles"]) > 1
            out.append({"key": f"{e['id']}/{letter}", "group": "builtin", "cat": e["id"],
                        "title": e["en"] + (f" {letter}" if many else ""), "title_zh": zh,
                        "style": letter, "en": st.get("en", ""),
                        "thumb": thumb if os.path.isfile(os.path.join(THUMBS, thumb)) else None})
    lib = library_dir()
    try:
        names = sorted(f[:-5] for f in os.listdir(lib) if f.endswith(".json") and not f.startswith("_"))
    except OSError:
        names = []
    for n in names:
        r = _read(os.path.join(lib, n + ".json"))
        if r and r.get("kind") in ("photo", "clip"):
            out.append({"key": f"my/{n}", "group": "mine", "title": r.get("label") or n, "title_zh": r.get("label") or n,
                        "en": r.get("en", ""), "thumb": None})
    try:
        own = sorted(f[:-5] for f in os.listdir(csd_dir()) if f.endswith(".json"))
    except OSError:
        own = []
    for n in own:
        r = _read(os.path.join(csd_dir(), n + ".json"))
        if r:
            out.append({"key": f"csd/{n}", "group": "saved", "title": r.get("label") or n,
                        "title_zh": r.get("label") or n, "en": r.get("en", ""), "thumb": None})
    return out


# ----------------------------------------------------------------------------- recipe -> slider values
def _zero() -> dict:
    d = {s: 0.0 for s in SLIDERS}
    d["kp"] = []
    return d


def _scaled(p: dict, k: float) -> dict:
    out = {s: float(p.get(s, 0.0)) * k for s in SLIDERS}
    out["kp"] = [[int(a), int(b), float(v) * k] for a, b, v in p.get("kp", [])]
    return out


def _add(a: dict, b: dict) -> dict:
    out = {s: a.get(s, 0.0) + b.get(s, 0.0) for s in SLIDERS}
    out["kp"] = list(a.get("kp", [])) + list(b.get("kp", []))
    return out


def _corner(v):
    return [[20, 1, -0.01 * v], [14, 1, -0.02 * v], [17, 1, 0.0065 * v], [17, 2, 0.003 * v]]


def _cheek(v):
    return [[13, 1, -0.00275 * v], [16, 1, -0.00275 * v], [3, 1, -0.0035 * v], [7, 1, -0.0035 * v]]


def _press(v):
    return [[19, 1, -0.006 * v], [20, 2, -0.012 * v]]


def _tune_pair(tune: dict | None) -> tuple[dict, dict]:
    """tune -> (screen-left, screen-right) sliders + keypoints, as H3MD Expression Studio's tune_pair."""
    t = {k: float((tune or {}).get(k, 0.0) or 0.0) for k in TUNE_KEYS + LEGACY_TUNE}
    base = _zero()
    base.update(eyebrow=t["brow_raise"] - t["brow_knit"] + t["eyebrow"], blink=-(t["eyes_narrow"] + t["eyes"]),
                smile=t["smile"], aaa=t["mouth_open"], eee=t["lips_stretch"], woo=t["pucker"], pupil_x=t["look_x"],
                pupil_y=t["look_y"], pitch=t["head_pitch"], yaw=t["head_yaw"], roll=t["head_roll"])
    shared = _cheek(t["cheek_raise"]) + _press(t["lips_press"])
    left = dict(base, kp=shared + _corner(t["mouth_corners"] + t["mouth_corner_screen_left"]))
    right = dict(base, kp=shared + _corner(t["mouth_corners"] + t["mouth_corner_screen_right"]))
    return left, right


def _tune(t: dict | None) -> dict:
    return _tune_pair(t)[0]


def _style(key: str) -> dict | None:
    eid, letter = key.split("/", 1)
    for e in presets():
        if e["id"] == eid:
            for st in e["styles"]:
                if st["name"].split()[0] == letter:
                    return st
    return None


def resolve(cell: dict) -> dict:
    """-> {"kind": "sides", "left", "right", "en"} or {"kind": "captured", "exp"/"rel", "rot", "k", "tune", "en"}."""
    key = str(cell.get("expr") or "")
    k = max(0.0, min(2.0, float(cell.get("strength", 1.0))))
    tl, tr = _tune_pair(cell.get("tune"))
    tune = tl
    if key.startswith("my/"):
        r = _read(os.path.join(library_dir(), safe_name(key[3:]) + ".json")) or {}
        if r.get("kind") == "photo":
            return {"kind": "captured", "exp": r["exp"], "rel": None, "rot": (0, 0, 0), "k": k, "tune": tune,
                    "en": r.get("en", "")}
        if r.get("kind") == "clip":   # the frame with the strongest expression
            f = max(r["frames"], key=lambda fr: float(np.abs(np.array(fr["exp"])).sum()))
            return {"kind": "captured", "exp": None, "rel": f["exp"], "rot": f.get("rot", (0, 0, 0)), "k": k,
                    "tune": tune, "en": r.get("en", "")}
        raise ValueError(f"expression {key} is not a photo or clip recipe")
    if key.startswith("csd/"):
        r = _read(os.path.join(csd_dir(), safe_name(key[4:]) + ".json"))
        if not r:
            raise ValueError(f"expression {key} not found")
        st = r
    else:
        st = _style(key)
        if not st:
            raise ValueError(f"unknown expression {key}")
    both = st.get("both", {})
    left = _add(_add(_scaled(both, k), _scaled(st.get("left", {}), k)), tl)
    right = _add(_add(_scaled(both, k), _scaled(st.get("right", {}), k)), tr)
    return {"kind": "sides", "left": left, "right": right, "en": st.get("en", "")}


def prompt_words(cell: dict) -> str:
    """The words the HD redraw gets for this cell: the recipe's muscle line, then the user's own words."""
    parts = []
    if cell.get("expr"):
        try:
            en = resolve(cell)["en"]
        except (ValueError, KeyError, OSError):
            en = ""
        if en:
            parts.append(f"the face shows {en.rstrip('.')}")
    if str(cell.get("extra", "")).strip():
        parts.append(str(cell["extra"]).strip().rstrip("."))
    return ("; ".join(parts) + ".") if parts else ""


def save_csd(name: str, label: str, cell: dict) -> dict:
    """Bake a cell's expression (recipe x strength + tune) and its words into a new style of our own."""
    r = resolve(cell)
    if r["kind"] != "sides":
        raise ValueError("photo / clip expressions are saved in H3MD Expression; pick a built-in or saved style")
    n = safe_name(name)
    en = r["en"]
    if str(cell.get("extra", "")).strip():
        en = (en.rstrip(".") + "; " if en else "") + str(cell["extra"]).strip()
    rec = {"format": "h3md-csd-expression", "version": 1, "name": n, "label": (label or name).strip()[:60],
           "en": en, "both": {}, "left": r["left"], "right": r["right"]}
    with open(os.path.join(csd_dir(), n + ".json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)
    return {"key": f"csd/{n}", "title": rec["label"]}


# ----------------------------------------------------------------------------- rendering
def _same(a: dict, b: dict) -> bool:
    return all(abs(a[s] - b[s]) < 1e-6 for s in SLIDERS) and a.get("kp", []) == b.get("kp", [])


def apply(rgb_uint8: np.ndarray, cell: dict, crop_factor: float = 1.7, with_box: bool = False):
    """The cell picture with the expression on its face (H x W x 3 uint8 in and out). Raises if no face is found.
    with_box: also return the face area (x0, y0, x1, y1) the engine changed, for a zoomed preview."""
    import torch
    from .expr.face_engine import engine as FE
    eng = FE.ENGINE
    psi = eng.prepare(rgb_uint8, crop_factor)
    pipe = eng.nets()
    r = resolve(cell)
    s = psi.x_s_info

    def motion(p):
        e = torch.zeros_like(s["exp"])
        rr = FE.expression_offsets(e, p["blink"], p["eyebrow"], p["wink"], p["pupil_x"], p["pupil_y"], p["aaa"],
                                   p["eee"], p["woo"], p["smile"], p["pitch"], -p["yaw"], p["roll"])
        for kk, a, v in p.get("kp", []):
            e[0, kk, a] += v
        return e, rr

    def decode(e, rr):
        s_exp = s["exp"].clone() + s["kp"]
        R = FE.rotation_matrix(s["pitch"] + rr[0], s["yaw"] + rr[1], s["roll"] + rr[2])
        x = s["scale"] * ((s_exp + e) @ R) + s["t"]
        x = pipe.stitching(psi.x_s_user, x)
        out = pipe.warp_decode(psi.f_s_user, psi.x_s_user, x)
        return pipe.parse_output(out["out"])[0]

    if r["kind"] == "sides":
        head = {h: r["left"][h] for h in HEAD}
        left, right = dict(r["left"], **head), dict(r["right"], **head)
        el, rot = motion(left)
        if _same(left, right):
            crop = decode(el, rot)
        else:
            er, _ = motion(right)
            cl, cr = decode(el, rot).astype(np.float32), decode(er, rot).astype(np.float32)
            w = cl.shape[1]
            x = np.arange(w, dtype=np.float32)
            m = np.clip((x - (w * 0.5 - w * 0.06)) / (w * 0.12), 0, 1)[None, :, None]
            crop = np.clip(cl * (1 - m) + cr * m, 0, 255).astype(np.uint8)
    else:
        e, rr = motion(r["tune"])
        if r["exp"] is not None:
            d = torch.tensor(r["exp"], dtype=e.dtype, device=e.device).view_as(e) - s["exp"]
            d[0, 5, 0:2] = 0
            e = e + d * r["k"]
        if r["rel"] is not None:
            e = e + torch.tensor(r["rel"], dtype=e.dtype, device=e.device).view_as(e) * r["k"]
        rr = rr + torch.tensor([float(v) * r["k"] for v in r["rot"]], dtype=rr.dtype)
        crop = decode(e, rr)
    import cv2
    h, w = psi.src_rgb.shape[:2]
    full = cv2.warpAffine(crop, psi.crop_trans_m, (w, h), cv2.INTER_LINEAR)
    out = psi.mask_ori * full + (1 - psi.mask_ori) * psi.src_rgb
    out = np.clip(out, 0, 255).astype(np.uint8)
    if not with_box:
        return out
    m = np.asarray(psi.mask_ori)
    m = m[..., 0] if m.ndim == 3 else m
    ys, xs = np.nonzero(m > 0.05)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else (0, 0, w, h)
    return out, box
