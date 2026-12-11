"""0.17 slot check (user 2026-12-10: "锁死的是槽位，不是名字"). Every model the node uses is a slot the user fills with
any file; nothing may pass or fail on a file's name, version or hash. Run before every hand-over and release:
    python tools/check_slots.py
Runs without ComfyUI (a stand-in folder_paths with renamed files of every kind)."""
from __future__ import annotations

import ast
import json
import os
import re
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
fails, oks = [], []


def check(ok, what):
    (oks if ok else fails).append(what)


def read(p):
    with open(os.path.join(HERE, p), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- a ComfyUI stand-in: only renamed / other-version files
root = tempfile.mkdtemp()
md = os.path.join(root, "models")
LISTS = {"diffusion_models": ["merges/my_uc_mix_int8.safetensors", "turbo-v2.gguf"],
         "text_encoders": ["my_text_encoder_fp8.safetensors"], "vae": ["qwen_vae_renamed.safetensors",
         "seedvr_vae_other.safetensors", "h3vae_mine.safetensors"],
         "loras": ["detailer_v2.safetensors", "lowres_slider_v2.safetensors", "uncensor_mine.safetensors",
                   "bfs_body_swap_v3.0.safetensors", "anime_v9.safetensors", "dmd_2step_v2.safetensors"]}
fp = types.ModuleType("folder_paths")
fp.models_dir = md
fp.get_filename_list = lambda k: list(LISTS.get(k, []))
fp.get_folder_paths = lambda k: [os.path.join(md, k)]
sys.modules["folder_paths"] = fp
for rel in ("LLM/enh/my_enhancer_q8.gguf", "LLM/enh/my_mmproj.gguf"):
    os.makedirs(os.path.dirname(os.path.join(md, rel)), exist_ok=True)
    open(os.path.join(md, rel), "w").close()
os.makedirs(os.path.join(md, "seg", "my_segformer"), exist_ok=True)
for f in ("config.json", "model.safetensors"):
    open(os.path.join(md, "seg", "my_segformer", f), "w").close()

from csd import deps as D, models as M, spec as S  # noqa: E402

PICKS = {"unet_uc": "merges/my_uc_mix_int8.safetensors", "unet_turbo": "turbo-v2.gguf", "clip": "my_text_encoder_fp8.safetensors",
         "vae": "qwen_vae_renamed.safetensors", "step_lora_2": "dmd_2step_v2.safetensors", "pe_model": "enh/my_enhancer_q8.gguf",
         "pe_mmproj": "enh/my_mmproj.gguf", "face_cut": "seg/my_segformer", "seedvr2_dit": "turbo-v2.gguf",
         "seedvr2_vae": "seedvr_vae_other.safetensors", "h3vae": "h3vae_mine.safetensors"}
LORA_PICKS = {"lora_detailer": "detailer_v2.safetensors", "lora_lowres": "lowres_slider_v2.safetensors",
              "lora_uncensored": "uncensor_mine.safetensors", "lora_bfs": "bfs_body_swap_v3.0.safetensors",
              "lora_anime": "anime_v9.safetensors"}

# 1. every slot of models.SLOTS is offered in the panel and has a recommended line
check(set(PICKS) == set(M.SLOTS), f"every slot tested ({sorted(set(M.SLOTS) ^ set(PICKS))})")
rec = D.recommended()
for k in list(M.SLOTS) + list(LORA_PICKS):
    check(k in rec and rec[k]["name"], f"recommended file shown above slot {k}")

# 2. every model row of the Setup page is a slot (or a LoRA row, or downloaded on first use)
for d in D.DEPS:
    if d["kind"] == "model":
        check(bool(d.get("slots")) or d.get("lora_row") or (d.get("how") == "auto" and not d["files"]),
              f"Setup row {d['id']} is a slot, not a file name")

# 3. renamed / other-version files in every slot: every row passes, every tier runs
loras = S.default_loras()
for l in loras:
    l["file"] = LORA_PICKS[l["dep"]]
rows = {r["id"]: r for r in D.status(PICKS, loras)}
for d in D.DEPS:
    if d["kind"] == "model":
        check(rows[d["id"]]["state"] == "ok", f"{d['id']}: a file under another name/version passes ({rows[d['id']]['state']})")
r = M.resolve(PICKS, loras)
check(all(t["ok"] for t in r["tiers"].values()) and r["clip"] and r["vae"], "every speed runs with renamed base models / encoder / VAE")
check(all(l["found"] for l in r["loras"]), "every LoRA row found under its new name")
for k in M.SLOTS:
    check(M.slot_file(k, PICKS) is not None, f"slot {k} takes the picked file")

# 4. empty slots (nothing picked, no recommended file): rows say missing and the dropdown offers the user's files
rows = {r["id"]: r for r in D.status({}, S.default_loras())}
for k, (kind, _) in M.SLOTS.items():
    check(M.choices(kind), f"slot {k}: the dropdown lists the installed files of its kind")
check(rows["unet_turbo"]["state"] == "missing" and rows["lora_bfs"]["state"] == "missing", "empty slots shown as missing")
check(M.slot_file("clip", {"clip": "gone.safetensors"}) is None, "a picked file that is gone = empty slot (no silent fallback)")

# 5. a LoRA switched off or removed = off, not missing
L2 = S.default_loras()
L2[1]["on"] = False
L3 = [l for l in S.default_loras() if l["dep"] != "lora_lowres"]
check(D.state(D.by_id("lora_lowres"), {}, L2) == "off" and D.state(D.by_id("lora_lowres"), {}, L3) == "off", "LoRA off/removed = off")

# 5b. the UC base model is required only at 2 / 25 steps (user 2026-12-10)
uc = D.by_id("unet_uc")
check(D.need(uc, "8") == "optional" and D.need(uc, "2") == "required" and D.need(uc, "25") == "required",
      "UC base model: required at 2 / 25 steps only")
rows8 = {r["id"]: r for r in D.status({}, S.default_loras(), "8")}
check(rows8["unet_uc"]["need"] == "optional" and rows8["unet_turbo"]["need"] == "required", "8 steps: UC optional, Turbo required")
rows2 = {r["id"]: r for r in D.status({}, S.default_loras(), "2")}
check(rows2["unet_turbo"]["need"] == "optional" and rows2["unet_uc"]["need"] == "required", "2 steps: Turbo optional, 2/25 base required")
check("UC" not in D.by_id("unet_uc")["name"], "the 2/25-step row is named by its job, not by one model (official base works too)")

# 6. old saves: the body swap row is still known (dep/role filled in once, from the name it was saved with)
sp, _ = S.parse_payload(json.dumps({"loras": [{"file": "Qwen_2.1 bfs_body_swap_v1.0.safetensors", "cells": "pose"}]}))
check(sp.loras[0].get("role") == "swap", "a body swap row saved before 0.17 keeps its role")
sp, _ = S.parse_payload(json.dumps({"loras": [{"file": "bfs_body_swap_v3.0.safetensors", "cells": "pose", "dep": "lora_bfs", "role": "swap"}]}))
check(sp.loras[0].get("role") == "swap" and sp.loras[0]["file"] == "bfs_body_swap_v3.0.safetensors", "a newer body swap LoRA keeps the swap role")

# 7. source: no pass/fail on a fixed name
nodes_src, pe_src, deps_src, img_src = read("csd/nodes.py"), read("csd/pe.py"), read("csd/deps.py"), read("csd/imaging.py")
# lines marked "te-own-build": the TE-Speed SeedVR2 build on the author's machine only (never shipped, user 2026-12-08)
code = lambda src: "\n".join(l.split("#", 1)[0] for l in src.splitlines() if "te-own-build" not in l)   # noqa: E731
check(not re.search(r"bfs_body_swap", code(nodes_src)), "nodes.py: the body swap LoRA is found by its slot (role), never by name")
check(not re.search(r"['\"][^'\"]+\.(safetensors|gguf)['\"]", code(nodes_src)), "nodes.py: no model file name in the code")
check(not re.search(r"['\"][^'\"]+\.(safetensors|gguf)['\"]", code(pe_src)), "pe.py: no model file name in the code (slots)")
check("FACE_CUT_DIRS" not in img_src, "imaging.py: the face cut model is a slot")
tree = ast.parse(deps_src)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "state")
names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
check(not names & {"_find", "_find_any", "FIXED_LORAS", "TEXT_ENCODERS", "VAE", "POSE_LORA_FILES"}, "deps.state(): no comparison with fixed names")

# 8. structure (global rule 2026-12-10): models <- deps <- routes / nodes; models knows nothing of deps or nodes
check(not re.search(r"from \. import (deps|nodes)|from \.(deps|nodes) import", read("csd/models.py")), "models.py does not import deps / nodes")
check(not re.search(r"from \. import nodes|from \.nodes import", deps_src), "deps.py does not import nodes")

# 9. panel: every slot can be picked in Settings, texts in both languages
js = read("web/h3md_csd_panel.js")
for k in M.SLOTS:
    check(f'slotPick("{k}"' in js or k in ("unet_uc", "unet_turbo", "step_lora_2"), f"panel Settings: slot {k} has a dropdown")
keys = set(re.findall(r'T\("((?:slot|setup)\.[a-z0-9_.]+)"\)', js))
for lang in ("en", "zh"):
    t = json.loads(read(f"locales/{lang}/panel.json"))
    miss = sorted(k for k in keys if k not in t)
    check(not miss, f"{lang}: panel texts present {miss}")

print(f"check_slots: {len(oks)} passed, {len(fails)} failed")
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
