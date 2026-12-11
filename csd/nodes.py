"""The node. Everything the user sets lives in the panel; the panel writes it into the hidden `sheet_data` text,
so a saved workflow (locally or on RunningHub) carries the whole sheet with it.

The node expands into ComfyUI's own nodes (stage A grid in one pass -> B split -> C HD per cell -> E assemble),
so VRAM handling, low-VRAM offload, progress and Cancel are ComfyUI's own.
"""
from __future__ import annotations

import json
import os
from typing import Any

from . import imaging as IM
from . import models as M
from . import prompts as P
from . import spec as S
from .version import NAME, TAG, VERSION

CATEGORY = "MiniMax H3/H3MD/Character Sheet"


def _tier_loras(found: dict, speed: str) -> list[dict]:
    """The Settings LoRAs that apply at this speed and are installed."""
    return [l for l in found["loras"] if l["on"] and speed in l["tiers"] and l["found"] and l.get("cells") != "pose"]


def build_report(spec: S.SheetSpec, warnings: list[str], found: dict[str, Any]) -> str:
    lay = spec.layout_obj()
    w, h = S.sheet_size(lay, S.RESOLUTIONS[spec.resolution]["long_edge"])
    tier = found["tiers"][spec.speed]
    lines = [f"{NAME} v{VERSION}",
             f"Layout: {lay.name} · {len(lay.cells)} cells · sheet {w}x{h}"
             + (f" (upscaled with {spec.upscaler})" if spec.resolution == "4K" else ""),
             f"Speed: {S.SPEEDS[spec.speed]['label']} · base model: {tier['unet'] or 'NOT FOUND'}",
             f"Text encoder: {found['clip'] or 'NOT FOUND'} · VAE: {found['vae'] or 'NOT FOUND'}",
             "LoRAs: " + (", ".join(f"{os.path.basename(l['found'])}@{l['strength']}" for l in _tier_loras(found, spec.speed))
                          or "none at this speed")
             + "".join(f" · {l['file']} not found, skipped" for l in found["loras"]
                       if l["on"] and spec.speed in l["tiers"] and not l["found"] and l.get("cells") != "pose"),
             f"References: {sum(1 for r in spec.refs if r['enabled'])} · wardrobe items: {len(spec.wardrobe)}"
             + (f" · prop: {spec.prop.get('name', '?')}" if spec.prop else "")]
    for wmsg in warnings:
        lines.append(f"Warning: {wmsg}")
    return "\n".join(lines)


BODY_VIEWS = tuple(v for v in S.POSE_VIEWS if v != "portrait")


def crop_only(L) -> set[int]:
    """Cells not drawn but cut from the base picture: a bust when the layout has a whole-body cell (Hero + 4)."""
    if not any(c.view in BODY_VIEWS for c in L.cells):
        return set()
    return {i for i, c in enumerate(L.cells) if c.view == "bust"}


def plan_sizes(spec: S.SheetSpec) -> dict[str, Any]:
    """What will actually run (the user's rule: check this before any GPU run). Pure, no GPU."""
    L = spec.layout_obj()
    res = S.RESOLUTIONS[spec.resolution]
    native = S.RESOLUTIONS[res.get("upscale_from", spec.resolution)]["long_edge"]
    sw, sh = S.sheet_size(L, native)
    gutter = max(4, round(max(sw, sh) * 0.008))
    rects = S.layout_rects(L, sw, sh, gutter=gutter)
    cells = [(c.id, w, h) for c, (_, _, w, h) in zip(L.cells, rects)]
    # every cell drawn on its own from the original pictures, all with the same seed, at the resolution picked
    # in the panel (the cell's long edge), with the cell's own shape; the picture is used as it comes out
    # (user 2026-12-04 22:16 / 22:18 / 22:19: no grid, no cut, no HD loop, nothing drawn first and fed back in)
    # a cell cut from a whole body is drawn as a whole body, 9:16 (user 2026-12-05 08:24); the bust of Hero + 4 is not
    # drawn at all: it is cut from the base, the front whole-body cell (user 08:24 "要胸像就取胸像")
    cut_only = crop_only(L)
    passes = [(one, [i], S.full_canvas(native) if S.cell_crop(L, L.cells[i].view) else S.cell_canvas(one, native))
              for i, one in ((i, S.single_cell_layout(L, i)) for i in range(len(L.cells))) if i not in cut_only]
    # pose board: a cell without a pose is not drawn and stays empty on the sheet (user 2026-12-05 02:13)
    empty = [i for i, c in enumerate(L.cells) if L.pose_board and not (spec.cells.get(c.id) or {}).get("pose")]
    passes = [p for p in passes if p[1][0] not in empty]
    if L.special_base:   # close-up boards: one base (adult: + a back view for the buttocks), cells cut from them
        passes = [(S.single_cell_layout(L, 0), [0], S.full_canvas(native))] +             ([(S.single_cell_layout(L, 2), [2], S.full_canvas(native))] if L.special_base == "adult" else [])
    return {"sheet": (sw, sh), "grid": passes[0][2] if passes else None, "passes": passes, "cells": cells,
            "runs": len(passes), "empty": empty,
            "final": S.sheet_size(L, res["long_edge"]) if spec.resolution == "4K" else (sw, sh)}


# A cell with a pose from the bundled library is drawn the user's way (2026-12-04 21:50): one step from three original
# pictures - <image1> = the pose mannequin at its own size, <image2> = the character picture at 0.59 MP, <image3>... =
# the clothing pictures as they are - with the body-swap LoRA, resolution 0, the latent taken from the encoder and
# the plain sentence of P.pose_swap_prompt. Nothing is drawn first and fed back in.
# The prompt enhancer: since 0.16 the sheet's own (csd/pe.py, node CSDEnhance) instead of ComfyUI-Prompt-Enhancer's
# nodes - same GGUF model files (qwenimage-pe/pe_i2i_heretic-Q4_K_M.gguf + mmproj), the official system prompt, thinking
# on and plan length not limited by default (user 2026-12-05 01:38, 2026-12-09 22:30).


class _PEJobs:
    """The CSDEnhance nodes of one sheet. The first cell (and any cell not changed from it) gets its own node; the
    changed cells share one node, filled in while the graph is built, so they are written side by side. Every
    single node is told how many cells the shared node will hold, so the enhancer is loaded once at the right
    size (`reserve`)."""

    def __init__(self, settings: dict):
        self.settings = dict(settings)
        self.node, self.jobs, self.slots, self.singles = None, [], [], []

    def _settings(self) -> str:
        return json.dumps({**self.settings, "reserve": max(1, len(self.jobs))})

    def _refresh(self):
        for n in self.singles + ([self.node] if self.node is not None else []):
            n.set_input("settings", self._settings())

    def single(self, g, request: str, imgs: list, cell: int):
        n = g.node("CSDEnhance", jobs=json.dumps([{"request": request, "images": list(range(1, len(imgs) + 1)),
                                                    "cell": cell + 1}], ensure_ascii=False),
                   settings=self._settings(), **{f"image_{k}": v for k, v in enumerate(imgs, start=1)})
        self.singles.append(n)
        self._refresh()
        return n.out(0)

    def add(self, g, request: str, imgs: list, cell: int):
        if self.node is None:
            self.node = g.node("CSDEnhance", jobs="[]", settings=self._settings())
        nums = []
        for v in imgs:   # a picture several cells use (the first cell, the face cut) goes in once
            k = next((j for j, s in enumerate(self.slots, start=1) if s == v), 0)
            if not k:
                self.slots.append(v)
                k = len(self.slots)
                self.node.set_input(f"image_{k}", v)
            nums.append(k)
        self.jobs.append({"request": request, "images": nums, "cell": cell + 1})
        self.node.set_input("jobs", json.dumps(self.jobs, ensure_ascii=False))
        self._refresh()
        return self.node.out(len(self.jobs) - 1)


SWAP_REF_MP = 0.59
# the cells changed from the first one that get one more picture = the face picture cut to hair + face (user
# 2026-12-06 21:16-21:20): pose cells and the side views; the back view does not (no face is seen)
FACE_CUT_VIEWS = ("full_profile_left", "full_45_right", "head_45_right", "head_45_left", "head_profile_left")


def _lora_link(row: dict) -> str:
    """Where the recommended file of a LoRA row is downloaded (its Setup row), for messages."""
    from . import deps as D
    d = D.by_id(row.get("dep", "")) if row.get("dep") else None
    return (D.page_url(d) or "") if d else ""


def _pose_loras(found: dict, speed: str) -> tuple[list[tuple[str, float]], list[dict]]:
    """The pose-cell LoRA rows of Settings (cells == "pose") ticked for this speed: ([(file, strength)] found,
    [rows] whose slot is empty). Shown and switched in the LoRA list (user 2026-12-06 21:14-21:20)."""
    got, miss = [], []
    for l in found["loras"]:
        if l.get("cells") == "pose" and l["on"] and speed in l["tiers"]:
            (got.append((l["found"], float(l["strength"]))) if l["found"] else miss.append(l))
    return got, miss


def _scale_mp(g, image, mp: float):
    kw = {"image": image, "upscale_method": "lanczos", "megapixels": mp}
    try:   # newer ComfyUI: one more required input
        import nodes as _n
        if "resolution_steps" in (_n.NODE_CLASS_MAPPINGS["ImageScaleToTotalPixels"].INPUT_TYPES().get("required") or {}):
            kw["resolution_steps"] = 1
    except Exception:
        pass
    return g.node("ImageScaleToTotalPixels", **kw).out(0)


HD_MEGAPIXELS = 2.5   # the user's storyboard workflow: every cell redrawn on a full 2.5 MP canvas


def hd_canvas(w: int, h: int) -> tuple[int, int]:
    """The HD canvas of a cell: 2.5 MP with the cell's shape, multiples of 16."""
    a = w / h
    H = (HD_MEGAPIXELS * 1_000_000 / a) ** 0.5
    return int(round(H * a / 16)) * 16, int(round(H / 16)) * 16


def _hd_cell(g, clip, vae, tier, model, crop, extra: str, w: int, h: int, seed: int, trigger: str = ""):
    """Stage C for one cell, as the user's storyboard workflow does it: the cell is the only picture, drawn on a
    full 2.5 MP canvas (EmptyLatentImage), then enlarged 1.05x and centre-cropped back (removes the gutter edge)."""
    W, H = hd_canvas(w, h)
    e = g.node("TextEncodeQwenImage21", clip=clip, vae=vae, prompt=P.with_trigger(P.hd_prompt(extra), trigger), negative_prompt="",
               resolution=1024, **{"images.image_1": crop})
    lat = g.node("EmptyLatentImage", width=W, height=H, batch_size=1).out(0)
    img = g.node("VAEDecode", samples=_sample(g, tier, model, e.out(0), e.out(1), lat, seed), vae=vae).out(0)
    img = g.node("ImageScaleBy", image=img, upscale_method="nearest-exact", scale_by=1.05).out(0)
    return g.node("CenterCropImages", images=img, width=W, height=H).out(0)


def upscaler_build(kind: str) -> str | None:
    """Which build of an upscaler runs: "te" when a TE-Speed build is installed (the author's own machine, user
    2026-12-08: "I use the TE build myself"), else "official" (what is shipped and documented), else None."""
    if M.node_available(S.TE_UPSCALER_NODES[kind]):
        return "te"
    if M.node_available(S.UPSCALER_NODES[kind]):
        return "official"
    return None


class _Up:
    """The detail pass (factor 1) and 4K: every HD cell through the chosen upscaler (loaded once per run).
    Shipped: the official builds (ComfyUI-VOSR2, ComfyUI's own SeedVR2 nodes); a TE-Speed build is used instead only on
    a machine that has it installed (the author's). Settings of the official graphs: ComfyUI-VOSR2's node defaults with the tiles the TE graph used
    (512 / 32, VAE 1024 / 32); SeedVR2 as ComfyUI's own blueprint "Upscale Video (SeedVR2 3B Int8)" (VAE tiles 512 /
    128 / 64 / 8, KSampler 1 step euler simple cfg 1) with the TE graph's lab colour match."""

    def __init__(self, g, kind: str, factor: float, over: dict | None = None):
        self.g, self.kind, self.factor, self.m, self.over = g, kind, factor, None, over   # over = the model slots (0.17)
        self.build = upscaler_build(kind)
        # factor 1 = the user's detail pass (VOSR2 at scale 1 after the colour chain in their workflows)

    def _scale(self) -> int:
        import math
        return 1 if self.factor <= 1 else max(2, math.ceil(self.factor))

    def __call__(self, img, w: int, h: int, seed: int):
        g = self.g
        if self.kind == "vosr2" and self.build == "official":
            if self.m is None:
                self.m = (g.node("VOSR2ModelLoader", model="VOSR2", dtype="default").out(0),)
            return g.node("VOSR2Upscale", model=self.m[0], image=img, upscale=self._scale(), seed=seed % 2 ** 32,
                          color_alignment="wavelet", tile_size=512, tile_overlap=32, vae_tile_size=1024,
                          vae_tile_overlap=32).out(0)
        if self.kind == "vosr2":
            if self.m is None:
                self.m = (g.node("TESpeedVOSR2Loader", model_bundle="VOSR2", precision="auto", memory_policy="auto",
                                 torch_compile=False, vae_encode_amp=False).out(0),
                          g.node("TESpeedVOSR2Settings", quality_profile="speed", tile_strategy="auto", tile_size=512,
                                 tile_overlap=32, vae_tile_size=1024, vae_tile_overlap=32, image_batch=1,
                                 frame_batch=2, dino_batch=2, temporal_cache=False, cache_threshold=0.003,
                                 cache_refresh=4, memory_policy="auto", color_alignment="wavelet").out(0))
            return g.node("TESpeedVOSR2Image", model=self.m[0], images=img, scale=self._scale(),
                          seed=seed % 2 ** 32, settings=self.m[1]).out(0)
        long_edge = int(round(max(w, h) * self.factor / 16)) * 16
        if self.build == "official":
            if self.m is None:
                self.m = (g.node("UNETLoader", unet_name=M.seedvr2_file("dit", self.over), weight_dtype="default").out(0),
                          g.node("VAELoader", vae_name=M.seedvr2_file("vae", self.over)).out(0))
            model, vae = self.m
            k = long_edge / max(w, h)
            rs = g.node("ImageScale", image=img, upscale_method="lanczos", width=int(round(w * k / 2)) * 2,
                        height=int(round(h * k / 2)) * 2, crop="disabled").out(0)
            pre = g.node("SeedVR2Preprocess", resized_images=rs).out(0)
            lat = g.node("VAEEncodeTiled", pixels=pre, vae=vae, tile_size=512, overlap=128, temporal_size=64,
                         temporal_overlap=8).out(0)
            cond = g.node("SeedVR2Conditioning", model=model, vae_conditioning=lat)
            smp = g.node("KSampler", model=model, seed=seed % 2 ** 32, steps=1, cfg=1.0, sampler_name="euler",
                         scheduler="simple", positive=cond.out(0), negative=cond.out(1), latent_image=lat,
                         denoise=1.0).out(0)
            dec = g.node("VAEDecodeTiled", samples=smp, vae=vae, tile_size=512, overlap=128, temporal_size=64,
                         temporal_overlap=8).out(0)
            return g.node("SeedVR2PostProcessing", images=dec, original_resized_images=rs,
                          color_correction_method="lab").out(0)
        if self.m is None:
            ld = g.node("TESpeedSeedVR2Loader", dit_name="seedvr2_ema_3b_fp8_e4m3fn.safetensors",  # te-own-build
                        vae_name="ema_vae_fp16.safetensors")  # te-own-build: the author's machine only, never shipped
            self.m = (ld.out(0), ld.out(1))
        return g.node("TESpeedSeedVR2Integrated", model=self.m[0], vae=self.m[1], images=img,
                      max_long_edge=long_edge, seed=seed % 2 ** 32, steps=1,
                      processing_control_value=0.0, mode="balanced", color_correction_method="lab",
                      attention_backend="sage", vae_tiling="auto", vae_tile_size=512, vae_tile_overlap=64,
                      video_batch_size=0, temporal_overlap=1, vram_budget_gb=0.0, spatial_window_batch=0).out(0)


def _cell(g, clip, vae, tier, model, crop, view: str, cfg: dict, w: int, h: int, seed: int, up=None, trigger=""):
    """One cell after the cut: the expression (face views only), the HD redraw with the expression's words and
    the user's words, then the 4K upscale."""
    import json as _json
    from . import expressions as X
    if cfg.get("expr") and S.takes_expr(view, cfg):
        crop = g.node("CSDExpression", image=crop, recipe=_json.dumps(cfg)).out(0)
    out = _hd_cell(g, clip, vae, tier, model, crop, X.prompt_words(cfg) if (cfg.get("expr") or cfg.get("extra")) else "",
                   w, h, seed, trigger)
    out = g.node("CSDRGB", image=out).out(0)
    return up(out, w, h, seed) if up else out


def _detail(spec):
    """The VOSR2 1x detail pass of the user's workflows, when on and installed (4K upscales with VOSR2 anyway)."""
    return spec.detail_pass and spec.resolution != "4K" and upscaler_build("vosr2") is not None


def _model_chain(g, tier: dict, found_tier: dict, loras: list[dict], swap: str | None = None, extra=(), trunk=None):
    """UNET -> QwenImage21Cache -> Sage attention (when KJNodes is there) -> speed LoRA -> Settings LoRAs ->
    AuraFlow: the order of the user's qwen_image_2_1_图片编辑+官方提示词增强.json. `trunk` = a UNET -> Cache -> Sage
    already in the graph, shared so the base model is loaded once (review 2026-12-06)."""
    m = trunk if trunk is not None else _model_trunk(g, found_tier)
    return _model_tail(g, m, found_tier, loras, swap, extra)


def _model_trunk(g, found_tier: dict):
    """UNET -> QwenImage21Cache -> Sage attention."""
    if M.is_gguf(found_tier["unet"]):   # a GGUF base model (small cards): ComfyUI-GGUF's loader
        if not M.node_available([M.GGUF_LOADER]):
            raise RuntimeError(f"{TAG} {found_tier['unet']} is a GGUF model: install ComfyUI-GGUF (ComfyUI Manager), "
                               f"or pick a .safetensors model in Settings.")
        m = g.node(M.GGUF_LOADER, unet_name=found_tier["unet"]).out(0)
    else:
        m = g.node("UNETLoader", unet_name=found_tier["unet"], weight_dtype="default").out(0)
    m = g.node("QwenImage21Cache", model=m, device="auto", dtype="default").out(0)
    if M.node_available(["PathchSageAttentionKJ"]):
        m = g.node("PathchSageAttentionKJ", model=m, sage_attention="auto", allow_compile=False).out(0)
    return m


def _model_tail(g, m, found_tier: dict, loras: list[dict], swap: str | None = None, extra=()):
    """trunk -> (body swap) -> (pose-cell LoRAs) -> speed LoRA -> Settings LoRAs."""
    if swap:   # the body-swap LoRA, in front of the speed LoRA (the order of the tests of 2026-12-04)
        m = g.node("LoraLoaderModelOnly", model=m, lora_name=swap, strength_model=1.0).out(0)
    for name, st in extra:   # cells changed from the first one: the pose-cell LoRA rows of Settings (user 2026-12-06 21:20)
        m = g.node("LoraLoaderModelOnly", model=m, lora_name=name, strength_model=st).out(0)
    if found_tier.get("step_lora"):
        m = g.node("LoraLoaderModelOnly", model=m, lora_name=found_tier["step_lora"], strength_model=1.0).out(0)
    for l in loras:
        if l["found"]:
            m = g.node("LoraLoaderModelOnly", model=m, lora_name=l["found"], strength_model=float(l["strength"])).out(0)
    return m


def _finish(g, tier: dict, m):
    """AuraFlow shift last (after the ControlNet), as in the user's workflow."""
    if tier.get("aura_shift") is not None:
        m = g.node("ModelSamplingAuraFlow", model=m, shift=float(tier["aura_shift"])).out(0)
    return m


def _sample(g, tier: dict, model, pos, neg, latent, seed: int):
    if "sigmas" in tier:
        sampler = g.node("KSamplerSelect", sampler_name=tier["sampler"]).out(0)
        sigmas = g.node("ManualSigmas", sigmas=tier["sigmas"]).out(0)
        return g.node("SamplerCustom", model=model, add_noise=True, noise_seed=seed, cfg=float(tier["cfg"]),
                      positive=pos, negative=neg, sampler=sampler, sigmas=sigmas, latent_image=latent).out(0)
    return g.node("KSampler", model=model, seed=seed, steps=int(tier["steps"]), cfg=float(tier["cfg"]),
                  sampler_name=tier["sampler"], scheduler=tier["scheduler"], positive=pos, negative=neg,
                  latent_image=latent, denoise=1.0).out(0)


IMAGE_INPUTS = {
    "face": "The character's face picture. When connected it replaces the panel's face picture (RunningHub upload).",
    "outfit": "A full outfit picture. When connected it replaces the panel's outfit picture.",
    "background": "A background picture (used when Background is set to the picture).",
    "prop": "A prop picture.",
    "pose": "A pose picture (any figure in the pose). When connected it replaces the pose picked on the Poses page.",
}


def _resolve_library_refs(spec) -> None:
    """Fill lib_path for refs that point at a bundled pose or costume picture."""
    from . import poses as PZ
    from . import wardrobe as W
    for r in spec.refs:
        if r.get("lib_path"):
            continue
        if r.get("library") == "pose" and r.get("lib_id"):
            r["lib_path"] = PZ.full_path(r["lib_id"])
        elif r.get("library") == "costume" and r.get("lib_id"):
            r["lib_path"] = W.costume_full_path(r["lib_id"])
            item = W.find_costume(r["lib_id"]) or {}
            if not (r.get("note") or "").strip():   # the outfit's own list of garments, for the prompt
                r["note"] = item.get("note", "")
            if item.get("zh_pieces"):   # the pieces in the user's plain words (posed cells' sentence)
                r["zh_pieces"] = item["zh_pieces"]


def _load_ref(g, r):
    """Wire a reference picture: a connected input, a bundled library file, or a LoadImage from input/."""
    if r.get("link"):
        return r["link"]
    if r.get("lib_path"):
        return g.node("CSDLoadLibraryImage", path=r["lib_path"]).out(0)
    return g.node("LoadImage", image=r["file"]).out(0)


def _use_pose(spec) -> None:
    """Every pose dropped on a whole-body cell goes in as one more numbered reference picture, loaded from
    this package's bundled pose library (one picture per different pose). A pose picture connected from
    outside (RunningHub) is used for every whole-body cell without a pose of its own."""
    from . import poses as PZ
    L = spec.layout_obj()
    ids = []
    for c in L.cells:
        pid = (spec.cells.get(c.id) or {}).get("pose")
        if c.view in S.POSE_VIEWS and pid and pid not in ids:
            ids.append(pid)
    if not ids:
        return
    for pid in ids:
        path = PZ.full_path(pid)
        if not path:
            raise RuntimeError(f"{TAG} Pose {pid} was not found in the pose library (bundled or PoseAtlas).")
        spec.refs.append({"file": "", "role": "pose", "note": "", "enabled": True, "slot": "outfit",
                          "library": "pose", "lib_id": pid, "lib_path": path,
                          "words": PZ.pose_words(pid), "standing": PZ.is_standing(pid)})


def _use_links(spec, links: dict) -> None:
    """Connected picture inputs (RunningHub) take the place of the panel's pictures of the same role; the panel's
    note for that role (accessories to bring over, how a prop is held) is kept."""
    for role in IMAGE_INPUTS:
        link = links.get(f"image_{role}")
        if not (isinstance(link, list) and len(link) == 2):
            continue
        old = [r for r in spec.refs if r["role"] == role and r["enabled"]]
        spec.refs = [r for r in spec.refs if not (r["role"] == role and r["enabled"])]
        spec.refs.append({"file": "", "role": role, "note": old[0]["note"] if old else "", "enabled": True,
                          "slot": old[0].get("slot", "outfit") if old else "outfit", "link": link})


def export_graph(graph: dict) -> dict:
    """The graph that runs, as a ComfyUI API-format workflow with plain numbered nodes (drag it into ComfyUI to see
    and check every node). The sheet node's own options are left out of it."""
    import copy
    ids = {k: str(i) for i, k in enumerate(graph, start=1)}
    out, extern = {}, {}
    for k, n in graph.items():
        n = copy.deepcopy(n)
        for name, v in list(n["inputs"].items()):
            if isinstance(v, list) and len(v) == 2 and v[0] in ids:
                n["inputs"][name] = [ids[v[0]], v[1]]
            elif isinstance(v, list) and len(v) == 2 and isinstance(v[1], int) and isinstance(v[0], (str, int)):
                key = (str(v[0]), v[1])   # a picture connected from outside the node (RunningHub upload)
                if key not in extern:
                    extern[key] = str(len(graph) + len(extern) + 1)
                    out[extern[key]] = {"class_type": "LoadImage", "inputs": {"image": "connected_input.png"},
                                        "_meta": {"title": f"(picture connected to input {v[0]})"}}
                n["inputs"][name] = [extern[key], 0]
        if n["class_type"] == "CSDAssemble":
            n["inputs"]["options"] = "{}"
        n.setdefault("_meta", {"title": n["class_type"]})
        out[ids[k]] = n
    return out


def _with_export(g, asm):
    """Finalize the graph; the sheet node gets a copy of it to save as workflow_api.json beside the pictures."""
    import json as _json
    graph = g.finalize()
    node = graph[asm.id]
    o = _json.loads(node["inputs"]["options"])
    o["workflow_api"] = export_graph(graph)
    node["inputs"]["options"] = _json.dumps(o)
    return graph


class H3MDCharacterSheetDesigner:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "sheet_data": ("STRING", {"default": "{}", "multiline": False,
                                      "tooltip": "Written by the panel; not meant for typing."}),
        }}   # (the five picture inputs for RunningHub were taken out by the user 2026-12-05 12:59)

    RETURN_TYPES = ("IMAGE", "IMAGE", "STRING")
    RETURN_NAMES = ("sheet", "cells", "report")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    OUTPUT_NODE = True   # it saves every run itself (output/h3md_csd/<run>/); SaveImage outside is only for RunningHub
    DESCRIPTION = "Character sheets with Qwen Image 2.1: the whole grid in one pass, every cell redrawn in HD."

    def run(self, sheet_data, **links):
        from comfy_execution.graph_utils import GraphBuilder

        try:
            _raw_layout = (json.loads(sheet_data) if isinstance(sheet_data, str) else dict(sheet_data)).get("layout")
        except Exception:   # noqa: BLE001 - parse_payload reports a broken payload itself
            _raw_layout = None
        if _raw_layout == "pose23":   # removed by the user 2026-12-05 11:21
            raise RuntimeError(f"{TAG} The Poses 2×3 layout has been removed; pick another layout in the panel.")
        spec, warnings = S.parse_payload(sheet_data)
        _use_pose(spec)
        _resolve_library_refs(spec)
        # the fixed trigger words box under the LoRAs in Settings: put in front of every prompt when ticked
        spec.active_trigger = spec.lora_trigger if spec.trigger_on else ""
        found = M.resolve(spec.models, spec.loras)
        tier, ftier = S.SPEEDS[spec.speed], found["tiers"][spec.speed]
        missing = list(ftier["missing"])
        if not found["clip"]:
            missing.append(found["clip_wanted"])
        if not found["vae"]:
            missing.append(found["vae_wanted"])
        refs = P.ordered_refs(spec)
        if spec.resolution == "4K" and upscaler_build(spec.upscaler) is None:
            raise RuntimeError(f"{TAG} 4K with {spec.upscaler} needs the "
                               + ("ComfyUI-VOSR2" if spec.upscaler == "vosr2" else "ComfyUI 0.28+ (built-in SeedVR2)")
                               + " nodes installed (or use the Setup page: 🧰 in the panel's top bar); or pick 1440p.")
        if spec.export_refmod and not (M.node_available([S.REFMOD_NODE]) and M.h3_video_vae(spec.models)):
            raise RuntimeError(f"{TAG} RefMod export needs ComfyUI-MiniMaxH3Mod and a MiniMax H3 video VAE in its slot "
                               f"(Settings); or turn the export off.")
        pose_loras, pose_loras_missing = _pose_loras(found, spec.speed)
        report = build_report(spec, warnings, found) + ("\nLoRA trigger words: on" if spec.active_trigger else "")
        # the enhancer slots (0.17: the sheet cannot be written without them)
        missing += [M.slot_wanted(k, spec.models) for k in ("pe_model", "pe_mmproj") if not M.slot_file(k, spec.models)]
        if missing:
            raise RuntimeError(f"{TAG} Empty model slots: {', '.join(missing)} not found. Pick your own file for each in "
                               f"Settings (any name or version), or download the recommended one on the Setup page "
                               f"(🧰 in the panel's top bar).\n\n{report}")
        if not refs and not spec.redo:
            raise RuntimeError(f"{TAG} Add at least one reference picture (the character's face) on the References "
                               f"page.\n\n{report}")

        if spec.upscale:   # the 4K button: the saved 1440p cells upscaled, nothing drawn again
            return self._upscale(spec, report)
        if not spec.seed:   # 0 = no seed set yet: pick one and say which in the report
            import random
            spec.seed = random.randint(1, 2 ** 48)
        redo, keep_seeds = self._redo_setup(spec) if spec.redo else (None, None)
        L = spec.layout_obj()
        sz = plan_sizes(spec)
        g = GraphBuilder()
        # (12:09 the uncensored LoRA was forced on the adult board at 2 steps; taken out 12:11 - the user: the 2-step
        # base model and the text encoder are uncensored already, it need not be loaded)
        trunk = _model_trunk(g, ftier)   # one base model load, shared by every chain (review 2026-12-06)
        base = _model_chain(g, tier, ftier, _tier_loras(found, spec.speed), trunk=trunk)
        clip = g.node("CLIPLoader", clip_name=found["clip"], type="qwen_image", device="default").out(0)
        vae = g.node("VAELoader", vae_name=found["vae"]).out(0)
        model = _finish(g, tier, base)
        pose_model = None   # built when a pose cell changed from the first one is drawn

        loaded = [_load_ref(g, r) for r in refs]
        has_face = any(r["role"] == "face" for r in refs)

        # every cell is its own flow from the original pictures, every cell with the same seed (spec.seed), drawn
        # at the panel's resolution and used as it comes out (user 2026-12-04 22:16 / 22:18 / 22:19). Since
        # 2026-12-05 (user): every cell's short plain request goes through the official prompt enhancer with all of the
        # cell's pictures; the fixed trigger words go in front of the enhanced prompt ("，"), as in the user's
        # qwen_image_2_1_图片编辑+官方提示词增强.json. No body-swap / outfit LoRA: speed LoRA + the Settings LoRAs only.
        from . import expressions as X
        # 0.16: the sheet's own enhancer (csd/pe.py) - same model files, system prompt, template and sampling as the
        # official one; Settings: thinking, plan length (-1 = no limit), unload after use (user 2026-12-09)
        pe_set = {"seed": spec.seed % 0xFFFFFFFF, "plan": spec.pe_plan, "think": spec.pe_think,
                  "unload": spec.pe_unload}
        # 0.17: the two enhancer slots - only written when the user picked a file (else the defaults, as before)
        pe_set.update({k: spec.models[s] for k, s in (("model", "pe_model"), ("mmproj", "pe_mmproj")) if spec.models.get(s)})
        pe_batch = _PEJobs(pe_set)
        pe_single = pe_batch.single
        report += "\nPrompt enhancer: own (csd/pe.py), " + ", ".join(f"{k}={v}" for k, v in pe_set.items())
        up = _Up(g, spec.upscaler, sz["final"][0] / sz["sheet"][0], spec.models) if spec.resolution == "4K" \
            else (_Up(g, "vosr2", 1.0, spec.models) if _detail(spec) else None)
        if not sz["passes"]:
            raise RuntimeError(f"{TAG} {L.name}: no cell has a pose. Drag a pose onto each cell to draw; a cell "
                               f"without a pose is left empty.\n\n{report}")
        extras, hd, drawn, requests = {}, {}, [], []
        shared_cut = None
        keys, prompts, reused = dict(redo["keys"]) if redo else {}, {}, []
        seeds = list(keep_seeds) if redo else [spec.seed] * len(L.cells)
        by_ref = {id(r): n for r, n in zip(refs, loaded)}
        # the FIRST cell of the sheet is drawn as before; every whole-body cell and head turn after it is changed
        # from that picture - only its pose (or its view) - so clothes, size and place follow the first picture
        # (user 2026-12-05 05:58; 06:45 the first cell; 06:47 head turns too). The expression board draws the
        # first picture only and every cell is that picture with its own expression (its old rule, restored 06:47).
        body_views = [v for v in S.POSE_VIEWS if v != "portrait"]
        derive_views = body_views + list(P.HEAD_TURN_ZH)
        first = sz["passes"][0][1][0] if sz["passes"] else None
        # a bust first (Hero + 4) shows no feet, so the shoes were lost: the first whole-body cell is the base
        # and the bust is changed from it too (user 2026-12-05 07:22, way A)
        if first is not None and L.cells[first].view == "bust":
            fb = next((p[1][0] for p in sz["passes"] if L.cells[p[1][0]].view in body_views), None)
            if fb is not None:
                first = fb
                derive_views = derive_views + ["bust"]
        shared = bool(L.shared) and first is not None
        body = [p[1][0] for p in sz["passes"]
                if p[1][0] != first and (shared or L.cells[p[1][0]].view in derive_views)]
        cut_only = sorted(crop_only(L))   # cut from the base, not drawn (the bust of Hero + 4)
        base_i = first if (body or cut_only) else None
        # cells changed from the first one that are pose cells or side views: they take the pose-cell LoRAs and the
        # face picture cut to hair + face (user 2026-12-06 21:16-21:20); a missing file stops the run, in red
        face_ref = next((r for r in refs if r["role"] == "face"), None)
        cut_cells = [i for i in body if L.cells[i].view in FACE_CUT_VIEWS
                     # a pose dropped on any cell (the back view too) overrides its view (user 2026-12-06 21:36)
                     or (L.cells[i].view in S.POSE_VIEWS and (spec.cells.get(L.cells[i].id) or {}).get("pose"))]
        face_cut = None   # built once, when the first such cell is drawn
        # a redraw: only the cells drawn again need the files (review 2026-12-06)
        todo = ({redo["index"]} | (set(body) | set(cut_only) if redo["index"] == base_i else set())) if redo else set()
        need_cut = [i for i in cut_cells if not redo or i in todo]
        if cut_cells:   # which pose-cell LoRAs those cells take; a missing one other than body swap is skipped (21:34)
            report += ("\nPose / side cells changed from the first: "
                       + (", ".join(f"{os.path.basename(x)} @{st:g}" for x, st in pose_loras) or "no pose-cell LoRA")
                       + "".join(f" · {os.path.basename(x['file'])} not found, skipped" for x in pose_loras_missing
                                 if x.get("role") != "swap"))
        # only the body swap slot stops the run (user 2026-12-06 21:34: without it the person is not changed; 0.17,
        # user 2026-12-10: the slot is required, never a name or version - any body swap LoRA the user puts in it).
        # Any other empty pose-cell LoRA slot is skipped and named in the report.
        swap_rows = [l for l in found["loras"] if l.get("role") == "swap" and l.get("cells") == "pose"]
        swap_missing = [x for x in pose_loras_missing if x.get("role") == "swap"]
        if need_cut and (swap_missing or not any(l["on"] and spec.speed in l["tiers"] for l in swap_rows)):
            raise RuntimeError(f"{TAG} The body swap LoRA slot is empty"
                + "".join(f" ({os.path.basename(x['file'])} not found)" for x in swap_missing)
                + ". The pose and side cells need a body swap LoRA (any version): pick yours in Settings → LoRAs, or "
                + f"download the recommended one ({_lora_link({'dep': 'lora_bfs'})}) into models/loras. "
                + f"(or use the Setup page: 🧰 in the panel's top bar)\n\n{report}")
        # the hair + face cut model slot (0.17, user 2026-12-10): it only improves the face on those cells - when the
        # slot is empty the run goes on without the cut picture and says so in red in the report
        cut_dir = M.slot_file("face_cut", spec.models)
        if need_cut and face_ref is not None and cut_dir is None:
            report += ("\nWARNING: the hair + face cut model slot is empty - pose and side cells are drawn without the "
                       f"cut face picture, faces may drift. Pick a SegFormer clothes model in Settings or download "
                       f"{IM.FACE_CUT_LINK} on the Setup page.")
        # a redraw: that cell; a redraw of the first cell also redraws every cell changed from it (user 06:47)
        if redo and L.special_base:   # a close-up board is drawn again as a whole (its cells share the base)
            todo = set(range(len(L.cells)))
        cropping = any(S.cell_crop(L, c.view) for c in L.cells) or bool(L.special_base)
        if redo and L.crop and base_i is not None and not redo.get("cut_run"):
            # a run from before the cells were cut from whole bodies: its base is a head picture (12-05 checker)
            raise RuntimeError(f"{TAG} {redo['run']} was made before {L.name} was cut from whole-body pictures; "
                               f"run the sheet again.")
        if cropping and not M.node_available(["DWPreprocessor"]):
            raise RuntimeError(f"{TAG} {L.name} cuts its cells from whole-body pictures with DWPose: install "
                               f"comfyui_controlnet_aux (or use the Setup page: 🧰 in the panel's top bar).\n\n{report}")

        vups = []

        def vosr(img, scale, w, h, seed):
            """VOSR2 at a whole scale, then down to the cell's size (user 10:12: enlarge, then fit the cell)."""
            if not vups:   # the detail pass's loader when there is one, else its own
                vups.append(up if (up is not None and up.kind == "vosr2") else _Up(g, "vosr2", 1.0, spec.models))
            u = vups[0]
            u.factor, keep = float(scale), u.factor
            r = u(img, w, h, seed)
            u.factor = keep
            return g.node("ImageScale", image=r, upscale_method="lanczos", width=w, height=h, crop="disabled").out(0)

        def cut(full, i, framing, seed):
            """Cell i cut to its framing from a whole-body picture; enlarged when smaller than its place (10:12)."""
            _, w, h = sz["cells"][i]
            close = framing in IM.CSDCropFraming.CLOSE   # eyes / mouth / hands need the face and hand points
            kps = g.node("DWPreprocessor", image=full, detect_hand="enable" if close else "disable",
                         detect_body="enable", detect_face="enable" if close else "disable", resolution=1024).out(1)
            c = g.node("CSDCropFraming", image=full, pose_kps=kps, framing=framing, aspect=w / h).out(0)
            if framing in S.CROP_UPSCALE:
                c = vosr(c, S.CROP_UPSCALE[framing], w, h, seed)
            return c
        if redo:   # the other cells as saved in that run, with their saved prompts
            load = lambda name: g.node("CSDLoadRunImage", run=redo["run"], name=name).out(0)
            for i in range(len(L.cells)):
                if i not in todo:
                    hd[f"cell_{i + 1}"] = load(f"cell_{i + 1}")
                    if f"full_{i + 1}" in redo.get("fulls", ()):   # the whole bodies carry over (user 10:51 error)
                        extras[f"full_{i + 1}"] = load(f"full_{i + 1}")
            prompts = {f"prompt_{k}": v for k, v in redo["prompts"].items() if int(k) - 1 not in todo}
        base_img = None
        if redo and base_i is not None and base_i not in todo:
            # the first cell without its expression (base.png), else the saved cell (an older run)
            base_img = load("base" if redo.get("has_base") else f"cell_{base_i + 1}")
            extras["base"] = base_img
        if L.special_base:   # the close-up boards (user 2026-12-05 11:33-11:46)
            import json as _json
            gw, gh = sz["passes"][0][2]
            grey = g.node("EmptyImage", width=gw, height=gh, batch_size=1,
                          color=int(P.LIGHT_GREY.lstrip("#"), 16)).out(0)   # the only backdrop these boards take

            def draw_base(imgs, request, seed, i):
                requests.append((i, request))
                prompts[f"prompt_{i + 1}"] = request
                text = request
                # the adult board takes no fixed trigger words (user 2026-12-05 12:17: they kept the clothes on)
                if spec.active_trigger and L.special_base != "adult":
                    text = g.node("StringConcatenate", string_a=spec.active_trigger.strip(), string_b=text,
                                  delimiter="，").out(0)
                enc = g.node("TextEncodeQwenImage21", clip=clip, vae=vae, prompt=text, negative_prompt="",
                             resolution=1024, **{f"images.image_{j}": n for j, n in enumerate(imgs, start=1)})
                lat = g.node("EmptyLatentImage", width=gw, height=gh, batch_size=1).out(0)
                out = g.node("VAEDecode", samples=_sample(g, tier, model, enc.out(0), enc.out(1), lat, seed),
                             vae=vae).out(0)
                full = g.node("CSDRGB", image=out).out(0)
                drawn.append(f"{gw}x{gh} base")
                return up(full, gw, gh, seed) if up else full
            person = [r for r in refs if r["role"] == "face"][:1]
            if not person:   # picture 1 must be the character (checker 11:50)
                raise RuntimeError(f"{TAG} {L.name} needs the character's picture (role: face) on the References page.")
            if L.special_base == "close":   # dressed in the whole outfit (11:42), shoes or bare feet (11:33)
                pics = person + [r for r in refs if r["role"] == "outfit"]
                wear = P._wear(pics)
                request = (P.CLOSE_BASE_ZH.format(wear=wear, bg=len(pics) + 1) if wear
                           else P.CLOSE_BASE_BARE_ZH.format(bg=len(pics) + 1))
            else:                           # naked, standing, facing the camera (11:40)
                pics = person
                request = P.ADULT_BASE_ZH.format(bg=len(pics) + 1)
            front = draw_base([by_ref[id(r)] for r in pics] + [grey], request, spec.seed, 0)
            base_img = extras["base"] = front
            back = None
            if L.special_base == "adult":   # turned round for the buttocks (11:40 / 11:46)
                back = draw_base([front], P.ADULT_BACK_ZH, spec.seed + 3, 2)   # words only (12:08)
                extras["full_3"] = back
            for i, c in enumerate(L.cells):
                cfg_i = spec.cells.get(c.id) or {}
                seeds[i] = spec.seed + 3 if c.view == "butt" else spec.seed
                cell = cut(back if c.view == "butt" else front, i, c.view, seeds[i])
                if cfg_i.get("expr") and S.takes_expr(c.view, cfg_i):
                    cell = g.node("CSDExpression", image=cell, recipe=_json.dumps(cfg_i)).out(0)
                hd[f"cell_{i + 1}"] = g.node("CSDRGB", image=cell).out(0)
        for one, idx, (gw, gh) in ([] if L.special_base else
                                   sorted(sz["passes"], key=lambda p: 0 if p[1][0] == base_i else 1)):
            i = idx[0]
            if redo and i not in todo:
                continue
            if shared and i != base_i:
                continue   # the expression board: made below from the first picture
            c0 = L.cells[i]
            cfg = spec.cells.get(c0.id) or {}
            # the expression is not given to the enhancer: the face engine (CSDExpression) puts it on the drawn
            # cell, so a new expression keeps the saved prompt and the same draw (user 2026-12-05 03:37)
            words = ""
            pid = cfg.get("pose") if c0.view in S.POSE_VIEWS else None
            derived = base_i is not None and i != base_i and i in body
            # a cell changed from the first one gets its own seed (the sheet seed + its cell number): with the very
            # noise the first cell was drawn with it came out over-sharp and too saturated (user 2026-12-05 06:19)
            cseed = spec.seed + i + 1 if derived else spec.seed
            framing = S.cell_crop(L, c0.view)
            # a cropped cell that is not a whole-body view (expressions, portrait) is drawn as the front whole body
            draw_view = "full_front" if framing and c0.view not in BODY_VIEWS else c0.view
            no_pe = False
            if derived:   # picture 1 = the first cell as drawn, picture 2 = the pose mannequin; nothing else
                pics = [{"role": "base"}] + [r for r in refs if r["role"] == "pose" and pid and r.get("lib_id") == pid][:1]
                imgs = [base_img] + [by_ref[id(r)] for r in pics[1:]]
                if len(pics) == 1 and c0.view in P.ANGLE_MANNEQUIN:   # profile / back: the angle mannequin (10:10)
                    pics.append({"role": "angle", "file": P.ANGLE_MANNEQUIN[c0.view]})
                    imgs.append(g.node("CSDLoadLibraryImage",
                                       path=os.path.join(IM.ANGLE_LIB, P.ANGLE_MANNEQUIN[c0.view])).out(0))
                no_pe = len(pics) == 1 and c0.view == "full_45_right"   # 45 degrees: no enhancer (user 10:02)
                if no_pe:   # picture 2 = the user's mannequin twisting_02 (user 09:46 / 10:55)
                    from . import poses as PZ
                    pics.append({"role": "angle", "file": P.ANGLE45_POSE})
                    imgs.append(g.node("CSDLoadLibraryImage", path=PZ.full_path(P.ANGLE45_POSE)).out(0))
                # 0.16: a changed cell that goes through the enhancer takes its pictures as P.DERIVED_ORDER says - what
                # every changed cell shares first (图1 the first cell, 图2 the face cut), its own mannequin last - so the
                # enhancer reads the shared part once for all cells (user 2026-12-09 21:37-21:47). A cell that goes
                # straight to the encoder (the 45-degree cell) gains nothing from it and keeps the order it was tested
                # with: the face cut last (user 2026-12-09 23:20). The sentences find the numbers by role either way.
                if i in cut_cells and face_ref is not None and cut_dir is not None:
                    if face_cut is None:
                        face_cut = g.node("CSDFaceCut", image=by_ref[id(face_ref)],
                                          **({"folder": spec.models["face_cut"]} if spec.models.get("face_cut") else {})).out(0)
                    fc_pic = {"role": "face_cut",
                              "file": face_ref.get("file") or face_ref.get("lib_id") or face_ref.get("link")}
                    at = len(pics) if no_pe else 1
                    pics.insert(at, fc_pic)
                    imgs.insert(at, face_cut)
                # 0.16: a changed cell the enhancer writes is also given the user's prop picture(s), right after
                # 图1 (shared by every changed cell, so read once), with the user's own note in the request below:
                # without them the enhancer only saw the small prop in the first cell and took a perfume bottle
                # for a clutch bag (hero4 sitting_03, 2026-12-10 00:10). Cells straight to the encoder: unchanged.
                if not no_pe:
                    props = [r for r in refs if r["role"] == "prop"]
                    pics[1:1] = props
                    imgs[1:1] = [by_ref[id(r)] for r in props]
            else:
                pics = P.cell_pictures(refs, pid)
                if S.VIEWS[c0.view]["framing"] == "detail":
                    # close-ups (user 2026-12-05 11:16-11:17): only the character picture (feet: + the clothing
                    # pictures, for the footwear), the original framing sentence, no enhancer - no clothing, background,
                    # notes or extra prompt
                    pics = [r for r in refs if r["role"] == "face"][:1] +                         ([r for r in refs if r["role"] == "outfit"] if c0.view == "feet" else [])
                    no_pe = True
                imgs = [by_ref[id(r)] for r in pics]
            # the red-box picture (05:25-05:43) is off: it worked now and then and once was drawn (user 05:55)
            framed = False
            frame_n = 0
            if framed:
                fr = dict(width=gw, height=gh, color=S.BACKGROUNDS.get(spec.background, {}).get("color") or "#d9d9dc",
                          top=0.04, bottom=0.96, box_width=0.8)
                bg = next((j for j, r in enumerate(pics) if r["role"] == "background"), None)
                if bg is not None:   # the box goes on the background picture itself (user 2026-12-05 05:43)
                    imgs[bg] = g.node("CSDFrame", image=imgs[bg], **fr).out(0)
                    frame_n = bg + 1
                else:
                    imgs.append(g.node("CSDFrame", **fr).out(0))
                    frame_n = len(imgs)
            # a changed cell with a pose: the whole sentence is "图1中的人照图2的姿势" (user 2026-12-05 05:59)
            # the pose / angle mannequin's number in this cell (图2 without the face cut, 图3 with it)
            pn = next((j for j, r in enumerate(pics, start=1) if r["role"] in ("pose", "angle")), 0)
            if no_pe and not derived:   # a close-up: its original sentence, word for word
                request = P.VIEW_TEXT[c0.view]
            elif derived and no_pe:
                request = P.ANGLE45_ZH.format(p=pn)
            elif derived and pn and pics[pn - 1]["role"] == "angle" and c0.view in P.ANGLE_DIR_ZH:
                request = P.POSE_PLAIN_ZH.format(p=pn) + ", " + P.ANGLE_DIR_ZH[c0.view]
            elif derived:
                # a pose cell: the user's sentence (2026-12-06 03:59, replaces the 12-05 23:47 head / feet one)
                request = (P.POSE_SWAP_ZH.format(p=pn) if pics[pn - 1]["role"] == "pose"
                           else P.POSE_PLAIN_ZH.format(p=pn)) if pn else (P.HEAD_TURN_ZH.get(c0.view)
                                                                         or P.cell_request(c0.view, pics))
            else:
                request = P.cell_request(draw_view, pics, words=words, extra=(spec.extra_prompt or "").strip(),
                                         frame=frame_n)
            # a pose cell or a side view changed from the first one: the face picture cut to hair + face is 图2
            # (inserted above), and the user's sentence about it (2026-12-06 21:03-21:20)
            lora_cell = derived and i in cut_cells
            fc = next((j for j, r in enumerate(pics, start=1) if r["role"] == "face_cut"), 0)
            if fc:
                request += P.FACE_CUT_ZH.format(n=fc)
            if derived and not no_pe:   # the user's prop note, word for word, + the hidden-prop rule (0.16)
                request += P.prop_clauses(pics)
            requests.append((i, request))
            # what the enhancer is given (the request and its pictures): a redraw with the same key reuses the saved
            # enhanced prompt and only draws with a new seed (user 2026-12-05 02:48)
            key = request + " | " + ", ".join(f"{r['role']}:{r.get('lib_id') or r.get('file') or r.get('link')}:"
                                              f"{r.get('slot', '')}" for r in pics) + (" | frame" if framed else "") \
                + (f" | from cell {base_i + 1} seed {seeds[base_i]}" if derived else "")
            # (the first cell's seed is in the key: once the first cell is drawn again, the prompts written for the
            # old first picture are not reused - user 06:47)
            keys[str(i + 1)] = key
            old = redo and not redo["rewrite"] and redo["keys"].get(str(i + 1)) == key and redo["prompts"].get(str(i + 1))
            if no_pe:   # the sentence goes straight to the encoder
                text = request
            elif old:
                text = old
                reused.append(i + 1)
            elif derived:
                # 0.16: the changed cells are enhanced together in one CSDEnhance node (written side by side,
                # their shared pictures read once); its jobs are filled in as the cells come
                text = pe_batch.add(g, request, imgs, i)
            else:
                text = pe_single(g, request, imgs, i)
            prompts[f"prompt_{i + 1}"] = text
            swap_cell = lora_cell   # the pose-cell LoRAs of Settings: pose and side cells (user 2026-12-06 21:20)
            if swap_cell and pose_model is None:
                pose_model = _finish(g, tier, _model_chain(g, tier, ftier, _tier_loras(found, spec.speed), extra=pose_loras, trunk=trunk))
            # pose cells take the fixed trigger words too: the right column looked clearly more real (user 2026-12-06 05:03)
            if spec.active_trigger:
                text = g.node("StringConcatenate", string_a=spec.active_trigger.strip(), string_b=text,
                              delimiter="，").out(0)
            enc = g.node("TextEncodeQwenImage21", clip=clip, vae=vae, prompt=text, negative_prompt="", resolution=1024,
                         **{f"images.image_{j}": n for j, n in enumerate(imgs, start=1)})
            lat = g.node("EmptyLatentImage", width=gw, height=gh, batch_size=1).out(0)
            out = g.node("VAEDecode", samples=_sample(g, tier, pose_model if swap_cell else model, enc.out(0), enc.out(1), lat, cseed),
                         vae=vae).out(0)
            pose_img = None   # every cell is drawn at its own canvas now
            has_expr = bool(cfg.get("expr") and S.takes_expr(c0.view, cfg))
            cid, w, h = sz["cells"][i]
            if framing:   # the whole body (kept as full_N.png, user 10:10), then the cut; the expression on the cut
                full = g.node("CSDRGB", image=out).out(0)
                full = up(full, w, h, cseed) if up else full
                extras[f"full_{i + 1}"] = full
                if i == base_i:
                    base_img = full
                    extras["base"] = base_img
                cell = cut(full, i, framing, cseed)
                if i == base_i:
                    shared_cut = cell
                if has_expr:
                    import json as _json
                    cell = g.node("CSDExpression", image=cell, recipe=_json.dumps(cfg)).out(0)
                hd[f"cell_{i + 1}"] = g.node("CSDRGB", image=cell).out(0)
                seeds[i] = cseed
                drawn.append(f"{gw}x{gh} cut to {framing}")
                continue
            if i == base_i and has_expr:   # the others start from the first cell without its expression
                raw = g.node("CSDRGB", image=out).out(0)
                base_img = up(raw, w, h, cseed) if up else raw
            if has_expr:
                import json as _json
                out = g.node("CSDExpression", image=out, recipe=_json.dumps(cfg)).out(0)
            out = g.node("CSDRGB", image=out).out(0)
            hd[f"cell_{i + 1}"] = up(out, w, h, cseed) if up else out
            if i == base_i and not has_expr:
                # the others start from the first cell AFTER the detail pass, as a redraw does: from the raw decode
                # they came out over-sharp and too saturated, from the saved cell they were fine (user 06:08 / 06:09)
                base_img = hd[f"cell_{i + 1}"]
            if i == base_i:
                extras["base"] = base_img   # saved as base.png for later redraws
            seeds[i] = cseed
            drawn.append("pose-picture size" if pose_img is not None else f"{gw}x{gh}")

        for i in cut_only:   # the bust of Hero + 4: cut from the base (user 2026-12-05 08:24)
            if base_img is None or (redo and i not in todo):
                continue
            cfg_i = spec.cells.get(L.cells[i].id) or {}
            _, w, h = sz["cells"][i]
            cell = cut(base_img, i, S.cell_crop(L, L.cells[i].view), seeds[base_i])
            if cfg_i.get("expr") and S.takes_expr(L.cells[i].view, cfg_i):
                import json as _json
                cell = g.node("CSDExpression", image=cell, recipe=_json.dumps(cfg_i)).out(0)
            hd[f"cell_{i + 1}"] = g.node("CSDRGB", image=cell).out(0)
            seeds[i] = seeds[base_i]
        if shared and L.crop and shared_cut is None and base_img is not None:   # a redraw: cut the saved base
            shared_cut = cut(base_img, base_i, L.crop, seeds[base_i])
        if shared:   # the expression board: every cell is the first picture with its own expression
            for i in range(len(L.cells)):
                if i == base_i or (redo and i not in todo):
                    continue
                cfg_i = spec.cells.get(L.cells[i].id) or {}
                img = shared_cut if L.crop else base_img
                if cfg_i.get("expr") and S.takes_expr(L.cells[i].view, cfg_i):
                    import json as _json
                    img = g.node("CSDExpression", image=img, recipe=_json.dumps(cfg_i)).out(0)
                hd[f"cell_{i + 1}"] = g.node("CSDRGB", image=img).out(0)
                seeds[i] = seeds[base_i]
        for r in refs:
            if r["role"] == "pose":
                cells_on = [str(i + 1) for i, c in enumerate(L.cells) if c.view in S.POSE_VIEWS and
                            (spec.cells.get(c.id) or {}).get("pose") == r.get("lib_id")] if r.get("lib_id") else ["all body"]
                report += (f"\nPose picture: " + (f"library {r['lib_id']}" if r.get("lib_id")
                           else "connected input") + f" on cell(s) {', '.join(cells_on)}")
        for i in sz["empty"]:   # pose board: an empty cell is a plain backdrop square, not drawn
            if redo and i != redo["index"]:
                continue
            hd[f"cell_{i + 1}"] = g.node("EmptyImage", width=64, height=64, batch_size=1,
                                         color=int((S.BACKGROUNDS.get(spec.background, {}).get("color") or "#d9d9dc")
                                                   .lstrip("#"), 16)).out(0)
        if sz["empty"]:
            report += "\nEmpty cells (no pose, not drawn): " + ", ".join(str(i + 1) for i in sz["empty"])
        report += self._refmod(g, spec, L, {k: v for k, v in hd.items()
                                            if int(k.split("_")[1]) - 1 not in sz["empty"]})
        report += "".join(f"\nRequest, cell {k + 1}: {q}" for k, q in requests)
        if base_i is not None:
            report += (f"\n{'Expression board: cells use' if shared else 'Cells changed from'} cell {base_i + 1}"
                       f"{'' if shared else ' (pose / view only)'}: "
                       + ", ".join(str(k + 1) for k in body if k != base_i))
        if reused:
            report += "\nEnhanced prompt reused from the saved run (same request and pictures): cell " + \
                ", ".join(str(k) for k in reused)
        if redo:
            report += (f"\nRedraw of cell {redo['index'] + 1} of {redo['run']} · new seed {spec.seed}"
                       + (f" · with it the cells changed from it: {', '.join(str(k + 1) for k in sorted(todo - {redo['index']}))}"
                          if len(todo) > 1 else "")
                       + f" · the other cells as saved (seeds {', '.join(str(x) for x in keep_seeds)})")
        sz = {**sz, "runs": len(drawn)}
        report += (f"\nSeed: {spec.seed} ({'this cell' if redo else 'cells changed from the first: seed + cell number'}) · Runs: {sz['runs']} samplings, one per cell, drawn at "
                   + ", ".join(drawn)
                   + (f" · 4K with {spec.upscaler}, sheet {sz['final'][0]}x{sz['final'][1]}" if spec.resolution == "4K"
                      else (" · VOSR2 1x detail pass" if up else ""))
                   + "".join(f"\nExpression on cell {i + 1}: {spec.cells[c.id]['expr']}" for i, c in enumerate(L.cells)
                             if spec.cells.get(c.id, {}).get("expr"))
                   + (f"\nExtra prompt: {spec.extra_prompt}" if spec.extra_prompt else ""))
        more = {"cell_seeds": seeds, "report": report, "prompt_keys": keys}
        if redo:
            more["redo_of"] = {"run": redo["run"], "cell": redo["index"] + 1, "seed": spec.seed}
        asm = self._assemble(g, spec, L, sz, refs, hd, {**extras, **prompts}, more)
        return {"result": (asm.out(0), asm.out(1), self._report_node(g, report)), "expand": _with_export(g, asm)}

    def _refmod(self, g, spec, L, hd) -> str:
        """Also save the cells as an H3 RefMod (identity, Full Reference, separate stills), named after the
        character, into models/refmods/character/ - the settings of the user's own Qwen-to-RefMod workflow."""
        self._refmod_out = None
        if not spec.export_refmod:
            return ""
        import re
        name = re.sub(r"[^A-Za-z0-9_\-]+", "_", spec.character.strip()).strip("_") or f"sheet_{spec.seed % 100000}"
        h3vae = g.node("VAELoader", vae_name=M.h3_video_vae(spec.models)).out(0)
        refs = {f"refs_image.ref_image_{n}": hd[k] for n, k in
                enumerate(sorted(hd, key=lambda k: int(k.split("_")[1])))}
        r = g.node(S.REFMOD_NODE, name=name, mode="Full Reference", concept_type="identity", background_retention=0.0,
                   ref_resolution=1024, pool_h=16, pool_w=16, latent_frames=16, identity=0, merge=False,
                   motion_only=False, multiplier=1, max_tokens=10240,
                   description=f"{spec.character or name}, character sheet ({L.name})", save=True,
                   extraction_preset="manual", subfolder="character", budget_policy="truncate",
                   image_refs="separate", vae=h3vae, **refs)
        self._refmod_out = r.out(1)
        return f"\nRefMod: character/{name} (saved in models/refmods/character/)"

    def _report_node(self, g, report):
        """The report as a node output, joined with the RefMod node's text so the RefMod is actually made."""
        if getattr(self, "_refmod_out", None) is None:
            return report
        return g.node("CSDNote", text=report, info=self._refmod_out).out(0)

    @staticmethod
    def _assemble(g, spec, L, sz, refs, hd, extras, more: dict):
        import json as _json
        bgc = S.BACKGROUNDS.get(spec.background, {}).get("color") or "#d9d9dc"
        opts = {"gutter_color": bgc, "labels": spec.labels, "name": spec.character,
                "settings": {"layout": L.id, "speed": spec.speed, "resolution": spec.resolution, "seed": spec.seed,
                             "pose": spec.pose, "background": spec.background,
                             "refs": [{k: r.get(k) for k in ("file", "role", "note", "slot")} for r in refs],
                             "cells": spec.cells, "views": [c.view for c in L.cells], **more}}
        opts["colour"] = spec.colour
        opts["empty"] = [i + 1 for i in sz.get("empty", [])]   # pose board cells left empty: no label
        opts["settings"]["colour"] = spec.colour
        opts["settings"]["gutter_color"] = bgc
        sw, sh = sz["final"]
        opts["settings"]["sheet_wh"] = [sw, sh]
        opts["settings"]["upscaler"] = spec.upscaler if spec.resolution == "4K" else None
        return g.node("CSDAssemble", layout=L.id, width=sw, height=sh, options=_json.dumps(opts), **hd, **extras)

    def _upscale(self, spec, report):
        """4K from a finished 1440p result (user 2026-12-05 05:17): every saved cell goes through the chosen
        upscaler and the sheet is assembled again at 4K, saved as a new result. Nothing is drawn or enhanced again."""
        import os
        from comfy_execution.graph_utils import GraphBuilder
        run = spec.upscale["run"]
        st = IM.read_run(run).get("settings", {})
        if st.get("resolution") != "1440p":
            raise RuntimeError(f"{TAG} 4K is made from a 1440p result; {run} is {st.get('resolution')}. "
                               f"Run the sheet at 1440p first.")
        if upscaler_build(spec.upscaler) is None:
            raise RuntimeError(f"{TAG} 4K with {spec.upscaler} needs the "
                               + ("ComfyUI-VOSR2" if spec.upscaler == "vosr2" else "ComfyUI 0.28+ (built-in SeedVR2)")
                               + " nodes installed (or use the Setup page: 🧰 in the panel's top bar).")
        if st.get("layout") not in S.LAYOUTS:
            raise RuntimeError(f"{TAG} {run}: unknown layout {st.get('layout')}.")
        spec.layout, spec.resolution = st["layout"], "4K"
        spec.background = st.get("background", spec.background)
        spec.cells = dict(st.get("cells") or {})
        if st.get("colour"):
            spec.colour = st["colour"]
        spec.seed = int(st.get("seed") or 1)
        L = spec.layout_obj()
        if st.get("views") != [c.view for c in L.cells]:
            raise RuntimeError(f"{TAG} the {L.name} layout has changed since {run} was made.")
        d = IM.run_dir(run)
        missing = [i + 1 for i in range(len(L.cells)) if not os.path.isfile(os.path.join(d, f"cell_{i + 1}.png"))]
        if missing:
            raise RuntimeError(f"{TAG} {run} is missing cell picture(s) {missing}.")
        sz = plan_sizes(spec)
        g = GraphBuilder()
        up = _Up(g, spec.upscaler, sz["final"][0] / sz["sheet"][0])
        load = lambda name: g.node("CSDLoadRunImage", run=run, name=name).out(0)
        hd = {}
        for i, (cid, w, h) in enumerate(sz["cells"]):
            img = load(f"cell_{i + 1}")
            hd[f"cell_{i + 1}"] = img if i in sz["empty"] else up(img, w, h, spec.seed)
        prompts = {f"prompt_{k}": v for k, v in (st.get("prompts") or {}).items()}
        report += (f"\n4K from {run}: {len(L.cells) - len(sz['empty'])} cells upscaled with {spec.upscaler}, "
                   f"sheet {sz['final'][0]}x{sz['final'][1]}; nothing drawn again")
        more = {"cell_seeds": st.get("cell_seeds") or [], "report": report, "prompt_keys": st.get("prompt_keys") or {},
                "upscaled_from": run}
        asm = self._assemble(g, spec, L, sz, [], hd, prompts, more)
        return {"result": (asm.out(0), asm.out(1), report), "expand": _with_export(g, asm)}

    @staticmethod
    def _redo_setup(spec):
        """Redraw one cell of a saved run (the small icon on each cell of the result, user 2026-12-05 02:24: draw
        again, like drawing a card): the same flow as a whole sheet, for that cell only, with a new seed and the
        panel's settings now (a new pose, other pieces, an expression); the other cells are loaded as saved; the
        sheet is assembled again as a new run. Size, backdrop and colour stay as in that run."""
        import os
        run, index = spec.redo["run"], int(spec.redo["index"])
        st = IM.read_run(run).get("settings", {})
        d = IM.run_dir(run)
        if st.get("layout") != spec.layout:
            raise RuntimeError(f"{TAG} {run} was made with another layout ({st.get('layout')}); pick that layout "
                               f"in the panel to redraw one of its cells.")
        L = spec.layout_obj()
        if st.get("views") != [c.view for c in L.cells] or not 0 <= index < len(L.cells):
            raise RuntimeError(f"{TAG} the {L.name} layout has changed since {run} was made; run the sheet again.")
        missing = [i + 1 for i in range(len(L.cells)) if not os.path.isfile(os.path.join(d, f"cell_{i + 1}.png"))]
        if missing:
            raise RuntimeError(f"{TAG} {run} is missing cell picture(s) {missing}; run the sheet again.")
        spec.resolution = st.get("resolution", spec.resolution)
        spec.background = st.get("background", spec.background)
        if st.get("colour"):
            spec.colour = st["colour"]
        seeds = list(st.get("cell_seeds") or [])
        if len(seeds) != len(L.cells):
            seeds = [st.get("seed", 0)] * len(L.cells)
        # "rewrite" (the ✎ icon, user 2026-12-05 03:13): the enhancer writes the prompt again even when nothing changed
        # a run whose cells were cut from whole bodies: it kept full_N.png, or (a redraw of one, before full_N was
        # carried over) its report says "cut to"
        fulls = [f"full_{i + 1}" for i in range(len(L.cells)) if os.path.isfile(os.path.join(d, f"full_{i + 1}.png"))]
        cut_run = bool(fulls) or "cut to" in str(st.get("report") or "")
        return {"run": run, "index": index, "rewrite": bool(spec.redo.get("rewrite")), "fulls": fulls,
                "cut_run": cut_run,
                "has_base": os.path.isfile(os.path.join(d, "base.png")), "prompts": dict(st.get("prompts") or {}),
                "keys": dict(st.get("prompt_keys") or {})}, seeds


from . import pe as PE   # noqa: E402  (the sheet's own prompt enhancer, 0.16)

NODE_CLASS_MAPPINGS = {"H3MDCharacterSheetDesigner": H3MDCharacterSheetDesigner, **IM.NODE_CLASS_MAPPINGS,
                       **PE.NODE_CLASS_MAPPINGS}
# the node title carries no version: it shows only in the panel header (user 2026-12-10)
NODE_DISPLAY_NAME_MAPPINGS = {"H3MDCharacterSheetDesigner": NAME, **IM.NODE_DISPLAY_NAME_MAPPINGS,
                              **PE.NODE_DISPLAY_NAME_MAPPINGS}
