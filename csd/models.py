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


def _face_cut_ok() -> bool:
    from . import imaging as IM   # here: imaging is not needed for the rest of this module
    return IM.face_cut_dir() is not None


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
    """Map every part the sheet needs to an installed file, or None when it is missing."""
    over = spec_models or {}
    tiers = {}
    for sid, t in S.SPEEDS.items():
        slot = S.TIER_SLOT[sid]
        unet = _find_any(UNET_KINDS, over.get(f"unet_{slot}") or t["unet"])
        lora = find_lora(over.get(f"step_lora_{sid}") or t["step_lora"]) if t.get("step_lora") else None
        ok = unet is not None and (t.get("step_lora") is None or lora is not None)
        tiers[sid] = {"unet": unet, "step_lora": lora, "ok": ok,
                      "missing": [n for n, f in ((over.get(f"unet_{slot}") or t["unet"], unet),
                                                 (over.get(f"step_lora_{sid}") or t.get("step_lora"), lora)) if n and not f]}
    clip = None
    for name in ([over["clip"]] if over.get("clip") else []) + S.TEXT_ENCODERS:
        clip = _find_any(["text_encoders", "clip"], name)
        if clip:
            break
    vae = _find("vae", over.get("vae") or S.VAE)
    loras = [dict(l, found=find_lora(l["file"])) for l in (S.default_loras() if loras is None else loras)]
    return {"tiers": tiers, "clip": clip, "vae": vae, "loras": loras,
            "clip_wanted": over.get("clip") or S.TEXT_ENCODERS[0], "vae_wanted": over.get("vae") or S.VAE}


def node_available(names: list[str]) -> bool:
    try:
        import nodes
        return all(n in nodes.NODE_CLASS_MAPPINGS for n in names)
    except Exception:
        return False


def seedvr2_file(part: str) -> str:
    """The SeedVR2 model ("dit") or VAE ("vae") file for ComfyUI's own SeedVR2 nodes (Comfy-Org/SeedVR2 names)."""
    name = S.SEEDVR2_FILES[part]
    hit = _find_any(UNET_KINDS if part == "dit" else ["vae"], name)
    if hit is None:
        raise RuntimeError(f"{S.TAG_HINT} 4K with SeedVR2 needs {name} in models/{'diffusion_models' if part == 'dit' else 'vae'} "
                           f"(Comfy-Org/SeedVR2 on Hugging Face; the Setup page can download it).")
    return hit


def upscaler_ready(kind: str) -> bool:
    return node_available(S.UPSCALER_NODES[kind]) or node_available(S.TE_UPSCALER_NODES[kind])


def h3_video_vae() -> str | None:
    """The MiniMax H3 video VAE for RefMod export (bf16 preferred over the int8 one)."""
    c = [n for n in _list("vae") if "h3" in n.lower() and "video" in n.lower() and "vae" in n.lower()]
    c.sort(key=lambda n: ("int8" in n.lower(), len(n)))
    return c[0] if c else None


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
        "clipChoices": [n for n in S.TEXT_ENCODERS if _find_any(["text_encoders", "clip"], n)],
        "clipUsed": r["clip"],
        "unets": {sid: t["unet"] for sid, t in r["tiers"].items()},
        "unetFiles": sorted({n for k in UNET_KINDS for n in _list(k)}),
        "sage": node_available(["PathchSageAttentionKJ"]),
        "gguf": node_available([GGUF_LOADER]),
    }
