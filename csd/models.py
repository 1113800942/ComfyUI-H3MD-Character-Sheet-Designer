"""What is installed: the three speed tiers' base models, the text encoder, the VAE and the fixed LoRAs.

Files are found by name across every folder ComfyUI knows (extra_model_paths.yaml included), ignoring the
sub-folder and letter case. A user who picked a different file in the panel's Settings page wins.
A tier whose base model is missing is reported as "not downloaded" and greyed out in the panel; nothing is
forced to install and nothing turns red.
"""
from __future__ import annotations

import os
from typing import Any

from . import spec as S


def _list(kind: str) -> list[str]:
    try:
        import folder_paths
        return list(folder_paths.get_filename_list(kind))
    except Exception:
        return []


def _find(kind: str, wanted: str | None) -> str | None:
    """The listed name (with its sub-folder) whose file name matches `wanted`, else None. LoRAs on a server that lists
    none (RunningHub keeps models/loras empty and loads the name it is given) are taken as named."""
    if not wanted:
        return None
    if kind in ("loras", "diffusion_models", "unet", "unet_gguf") and not _list(kind):
        # RunningHub lists no files: a picked name is taken as given (a .gguf only through the GGUF list)
        if kind == "loras" or (kind == "diffusion_models" and not is_gguf(wanted)) or (kind == "unet_gguf" and is_gguf(wanted)):
            return wanted
        return None
    w = os.path.basename(wanted.replace("\\", "/")).lower()
    for name in _list(kind):
        if os.path.basename(name.replace("\\", "/")).lower() == w:
            return name
    return None


def _face_cut_ok(over: dict[str, str] | None = None) -> bool:
    return slot_file("face_cut", over) is not None


def find_lora(wanted: str | None) -> str | None:
    """A LoRA by its name, or by another name it is known under (S.LORA_ALIASES: the body swap LoRA)."""
    for n in [wanted] + list(S.LORA_ALIASES.get(os.path.basename(str(wanted or "").replace("\\", "/")), [])):
        hit = _find("loras", n)
        if hit:
            return hit
    return None


def _find_any(kinds: list[str], wanted: str | None) -> str | None:
    for k in kinds:
        hit = _find(k, wanted)
        if hit:
            return hit
    return None


UNET_KINDS = ["diffusion_models", "unet", "unet_gguf"]   # unet_gguf: the .gguf files ComfyUI-GGUF lists
GGUF_LOADER = "UnetLoaderGGUF"   # ComfyUI-GGUF (Apache-2.0), installed by the user for small graphics cards


def is_gguf(name: str | None) -> bool:
    return bool(name) and str(name).lower().endswith(".gguf")


def resolve(spec_models: dict[str, str] | None = None, loras: list[dict] | None = None) -> dict[str, Any]:
    """Map every slot the sheet needs to an installed file, or None when the slot is empty (0.17: slots, not names)."""
    over = spec_models or {}
    tiers = {}
    for sid, t in S.SPEEDS.items():
        key = f"unet_{S.TIER_SLOT[sid]}"
        unet = slot_file(key, over)
        lora = slot_file(f"step_lora_{sid}", over) if t.get("step_lora") else None
        ok = unet is not None and (t.get("step_lora") is None or lora is not None)
        tiers[sid] = {"unet": unet, "step_lora": lora, "ok": ok,
                      "missing": ([] if unet else [slot_wanted(key, over)])
                                 + ([slot_wanted(f"step_lora_{sid}", over)] if t.get("step_lora") and not lora else [])}
    loras = [dict(l, found=find_lora(l["file"])) for l in (S.default_loras() if loras is None else loras)]
    return {"tiers": tiers, "clip": slot_file("clip", over), "vae": slot_file("vae", over), "loras": loras,
            "clip_wanted": slot_wanted("clip", over), "vae_wanted": slot_wanted("vae", over)}


# ------------------------------------------------------------------------------------ model slots (0.17)
# User 2026-12-10: every model is a slot, like a loader in a normal workflow - the user puts any file in it (another
# name, another version such as body swap 1.5 or 3.0, int8, GGUF, a merge, their own fine-tune). Only the slot is
# required, never a name: a slot is filled when the file the user picked exists. Names in spec.py are only what an
# empty slot starts with (the first one installed).
SLOTS: dict[str, tuple[str, list[str]]] = {
    "unet_uc": ("unet", [S.MODEL_SLOTS["uc"]["default"]]),
    "unet_turbo": ("unet", [S.MODEL_SLOTS["turbo"]["default"]]),
    "clip": ("clip", list(S.TEXT_ENCODERS)),
    "vae": ("vae", [S.VAE]),
    **{f"step_lora_{sid}": ("lora", [t["step_lora"]]) for sid, t in S.SPEEDS.items() if t.get("step_lora")},
    "pe_model": ("llm", [S.PE_MODEL]),
    "pe_mmproj": ("llm", [S.PE_MMPROJ]),
    "face_cut": ("dir", list(S.FACE_CUT_DEFAULTS)),
    "seedvr2_dit": ("unet", [S.SEEDVR2_FILES["dit"]]),
    "seedvr2_vae": ("vae", [S.SEEDVR2_FILES["vae"]]),
    "h3vae": ("vae", [S.H3_VIDEO_VAE]),
}
FACE_CUT_FILES = ("config.json", "model.safetensors")


def llm_roots() -> list[str]:
    """The folders the prompt enhancer models are looked for in: ComfyUI's LLM paths, then models/LLM."""
    try:
        import folder_paths
    except Exception:
        return []
    try:
        roots = list(folder_paths.get_folder_paths("LLM"))
    except Exception:
        roots = []
    local = os.path.join(folder_paths.models_dir, "LLM")
    return roots + ([local] if local not in roots else [])


def _walk(root: str, depth: int = 3):
    base = root.rstrip("\\/")
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, base)
        lvl = 0 if rel == "." else rel.count(os.sep) + 1
        if lvl >= depth:
            dirs[:] = []
        yield d, ("" if rel == "." else rel.replace(os.sep, "/")), files


def llm_files() -> list[str]:
    """Every .gguf under the LLM folders, as 'sub/name.gguf'."""
    out = []
    for r in llm_roots():
        if os.path.isdir(r):
            for _, rel, files in _walk(r):
                out += [f"{rel}/{f}" if rel else f for f in files if f.lower().endswith(".gguf")]
    return sorted(set(out), key=str.lower)


def _llm_path(rel: str | None) -> str | None:
    if not rel:
        return None
    if os.path.isabs(rel) and os.path.isfile(rel):
        return rel
    for r in llm_roots():
        p = os.path.join(r, *rel.replace("\\", "/").split("/"))
        if os.path.isfile(p):
            return p
    return None


def _models_dir() -> str | None:
    try:
        import folder_paths
        return folder_paths.models_dir
    except Exception:
        return None


def dir_choices() -> list[str]:
    """Folders under models/ that hold a transformers model (config.json + model.safetensors), as 'sub/name'."""
    base = _models_dir()
    if not base or not os.path.isdir(base):
        return []
    return sorted((rel for _, rel, files in _walk(base, 2) if rel and all(f in files for f in FACE_CUT_FILES)), key=str.lower)


def _dir_path(rel: str | None) -> str | None:
    base = _models_dir()
    if not rel or not base:
        return None
    p = rel if os.path.isabs(rel) else os.path.join(base, *rel.replace("\\", "/").split("/"))
    return p if all(os.path.isfile(os.path.join(p, f)) for f in FACE_CUT_FILES) else None


def _find_kind(kind: str, name: str | None) -> str | None:
    if kind == "unet":
        return _find_any(UNET_KINDS, name)
    if kind == "clip":
        return _find_any(["text_encoders", "clip"], name)
    if kind == "vae":
        return _find("vae", name)
    if kind == "lora":
        return find_lora(name)
    if kind == "llm":
        return _llm_path(name)
    if kind == "dir":
        return _dir_path(name)
    raise ValueError(kind)


def slot_file(key: str, over: dict[str, str] | None = None) -> str | None:
    """The file in a slot: the one the user picked (None when it is gone), else the first default installed."""
    kind, defaults = SLOTS[key]
    picked = (over or {}).get(key)
    if picked:
        return _find_kind(kind, picked)
    for d in defaults:
        hit = _find_kind(kind, d)
        if hit:
            return hit
    if key == "h3vae":   # before 0.17 any MiniMax H3 video VAE was taken (bf16 before int8): still the default
        c = [n for n in _list("vae") if "h3" in n.lower() and "video" in n.lower() and "vae" in n.lower()]
        c.sort(key=lambda n: ("int8" in n.lower(), len(n)))
        return c[0] if c else None
    return None


def slot_wanted(key: str, over: dict[str, str] | None = None) -> str:
    """What the slot asks for, for messages: the picked file or the first default."""
    return (over or {}).get(key) or SLOTS[key][1][0]


def choices(kind: str) -> list[str]:
    """What a slot's dropdown lists."""
    if kind == "unet":
        return sorted({n for k in UNET_KINDS for n in _list(k)}, key=str.lower)
    if kind == "clip":
        return sorted({n for k in ("text_encoders", "clip") for n in _list(k)}, key=str.lower)
    if kind in ("vae", "loras", "lora"):
        return _list("loras" if kind in ("loras", "lora") else "vae")
    if kind == "llm":
        return llm_files()
    if kind == "dir":
        return dir_choices()
    return []


def node_available(names: list[str]) -> bool:
    try:
        import nodes
        return all(n in nodes.NODE_CLASS_MAPPINGS for n in names)
    except Exception:
        return False


def seedvr2_file(part: str, over: dict[str, str] | None = None) -> str:
    """The SeedVR2 model ("dit") or VAE ("vae") in its slot, for ComfyUI's own SeedVR2 nodes."""
    key = "seedvr2_dit" if part == "dit" else "seedvr2_vae"
    hit = slot_file(key, over)
    if hit is None:
        raise RuntimeError(f"{S.TAG_HINT} 4K with SeedVR2: the SeedVR2 {'model' if part == 'dit' else 'VAE'} slot is empty "
                           f"({slot_wanted(key, over)} not found). Pick your file in Settings, or download it on the Setup page.")
    return hit


def upscaler_ready(kind: str) -> bool:
    return node_available(S.UPSCALER_NODES[kind]) or node_available(S.TE_UPSCALER_NODES[kind])


def h3_video_vae(over: dict[str, str] | None = None) -> str | None:
    """The MiniMax H3 video VAE slot for RefMod export."""
    return slot_file("h3vae", over)


def status_for_panel() -> dict[str, Any]:
    """Short form for the panel: which tiers can run, what is missing and where it goes."""
    r = resolve()
    return {
        "tiers": {sid: {"ok": t["ok"], "missing": t["missing"]} for sid, t in r["tiers"].items()},
        "clip": bool(r["clip"]), "vae": bool(r["vae"]),
        "missing": ([] if r["clip"] else [f"{r['clip_wanted']} → models/text_encoders"])
                   + ([] if r["vae"] else [f"{r['vae_wanted']} → models/vae"]),
        "loras": [{"file": l["file"], "found": bool(l["found"])} for l in r["loras"]],
        "loraFiles": _list("loras"),
        "stepLoras": {sid: t["step_lora"] for sid, t in S.SPEEDS.items() if t.get("step_lora")},
        "defaultLoras": S.default_loras(),
        "loraAliases": S.LORA_ALIASES,
        "faceCut": _face_cut_ok(),
        "upscalers": {k: upscaler_ready(k) for k in S.UPSCALER_NODES},
        "refmod": node_available([S.REFMOD_NODE]) and h3_video_vae() is not None,
        "h3vae": h3_video_vae(),
        "clipChoices": choices("clip"),   # 0.17: every text encoder installed, not two fixed names
        "clipUsed": r["clip"],
        "unets": {sid: t["unet"] for sid, t in r["tiers"].items()},
        "unetFiles": sorted({n for k in UNET_KINDS for n in _list(k)}),
        "sage": node_available(["PathchSageAttentionKJ"]),
        "gguf": node_available([GGUF_LOADER]),
        # 0.17: the model slots - what each lists and what an empty slot uses (the first default installed)
        "slots": {k: {"kind": kind, "defaults": d, "auto": slot_file(k)} for k, (kind, d) in SLOTS.items()},
        "choices": {kind: choices(kind) for kind in ("unet", "clip", "vae", "llm", "dir")},
    }
