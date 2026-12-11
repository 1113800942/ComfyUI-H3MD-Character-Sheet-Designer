"""What a character sheet is: layouts, views, poses, backgrounds, sizes, speed tiers, and the panel payload.

Pure data and pure functions: no ComfyUI, no torch. The panel reads these lists through the routes, so the panel
can only offer what the node implements.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

# ----------------------------------------------------------------------------- views (what a cell shows)
# framing: "head" (face visible, expressions apply), "body" (full / half body), "detail" (a crop, one cell)
# face: whether a face is visible, so an expression can be applied there (profiles too: if the face engine does not
# find a 90-degree face the cell keeps its face and only the expression words in the HD prompt act on it)
VIEWS: dict[str, dict[str, Any]] = {
    "head_front":    {"label": "Head · front",          "framing": "head",   "face": True},
    "head_45_right": {"label": "Head · 45° to the right", "framing": "head",  "face": True},
    "head_45_left":  {"label": "Head · 45° to the left",  "framing": "head",  "face": True},
    "head_profile_left": {"label": "Head · profile, facing left", "framing": "head", "face": True},
    "headshot":      {"label": "Headshot",              "framing": "head",   "face": True},
    "bust":          {"label": "Bust portrait",         "framing": "head",   "face": True},
    "half_body":     {"label": "Half body",             "framing": "body",   "face": True},
    "full_front":    {"label": "Full body · front",     "framing": "body",   "face": True},
    "full_45_right": {"label": "Full body · 45° to the right", "framing": "body", "face": True},
    "full_profile_left": {"label": "Full body · profile, facing left", "framing": "body", "face": True},
    "full_back":     {"label": "Full body · back",      "framing": "body",   "face": False},
    "portrait":      {"label": "Portrait",              "framing": "body",   "face": True},
    "face":          {"label": "Face",                  "framing": "detail", "face": True},
    "eyes":          {"label": "Eyes",                  "framing": "detail", "face": True},
    "mouth":         {"label": "Mouth",                 "framing": "detail", "face": True},
    "hands":         {"label": "Hands",                 "framing": "detail", "face": False},
    "feet":          {"label": "Feet",                  "framing": "detail", "face": False},
    "breasts":       {"label": "Breasts",               "framing": "detail", "face": False, "adult": True},
    "groin":         {"label": "Groin",                 "framing": "detail", "face": False, "adult": True},
    "butt":          {"label": "Butt",                  "framing": "detail", "face": False, "adult": True},
}


# The views a pose applies to: the whole-body framings. As in the 5tar5ystem Character Sheet Builder (VIEW_VARIANTS
# "pose" / POSE_FRAMINGS), a pose belongs to a cell, is dropped on that cell, and only a whole-body cell can show
# it; head views take expressions, close-ups take neither.
POSE_VIEWS = ("full_front", "full_45_right", "full_profile_left", "full_back", "portrait")   # every whole-body cell; a pose replaces the cell's own view (user 2026-12-05 02:18)
# kept for older sheet_data; bundled poses are one picture each, reused across views:
POSE_ANGLE = {"full_front": "front", "full_45_right": "diagonal", "full_profile_left": "side", "full_back": "front"}
# The views an expression applies to: the framings where the face is the subject (5tar5ystem VIEW_VARIANTS
# "expression": face, portrait, eyes, mouth), and the whole-body views but the back (user 2026-12-05 03:36: the face
# is small but an open mouth or a pout still shows; on 2026-12-02 the sliders had made no visible change there).
EXPR_VIEWS = tuple(k for k, v in VIEWS.items() if v["framing"] == "head") + ("portrait", "half_body", "eyes", "mouth", "face") \
    + ("full_front", "full_45_right", "full_profile_left")


def _tune_groups():
    from . import expressions as X   # here, not at the top: expressions is loaded only when needed
    return X.TUNE_GROUPS


def takes_expr(view: str, cfg: dict | None) -> bool:
    """A cell takes an expression on an expression view, and on any whole-body cell with a pose: the pose replaces the
    view, so a back view with a pose may show the face (user 2026-12-05 03:55)."""
    return view in EXPR_VIEWS or (view in POSE_VIEWS and bool((cfg or {}).get("pose")))

# The short form is what the sheet's corner tags show (a long tag covered the face of a narrow cell).
SHORT_LABELS = {'head_front': 'Front', 'head_45_right': '45° right', 'head_45_left': '45° left', 'head_profile_left': 'Profile', 'headshot': 'Headshot', 'bust': 'Portrait', 'half_body': 'Half body', 'full_front': 'Front', 'full_45_right': '45° right', 'full_profile_left': 'Profile', 'full_back': 'Back', 'portrait': 'Portrait', 'eyes': 'Eyes', 'mouth': 'Mouth', 'face': 'Face', 'hands': 'Hands', 'feet': 'Feet', 'breasts': 'Breasts', 'groin': 'Groin', 'butt': 'Butt'}


@dataclass(frozen=True)
class Cell:
    id: str
    view: str
    area: tuple[int, int, int, int]  # row0, col0, row1, col1 (0-based, end exclusive)


@dataclass(frozen=True)
class Layout:
    id: str
    name: str
    rows: int
    cols: int
    col_weights: tuple[float, ...]
    cell_aspect: float               # width / height of one plain cell
    cells: tuple[Cell, ...]
    adult: bool = False
    expression_board: bool = False   # cells are meant to carry an expression each
    # Stage A in several passes: groups of cell ids, each drawn as its own picture. None = the whole sheet at once.
    # Uneven layouts need it: in one pass Qwen does not keep a tall hero panel (first Hero + 4 test, 2026-12-02).
    passes: tuple[tuple[str, ...], ...] | None = None
    # One picture drawn once and used for every cell (Expressions 2x3: the same headshot, a different expression in
    # each cell; drawing six headshots in one grid came out misaligned, 2026-12-02)
    shared: bool = False
    # pose board: only the cells with a pose are drawn; a cell left without a pose stays empty (user 2026-12-05 02:13)
    pose_board: bool = False
    # every cell is drawn as a whole body and then cut to this framing (user 2026-12-05 08:24 / 08:31 / 10:29)
    crop: str = ""
    # close-up boards cut from a base of their own on a plain light-grey backdrop (user 2026-12-05 11:33-11:46):
    # "close" = dressed, both hands raised; "adult" = naked, standing (+ a back view for the buttocks)
    special_base: str = ""

    def sheet_aspect(self) -> float:
        """Width / height of the whole sheet (gutters ignored; they are small and uniform)."""
        return sum(self.col_weights) * self.cell_aspect / self.rows

    def to_public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "rows": self.rows, "cols": self.cols,
                "colWeights": list(self.col_weights), "aspect": round(self.sheet_aspect(), 4),
                "adult": self.adult, "expressionBoard": self.expression_board, "poseBoard": self.pose_board,
                "cells": [{"id": c.id, "view": c.view, "label": VIEWS[c.view]["label"],
                           "framing": VIEWS[c.view]["framing"], "face": c.view in EXPR_VIEWS,
                           "area": list(c.area)} for c in self.cells]}


def _grid(ids_views: list[tuple[str, str]], rows: int, cols: int) -> tuple[Cell, ...]:
    return tuple(Cell(cid, v, (i // cols, i % cols, i // cols + 1, i % cols + 1))
                 for i, (cid, v) in enumerate(ids_views))


LAYOUTS: dict[str, Layout] = {l.id: l for l in [
    Layout("single", "Single portrait", 1, 1, (1.0,), 0.75, _grid([("c1", "portrait")], 1, 1)),
    Layout("hero4", "Hero + 4", 2, 3, (2.0, 1.0, 1.0), 0.75, (
        Cell("hero", "bust", (0, 0, 2, 1)),
        Cell("c2", "full_front", (0, 1, 1, 2)),
        Cell("c3", "full_45_right", (0, 2, 1, 3)),
        Cell("c4", "full_profile_left", (1, 1, 2, 2)),
        Cell("c5", "full_back", (1, 2, 2, 3))), passes=(("hero",), ("c2", "c3", "c4", "c5"))),
    # front / 45 / profile / back, each a whole body cut to the half body (user 2026-12-05 08:37 / 08:31 / 10:29)
    Layout("head22", "Head 2×2", 2, 2, (1.0, 1.0), 1.0, _grid(
        [("c1", "full_front"), ("c2", "full_45_right"), ("c3", "full_profile_left"), ("c4", "full_back")], 2, 2),
        crop="half"),
    Layout("body22", "Full body 2×2", 2, 2, (1.0, 1.0), 1.0, _grid(
        [("c1", "full_front"), ("c2", "full_45_right"), ("c3", "full_profile_left"), ("c4", "full_back")], 2, 2)),
    # 9:16 cells (user 2026-12-05 04:19): the 1:3 cells stretched the figure (long neck)
    Layout("turn3", "Turnaround", 1, 3, (1.0, 1.0, 1.0), 9 / 16, _grid(
        [("c1", "full_front"), ("c2", "full_profile_left"), ("c3", "full_back")], 1, 3)),
    Layout("expr23", "Expressions 2×3", 2, 3, (1.0, 1.0, 1.0), 1.0, _grid(
        [(f"c{i}", "headshot") for i in range(1, 7)], 2, 3), expression_board=True,
        passes=(("c1",),), shared=True, crop="half"),
    # closeups: each drawn on its own picture (in one grid Qwen drew people instead of eyes / hands / feet)
    Layout("close22", "Closeups 2×2", 2, 2, (1.0, 1.0), 1.0, _grid(
        [("c1", "eyes"), ("c2", "mouth"), ("c3", "hands"), ("c4", "feet")], 2, 2),
        passes=(("c1",), ("c2",), ("c3",), ("c4",)), special_base="close"),
    # (Poses 2x3, added 02:12, removed by the user 2026-12-05 11:21)
    Layout("adult22", "Closeups 2×2 (Adult)", 2, 2, (1.0, 1.0), 1.0, _grid(
        [("c1", "breasts"), ("c2", "groin"), ("c3", "butt"), ("c4", "face")], 2, 2), adult=True,
        passes=(("c1",), ("c2",), ("c3",), ("c4",)), special_base="adult"),
]}

def single_cell_layout(layout: Layout, i: int) -> Layout:
    """Cell i of a layout on its own canvas, with the cell's own shape (id "<layout>~<i>")."""
    c = layout.cells[i]
    r0, c0, r1, c1 = c.area
    a = sum(layout.col_weights[c0:c1]) * layout.cell_aspect / (r1 - r0)
    return Layout(f"{layout.id}~{i}", layout.name, 1, 1, (1.0,), a, (Cell(c.id, c.view, (0, 0, 1, 1)),), layout.adult)


def get_layout(lid: str) -> Layout:
    """A layout by id; "<layout>#<pass index>" is the part of a layout drawn in one stage-A pass, "<layout>~<cell>"
    one cell drawn alone (a cell with a pose)."""
    if "~" in lid:
        base, i = lid.split("~", 1)
        return single_cell_layout(LAYOUTS[base], int(i))
    if "#" not in lid:
        return LAYOUTS[lid]
    base, k = lid.split("#", 1)
    return pass_layouts(LAYOUTS[base])[int(k)][0]


def pass_layouts(layout: Layout) -> list[tuple[Layout, list[int]]]:
    """Stage-A passes: (the layout drawn in that pass, index of each of its cells in the full layout)."""
    if not layout.passes:
        return [(layout, list(range(len(layout.cells))))]
    out = []
    for k, ids in enumerate(layout.passes):
        idx = [i for i, c in enumerate(layout.cells) if c.id in ids]
        cells = [layout.cells[i] for i in idx]
        r0 = min(c.area[0] for c in cells); r1 = max(c.area[2] for c in cells)
        c0 = min(c.area[1] for c in cells); c1 = max(c.area[3] for c in cells)
        weights = layout.col_weights[c0:c1]
        if len(cells) == 1:   # one panel on its own canvas, with the panel's own shape
            a = sum(weights) * layout.cell_aspect / (r1 - r0)
            sub = Layout(f"{layout.id}#{k}", layout.name, 1, 1, (1.0,), a,
                         (Cell(cells[0].id, cells[0].view, (0, 0, 1, 1)),), layout.adult)
        else:
            sub = Layout(f"{layout.id}#{k}", layout.name, r1 - r0, c1 - c0, tuple(weights), layout.cell_aspect,
                         tuple(Cell(c.id, c.view, (c.area[0] - r0, c.area[1] - c0, c.area[2] - r0, c.area[3] - c0))
                               for c in cells), layout.adult)
        out.append((sub, idx))
    return out


POSES = ["Neutral", "A-pose", "T-pose", "Sitting", "Kneeling", "Walking", "Contrapposto", "Hands on hips",
         "Arms crossed", "Hand through hair"]

BACKGROUNDS = {
    "light": {"label": "Light grey", "color": "#cfcfd3"},
    "white": {"label": "White", "color": "#ffffff"},
    "mid": {"label": "Mid grey", "color": "#8a8a90"},
    "black": {"label": "Black", "color": "#111111"},
    "green": {"label": "Green screen", "color": "#00b140"},
    "ref": {"label": "Background picture", "color": None},
}

# The card decides the long edge of the WHOLE assembled sheet. Qwen Image 2.1 works at about 2K, so 1440p is the
# top native tier; 4K = the 1440p sheet upscaled to a 3840 long edge (scale worked out from the long edge).
RESOLUTIONS = {
    "720p": {"long_edge": 1280},
    "1080p": {"long_edge": 1920},
    "1440p": {"long_edge": 2560},
    "4K": {"long_edge": 3840, "upscale_from": "1440p"},
}
UPSCALERS = ["vosr2", "seedvr2"]
# The detail pass and 4K call the official upscalers (user 2026-12-08: everything shipped uses the official ones):
# VOSR2 = ylchen333/ComfyUI-VOSR2 (Apache-2.0), SeedVR2 = built into ComfyUI 0.28+. A machine that has a TE-Speed
# build installed uses that one (the author's own machine: "I use the TE build myself", user 2026-12-08); the TE
# builds are never named in anything shipped (README, Setup page, models list).
UPSCALER_NODES = {"vosr2": ["VOSR2ModelLoader", "VOSR2Upscale"],
                  "seedvr2": ["SeedVR2Preprocess", "SeedVR2Conditioning", "SeedVR2PostProcessing"]}
TE_UPSCALER_NODES = {"vosr2": ["TESpeedVOSR2Loader", "TESpeedVOSR2Settings", "TESpeedVOSR2Image"],
                     "seedvr2": ["TESpeedSeedVR2Loader", "TESpeedSeedVR2Integrated"]}
TAG_HINT = "[H3MD CSD]"
SEEDVR2_FILES = {"dit": "seedvr2_3b_int8_convrot.safetensors", "vae": "seedvr2_ema_vae_fp16.safetensors"}
H3_VIDEO_VAE = "minimax_h3_video_vae_fp16.safetensors"
REFMOD_NODE = "MiniMaxH3RefModExtract"   # ComfyUI-MiniMaxH3Mod, same as H3MD Expression's RefMod export

# ----------------------------------------------------------------------------- speed tiers
# From the user's workflow "qwen_image_2_1_图片编辑+官方提示词增强.json" (groups Turbo 2STEP / Turbo 8 Step BF16 / BF16).
SPEEDS: dict[str, dict[str, Any]] = {
    "2": {"label": "2 steps", "sub": "Fast",
          "unet": "qwen-image-2.1-UC-BF16_bf16.safetensors",
          "step_lora": "pytorch_lora_weights_v1_5.safetensors",   # official name (linoyts/Qwen-Image-2.1-DMD2-2steps v1.5)
          "sampler": "euler", "sigmas": "1.0, 0.5, 0", "cfg": 1.0, "aura_shift": 1.0,
          },
    "8": {"label": "8 steps", "sub": "Stable",
          "unet": "qwen_image_2.1_turbo_bf16.safetensors", "step_lora": None,
          "sampler": "euler",
          "sigmas": "1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0.0", "cfg": 1.0},
    "25": {"label": "25 steps", "sub": "Best · UC",
           "unet": "qwen-image-2.1-UC-BF16_bf16.safetensors", "step_lora": None,
           "sampler": "euler", "scheduler": "simple", "steps": 25, "cfg": 1.0},
}
DEFAULT_SPEED = "8"
# The two base models the user can choose (Settings, or RunningHub's model library): UC serves 2 and 25 steps,
# Turbo serves 8 steps - as in the user's workflows (qwen_image_2_1_图片编辑+官方提示词增强.json, storyboard).
MODEL_SLOTS = {"uc": {"tiers": ["2", "25"], "default": "qwen-image-2.1-UC-BF16_bf16.safetensors"},
               "turbo": {"tiers": ["8"], "default": "qwen_image_2.1_turbo_bf16.safetensors"}}
TIER_SLOT = {t: k for k, v in MODEL_SLOTS.items() for t in v["tiers"]}
# The colour chain of the user's workflows (LayerStyle Gamma 1 -> ColorTemperature 15 -> Brightness & Contrast
# 1 / 1 / saturation 1.1), the default for every sheet. LayerStyle's temperature +15 makes the picture cooler.
COLOUR_DEFAULT = {"temperature": 15.0, "brightness": 1.0, "contrast": 1.0, "saturation": 1.1, "gamma": 1.0}

# The model slots of Settings / the Setup page (0.17): spec.models key -> (kind of file, default names in order).
# Kind = which files the dropdown lists. A slot left empty uses the first default that is installed.
PE_MODEL = "qwenimage-pe/pe_i2i_heretic-Q4_K_M.gguf"
PE_MMPROJ = "qwenimage-pe/pe_i2i_heretic.mmproj-bf16.gguf"
FACE_CUT_DEFAULTS = ["segformer_b2_clothes", "RMBG/segformer_clothes"]   # folders under models/ (the second = ComfyUI-RMBG's copy)
TEXT_ENCODERS = ["qwen3vl_8b_int8_convrot.safetensors", "qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors"]
VAE = "qwen_image_2.1_vae_bf16.safetensors"
FIXED_LORAS = [
    ("qwen2-1-detailer-v1-elusarcas.safetensors", 0.6),
    ("Qwen2.1_Low_Resolution_Slider_V1-3-3.safetensors", -2.0),
]
# The LoRA list a new sheet starts with (Settings can change, add and remove entries). User 2026-12-04 22:02: detailer
# 0.6 + low-resolution slider -2 on at all three speeds, as in the user's current workflows (2-step body-swap runs of
# 2026-12-04 21:50). Before: detailer 0.7, on at 25 steps only (from the 10-30 "Qwen2.1 image editor.json").
# the pose-cell LoRAs (body swap, consistency) and where to get them; the body swap LoRA is also known under the
# name the user saved it as
POSE_LORA_FILES = ["bfs_body_swap_v1.0_qwen_2.1.safetensors", "Qwen2.1_Anime_consistency.safetensors"]
POSE_LORA_LINKS = {"bfs_body_swap_v1.0_qwen_2.1.safetensors": "https://huggingface.co/Alissonerdx/BFS-Best-Face-Swap",
                   "Qwen2.1_Anime_consistency.safetensors": "https://huggingface.co/WarmBloodAban/Qwen-Image-2.1-LoRAs"}
LORA_ALIASES = {"bfs_body_swap_v1.0_qwen_2.1.safetensors": ["Qwen_2.1 bfs_body_swap_v1.0.safetensors"],
                # the author saved the 2-step LoRA under a longer name (0.14 shipped that name; 0.15 uses the official one)
                "pytorch_lora_weights_v1_5.safetensors": ["Qwqen21 2 step lora v1.5 pytorch_lora_weights_v1_5.safetensors"]}
# 0.17 (user 2026-12-10): every model is a slot the user fills with any file (renamed, other version, int8, GGUF, a
# merge, their own fine-tune). The names here are only what a slot starts with. A LoRA row carries "dep" = its row on
# the Setup page (where to download the official file) and, for the body swap LoRA, "role": "swap".
FIXED_LORA_DEPS = ["lora_detailer", "lora_lowres"]
POSE_LORA_DEPS = ["lora_bfs", "lora_anime"]
DEFAULT_LORAS = [{"file": f, "strength": st, "tiers": ["2", "8", "25"], "on": True, "dep": d}
                 for (f, st), d in zip(FIXED_LORAS, FIXED_LORA_DEPS)] + [
    # user 2026-12-05 23:48 / 23:49: the uncensor LoRA with those two, by default at 8 steps only; 1.0 as in the
    # user's own 8-step setting (outline, 12-04 00:46 "uncensored 1.0")
    {"file": "qwen-image-2.1-uncensored-lora.safetensors", "strength": 1.0, "tiers": ["8"], "on": True, "dep": "lora_uncensored"}] + [
    # the two LoRAs of the cells changed from the first one (pose and side cells), shown in the list (user 2026-12-06
    # 21:14-21:20): on, 1.0, every speed; "cells": "pose" = used only there, never on the first cell or a close-up
    dict({"file": f, "strength": 1.0, "tiers": ["2", "8", "25"], "on": True, "cells": "pose", "dep": d},
         **({"role": "swap"} if d == "lora_bfs" else {}))
    for f, d in zip(POSE_LORA_FILES, POSE_LORA_DEPS)]


def lora_row_meta(file: str) -> dict[str, str]:
    """For a LoRA row saved before 0.17 (no "dep"/"role"): which default row it is, by the name it was saved with -
    only to show the right download link and to know the body swap row; never a check that a file is right."""
    b = os.path.basename(str(file).replace("\\", "/")).lower()
    for l in DEFAULT_LORAS:
        names = [l["file"], RH_LORA_NAMES.get(l["file"], "")] + LORA_ALIASES.get(l["file"], [])
        if b in {os.path.basename(n).lower() for n in names if n}:
            return {k: l[k] for k in ("dep", "role") if k in l}
    return {}
# RunningHub (lists no LoRA files, loads the name it is given): its library names for our files (user 2026-12-06 11:52:
# the names in the user's RH workflow "Qwen2.1 One Click Head Swap"; the slider is RH's V1)
RH_LORA_NAMES = {
    "qwen2-1-detailer-v1-elusarcas.safetensors": "elusarcas-qwen2-1-detailer-v1.safetensors",
    "Qwen2.1_Low_Resolution_Slider_V1-3-3.safetensors": "Qwen-Image-2.1 Low_Resolution_Slider_V1.safetensors",
    "bfs_body_swap_v1.0_qwen_2.1.safetensors": "bfs_body_swap_v1.0_qwen_2.1_3252381.safetensors",
}


def on_cloud() -> bool:
    """True on a server that lists no LoRA and no base-model files (RunningHub, checked 2026-12-06: both lists empty);
    a local install always lists its base models. False in the dry checks."""
    try:
        import folder_paths
        return not any(folder_paths.get_filename_list(k) for k in ("loras", "diffusion_models"))
    except Exception:
        return False


def rh_name(file: str) -> str:
    """On RunningHub our name -> RH's library name; locally an RH name saved on RunningHub -> our name."""
    if on_cloud():
        return RH_LORA_NAMES.get(file, file)
    return {v: k for k, v in RH_LORA_NAMES.items()}.get(file, file)


def default_loras() -> list[dict[str, Any]]:
    """DEFAULT_LORAS, with RunningHub's library names when on RunningHub."""
    return [dict(l, file=rh_name(l["file"]), tiers=list(l["tiers"])) for l in DEFAULT_LORAS]
# The fixed trigger words of the detailer / low-resolution LoRA pair, from the user's "Qwen2.1 image editor.json"
# (CR Prompt Text #16, joined in front of the prompt by CR Text Concatenate #46 with "，"); wording as the user gave
# it on 2026-12-02. A fixed box under the LoRAs in Settings, ticked or not by the user; when ticked it goes in front of
# every prompt (grid passes and HD cells) unchanged.
LORA_TRIGGER = 'Fix damaged pixels, Increase texture details, Improve image texture, Ultra-realistic photos, Authentic portrait photography, Realistic skin, Cool white skin tone, Fair skin texture, Studio lighting, Professional digital portraits, Well-defined facial features, Masterpiece, Clearly visible hair, 64K photo, an ultra-high-resolution photograph captured with a professional DSLR camera, using master-level photographic techniques by a professional photographer. 哑光肌理, 皮肤自然, 高清修复, 皮肤恢复红润血色。去掉脸部和全身皮肤油光. 增加锐化, 去除噪点,'
MAX_REFERENCE_PICTURES = 16   # TextEncodeQwenImage21 has image_1 .. image_16

REF_ROLES = ["face", "outfit", "background", "prop", "pose", "other"]
WARDROBE_SLOTS = ["outfit", "coat", "top", "bottom", "dress", "shoes", "hat", "accessory"]


def norm_slot(v) -> str:
    """A clothing picture's pieces, several allowed (user 2026-12-05 01:52): "top,bottom"; none or 整套 = "outfit"."""
    got = {p.strip() for p in str(v or "").split(",")}
    pieces = [p for p in WARDROBE_SLOTS if p != "outfit" and p in got]
    return ",".join(pieces) or "outfit"


# ----------------------------------------------------------------------------- payload (the panel's state)
@dataclass
class SheetSpec:
    layout: str = "hero4"
    speed: str = DEFAULT_SPEED
    resolution: str = "1440p"
    upscaler: str = "vosr2"
    background: str = "light"
    pose: str = "Neutral"
    character: str = ""
    labels: bool = True
    adult: bool = False
    seed: int = 0
    colour: dict[str, float] = field(default_factory=lambda: dict(COLOUR_DEFAULT))          # temperature / brightness / contrast / saturation / gamma
    loras: list[dict[str, Any]] = field(default_factory=lambda: default_loras())
    lora_trigger: str = LORA_TRIGGER                                 # Settings: the fixed trigger words box
    trigger_on: bool = True                                          # Settings: its tick
    detail_pass: bool = True                                         # VOSR2 1x on every HD cell (user's workflows)
    extra_prompt: str = ""                                          # the user's extra words for the whole sheet
    pe_plan: int = -1                                               # enhancer plan length: -1 (no limit, default since 0.16, user 2026-12-09 22:30), 800, 400
    pe_think: bool = True                                           # enhancer thinks first (Settings, user 04:03)
    pe_unload: bool = True                                          # unload the prompt enhancer after each cell (Settings, user 2026-12-05 02:22)
    export_refmod: bool = False                                     # also save the cells as an H3 RefMod (character)
    upscale: dict[str, Any] | None = None                          # {run}: the 4K button on a 1440p result (user 05:17)
    redo: dict[str, Any] | None = None                             # {run, index}: redo one cell's HD of a saved run
    refs: list[dict[str, Any]] = field(default_factory=list)       # {file, role, note, enabled}
    wardrobe: dict[str, Any] = field(default_factory=dict)         # slot -> {name, file, thing, use}
    prop: dict[str, Any] | None = None                             # {name, file, thing, use}
    cells: dict[str, dict[str, Any]] = field(default_factory=dict) # cell id -> {expression, extra}
    models: dict[str, str] = field(default_factory=dict)           # the slots the user filled (MODEL_KEYS); empty = the default file

    def layout_obj(self) -> Layout:
        return LAYOUTS[self.layout]


def parse_payload(raw: Any) -> tuple[SheetSpec, list[str]]:
    """Read the panel's JSON. Unknown or broken values fall back to defaults with a warning, never an exception:
    a sheet that cannot be read must still say why in the report."""
    warnings: list[str] = []
    data: dict[str, Any] = {}
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                warnings.append("Panel data is not an object; defaults used.")
                data = {}
        except json.JSONDecodeError as e:
            warnings.append(f"Panel data could not be read ({e.msg}); defaults used.")
    spec = SheetSpec()

    def pick(key, allowed, default):
        v = data.get(key, default)
        if v not in allowed:
            warnings.append(f"Unknown {key} '{v}'; using '{default}'.")
            return default
        return v

    spec.layout = pick("layout", LAYOUTS, spec.layout)
    spec.speed = str(pick("speed", SPEEDS, spec.speed))
    spec.resolution = pick("resolution", RESOLUTIONS, spec.resolution)
    spec.upscaler = pick("upscaler", UPSCALERS, spec.upscaler)
    spec.background = pick("background", BACKGROUNDS, spec.background)
    spec.pose = pick("pose", POSES, spec.pose)
    spec.character = str(data.get("character", "") or "")[:80]
    spec.labels = bool(data.get("labels", True))
    spec.adult = bool(data.get("adult", False))
    try:
        spec.seed = int(data.get("seed", 0)) & 0xFFFFFFFFFFFFFFFF
    except (TypeError, ValueError):
        warnings.append("Seed is not a number; using 0.")
    if spec.layout_obj().adult and not spec.adult:
        warnings.append("The adult layout is chosen but the Adult (18+) switch is off; using Hero + 4.")
        spec.layout = "hero4"

    refs = data.get("refs", [])
    if isinstance(refs, list):
        for r in refs:
            if not isinstance(r, dict):
                continue
            lib = r.get("library") if r.get("library") in ("pose", "costume") else ""
            lib_id = str(r.get("lib_id") or "").strip()
            if lib_id and not all(ch.isalnum() or ch in "-_" for ch in lib_id):
                lib, lib_id = "", ""
            file = str(r.get("file") or "")
            if not file and not (lib and lib_id):
                continue
            role = r.get("role", "other")
            slot = norm_slot(r.get("slot", "outfit"))
            item = {"file": file, "role": role if role in REF_ROLES else "other",
                    "note": str(r.get("note", ""))[:300], "enabled": bool(r.get("enabled", True)),
                    "slot": slot}
            if lib and lib_id:
                item["library"] = lib
                item["lib_id"] = lib_id
            spec.refs.append(item)
    if isinstance(data.get("colour"), dict):
        lim = {"temperature": (-100, 100), "brightness": (0.5, 1.5), "contrast": (0.5, 1.5),
               "saturation": (0, 2), "gamma": (0.5, 2)}
        for k, (lo, hi) in lim.items():
            try:
                if k in data["colour"]:
                    spec.colour[k] = min(hi, max(lo, float(data["colour"][k])))
            except (TypeError, ValueError):
                pass
    # RefMod export is hidden on RunningHub (user 2026-12-06 11:52): it is written to models/refmods/ there, out of reach
    spec.export_refmod = bool(data.get("exportRefmod", False)) and not on_cloud()
    spec.pe_unload = bool(data.get("peUnload", True))
    try:
        spec.pe_plan = int(data.get("pePlan", -1))
    except (TypeError, ValueError):
        spec.pe_plan = -1
    if spec.pe_plan not in (-1, 800, 400):
        spec.pe_plan = -1
    spec.pe_think = bool(data.get("peThink", True))
    up = data.get("upscale")
    spec.upscale = {"run": str(up["run"])} if isinstance(up, dict) and up.get("run") else None
    spec.extra_prompt = str(data.get("extraPrompt", "") or "").strip()[:1500]
    spec.detail_pass = bool(data.get("detailPass", True))
    spec.trigger_on = bool(data.get("triggerOn", True))
    if isinstance(data.get("loraTrigger"), str):
        spec.lora_trigger = data["loraTrigger"].strip()[:2000]
    if isinstance(data.get("loras"), list):   # Settings: {file, strength, tiers, on}
        spec.loras = []
        for l in data["loras"][:12]:
            if not isinstance(l, dict) or not str(l.get("file", "")).strip():
                continue
            try:
                stv = max(-10.0, min(10.0, float(l.get("strength", 1.0))))
            except (TypeError, ValueError):
                stv = 1.0
            tiers = [t for t in (l.get("tiers") or list(SPEEDS)) if t in SPEEDS]
            # the detailer LoRA is 0.6 (user 2026-12-04 22:02); sheets saved before still carry the old 0.7 (user 12-05 10:06)
            if "qwen2-1-detailer-v1-elusarcas" in str(l["file"]).lower() and abs(stv - 0.7) < 1e-9:
                stv = 0.6
            row = {"file": rh_name(str(l["file"])), "strength": stv, "tiers": tiers, "on": bool(l.get("on", True))}
            if l.get("cells") == "pose":   # a pose-cell LoRA row (user 2026-12-06 21:20)
                row["cells"] = "pose"
            meta = {k: str(l[k]) for k in ("dep", "role") if l.get(k)} if (l.get("dep") or l.get("role")) else lora_row_meta(l["file"])
            row.update(meta)
            spec.loras.append(row)
    rd = data.get("redo")
    if isinstance(rd, dict) and rd.get("run") and isinstance(rd.get("index"), int):
        spec.redo = {"run": str(rd["run"]), "index": int(rd["index"]), "rewrite": bool(rd.get("rewrite"))}
    if isinstance(data.get("wardrobe"), dict):
        spec.wardrobe = {k: v for k, v in data["wardrobe"].items() if k in WARDROBE_SLOTS and isinstance(v, dict)}
        if spec.wardrobe.get("outfit") and (spec.wardrobe.get("top") or spec.wardrobe.get("bottom")):
            warnings.append("A full outfit and a top / bottom were both picked; the full outfit wins.")
            spec.wardrobe.pop("top", None)
            spec.wardrobe.pop("bottom", None)
    if isinstance(data.get("prop"), dict) and data["prop"].get("file"):
        spec.prop = data["prop"]
    if isinstance(data.get("cells"), dict):
        views = {c.id: c.view for c in spec.layout_obj().cells}
        spec.cells = {}
        for k, v in data["cells"].items():
            if k not in views or not isinstance(v, dict):
                continue
            v = dict(v)
            if not takes_expr(views[k], v):            # an expression only where a face can be seen
                for f in ("expr", "extra", "strength", "tune"):
                    v.pop(f, None)
            if views[k] not in POSE_VIEWS:             # a pose only on a whole-body cell
                v.pop("pose", None)
            elif v.get("pose"):
                # a pose id that is not in the bundled library (a sheet saved when the Poses page still read
                # PoseAtlas, e.g. full_sexy_P031) is dropped: Run stopped with "Pose ... was not found" (2026-12-04)
                from . import poses as PZ
                if not PZ.find(str(v["pose"])):
                    v.pop("pose", None)
            if v:
                spec.cells[k] = v
    if isinstance(data.get("models"), dict):
        spec.models = {k: str(v) for k, v in data["models"].items() if isinstance(v, str)}

    used = sum(1 for r in spec.refs if r["enabled"]) + len(spec.wardrobe) + (1 if spec.prop else 0)
    if used > MAX_REFERENCE_PICTURES:
        warnings.append(f"{used} pictures are in use but Qwen Image 2.1 takes {MAX_REFERENCE_PICTURES}; "
                        f"the extra ones are left out.")
    return spec, warnings


def sheet_size(layout: Layout, long_edge: int, align: int = 16) -> tuple[int, int]:
    """Whole-sheet size for a long edge, aligned to `align` px."""
    a = layout.sheet_aspect()
    w, h = (long_edge, long_edge / a) if a >= 1 else (long_edge * a, long_edge)
    return max(align, int(round(w / align)) * align), max(align, int(round(h / align)) * align)


def cell_canvas(layout: Layout, long_edge: int, align: int = 16) -> tuple[int, int]:
    """One cell drawn on its own: the panel's resolution as the cell's long edge, with the cell's shape
    (user 2026-12-04 22:19: every cell at the resolution picked, not the whole sheet)."""
    return sheet_size(layout, long_edge, align)


# the framing a cell is cut to from its whole-body picture: the layout's (Head 2x2, Expressions) or the view's own
VIEW_CROP = {"bust": "bust", "portrait": "portrait"}
# crops smaller than their place on the sheet are enlarged with VOSR2 (user 2026-12-05 10:12): bust about 2.6x,
# portrait about 2x at 1440p; the half body is larger than its cell and is not enlarged
CROP_UPSCALE = {"bust": 3, "portrait": 2,
                # close-up pieces: VOSR2 x4, then down to the cell (user 2026-12-05 11:35-11:42)
                "eyes": 4, "mouth": 4, "hands": 4, "feet": 4, "breasts": 4, "groin": 4, "face": 4, "butt": 4}


def cell_crop(layout: "Layout", view: str) -> str:
    return layout.crop or VIEW_CROP.get(view, "")


def full_canvas(long_edge: int, align: int = 16) -> tuple[int, int]:
    """The whole-body picture a cropped cell is cut from: 9:16 at the panel's resolution (1440x2560 at 1440p)."""
    return max(align, round(long_edge * 9 / 16 / align) * align), long_edge


GRID_MEGAPIXELS = 2.1   # stage A canvas, as in the user's Qwen editor workflow (Resolution Selector 2.1 MP)


def grid_size(layout: Layout, megapixels: float = GRID_MEGAPIXELS, align: int = 16) -> tuple[int, int]:
    """Stage A canvas: about `megapixels`, with the sheet's aspect."""
    a = layout.sheet_aspect()
    px = megapixels * 1_000_000
    w, h = (px * a) ** 0.5, (px / a) ** 0.5
    return max(align, int(round(w / align)) * align), max(align, int(round(h / align)) * align)


def layout_rects(layout: Layout, width: int, height: int, gutter: int = 0, top: int = 0) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of every cell on a canvas, in cell order. Columns follow col_weights, rows are equal;
    `gutter` px between and around cells, `top` px kept free above the grid (for the name strip)."""
    cw = width - gutter * (layout.cols + 1)
    rh = (height - top - gutter * (layout.rows + 1)) / layout.rows
    tot = sum(layout.col_weights)
    xs = [gutter]
    for wgt in layout.col_weights:
        xs.append(xs[-1] + cw * wgt / tot + gutter)
    out = []
    for c in layout.cells:
        r0, c0, r1, c1 = c.area
        x = xs[c0]
        x2 = xs[c1] - gutter
        y = top + gutter + r0 * (rh + gutter)
        y2 = top + gutter + r1 * (rh + gutter) - gutter
        out.append((int(round(x)), int(round(y)), int(round(x2 - x)), int(round(y2 - y))))
    return out


def public_meta() -> dict[str, Any]:
    """Everything the panel needs to draw its cards, in one call."""
    return {
        "layouts": [l.to_public() for l in LAYOUTS.values()],
        "poses": POSES,
        "backgrounds": [{"id": k, **v} for k, v in BACKGROUNDS.items()],
        "resolutions": [{"id": k, **v} for k, v in RESOLUTIONS.items()],
        "upscalers": UPSCALERS,
        "speeds": [{"id": k, "label": v["label"], "sub": v["sub"]} for k, v in SPEEDS.items()],
        "refRoles": REF_ROLES,
        "wardrobeSlots": WARDROBE_SLOTS,
        "maxPictures": MAX_REFERENCE_PICTURES,
        "poseViews": list(POSE_VIEWS),
        "exprViews": list(EXPR_VIEWS),
        "tuneGroups": _tune_groups(),
        "loraTrigger": LORA_TRIGGER,
        "colourDefault": COLOUR_DEFAULT,
        "modelSlots": {k: {"tiers": v["tiers"], "default": v["default"]} for k, v in MODEL_SLOTS.items()},
    }
