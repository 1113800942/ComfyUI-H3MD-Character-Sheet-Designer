"""Small helper nodes the main node expands into: cut one cell out of the stage-A grid, and assemble the sheet.
They are ordinary ComfyUI nodes (so the expansion can wire them), listed under .../Character Sheet/internal."""
from __future__ import annotations

import json
import os
import time

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from . import spec as S
from .version import TAG

INTERNAL = "MiniMax H3/H3MD/Character Sheet/internal"
MAX_CELLS = 6
MAX_PASSES = 6


def _to_pil(img: torch.Tensor) -> Image.Image:
    a = (img[0].clamp(0, 1).cpu().numpy() * 255).round().astype(np.uint8)
    return Image.fromarray(a[..., :3])


def _to_tensor(pils: list[Image.Image]) -> torch.Tensor:
    return torch.from_numpy(np.stack([np.asarray(p.convert("RGB"), dtype=np.float32) / 255.0 for p in pils]))


def _cover(p: Image.Image, w: int, h: int) -> Image.Image:
    """Scale to cover w x h, centre-crop the overflow (keeps proportions; the HD cell is already near that shape)."""
    s = max(w / p.width, h / p.height)
    q = p.resize((max(w, round(p.width * s)), max(h, round(p.height * s))), Image.LANCZOS)
    x, y = (q.width - w) // 2, (q.height - h) // 2
    return q.crop((x, y, x + w, y + h))


def _contain(p: Image.Image, w: int, h: int, bg) -> Image.Image:
    """Scale the whole picture into w x h keeping its proportions (never squashed, nothing cut off), centred on
    the backdrop colour (user 2026-12-04 22:21: a full-body picture in a square cell keeps its shape)."""
    s = min(w / p.width, h / p.height)
    q = p.resize((max(1, round(p.width * s)), max(1, round(p.height * s))), Image.LANCZOS)
    b = Image.new("RGB", (w, h), bg)
    b.paste(q.convert("RGB"), ((w - q.width) // 2, (h - q.height) // 2))
    return b


def _font(size: int):
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


# ----------------------------------------------------------------------------- colour (written for this package;
# the controls follow the LayerStyle colour nodes in the user's Qwen workflow: temperature, brightness, contrast,
# saturation, gamma)
COLOUR_NEUTRAL = {"temperature": 0.0, "brightness": 1.0, "contrast": 1.0, "saturation": 1.0, "gamma": 1.0}


def colour_is_neutral(c: dict | None) -> bool:
    c = c or {}
    return all(abs(float(c.get(k, v)) - v) < 1e-6 for k, v in COLOUR_NEUTRAL.items())


def grade(p: Image.Image, c: dict | None) -> Image.Image:
    """Colour-grade one picture the way the user's workflows do it: Gamma -> ColorTemperature ->
    Brightness & Contrast (brightness, contrast, saturation), with the same arithmetic as those LayerStyle nodes
    (MIT; re-written here, not imported): temperature is LayerStyle's number, so +15 is their default (cooler)."""
    if colour_is_neutral(c):
        return p
    from PIL import ImageEnhance
    c = {**COLOUR_NEUTRAL, **(c or {})}
    a = np.asarray(p.convert("RGB"), dtype=np.uint8)
    g = float(c["gamma"])
    if abs(g - 1) > 1e-6:
        lut = np.round(np.power(np.arange(256) / 255.0, g) * 255.0).astype(np.uint8)
        a = lut[a]
    t = float(c["temperature"]) / -100.0
    if abs(t) > 1e-9:
        f = a.astype(np.float32)
        if t > 0:
            f[:, :, 0] *= 1 + t
            f[:, :, 1] *= 1 + t * 0.4
        else:
            f[:, :, 0] *= 1 + t * 0.2
            f[:, :, 2] *= 1 - t
        a = np.clip(f, 0, 255).astype(np.uint8)
    q = Image.fromarray(a)
    if c["brightness"] != 1:
        q = ImageEnhance.Brightness(q).enhance(float(c["brightness"]))
    if c["contrast"] != 1:
        q = ImageEnhance.Contrast(q).enhance(float(c["contrast"]))
    if c["saturation"] != 1:
        q = ImageEnhance.Color(q).enhance(float(c["saturation"]))
    return q


class CSDExpression:
    """Put an expression recipe on the face in one cell (before its HD redraw). No face found: the cell is
    returned unchanged and the reason printed (a profile or back view has no face to change)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "recipe": ("STRING", {"default": "{}"})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, image, recipe):
        from . import expressions as X
        cell = json.loads(recipe or "{}")
        p = _to_pil(image)
        try:
            out = X.apply(np.asarray(p), cell)
        except Exception as e:   # noqa: BLE001 - a missing face must not stop the sheet
            print(f"{TAG} expression {cell.get('expr')} not applied: {e}")
            return (image,)
        return (_to_tensor([Image.fromarray(out)]),)


class CSDCellCrop:
    """Cut cell `index` of `layout` out of the grid picture, cutting `inset` of each side away so the gutter lines
    the model drew between panels do not survive (the user's workflow did the same with a 1.05 scale + centre crop)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "layout": ("STRING", {"default": "head22"}),
                             "index": ("INT", {"default": 0, "min": 0, "max": 15}),
                             "inset": ("FLOAT", {"default": 0.025, "min": 0.0, "max": 0.2, "step": 0.005})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, image, layout, index, inset):
        L = S.get_layout(layout)
        p = _to_pil(image)
        x, y, w, h = S.layout_rects(L, p.width, p.height)[index]
        dx, dy = round(w * inset), round(h * inset)
        return (_to_tensor([p.crop((x + dx, y + dy, x + w - dx, y + h - dy))]),)


class CSDAssemble:
    """Lay the HD cells onto the final sheet: the backdrop colour in the gutters, the character name on top and a
    small caption under each view when labels are on. Also returns the cells as one batch (letterboxed to the
    largest cell, since an IMAGE batch is one tensor)."""

    @classmethod
    def INPUT_TYPES(cls):
        opt = {f"cell_{i}": ("IMAGE",) for i in range(1, MAX_CELLS + 1)}
        opt.update({f"crop_{i}": ("IMAGE",) for i in range(1, MAX_CELLS + 1)})    # stage-B crops, kept for Redo HD
        opt.update({f"grid_{i}": ("IMAGE",) for i in range(1, MAX_PASSES + 1)})   # stage-A pictures, kept to inspect
        opt.update({f"full_{i}": ("IMAGE",) for i in range(1, MAX_CELLS + 1)})   # whole body before the crop (user 10:10)
        opt["base"] = ("IMAGE",)   # the first cell without its expression: the base of a later redraw (user 06:47)
        # each cell's enhanced prompt, kept in run.json so a redraw with the same settings reuses it (user 2026-12-05)
        opt.update({f"prompt_{i}": ("STRING", {"forceInput": True}) for i in range(1, MAX_CELLS + 1)})
        return {"required": {"layout": ("STRING", {"default": "head22"}),
                             "width": ("INT", {"default": 2048, "min": 64, "max": 16384}),
                             "height": ("INT", {"default": 2048, "min": 64, "max": 16384}),
                             "options": ("STRING", {"default": "{}"})},
                "optional": opt}

    RETURN_TYPES = ("IMAGE", "IMAGE")
    RETURN_NAMES = ("sheet", "cells")
    FUNCTION = "run"
    CATEGORY = INTERNAL
    OUTPUT_NODE = True

    def run(self, layout, width, height, options, **cells):
        L = S.get_layout(layout)
        o = json.loads(options or "{}")
        prompts = {str(i): str(cells[f"prompt_{i}"]) for i in range(1, MAX_CELLS + 1)
                   if isinstance(cells.get(f"prompt_{i}"), str)}
        if prompts:
            st = o.setdefault("settings", {})
            st["prompts"] = prompts
            st["report"] = (st.get("report") or "") + "".join(
                f"\nEnhanced prompt, cell {k}: {v}" for k, v in sorted(prompts.items(), key=lambda kv: int(kv[0])))
        bg = o.get("gutter_color", "#d9d9dc")
        labels = bool(o.get("labels", True))
        name = str(o.get("name", "")).strip() if labels else ""
        long_edge = max(width, height)
        gutter = max(4, round(long_edge * 0.008))
        top = round(long_edge * 0.05) if name else 0
        sheet = Image.new("RGB", (width, height + top), bg)
        rects = S.layout_rects(L, width, height + top, gutter=gutter, top=top)
        draw = ImageDraw.Draw(sheet)
        placed = []
        # one label size for the whole sheet, from the smallest cell (the first Hero + 4 had a huge hero label)
        # one label size for the whole sheet, from its long edge (tall cells made huge labels)
        f = _font(max(12, round(long_edge * 0.0115)))
        pad = max(4, round(long_edge * 0.004))
        for i, (c, (x, y, w, h)) in enumerate(zip(L.cells, rects), start=1):
            t = cells.get(f"cell_{i}")
            if t is None:
                raise RuntimeError(f"{TAG} cell {i} ({c.view}) did not arrive at the assembly step.")
            raw = _to_pil(t)
            pc = _contain(raw, w, h, bg)
            sheet.paste(grade(pc, o.get("colour")), (x, y))
            # the cell saved as drawn (each cell is drawn at the panel's resolution, user 2026-12-04 22:19), ungraded,
            # so Rebuild sheet can grade again from the original; the sheet holds it scaled into its place
            placed.append(raw)
            if labels and i not in (o.get("empty") or []):
                txt = S.SHORT_LABELS.get(c.view, S.VIEWS[c.view]["label"])
                pid = ((o.get("settings") or {}).get("cells") or {}).get(c.id, {}).get("pose")
                if pid and c.view in S.POSE_VIEWS:   # a pose replaces the view: its name, not "Front" (user 02:26)
                    from . import poses as PZ
                    txt = ((PZ.find(pid) or {}).get("names") or {}).get("en") or "Pose"
                tb = draw.textbbox((0, 0), txt, font=f)
                # a small tag in the top-left corner (backdrop there in every view); a band along the bottom
                # covered the shoes of the full-body views (2026-12-02)
                tag = (x + pad, y + pad, x + pad * 3 + (tb[2] - tb[0]), y + pad * 3 + (tb[3] - tb[1]))
                draw.rounded_rectangle(tag, radius=pad, fill=(20, 26, 32))
                draw.text((tag[0] + pad - tb[0], tag[1] + pad - tb[1]), txt, font=f, fill=(235, 240, 245))
        if name:
            fn = _font(round(top * 0.55))
            tb = draw.textbbox((0, 0), name, font=fn)
            draw.text(((width - (tb[2] - tb[0])) // 2, (top - (tb[3] - tb[1])) // 2 - tb[1] + gutter // 2), name,
                      font=fn, fill=(38, 38, 44))
        mw, mh = max(p.width for p in placed), max(p.height for p in placed)
        boxed = []
        for p in placed:
            b = Image.new("RGB", (mw, mh), (16, 16, 20))
            b.paste(grade(p, o.get("colour")), ((mw - p.width) // 2, (mh - p.height) // 2))
            boxed.append(b)
        extras = {}
        for k in ([f"crop_{i}" for i in range(1, MAX_CELLS + 1)] + [f"grid_{i}" for i in range(1, MAX_PASSES + 1)]
                  + [f"full_{i}" for i in range(1, MAX_CELLS + 1)] + ["base"]):
            if cells.get(k) is not None:
                extras[k] = _to_pil(cells[k])
        saved = _autosave(sheet, placed, o, extras)
        return {"ui": {"h3md_csd": [saved]}, "result": (_to_tensor([sheet]), _to_tensor(boxed))}


DEFAULT_SAVE_DIR = "h3md_csd"


def _settings_file() -> str:
    import folder_paths
    return os.path.join(folder_paths.get_user_directory(), "h3md_csd_settings.json")


def clean_save_dir(sub: str) -> str:
    """The save folder as typed in Settings -> a folder inside ComfyUI's output folder ("Eva/sheets"). Only folders
    inside output/ are taken: ComfyUI (/view) and cloud platforms such as RunningHub hand out files from there only,
    so a result saved anywhere else could not be opened or downloaded (2026-12-03)."""
    t = str(sub or "").strip().replace("\\", "/").strip("/")
    if not t:
        return DEFAULT_SAVE_DIR
    if ":" in t or t.startswith("~") or os.path.isabs(t):
        raise ValueError("Type a folder name inside ComfyUI's output folder (e.g. Eva/sheets), not a full path.")
    parts = [x.strip() for x in t.split("/") if x.strip()]
    for x in parts:
        if x in (".", "..") or not all(ch.isalnum() or ch in "-_ ." for ch in x):
            raise ValueError(f"Not allowed in a folder name: {x!r} (letters, digits, - _ . and spaces only).")
    return "/".join(parts)[:120]


def save_dir() -> str:
    """The save folder set in Settings (inside output/), default h3md_csd."""
    try:
        with open(_settings_file(), encoding="utf-8") as f:
            return clean_save_dir(json.load(f).get("save_dir", DEFAULT_SAVE_DIR))
    except (OSError, ValueError, AttributeError, json.JSONDecodeError):   # no settings yet: the default
        return DEFAULT_SAVE_DIR


def set_save_dir(sub: str) -> str:
    sub = clean_save_dir(sub)
    path = _settings_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {}
    data["save_dir"] = sub
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return sub


def output_root(sub: str | None = None) -> str:
    """Where saved sheets go (the Save button): output/<save folder from Settings>/ (default output/h3md_csd/)."""
    import folder_paths
    return os.path.join(folder_paths.get_output_directory(), *(sub or save_dir()).split("/"))


def work_root() -> str:
    """Where every run is kept until it is saved: ComfyUI's temp folder (emptied by ComfyUI at start-up), so trying
    things out leaves nothing behind in output/."""
    import folder_paths
    return os.path.join(folder_paths.get_temp_directory(), "h3md_csd")


def roots() -> list[tuple[str, str]]:
    """(folder, ComfyUI /view type) for every place a run can be, newest first in priority: the temp folder, the save
    folder set in Settings, and output/h3md_csd/ (results saved before the folder was changed)."""
    out = [(work_root(), "temp"), (output_root(), "output")]
    if save_dir() != DEFAULT_SAVE_DIR:
        out.append((output_root(DEFAULT_SAVE_DIR), "output"))
    return out


def view_subfolder(root: str, kind: str, run: str) -> str:
    """The /view subfolder of a run (relative to ComfyUI's output or temp folder), forward slashes."""
    import folder_paths
    base = folder_paths.get_temp_directory() if kind == "temp" else folder_paths.get_output_directory()
    return os.path.relpath(os.path.join(root, run), base).replace(os.sep, "/")


def _safe(s: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (s or "").strip())
    return keep.strip("_")[:40] or "sheet"


def _autosave(sheet: Image.Image, cells: list[Image.Image], o: dict, extras: dict | None = None) -> dict:
    """Every run is kept in its own folder under ComfyUI's temp folder (the panel's history, redo and compare read it
    from there): sheet.png, cell_N.png, the crops and grids for Redo, run.json, plus a small thumb.jpg and a
    preview.jpg so the panel never has to load the full sheet. The Save button copies it to output/h3md_csd/."""
    stem = f"{_safe(o.get('name', ''))}_{time.strftime('%Y%m%d-%H%M%S')}"
    run, n = stem, 1
    while any(os.path.isdir(os.path.join(r, run)) for r, _ in roots()):   # two saves in one second: never overwrite
        n += 1
        run = f"{stem}-{n}"
    d = os.path.join(work_root(), run)
    os.makedirs(d, exist_ok=True)
    sheet.save(os.path.join(d, "sheet.png"), compress_level=1)
    for i, c in enumerate(cells, start=1):
        c.save(os.path.join(d, f"cell_{i}.png"), compress_level=1)
        _small(c, 480).save(os.path.join(d, f"cell_{i}_thumb.jpg"), quality=85)
    for k, im in (extras or {}).items():
        im.save(os.path.join(d, f"{k}.png"), compress_level=1)
    _small(sheet, 260).save(os.path.join(d, "thumb.jpg"), quality=82)
    _small(sheet, 1600).save(os.path.join(d, "preview.jpg"), quality=90)
    meta = {"run": run, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "cells": len(cells),
            "size": list(sheet.size), "settings": o.get("settings", {})}
    with open(os.path.join(d, "run.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    if o.get("workflow_api"):   # the graph that ran (Export workflow button)
        with open(os.path.join(d, "workflow_api.json"), "w", encoding="utf-8") as f:
            json.dump(o["workflow_api"], f, ensure_ascii=False, indent=1)
    try:
        from server import PromptServer
        PromptServer.instance.send_sync("h3md_csd.done", {"run": run})
    except Exception:
        pass
    return {"run": run}


def _small(p: Image.Image, edge: int) -> Image.Image:
    q = p.convert("RGB").copy()
    q.thumbnail((edge, edge), Image.LANCZOS)
    return q


def _saved_path(run: str) -> str:
    """Where a saved run is, as "output/<folder>/<run>" for the panel."""
    import folder_paths
    for root, kind in roots()[1:]:
        if os.path.isdir(os.path.join(root, run)):
            return "output/" + os.path.relpath(os.path.join(root, run), folder_paths.get_output_directory()).replace(os.sep, "/")
    return ""


def save_run(run: str) -> str:
    """The Save button: copy a run from the temp folder to output/<save folder>/<run>/ (sheet, cells, run.json)."""
    import shutil
    src = run_dir(run)
    dst = os.path.join(output_root(), safe_run_name(run))
    if os.path.normpath(src) == os.path.normpath(dst):
        return dst
    os.makedirs(dst, exist_ok=True)
    for n in os.listdir(src):
        if n.endswith((".png", ".json", ".jpg")):
            shutil.copy2(os.path.join(src, n), os.path.join(dst, n))
    return dst


def cell_rects(meta: dict) -> list[list[float]] | None:
    """Where each cell sits on the sheet, as fractions (x, y, w, h) of the sheet picture - the same arithmetic as
    CSDAssemble - so the panel can let the user click a cell on the result picture (2026-12-03)."""
    try:
        st = meta.get("settings") or {}
        L = S.LAYOUTS[st["layout"]]
        W, H = (int(v) for v in meta["size"])
        w, h = (int(v) for v in st["sheet_wh"])
        gutter = max(4, round(max(w, h) * 0.008))
        return [[x / W, y / H, cw / W, ch / H] for x, y, cw, ch in S.layout_rects(L, w, H, gutter=gutter, top=H - h)]
    except (KeyError, TypeError, ValueError):
        return None


def list_runs(limit: int = 12) -> list[dict]:
    """Runs for the panel's history, newest first: the temp ones and the saved ones (marked)."""
    seen, items = set(), []
    for root, kind in roots():
        try:
            names = [n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "run.json"))]
        except OSError:
            continue
        for n in names:
            if n in seen and kind == "output":
                for it in items:
                    if it["run"] == n:
                        it["saved"] = True
                continue
            seen.add(n)
            items.append({"run": n, "kind": kind, "saved": kind == "output", "root": root,
                          "mtime": os.path.getmtime(os.path.join(root, n, "run.json"))})
    items.sort(key=lambda it: it["mtime"], reverse=True)
    out = []
    for it in items[:limit]:
        root = it["root"]
        d = os.path.join(root, it["run"])
        try:
            with open(os.path.join(d, "run.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        for small, edge in (("thumb.jpg", 260), ("preview.jpg", 1600)):   # older runs: make them once
            if not os.path.isfile(os.path.join(d, small)) and os.path.isfile(os.path.join(d, "sheet.png")):
                try:
                    _small(Image.open(os.path.join(d, "sheet.png")), edge).save(os.path.join(d, small), quality=85)
                except OSError:
                    pass
        out.append({"run": it["run"], "type": it["kind"], "sub": view_subfolder(root, it["kind"], it["run"]),
                    "savedTo": _saved_path(it["run"]) if it["saved"] else "",
                    "saved": it["saved"], "time": meta.get("time", ""),
                    "settings": meta.get("settings", {}), "cells": meta.get("cells", 0), "rects": cell_rects(meta), "size": meta.get("size"),
                    "redo": os.path.isfile(os.path.join(d, "cell_1.png"))})
    return out


def run_colour(run: str, colour: dict | None) -> dict:
    """The colour to grade with: the one sent, else the one the run was made with, else the workflow default.
    An empty colour never means "no grading" (the expression Apply came out yellow, 2026-12-02)."""
    if colour:
        return colour
    try:
        c = (read_run(run).get("settings") or {}).get("colour")
    except Exception:   # noqa: BLE001
        c = None
    return c or dict(S.COLOUR_DEFAULT)


def rebuild(run: str, name: str, labels: bool, colour: dict | None, expr_cells: dict | None = None) -> dict:
    """Assemble a saved run again with another name, labels or colour; no GPU. Saved as a new run.
    expr_cells {cell index: expression setting}: those finished cells get the expression put straight on their face with
    the face engine (like the Expression Studio) - no Qwen run."""
    meta = read_run(run)
    st = dict(meta.get("settings", {}))
    lay = st.get("layout")
    if lay not in S.LAYOUTS:
        raise RuntimeError(f"{TAG} {run} has no layout recorded.")
    L = S.LAYOUTS[lay]
    if st.get("views") and st["views"] != [c.view for c in L.cells]:   # e.g. Head 2x2 before 12-05 (other views)
        raise RuntimeError(f"{TAG} {run} was made with an older {L.name} (other views); run the sheet again.")
    d = run_dir(run)
    wh = st.get("sheet_wh")
    if not wh:   # runs before sheet_wh was recorded: worked out from the layout and resolution
        res = S.RESOLUTIONS.get(st.get("resolution", "1440p"), S.RESOLUTIONS["1440p"])
        wh = S.sheet_size(L, S.RESOLUTIONS[res.get("upscale_from", st.get("resolution", "1440p"))]["long_edge"])
    load = lambda n: _to_tensor([Image.open(os.path.join(d, n + ".png"))])
    # expression edits: every edited cell starts again from the cell as it was run (expr_base), and the cells
    # edited before on this result keep their edit (expr_applied) - editing a second cell lost the first, 2026-12-02
    applied, src = {}, d
    if expr_cells is not None:
        base = st.get("expr_base") or run
        src = run_dir(base)
        applied = {str(k): v for k, v in (st.get("expr_applied") or {}).items()}
        if not os.path.isfile(os.path.join(src, "cell_1.png")):   # the original is gone (temp emptied on restart):
            base, src, applied = run, d, {}                         # earlier edits stay as they are in this result
        applied.update({str(k): v for k, v in expr_cells.items()})
        applied = {k: v for k, v in applied.items() if v and v.get("expr")}   # Remove = back to the cell as run
        st["expr_base"] = base
        st["expr_applied"] = applied
    kw = {}
    for i in range(1, len(L.cells) + 1):
        kw[f"cell_{i}"] = _to_tensor([Image.open(os.path.join(src, f"cell_{i}.png"))])
        if expr_cells is not None and (i - 1) in expr_cells:
            # only the expression part of the cell changes: its pose stays (user 2026-12-05 04:51: after Apply the
            # labels went back to Front / Profile / Back and the back cell took no expression - the pose was lost)
            cells = dict(st.get("cells") or {})
            cid = L.cells[i - 1].id
            keep = {k: v for k, v in (cells.get(cid) or {}).items() if k not in ("expr", "extra", "strength", "tune")}
            new = {**keep, **{k: v for k, v in (expr_cells[i - 1] or {}).items()
                              if k in ("expr", "extra", "strength", "tune")}}
            if new:
                cells[cid] = new
            else:
                cells.pop(cid, None)
            st["cells"] = cells
        cfg = applied.get(str(i - 1))
        if cfg and S.takes_expr(L.cells[i - 1].view, (st.get("cells") or {}).get(L.cells[i - 1].id)):
            from . import expressions as X
            pic = np.asarray(Image.open(os.path.join(src, f"cell_{i}.png")).convert("RGB"))
            kw[f"cell_{i}"] = _to_tensor([Image.fromarray(X.apply(pic, cfg))])
        if os.path.isfile(os.path.join(d, f"crop_{i}.png")):
            kw[f"crop_{i}"] = load(f"crop_{i}")
    for k in range(1, MAX_PASSES + 1):
        if os.path.isfile(os.path.join(d, f"grid_{k}.png")):
            kw[f"grid_{k}"] = load(f"grid_{k}")
    if os.path.isfile(os.path.join(d, "base.png")):   # kept, so a redraw on the rebuilt result has its base
        kw["base"] = load("base")
    for i in range(1, len(L.cells) + 1):   # the whole-body pictures of cropped cells
        if os.path.isfile(os.path.join(d, f"full_{i}.png")):
            kw[f"full_{i}"] = load(f"full_{i}")
    st.update(rebuilt_from=run, name=name)
    st.pop("export_refmod", None)
    colour = run_colour(run, colour)
    opts = {"gutter_color": st.get("gutter_color") or (S.BACKGROUNDS.get(st.get("background", ""), {}) or {}).get("color") or "#d9d9dc",
            "labels": labels, "name": name, "colour": colour or {}, "settings": {**st, "colour": colour or {}}}
    res = CSDAssemble().run(lay, int(wh[0]), int(wh[1]), json.dumps(opts), **kw)
    return res["ui"]["h3md_csd"][0]


def safe_run_name(run: str) -> str:
    """A saved run's folder name, refused if it could point anywhere else."""
    run = str(run or "")
    if not run or not all(ch.isalnum() or ch in "-_" for ch in run):
        raise RuntimeError(f"{TAG} not a saved run: {run!r}")
    return run


def run_dir(run: str) -> str:
    """The folder of a run: in the temp folder if it is there, else the saved copy in output/h3md_csd/."""
    n = safe_run_name(run)
    for root, _ in roots():
        d = os.path.join(root, n)
        if os.path.isdir(d):
            return d
    return os.path.join(work_root(), n)


def read_run(run: str) -> dict:
    with open(os.path.join(run_dir(run), "run.json"), encoding="utf-8") as f:
        return json.load(f)


class CSDLoadRunImage:
    """One picture of a saved run (output/h3md_csd/<run>/<name>.png), for Redo HD."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"run": ("STRING", {"default": ""}), "name": ("STRING", {"default": "cell_1"})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, run, name):
        if not all(ch.isalnum() or ch == "_" for ch in name):
            raise RuntimeError(f"{TAG} bad picture name {name!r}")
        p = os.path.join(run_dir(run), f"{name}.png")
        if not os.path.isfile(p):
            raise RuntimeError(f"{TAG} {run}/{name}.png is missing; this run cannot be redone.")
        return (_to_tensor([Image.open(p)]),)


# the angle mannequins of the turned cells (Blender renders, user 2026-12-05 08:45-09:25): used only by those cells,
# not part of the pose library (user 08:53)
ANGLE_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "libraries", "angle")


class CSDLoadLibraryImage:
    """A picture from this package's bundled pose / costume / angle library, or from an installed PoseAtlas (read in
    place, user 2026-12-05 12:59)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"path": ("STRING", {"default": ""})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, path):
        from . import poses as PZ
        from . import wardrobe as W
        p = os.path.normpath(str(path or ""))
        from . import atlas as A
        roots = [os.path.normpath(PZ.LIB), os.path.normpath(W.COSTUME_LIB), os.path.normpath(ANGLE_LIB)] +             ([os.path.normpath(A.atlas_dir())] if A.atlas_dir() else [])   # PoseAtlas, read in place (12:59)
        if not p or not any(p == r or p.startswith(r + os.sep) for r in roots) or not os.path.isfile(p):
            raise RuntimeError(f"{TAG} library picture not found")
        return (_to_tensor([Image.open(p)]),)

class CSDCropFraming:
    """Cut a cell's framing out of a whole-body picture (user 2026-12-05 08:24: draw the whole body, then take what
    the cell shows; 10:29 the framings). Measured on the body skeleton (DWPose keypoints) only: S = shoulder line,
    D = hips - shoulders; head top = S - 0.72 D; bottom = S + f D (half body: waist, bust: under the breasts,
    portrait: below the buttocks); 5 % room above the head; the width from the cell's aspect, centred on the body."""
    FRACTION = {"half": 0.63, "bust": 0.45, "portrait": 1.35}
    HEAD = 0.72
    ROOM = 0.05
    # close-up boards (user 2026-12-05 11:33-11:46): each piece by its original sentence's framing, measured on the
    # skeleton (face / hand points for eyes, mouth, hands). The margins are first values, to be checked on a base.
    CLOSE = ("eyes", "mouth", "hands", "feet", "breasts", "groin", "face", "butt")
    # eyes and mouth: only their own strip is cut, the rest of the square cell is light grey (user 2026-12-05 11:55, A)
    STRIP = ("eyes", "mouth")
    GREY = "#cfcfd3"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "pose_kps": ("POSE_KEYPOINT",),
                             "framing": (list(cls.FRACTION) + list(cls.CLOSE),), "aspect": ("FLOAT", {"default": 1.0})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    @classmethod
    def box(cls, kps, W: int, H: int, framing: str, aspect: float) -> tuple[int, int, int, int]:
        frame = kps[0] if isinstance(kps, list) else kps
        people = (frame or {}).get("people") or []
        if not people:
            raise RuntimeError(f"{TAG} crop: no person found in the whole-body picture")
        p = max(people, key=lambda q: sum(1 for c in (q.get("pose_keypoints_2d") or [])[2::3] if c and c > 0))
        k = p.get("pose_keypoints_2d") or []
        cw_, ch_ = frame.get("canvas_width") or W, frame.get("canvas_height") or H

        def pt(j):
            if len(k) < 3 * j + 3 or not k[3 * j + 2]:
                return None
            x, y = k[3 * j], k[3 * j + 1]
            if x <= 1.0 and y <= 1.0:   # normalised
                x, y = x * cw_, y * ch_
            return x * W / cw_, y * H / ch_
        def group(key, idx=None):
            v = p.get(key) or []
            out = []
            for j in (idx if idx is not None else range(len(v) // 3)):
                if len(v) >= 3 * j + 3 and v[3 * j + 2]:
                    x, y = v[3 * j], v[3 * j + 1]
                    if x <= 1.0 and y <= 1.0:
                        x, y = x * cw_, y * ch_
                    out.append((x * W / cw_, y * H / ch_))
            return out
        sh = [q for q in (pt(2), pt(5)) if q] or [q for q in (pt(1),) if q]
        hp = [q for q in (pt(8), pt(11)) if q]
        if not sh or not hp:
            raise RuntimeError(f"{TAG} crop: shoulders or hips not found in the whole-body picture")
        s = sum(q[1] for q in sh) / len(sh)
        hy = sum(q[1] for q in hp) / len(hp)
        d = hy - s
        if d <= 0:
            raise RuntimeError(f"{TAG} crop: the figure is not standing (hips above the shoulders)")
        cx = sum(q[0] for q in sh + hp) / len(sh + hp)
        if framing in cls.CLOSE:
            return cls._close(framing, aspect, W, H, s, hy, d, cx, sh, hp, pt, group)
        head, bot = s - cls.HEAD * d, s + cls.FRACTION[framing] * d
        h = (bot - head) / (1 - cls.ROOM)
        w = h * aspect
        if w > W or h > H:   # larger than the picture: shrink, keeping the bottom line and the aspect
            f = min(W / w, H / h)
            w, h = w * f, h * f
        x0 = min(max(0.0, cx - w / 2), W - w)
        y0 = min(max(0.0, bot - h), H - h)
        return round(x0), round(y0), round(x0 + w), round(y0 + h)

    @classmethod
    def _close(cls, framing, aspect, W, H, s, hy, d, cx, sh, hp, pt, group):
        """The region the original sentence frames, then widened to the cell's aspect around its centre."""
        def bbox(ps, pad_x, pad_y):
            if not ps:
                raise RuntimeError(f"{TAG} crop {framing}: the points were not found in the base picture")
            x0, x1 = min(q[0] for q in ps), max(q[0] for q in ps)
            y0, y1 = min(q[1] for q in ps), max(q[1] for q in ps)
            w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
            return x0 - pad_x * w, y0 - pad_y * h, x1 + pad_x * w, y1 + pad_y * h
        hw = max(abs(sh[0][0] - sh[-1][0]), 0.3 * d) if len(sh) > 1 else 0.6 * d   # shoulder width
        hipw = max(abs(hp[0][0] - hp[-1][0]), 0.25 * d) if len(hp) > 1 else 0.5 * d
        if framing == "eyes":     # both eyes, lashes, brows, the bridge of the nose; no mouth
            r = bbox(group("face_keypoints_2d", list(range(17, 27)) + list(range(36, 48))), 0.25, 0.6)
        elif framing == "mouth":  # the mouth and the chin; the eyes out of shot
            r = bbox(group("face_keypoints_2d", list(range(48, 68)) + list(range(5, 12))), 0.3, 0.25)
        elif framing == "hands":  # both hands and wrists
            r = bbox(group("hand_left_keypoints_2d") + group("hand_right_keypoints_2d"), 0.12, 0.12)
        elif framing == "feet":   # from the ankle down
            an = [q for q in (pt(10), pt(13)) if q]
            if not an:
                raise RuntimeError(f"{TAG} crop feet: the ankles were not found in the base picture")
            ay = sum(q[1] for q in an) / len(an)
            r = (min(q[0] for q in an) - 0.35 * d, ay - 0.08 * d, max(q[0] for q in an) + 0.35 * d, ay + 0.32 * d)
        elif framing == "breasts":   # the collarbone above the frame, both breasts in
            r = (cx - 0.65 * hw, s + 0.08 * d, cx + 0.65 * hw, s + 0.62 * d)
        elif framing == "groin":     # the waist above the frame, the top of the thighs in
            r = (cx - 1.1 * hipw, s + 0.78 * d, cx + 1.1 * hipw, hy + 0.45 * d)
        elif framing == "face":      # head and shoulders just in frame
            r = (cx - 0.6 * hw, s - cls.HEAD * d - 0.05 * d, cx + 0.6 * hw, s + 0.15 * d)
        else:                        # butt, on the back view: the lower back above, the thighs below
            r = (cx - 1.2 * hipw, s + 0.62 * d, cx + 1.2 * hipw, hy + 0.5 * d)
        x0, y0, x1, y1 = r
        if framing in cls.STRIP:   # the strip as it is; run() puts it on a grey cell-shaped canvas
            x0, y0 = max(0.0, x0), max(0.0, y0)
            x1, y1 = min(float(W), x1), min(float(H), y1)
            if x1 - x0 < 2 or y1 - y0 < 2:
                raise RuntimeError(f"{TAG} crop {framing}: the face is outside the base picture")
            return round(x0), round(y0), round(x1), round(y1)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = x1 - x0, y1 - y0
        if w / h < aspect:
            w = h * aspect
        else:
            h = w / aspect
        if w > W or h > H:
            f = min(W / w, H / h)
            w, h = w * f, h * f
        x0 = min(max(0.0, mx - w / 2), W - w)
        y0 = min(max(0.0, my - h / 2), H - h)
        return round(x0), round(y0), round(x0 + w), round(y0 + h)

    def run(self, image, pose_kps, framing, aspect):
        p = _to_pil(image)
        c = p.crop(self.box(pose_kps, p.width, p.height, framing, float(aspect)))
        if framing in self.STRIP:   # centred on a light-grey canvas with the cell's shape (user 11:55)
            aspect = float(aspect)
            w, h = (c.width, max(c.height, round(c.width / aspect))) if c.width / c.height >= aspect else                 (max(c.width, round(c.height * aspect)), c.height)
            canvas = Image.new("RGB", (w, h), self.GREY)
            canvas.paste(c.convert("RGB"), ((w - c.width) // 2, (h - c.height) // 2))
            c = canvas
        return (_to_tensor([c]),)


class CSDFrame:
    """The red-box picture of a standing whole-body cell (user 2026-12-05 05:25): the cell's canvas in the backdrop
    colour with a red box in the same place in every cell, so the figure is drawn to the same height in each cell
    (head at the top edge of the box, feet at the bottom edge)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"width": ("INT", {"default": 1440, "min": 64, "max": 16384}),
                             "height": ("INT", {"default": 2560, "min": 64, "max": 16384}),
                             "color": ("STRING", {"default": "#d9d9dc"}),
                             "top": ("FLOAT", {"default": 0.04}), "bottom": ("FLOAT", {"default": 0.96}),
                             "box_width": ("FLOAT", {"default": 0.8})},
                # a background picture: the box is drawn on it, filled to the canvas (user 2026-12-05 05:43)
                "optional": {"image": ("IMAGE",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, width, height, color, top, bottom, box_width, image=None):
        if image is not None:
            from PIL import ImageOps
            im = ImageOps.fit(_to_pil(image).convert("RGB"), (width, height), Image.LANCZOS)
        else:
            im = Image.new("RGB", (width, height), color if str(color).startswith("#") else "#d9d9dc")
        d = ImageDraw.Draw(im)
        x0, x1 = round(width * (1 - box_width) / 2), round(width * (1 + box_width) / 2)
        lw = max(3, round(height * 0.006))
        d.rectangle((x0, round(height * top), x1, round(height * bottom)), outline=(230, 20, 20), width=lw)
        return (_to_tensor([im]),)


class CSDRGB:
    """Three colour channels (the Qwen 2.1 VAE decode gives four; RefMod and the upscalers want three)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, image):
        return (image[..., :3].contiguous(),)


# the hair + face cut of the face picture (user 2026-12-06 20:40 / 21:25): the SegFormer B2 clothes model
# (mattmdjaga/segformer_b2_clothes, NVIDIA non-commercial licence - not shipped, the user downloads it like a LoRA)
FACE_CUT_DIRS = ("segformer_b2_clothes", "RMBG/segformer_clothes")   # under models/; the second = ComfyUI-RMBG's copy
FACE_CUT_LINK = "https://huggingface.co/mattmdjaga/segformer_b2_clothes"
FACE_CUT_FILES = ("config.json", "model.safetensors")
_FACE_CUT = {}


def face_cut_dir() -> str | None:
    """The folder of the SegFormer clothes model under models/, or None when it is not there."""
    try:
        import folder_paths
        base = folder_paths.models_dir
    except Exception:
        return None
    for d in FACE_CUT_DIRS:
        p = os.path.join(base, *d.split("/"))
        if all(os.path.isfile(os.path.join(p, f)) for f in FACE_CUT_FILES):
            return p
    return None


class CSDFaceCut:
    """The face picture cut to hair + face (labels Hair 2, Face 11), on white - the steps of the cut tested on
    2026-12-06 20:40: picture resized to 1024 x 1024, ImageNet normalised, labels scaled back to the picture size."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, image):
        import torch
        import torch.nn.functional as F
        d = face_cut_dir()
        if d is None:
            raise RuntimeError(f"{TAG} The hair + face cut needs the SegFormer clothes model: download config.json "
                               f"and model.safetensors from {FACE_CUT_LINK} into models/segformer_b2_clothes/ (or use the Setup page: 🧰 in the panel's top bar)")
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        if _FACE_CUT.get("dir") != d:
            from transformers import AutoModelForSemanticSegmentation
            m = AutoModelForSemanticSegmentation.from_pretrained(d).eval().to(dev)
            _FACE_CUT.clear()
            _FACE_CUT.update(dir=d, model=m)
        model = _FACE_CUT["model"].to(dev)
        out = []
        for img in image[..., :3]:
            h, w = img.shape[0], img.shape[1]
            x = img.permute(2, 0, 1).unsqueeze(0).float()
            x = F.interpolate(x, size=(1024, 1024), mode="bilinear", align_corners=False, antialias=True)
            mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
            std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
            with torch.no_grad():
                logits = model(pixel_values=((x - mean) / std).to(dev)).logits.float().cpu()
            seg = F.interpolate(logits, size=(h, w), mode="bilinear", align_corners=False).argmax(dim=1)[0]
            keep = ((seg == 2) | (seg == 11)).unsqueeze(-1).float()
            out.append(img * keep + (1.0 - keep))
        model.to("cpu")   # off the graphics card again
        return (torch.stack(out).contiguous(),)


def grid_score(p: Image.Image, layout: S.Layout) -> float:
    """How badly the panels of a stage-A grid miss their places: along every expected divider, the lowest brightness
    spread within +-1% of it. A real gutter is flat (about 1); a figure drawn across the line gives 20-30
    (measured on the 2026-12-02 tests: good grids 0.7-1.3, misaligned ones 23-30)."""
    a = np.asarray(p.convert("L"), dtype=np.float32)
    H, W = a.shape
    worst = 0.0
    if layout.cols > 1:
        tot = sum(layout.col_weights)
        xs = np.cumsum(layout.col_weights)[:-1] / tot * W
        for r in range(layout.rows):
            band = a[int(H * (r + 0.08) / layout.rows):int(H * (r + 0.92) / layout.rows)]
            std = band.std(axis=0)
            for x in xs:
                w = max(3, int(W * 0.01))
                worst = max(worst, float(std[max(0, int(x) - w):int(x) + w].min()))
    if layout.rows > 1:
        for c in range(layout.cols):
            band = a[:, int(W * (c + 0.08) / layout.cols):int(W * (c + 0.92) / layout.cols)]
            std = band.std(axis=1)
            for r in range(1, layout.rows):
                y = H * r / layout.rows
                w = max(3, int(H * 0.01))
                worst = max(worst, float(std[max(0, int(y) - w):int(y) + w].min()))
    return worst


GRID_OK = 6.0


class CSDGridCheck:
    """Use the grid if its panels sit where the layout puts them; otherwise ask for the retry (drawn with another
    seed, only when asked: a lazy input) and keep whichever lines up better."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"grid": ("IMAGE",), "layout": ("STRING", {"default": "head22"}),
                             "retry": ("IMAGE", {"lazy": True})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def check_lazy_status(self, grid, layout, retry=None):
        if grid is None:
            return []
        s = grid_score(_to_pil(grid), S.get_layout(layout))
        if s > GRID_OK and retry is None:
            print(f"{TAG} grid panels misaligned (score {s:.1f}); drawing it again with another seed")
            return ["retry"]
        return []

    def run(self, grid, layout, retry=None):
        if retry is None:
            return (grid,)
        L = S.get_layout(layout)
        a, b = grid_score(_to_pil(grid), L), grid_score(_to_pil(retry), L)
        print(f"{TAG} grid scores: first {a:.1f}, retry {b:.1f}")
        return (retry if b < a else grid,)


class CSDNote:
    """Report text + another node's text (so that node, e.g. the RefMod export, is part of what runs)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"text": ("STRING", {"default": ""}), "info": ("STRING", {"default": ""})}}

    RETURN_TYPES = ("STRING",)
    FUNCTION = "run"
    CATEGORY = INTERNAL

    def run(self, text, info):
        return (f"{text}\n{info}".strip(),)


NODE_CLASS_MAPPINGS = {"CSDCellCrop": CSDCellCrop, "CSDAssemble": CSDAssemble, "CSDLoadRunImage": CSDLoadRunImage,
                       "CSDLoadLibraryImage": CSDLoadLibraryImage,
                       "CSDExpression": CSDExpression, "CSDNote": CSDNote, "CSDRGB": CSDRGB, "CSDFaceCut": CSDFaceCut, "CSDGridCheck": CSDGridCheck,
                       "CSDFrame": CSDFrame, "CSDCropFraming": CSDCropFraming}
NODE_DISPLAY_NAME_MAPPINGS = {"CSDCellCrop": "CSD Cell Crop (internal)", "CSDAssemble": "CSD Assemble (internal)",
                              "CSDLoadRunImage": "CSD Load Run Image (internal)",
                              "CSDLoadLibraryImage": "CSD Load Library Image (internal)",
                              "CSDExpression": "CSD Expression (internal)", "CSDNote": "CSD Note (internal)", "CSDRGB": "CSD RGB (internal)", "CSDFaceCut": "CSD Face Cut (internal)", "CSDGridCheck": "CSD Grid Check (internal)",
                              "CSDFrame": "CSD Frame (internal)", "CSDCropFraming": "CSD Crop Framing (internal)"}
