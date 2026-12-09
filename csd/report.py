"""Diagnostic report for a bug report (same idea and privacy rules as the H3MD Director's Report button, 0.5.0).

One click in the panel -> a .zip the user attaches to an issue:
  report.md / report.json  - environment (versions, GPU, VRAM, RAM, ComfyUI flags), which optional node packs and model
                             files are found, the panel's settings, the last runs (status, time, error + traceback) and
                             the Character Sheet Designer's own log lines
  workflow_api.json        - the graph the shown result actually ran (when there is one)

Privacy: a fixed whitelist only. No disk scans, no folder listings, no environment variables, no user / computer names,
IPs or accounts; models only "found / not found" by file name; every path cut to its file name; no pictures. Written to
the user's own output folder (output/H3MD_reports) and downloaded - never sent anywhere.
"""
from __future__ import annotations

import datetime as _dt
import io
import json
import os
import platform
import re
import zipfile

from . import models as M
from . import spec as S
from .version import NAME, TAG, VERSION

REPORT_SUBDIR = "H3MD_reports"

# the optional node packs the sheet can use: label -> node classes (nothing else is listed)
PACKS = [
    ("Qwen Image 2.1 core nodes", ["TextEncodeQwenImage21", "QwenImage21Cache"]),
    ("Crop Image (Center) - core", ["CenterCropImages"]),
    ("ComfyUI-GGUF (GGUF base models)", [M.GGUF_LOADER]),
    ("KJNodes (Sage attention)", ["PathchSageAttentionKJ"]),
    ("VOSR2 (detail pass, 4K)", S.UPSCALER_NODES["vosr2"]),
    ("SeedVR2 (4K)", S.UPSCALER_NODES["seedvr2"]),
    ("ComfyUI-MiniMaxH3Mod (RefMod export)", [S.REFMOD_NODE]),
]

# ----------------------------------------------------------------------------- privacy (as in the Director's report)
_QUOTED_PATH = re.compile(r"([\"'])((?:[A-Za-z]:|\\\\|/)[^\"'\n]*?)\1")
_WIN_PATH = re.compile(r"(?<![A-Za-z])(?:[A-Za-z]:|\\\\[^\\\s]+)[\\/][^\s\"'<>|*?,;]*")
_BACKSLASH_TOKEN = re.compile(r"[^\s\"'<>|]*\\[^\s\"'<>|]*")
_NIX_PATH = re.compile(r"(?<![\w./:])/(?:[^\s\"'<>|:,;/]+/)+[^\s\"'<>|:,;]*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def _tail_s(p):
    p = p.rstrip("\\/.")
    base = re.split(r"[\\/]", p)[-1]
    return ".../" + base if base else "..."


def scrub(text):
    """paths -> '.../file name', e-mail and IP addresses removed"""
    if text is None:
        return text
    s = str(text)
    s = _QUOTED_PATH.sub(lambda m: m.group(1) + _tail_s(m.group(2)) + m.group(1), s)
    s = _WIN_PATH.sub(lambda m: _tail_s(m.group(0)), s)
    s = _BACKSLASH_TOKEN.sub(lambda m: _tail_s(m.group(0)), s)
    s = _NIX_PATH.sub(lambda m: _tail_s(m.group(0)), s)
    s = _EMAIL.sub("<email>", s)
    return _IPV4.sub("<ip>", s)


def scrub_obj(obj):
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items()}
    return obj


# ----------------------------------------------------------------------------- parts
def environment() -> dict:
    env = {"tool": f"{NAME} v{VERSION}", "python": platform.python_version(),
           "os": f"{platform.system()} {platform.release()}"}
    try:
        import comfyui_version
        env["comfyui"] = str(comfyui_version.__version__)
    except Exception:
        env["comfyui"] = "?"
    try:
        import comfyui_frontend_package as f
        env["frontend"] = str(getattr(f, "__version__", None) or "?")
    except Exception:
        env["frontend"] = "?"
    try:
        import torch
        env["torch"], env["cuda"] = torch.__version__, torch.version.cuda
        if torch.cuda.is_available():
            i = torch.cuda.current_device()
            p = torch.cuda.get_device_properties(i)
            free, _ = torch.cuda.mem_get_info(i)
            env.update(gpu=p.name, vram_total_gb=round(p.total_memory / 1024 ** 3, 1),
                       vram_free_now_gb=round(free / 1024 ** 3, 1),
                       vram_peak_reserved_gb=round(torch.cuda.max_memory_reserved(i) / 1024 ** 3, 1))
    except Exception:
        pass
    try:
        import psutil
        vm = psutil.virtual_memory()
        env.update(ram_total_gb=round(vm.total / 1024 ** 3, 1), ram_free_now_gb=round(vm.available / 1024 ** 3, 1))
    except Exception:
        pass
    try:
        import comfy.model_management as mm
        env["vram_mode"] = getattr(getattr(mm, "vram_state", None), "name", "?")
    except Exception:
        pass
    try:
        from comfy.cli_args import args
        env["comfy_flags"] = {k: (v if isinstance(v, (bool, int, float)) else str(v)) for k in
                              ("lowvram", "novram", "highvram", "gpu_only", "reserve_vram", "use_sage_attention",
                               "disable_smart_memory", "cache_none", "fast") if (v := getattr(args, k, None))}
    except Exception:
        pass
    te = {"VOSR2 (detail pass, 4K)": S.TE_UPSCALER_NODES["vosr2"], "SeedVR2 (4K)": S.TE_UPSCALER_NODES["seedvr2"]}
    env["node_packs"] = [{"pack": label, "found": M.node_available(list(nodes)) or (label in te and M.node_available(te[label]))}
                         for label, nodes in PACKS]
    return env


def model_status(sheet: dict) -> dict:
    """found / not found by file name for what the panel's settings would use"""
    try:
        spec, _ = S.parse_payload(json.dumps(sheet or {}))
        r = M.resolve(spec.models, spec.loras)
    except Exception as e:   # noqa: BLE001
        return {"error": scrub(str(e))}
    base = lambda n: os.path.basename(str(n).replace("\\", "/")) if n else None
    return {"speeds": {sid: {"base_model": base(t["unet"]), "speed_lora": base(t["step_lora"]), "ok": t["ok"],
                             "missing": [base(m) for m in t["missing"]]} for sid, t in r["tiers"].items()},
            "text_encoder": base(r["clip"]), "vae": base(r["vae"]),
            "loras": [{"file": base(l["file"]), "found": bool(l["found"]), "on": l.get("on", True),
                       "speeds": l.get("tiers"), "strength": l.get("strength")} for l in r["loras"]]}


def recent_runs(n: int = 3) -> list:
    try:
        from server import PromptServer
        hist = PromptServer.instance.prompt_queue.get_history(max_items=n)
    except Exception:
        return []
    out = []
    for _pid, h in list(hist.items())[-n:]:
        st = h.get("status") or {}
        r = {"status": st.get("status_str"), "completed": st.get("completed")}
        t0 = t1 = None
        for m in st.get("messages") or []:
            kind, data = m[0], (m[1] if len(m) > 1 else {}) or {}
            if kind == "execution_start":
                t0 = data.get("timestamp")
            elif kind in ("execution_success", "execution_error", "execution_interrupted"):
                t1 = data.get("timestamp")
            if kind == "execution_error":
                r["error"] = {"node_type": data.get("node_type"), "node_id": data.get("node_id"),
                              "message": scrub(data.get("exception_message")),
                              "type": str(data.get("exception_type") or "").split(".")[-1],
                              "traceback": scrub("".join(data.get("traceback") or []))[-6000:]}
        if t0 and t1:
            r["seconds"] = round((t1 - t0) / 1000.0, 1)
        out.append(r)
    return out


def log_lines(limit: int = 400) -> list:
    """this tool's own lines from ComfyUI's log (plus errors / tracebacks), last `limit`"""
    try:
        from app.logger import get_logs
        logs = list(get_logs() or [])
    except Exception:
        return []
    out, keep = [], 0
    for e in logs:
        msg = str(e.get("m", "") if isinstance(e, dict) else e)
        for ln in msg.splitlines():
            hit = TAG in ln or "CSD" in ln or "Traceback" in ln or "Error" in ln or "error:" in ln.lower()
            if hit:
                keep = 12   # a few lines of context after an error
            if hit or keep > 0:
                out.append(scrub(ln)[:500])
                keep -= 1
    return out[-limit:]


def run_info(run: str | None) -> tuple[dict | None, dict | None]:
    """the shown result's settings (run.json) and the graph it ran (workflow_api.json), scrubbed"""
    if not run:
        return None, None
    from . import imaging as IM
    try:
        d = IM.run_dir(run)
    except Exception:
        return None, None
    meta = graph = None
    for name in ("run.json", "workflow_api.json"):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            try:
                v = scrub_obj(json.load(open(p, encoding="utf-8")))
            except Exception:
                continue
            if name == "run.json":
                meta = v
            else:
                graph = v
    return meta, graph


def build(sheet: dict, run: str | None = None) -> dict:
    meta, graph = run_info(run)
    r = {"created": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "environment": environment(),
         "models": model_status(sheet), "panel_settings": scrub_obj(sheet or {}), "shown_result": meta,
         "recent_runs": recent_runs(), "log": log_lines(), "_graph": graph}
    F = []
    for sid, t in (r["models"].get("speeds") or {}).items():
        if not t["ok"]:
            F.append(f"{sid}-step speed cannot run: missing {', '.join(m for m in t['missing'] if m)}")
    for l in r["models"].get("loras") or []:
        if l["on"] and not l["found"]:
            F.append(f"LoRA not found (skipped when run): {l['file']}")
    last = (r["recent_runs"] or [{}])[-1]
    if last.get("error"):
        e = last["error"]
        F.append(f"last run failed in {e.get('node_type')}: {e.get('message')}")
    r["findings"] = F
    return r


def to_markdown(r: dict) -> str:
    env = r["environment"]
    L = [f"# {env['tool']} - diagnostic report", "", f"Created {r['created']}", "", "## Findings", ""]
    L += [f"- {f}" for f in r["findings"]] or ["- nothing obvious found"]
    L += ["", "## Environment", ""]
    L += [f"- **{k}**: {v}" for k, v in env.items() if k != "node_packs"]
    L += ["", "## Optional node packs", ""] + [f"- {p['pack']}: {'found' if p['found'] else 'not installed'}"
                                               for p in env.get("node_packs", [])]
    m = r["models"]
    L += ["", "## Models", ""]
    for sid, t in (m.get("speeds") or {}).items():
        L.append(f"- {sid} steps: {t['base_model'] or 'NOT FOUND'}" + (f" + {t['speed_lora']}" if t.get("speed_lora") else "")
                 + ("" if t["ok"] else f" - missing {', '.join(x for x in t['missing'] if x)}"))
    L += [f"- text encoder: {m.get('text_encoder') or 'NOT FOUND'} · VAE: {m.get('vae') or 'NOT FOUND'}"]
    L += [f"- LoRA {l['file']} @ {l['strength']} ({'on' if l['on'] else 'off'}, speeds {l['speeds']}): "
          f"{'found' if l['found'] else 'NOT FOUND'}" for l in m.get("loras") or []]
    if r.get("shown_result"):
        rep = (r["shown_result"].get("settings") or {}).get("report")
        L += ["", "## Shown result", "", f"- run: {r['shown_result'].get('run')} · {r['shown_result'].get('time')}"]
        if rep:
            L += ["", "```", rep, "```"]
    L += ["", "## Last runs", ""]
    for x in r["recent_runs"]:
        L.append(f"- {x.get('status')} · {x.get('seconds', '?')} s" + (f" · ERROR in {x['error']['node_type']}: "
                                                                        f"{x['error']['message']}" if x.get("error") else ""))
    L += ["", "## Log (this tool's lines and errors)", "", "```"] + (r["log"] or ["(none)"]) + ["```", ""]
    return "\n".join(L)


def write_zip(r: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.md", to_markdown(r))
        z.writestr("report.json", json.dumps({k: v for k, v in r.items() if k != "_graph"}, ensure_ascii=False, indent=1))
        if r.get("_graph"):
            z.writestr("workflow_api.json", json.dumps(r["_graph"], ensure_ascii=False, indent=1))
    return buf.getvalue()


def save(data: bytes) -> str:
    import folder_paths
    d = os.path.join(folder_paths.get_output_directory(), REPORT_SUBDIR)
    os.makedirs(d, exist_ok=True)
    stem = "CSD_report_" + _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    name, k = stem + ".zip", 2
    while os.path.exists(os.path.join(d, name)):
        name, k = f"{stem}_{k}.zip", k + 1
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
    return name
