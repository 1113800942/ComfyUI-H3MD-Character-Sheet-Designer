"""Everything this node uses that is not in the package: third-party node packs and model files, with where to get
each one. ONE list, read by the Setup page (status, download / install buttons), by MODELS_AND_NODES.md (written from
it by tools/write_models_list.py) and by the release check (tools/check_release.py) - so the three never disagree.

Rule (user 2026-12-08): every released node ships a download list of every model, LoRA and third-party node pack it
uses: official file name, link, folder, size, required or optional, what it is for.

Every name here is the official file name as it is downloaded - what the download button saves and what an empty
slot starts with. 0.17 (user 2026-12-10): a row is never checked by its name. Each model row is a slot (models.SLOTS,
or a row of the LoRA list); it is filled when the file the user picked in it exists, whatever its name or version.
"""
from __future__ import annotations

import importlib.util
import os
from typing import Any

from . import models as M
from . import spec as S

GB, MB = 1024 ** 3, 1024 ** 2

# kind "node": a node pack; "classes" = node names that prove it is installed (any one of "alt" lists also counts).
# kind "model": "files" = [(file name, Hugging Face path or None)], "folder" = ComfyUI model folder kind (or a path
# under models/ when it starts with "models/").
# how: "hf" = download button (Hugging Face), "link" = open the page (site needs a sign-in), "auto" = the node that
# uses it downloads it on first use, "manager" = install button (ComfyUI Manager), "update" = update ComfyUI,
# "manual" = see the link.
# need: "required" = a sheet cannot run without it; "optional" = only the feature named in "use".
DEPS: list[dict[str, Any]] = [
    # ---------------------------------------------------------------- node packs
    # 0.16: the prompt enhancer is the sheet's own (csd/pe.py); the ComfyUI-Prompt-Enhancer node pack is no longer
    # needed. Its models and llama-cpp-python are used as before.
    {"id": "llama_cpp", "kind": "python", "need": "required", "how": "manual",
     "name": "llama-cpp-python (multimodal build)", "module": "llama_cpp",
     "link": "https://github.com/xiaowuapple-pixel/ComfyUI-Prompt-Enhancer#readme",
     "use": "The sheet's own prompt enhancer runs the qwenimage-pe GGUF models on it. Install the build that matches "
            "your CUDA, as the linked README says."},
    {"id": "dwpose", "kind": "node", "need": "required", "how": "manager",
     "name": "comfyui_controlnet_aux", "cnr": "comfyui_controlnet_aux", "repo": "https://github.com/Fannovel16/comfyui_controlnet_aux",
     "classes": ["DWPreprocessor"],
     "use": "DWPose: the head, bust and close-up cells are cut from whole-body pictures with it."},
    {"id": "vosr2", "kind": "node", "need": "optional", "how": "manager",
     "name": "ComfyUI-VOSR2", "cnr": "comfyui-vosr2", "repo": "https://github.com/ylchen333/ComfyUI-VOSR2",
     "classes": ["VOSR2ModelLoader", "VOSR2Upscale"], "alt": [S.TE_UPSCALER_NODES["vosr2"]],
     "use": "VOSR 2.0: the detail pass and 4K. Its weights (about 7 GB) download on first use."},
    {"id": "seedvr2", "kind": "node", "need": "optional", "how": "update",
     "name": "SeedVR2 (built into ComfyUI 0.28 or newer)", "link": "https://docs.comfy.org/tutorials/utility/seedvr2",
     "classes": ["SeedVR2Preprocess", "SeedVR2Conditioning", "SeedVR2PostProcessing"],
     "alt": [S.TE_UPSCALER_NODES["seedvr2"]],
     "use": "4K with SeedVR2 instead of VOSR2. No node pack: update ComfyUI."},
    {"id": "kjnodes", "kind": "node", "need": "optional", "how": "manager",
     "name": "ComfyUI-KJNodes", "cnr": "comfyui-kjnodes", "repo": "https://github.com/kijai/ComfyUI-KJNodes",
     "classes": ["PathchSageAttentionKJ"], "use": "Sage attention: faster runs when SageAttention is installed."},
    {"id": "h3mod", "kind": "node", "need": "optional", "how": "manager",
     "name": "ComfyUI-MiniMaxH3Mod", "cnr": "ComfyUI-MiniMaxH3Mod", "repo": "https://github.com/Luisacaotica/ComfyUI-MiniMaxH3Mod",
     "classes": [S.REFMOD_NODE], "use": "H3 RefMod export (also needs the MiniMax H3 video VAE in models/vae)."},
    {"id": "poseatlas", "kind": "node", "need": "optional", "how": "manager",
     "name": "ComfyUI-PoseAtlas", "repo": "https://github.com/mugicha-AI/ComfyUI-PoseAtlas",
     "check": "poseatlas", "use": "More poses and outfits on the Poses and Wardrobe pages."},
    {"id": "gguf", "kind": "node", "need": "optional", "how": "manager", "cnr": "ComfyUI-GGUF",
     "name": "ComfyUI-GGUF", "repo": "https://github.com/city96/ComfyUI-GGUF", "classes": [M.GGUF_LOADER],
     "use": "Only if you pick a GGUF base model in Settings (for small graphics cards)."},
    # ---------------------------------------------------------------- base models
    # need_tiers (user 2026-12-10): required only when the node is set to one of these speeds, optional otherwise
    {"id": "unet_uc", "kind": "model", "need": "required", "need_tiers": ["2", "25"], "how": "hf", "folder": "diffusion_models",
     "name": "Base model for 2 / 25 steps", "hf": "dh123456789123/Qwen-Image-2.1-Uncensored-BF16-SafeTensor",
     "files": [(S.MODEL_SLOTS["uc"]["default"], S.MODEL_SLOTS["uc"]["default"])], "size": 14230286176, "slots": ["unet_uc"],
     "use": "Needed only when 2 or 25 steps is picked. Recommended: Qwen Image 2.1 Uncensored BF16; the official Qwen "
            "Image 2.1 base model or any other Qwen Image 2.1 base model works too."},
    {"id": "unet_turbo", "kind": "model", "need": "required", "need_tiers": ["8"], "how": "hf", "folder": "diffusion_models",
     "name": "Base model for 8 steps", "hf": "Comfy-Org/Qwen-Image-2.1",
     "files": [(S.MODEL_SLOTS["turbo"]["default"], "diffusion_models/" + S.MODEL_SLOTS["turbo"]["default"])],
     "size": 14230280616, "slots": ["unet_turbo"],
     "use": "Needed only when 8 steps (the default speed) is picked. Recommended: Qwen Image 2.1 Turbo BF16; any other "
            "Qwen Image 2.1 turbo base model works too."},
    {"id": "clip", "kind": "model", "need": "required", "how": "hf", "folder": "text_encoders",
     "name": "Qwen3-VL 8B Heretic INT8 (text encoder)", "hf": "craftingmod/Qwen3-VL-8B-Heretic-INT8",
     "files": [("qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors", "qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors")],
     "any_of": S.TEXT_ENCODERS, "size": 10979853342, "slots": ["clip"],   # any_of: listed in MODELS_AND_NODES only
     "use": "Text encoder. The official qwen3vl_8b_int8_convrot.safetensors (Comfy-Org/Qwen-Image-2.1) also works."},
    {"id": "vae", "kind": "model", "need": "required", "how": "hf", "folder": "vae",
     "name": "Qwen Image 2.1 VAE", "hf": "Comfy-Org/Qwen-Image-2.1",
     "files": [(S.VAE, "vae/" + S.VAE)], "size": 676000000, "slots": ["vae"], "use": "VAE."},
    # ---------------------------------------------------------------- LoRAs
    {"id": "lora_2step", "kind": "model", "need": "optional", "how": "hf", "folder": "loras",
     "name": "Qwen Image 2.1 DMD2 2-step LoRA v1.5", "hf": "linoyts/Qwen-Image-2.1-DMD2-2steps",
     "files": [(S.SPEEDS["2"]["step_lora"], S.SPEEDS["2"]["step_lora"])], "size": 67100000,
     "slots": ["step_lora_2"], "use": "Needed for the 2-step speed only."},
    {"id": "lora_detailer", "kind": "model", "lora_row": True, "need": "required", "how": "link", "folder": "loras",
     "name": "Elusarcas Qwen 2.1 Detail Enhancer", "link": "https://civitai.com/models/2956730",
     "files": [(S.FIXED_LORAS[0][0], None)], "size": None,
     "use": "Default LoRA (0.6) at every speed. Civitai: download it on the page and put it in models/loras."},
    {"id": "lora_lowres", "kind": "model", "lora_row": True, "need": "required", "how": "link", "folder": "loras",
     "name": "Qwen Image 2.1 Low Resolution Slider", "link": "https://civitai.com/models/2955448",
     "files": [(S.FIXED_LORAS[1][0], None)], "size": None,
     "use": "Default LoRA (-2) at every speed. Civitai (sign-in needed): download it on the page into models/loras."},
    {"id": "lora_uncensored", "kind": "model", "lora_row": True, "need": "required", "how": "hf", "folder": "loras",
     "name": "Qwen Image 2.1 Uncensored LoRA", "hf": "KasugaiSakura/Qwen-Image-2.1-Uncensored-Abenzerps-GGUF",
     "files": [("qwen-image-2.1-uncensored-lora.safetensors", "qwen-image-2.1-uncensored-lora.safetensors")],
     "size": 33600000, "use": "Default LoRA at 8 steps (1.0)."},
    {"id": "lora_bfs", "kind": "model", "lora_row": True, "need": "required", "how": "hf", "folder": "loras",
     "name": "BFS body swap LoRA (Qwen 2.1)", "hf": "Alissonerdx/BFS-Best-Face-Swap",
     "files": [(S.POSE_LORA_FILES[0], S.POSE_LORA_FILES[0])], "size": 209753576,
     "use": "Pose and side cells: the body swap slot (any version). A run with such cells stops when it is empty."},
    {"id": "lora_anime", "kind": "model", "lora_row": True, "need": "optional", "how": "hf", "folder": "loras",
     "name": "Qwen 2.1 Anime consistency LoRA", "hf": "WarmBloodAban/Qwen-Image-2.1-LoRAs",
     "files": [(S.POSE_LORA_FILES[1], S.POSE_LORA_FILES[1])], "size": 167830408,
     "use": "Pose and side cells (skipped when missing)."},
    # ---------------------------------------------------------------- other models
    # (0.17: the text-only enhancer model was listed as required but is not used since 0.16 - dropped)
    {"id": "pe_i2i", "kind": "model", "need": "required", "how": "hf", "folder": "models/LLM/qwenimage-pe",
     "name": "Prompt enhancer I2I (Heretic GGUF)", "hf": "pottokao/Qwen-Image-2.1-PE-I2I-Heretic-GGUF",
     "files": [("pe_i2i_heretic-Q4_K_M.gguf", "pe_i2i_heretic-Q4_K_M.gguf"),
               ("pe_i2i_heretic.mmproj-bf16.gguf", "pe_i2i_heretic.mmproj-bf16.gguf")], "size": 6812000000,
     "folders": ["models/LLM/qwenimage-pe", "models/LLM/qwenimage-pe"], "slots": ["pe_model", "pe_mmproj"],
     "use": "Prompt enhancer model (with pictures) and its vision part."},
    {"id": "segformer", "kind": "model", "need": "required", "how": "hf", "folder": "models/segformer_b2_clothes",
     "name": "SegFormer B2 clothes", "hf": "mattmdjaga/segformer_b2_clothes",
     "files": [("config.json", "config.json"), ("model.safetensors", "model.safetensors")], "size": 109494963,
     "slots": ["face_cut"], "use": "Cuts the face picture to hair + face for pose and side cells."},
    {"id": "seedvr2_models", "kind": "model", "need": "optional", "how": "hf", "folder": None,
     "name": "SeedVR2 3B INT8 + VAE", "hf": "Comfy-Org/SeedVR2",
     "files": [("seedvr2_3b_int8_convrot.safetensors", "diffusion_models/seedvr2_3b_int8_convrot.safetensors"),
               ("seedvr2_ema_vae_fp16.safetensors", "vae/seedvr2_ema_vae_fp16.safetensors")],
     "folders": ["diffusion_models", "vae"], "size": 4000000000, "slots": ["seedvr2_dit", "seedvr2_vae"],
     "use": "4K with SeedVR2 only."},
    {"id": "h3vae", "kind": "model", "need": "optional", "how": "hf", "folder": "vae",
     "name": "MiniMax H3 video VAE", "hf": "Comfy-Org/MiniMax-H3",
     "files": [("minimax_h3_video_vae_fp16.safetensors", "vae/minimax_h3_video_vae_fp16.safetensors")],
     "size": 5207808496, "slots": ["h3vae"], "use": "H3 RefMod export only (with ComfyUI-MiniMaxH3Mod)."},
    {"id": "liveportrait", "kind": "model", "need": "optional", "how": "auto", "folder": "models/liveportrait",
     "name": "LivePortrait weights", "link": "https://huggingface.co/Kijai/LivePortrait_safetensors",
     "files": [], "size": None, "use": "Expressions on cells. Downloaded by this node on first use."},
]


def hf_url(repo: str, path: str) -> str:
    base = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    return f"{base}/{repo}/resolve/main/{path}"


def page_url(d: dict) -> str | None:
    if d.get("link"):
        return d["link"]
    if d.get("repo"):
        return d["repo"]
    if d.get("hf"):
        return f"https://huggingface.co/{d['hf']}"
    return None


def target_dir(d: dict, i: int = 0) -> str | None:
    """Where file i of a model entry goes: the first folder ComfyUI lists for that kind (extra_model_paths.yaml
    first when it is set as default), or a folder under models/."""
    try:
        import folder_paths
    except Exception:
        return None
    kind = (d.get("folders") or [d.get("folder")] * max(1, len(d.get("files") or [])))[i]
    if not kind:
        return None
    if kind.startswith("models/"):
        return os.path.join(folder_paths.models_dir, *kind.split("/")[1:])
    try:
        paths = folder_paths.get_folder_paths(kind)
    except Exception:
        paths = []
    for p in paths:   # e.g. diffusion_models lists models/unet first: prefer the folder named like the kind
        if os.path.basename(os.path.normpath(p)).lower() == kind.lower():
            return p
    return paths[0] if paths else os.path.join(folder_paths.models_dir, kind)


def _llm_roots() -> list[str]:
    return M.llm_roots()


def _file_present(d: dict, i: int, name: str) -> bool:
    """Only for a row without a slot: the file a download put in place."""
    kind = (d.get("folders") or [d.get("folder")] * len(d["files"]))[i]
    t = target_dir(d, i)
    return bool(t) and os.path.isfile(os.path.join(t, name))


def _lora_row(d: dict, loras: list[dict]) -> tuple[int, dict | None]:
    return next(((i, l) for i, l in enumerate(loras) if l.get("dep") == d["id"]), (-1, None))


def state(d: dict, models: dict[str, str] | None = None, loras: list[dict] | None = None) -> str:
    """ok / missing / off (a LoRA row the user switched off or removed). Slots, never names (0.17)."""
    if d["kind"] == "node":
        if d.get("check") == "poseatlas":
            from . import atlas
            return "ok" if atlas.atlas_dir() is not None else "missing"
        ok = M.node_available(d["classes"]) or any(M.node_available(a) for a in d.get("alt", []))
        return "ok" if ok else "missing"
    if d["kind"] == "python":
        try:
            return "ok" if importlib.util.find_spec(d["module"]) is not None else "missing"
        except Exception:
            return "missing"
    if d.get("lora_row"):
        _, row = _lora_row(d, S.default_loras() if loras is None else loras)
        if row is None or row.get("on") is False:
            return "off"
        return "ok" if M.find_lora(row["file"]) else "missing"
    if d.get("slots"):
        return "ok" if all(M.slot_file(k, models) for k in d["slots"]) else "missing"
    if d.get("how") == "auto" and not d["files"]:
        return "ok"
    return "ok" if all(_file_present(d, i, f) for i, (f, _) in enumerate(d["files"])) else "missing"


def installed(d: dict, models: dict[str, str] | None = None, loras: list[dict] | None = None) -> bool:
    return state(d, models, loras) != "missing"


def need(d: dict, speed: str | None = None) -> str:
    """required / optional for the node's speed: a row with need_tiers is required only at those speeds."""
    if d.get("need_tiers") and speed is not None:
        return "required" if speed in d["need_tiers"] else "optional"
    return d["need"]


def status(models: dict[str, str] | None = None, loras: list[dict] | None = None,
           speed: str | None = None) -> list[dict[str, Any]]:
    """The Setup page's rows, for the slots of the node the page is opened from (models / loras / speed)."""
    loras = S.default_loras() if loras is None else loras
    out = []
    for d in DEPS:
        st = state(d, models, loras)
        row = {"id": d["id"], "kind": d["kind"], "need": need(d, speed), "how": d["how"], "name": d["name"],
               "use": d["use"], "files": [f for f, _ in d.get("files", [])], "size": d.get("size"),
               "folder": d.get("folder") or ", ".join(d.get("folders") or []), "page": page_url(d),
               "repo": d.get("repo"), "cnr": d.get("cnr"), "installed": st != "missing", "state": st,
               "where": target_dir(d) if d["kind"] == "model" and d.get("how") == "hf" else None}
        if d.get("slots"):   # what each slot holds now and what its dropdown lists
            row["slots"] = [{"key": k, "kind": M.SLOTS[k][0], "picked": (models or {}).get(k, ""),
                             "file": M.slot_file(k, models)} for k in d["slots"]]
        if d.get("lora_row"):
            i, l = _lora_row(d, loras)
            row["loraRow"] = {"index": i, "file": l["file"] if l else ""}
        out.append(row)
    return out


def recommended() -> dict[str, dict[str, str]]:
    """For the line above each slot (user 2026-12-10): the file we recommend and where to get it. Only a hint -
    any file can go in the slot."""
    out = {}
    for d in DEPS:
        if d["kind"] != "model":
            continue
        names = [f for f, _ in d.get("files", [])]
        keys = list(d.get("slots") or []) + ([d["id"]] if d.get("lora_row") else [])
        for i, k in enumerate(keys):
            nm = names[i] if d.get("slots") and i < len(names) else (names[0] if names else "")
            if k == "face_cut":
                nm = "segformer_b2_clothes (config.json + model.safetensors)"
            out[k] = {"name": nm, "page": page_url(d) or "", "dep": d["id"]}
    return out


def by_id(i: str) -> dict | None:
    return next((d for d in DEPS if d["id"] == i), None)


# ---------------------------------------------------------------- install check for node packs (global rule 12)
def custom_nodes_dirs() -> list[str]:
    try:
        import folder_paths
        return list(folder_paths.get_folder_paths("custom_nodes"))
    except Exception:
        return []


def pack_folder_present(d: dict) -> bool:
    """After an install: the pack's folder is in custom_nodes (it loads after a restart)."""
    names = {str(d.get("repo", "")).rstrip("/").split("/")[-1].lower().removesuffix(".git"), str(d.get("cnr", "")).lower()}
    for base in custom_nodes_dirs():
        try:
            for n in os.listdir(base):
                if n.lower() in names or n.lower().split("@")[0] in names:
                    return True
        except OSError:
            pass
    return False


def precheck(d: dict) -> dict:
    """Before an install: read the pack's requirements.txt from GitHub and compare it with what is installed.
    A requirement that the installed version does not meet is a conflict: the panel shows it and does not install
    (global rule 12). Unknown / unreadable requirements are reported, not guessed."""
    import requests
    out = {"conflicts": [], "new": [], "read": False}
    repo = str(d.get("repo", "")).rstrip("/").removesuffix(".git")
    if not repo.startswith("https://github.com/"):
        return out
    raw = repo.replace("https://github.com/", "https://raw.githubusercontent.com/")
    text = None
    for branch in ("main", "master"):
        try:
            r = requests.get(f"{raw}/{branch}/requirements.txt", timeout=15)
            if r.status_code == 200:
                text = r.text
                break
            if r.status_code == 404:
                continue
        except Exception:
            break
    if text is None:
        return out
    out["read"] = True
    try:
        from importlib import metadata
        from packaging.requirements import Requirement
    except Exception:
        return out
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        try:
            req = Requirement(line)
        except Exception:
            continue
        if req.marker is not None and not req.marker.evaluate():
            continue
        try:
            have = metadata.version(req.name)
        except metadata.PackageNotFoundError:
            out["new"].append(str(req))
            continue
        if req.specifier and not req.specifier.contains(have, prereleases=True):
            out["conflicts"].append(f"{req} (installed: {req.name} {have})")
    return out
