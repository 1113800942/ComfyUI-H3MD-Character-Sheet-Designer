"""Writes MODELS_AND_NODES.md (the download list shipped in the package) from csd/deps.py - run before every release.
Usage: python tools/write_models_list.py"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from csd import deps as D  # noqa: E402
from csd.version import VERSION  # noqa: E402


def size(b):
    if not b:
        return "-"
    return f"{b / 1e9:.1f} GB" if b >= 1e9 else f"{max(1, round(b / 1e6))} MB"


def link(d, path=None):
    if d.get("hf") and path:
        return f"[{d['hf']}](https://huggingface.co/{d['hf']}/blob/main/{path.replace(' ', '%20')})"
    u = D.page_url(d)
    return f"[{u.replace('https://', '')}]({u})" if u else "-"


def need(d):
    """required / optional; a row needed only at some speeds says which (deps.need_tiers)."""
    return f"required at {' / '.join(d['need_tiers'])} steps" if d.get("need_tiers") else d["need"]


def main():
    nodes = [d for d in D.DEPS if d["kind"] != "model"]
    models = [d for d in D.DEPS if d["kind"] == "model"]
    L = [f"# Models and node packs - H3MD Character Sheet Designer {VERSION}", "",
         "Everything this node uses that is not in the package. The **Setup** page in the panel (🧰 button) checks all of",
         "it and has a Download / Install button for each missing item. Written from `csd/deps.py`.", "",
         "Every model is a **slot**: the file names below are the recommended files, not a requirement. Any file works",
         "in its slot (another name, a newer version, int8, GGUF, a merge, your own fine-tune) - pick it in Settings or",
         "on the Setup page.", "",
         "Tested on Windows and Linux with NVIDIA graphics cards. macOS is not tested.", "",
         "## Node packs", "", "| Name | Need | Link | What it is for |", "|---|---|---|---|"]
    for d in nodes:
        L.append(f"| {d['name']} | {need(d)} | {link(d)} | {d['use']} |")
    L += ["", "## Models and LoRAs", "", "| File | Need | Folder | Size | Download | What it is for |", "|---|---|---|---|---|---|"]
    for d in models:
        files = d.get("files") or []
        if not files:
            L.append(f"| {d['name']} | {need(d)} | `{d.get('folder') or '-'}` | - | {link(d)} | {d['use']} |")
            continue
        folders = d.get("folders") or [d.get("folder")] * len(files)
        for i, (f, path) in enumerate(files):
            L.append(f"| `{f}` | {need(d)} | `{folders[i]}` | {size(d.get('size')) if i == 0 else ''} | "
                     f"{link(d, path)} | {d['use'] if i == 0 else ''} |")
    L += ["", "Folders are ComfyUI model folders (`ComfyUI/models/<folder>`, or the matching path in "
          "`extra_model_paths.yaml`). In mainland China, replace `huggingface.co` with `hf-mirror.com` "
          "(the Setup page uses the `HF_ENDPOINT` environment variable).", ""]
    with open(os.path.join(HERE, "MODELS_AND_NODES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("wrote MODELS_AND_NODES.md")


if __name__ == "__main__":
    main()
