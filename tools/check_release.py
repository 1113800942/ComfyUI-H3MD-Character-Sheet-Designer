"""Release check (global rules 5, 11, 13, 16 and the 0.15 checklist). Run before every hand-over and release:
    python tools/check_release.py
Every failed line must be fixed; nothing is handed over while one fails."""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from csd import deps as D, spec as S  # noqa: E402
from csd.version import VERSION  # noqa: E402

fails, oks = [], []


def check(ok, what):
    (oks if ok else fails).append(what)


def read(p):
    with open(os.path.join(HERE, p), encoding="utf-8") as f:
        return f.read()


dep_files = {f for d in D.DEPS for f, _ in d.get("files", [])} | {n for d in D.DEPS for n in d.get("any_of", [])}
dep_classes = {c for d in D.DEPS for c in d.get("classes", [])} | {c for d in D.DEPS for a in d.get("alt", []) for c in a}

# 1. every model file the code uses is in the download list (rule 16)
used = {t["unet"] for t in S.SPEEDS.values()} | {t["step_lora"] for t in S.SPEEDS.values() if t.get("step_lora")}
used |= set(S.TEXT_ENCODERS) | {S.VAE} | {f for f, _ in S.FIXED_LORAS} | {l["file"] for l in S.DEFAULT_LORAS}
used |= set(S.POSE_LORA_FILES) | set(S.SEEDVR2_FILES.values())
nodes_src = read("csd/nodes.py")
used |= {os.path.basename(v) for v in re.findall(r'"qwenimage-pe/([^"]+)"', nodes_src)}
used |= {"config.json", "model.safetensors"}   # imaging.FACE_CUT_FILES
for f in sorted(used):
    check(f in dep_files, f"model in download list: {f}")

# 2. every node class the graphs call is core, our own, or in the list
CORE = {"CLIPLoader", "CenterCropImages", "EmptyImage", "EmptyLatentImage", "ImageScale", "ImageScaleBy",
        "ImageScaleToTotalPixels", "KSampler", "KSamplerSelect", "LoadImage", "LoraLoaderModelOnly", "ManualSigmas",
        "ModelSamplingAuraFlow", "QwenImage21Cache", "SamplerCustom", "StringConcatenate", "TextEncodeQwenImage21",
        "UNETLoader", "VAEDecode", "VAEDecodeTiled", "VAEEncodeTiled", "VAELoader"}
called = set(re.findall(r'g\.node\("([A-Za-z0-9_]+)"', read("csd/nodes.py") + read("csd/imaging.py")))
called |= {"DWPreprocessor"}   # 0.16: the prompt enhancer is the sheet's own (CSDEnhance)
for c in sorted(called):
    if c.startswith("CSD") or c in CORE or c == "UnetLoaderGGUF":
        continue
    check(c in dep_classes, f"node class covered by the list: {c}")

# 3. MODELS_AND_NODES.md is up to date
before = read("MODELS_AND_NODES.md")
subprocess.run([sys.executable, os.path.join(HERE, "tools", "write_models_list.py")], check=True, capture_output=True)
check(read("MODELS_AND_NODES.md") == before, "MODELS_AND_NODES.md matches csd/deps.py")
check(f" {VERSION}" in before.splitlines()[0], "MODELS_AND_NODES.md title has the version")

# 4. nothing shipped names the TE builds or the author's renamed files
shipped = ["README.md", "README.zh-CN.md", "MODELS_AND_NODES.md", "NOTICE.md", "locales/en/panel.json",
           "locales/zh/panel.json"] + [f"example_workflows/{n}" for n in os.listdir(os.path.join(HERE, "example_workflows"))]
for p in shipped:
    t = read(p)
    check(not re.search(r"TE-Speed|TESpeed|Qwqen21", t), f"no TE build / renamed file in {p}")
for d in D.DEPS:
    check(not re.search(r"TE-Speed|TESpeed", d["name"] + d["use"]), f"no TE build named in deps row {d['id']}")

# 5. one version everywhere
check(f'version = "{VERSION}"' in read("pyproject.toml"), "pyproject version")
# one version number on screen: the panel header (from version.py); the node title has none (user 2026-12-10)
for lang in ("en", "zh"):
    check(not re.search(r'"display_name":\s*"[^"]*v\d+\.\d+', read(f"locales/{lang}/nodeDefs.json")),
          f"node title without a version ({lang})")
check("v{VERSION}" not in read("csd/nodes.py").split("NODE_DISPLAY_NAME_MAPPINGS")[-1],
      "node display name without a version")
check("`v${this.meta.version}`" in read("web/h3md_csd_panel.js"), "panel header shows the version")
check(".title.replace(/\\sv\\d+" in read("web/h3md_csd_panel.js"), "old versioned node titles cleaned on load")
wf = os.listdir(os.path.join(HERE, "example_workflows"))
check(all(VERSION in n for n in wf), "example workflows carry the version")
check(f"H3MD_Character_Sheet_Designer_{VERSION}.json" in read("README.md") and
      f"H3MD_Character_Sheet_Designer_{VERSION}.json" in read("README.zh-CN.md"), "READMEs name this version's workflow")
check(read("CHANGELOG.md").split("\n## ")[1].startswith(VERSION), "CHANGELOG starts with this version")

# 6. UI: minimum width, preview clipped
js = read("web/h3md_csd_panel.js")
check("PANEL_MIN_W" in js and "node.onResize" in js, "panel minimum width")
check(re.search(r"\.csd-stage\{[^}]*overflow:hidden", js) is not None, "preview column clips its pictures")

# 7. locales: English has no Chinese, both have the same Setup keys
en, zh = json.loads(read("locales/en/panel.json")), json.loads(read("locales/zh/panel.json"))
check(not [k for k, v in en.items() if re.search(r"[一-鿿]", str(v)) and not k.startswith("help.")],
      "English UI text has no Chinese")
check({k for k in en if k.startswith("setup.")} == {k for k in zh if k.startswith("setup.")}, "Setup keys in both languages")
for k in re.findall(r'this\.T\("(setup\.[a-zA-Z]+)"\)', js):
    check(k in en, f"string defined: {k}")

# 8. every download row has what the Setup page needs
for d in D.DEPS:
    if d["how"] == "hf":
        check(bool(d.get("hf")) and all(p for _, p in d["files"]), f"download source: {d['id']}")
    if d["how"] == "manager":
        check(str(d.get("repo", "")).startswith("https://github.com/"), f"git address: {d['id']}")
    check(bool(D.page_url(d)), f"link: {d['id']}")

# 9. found by the 0.15 independent review - kept as permanent checks
for d in D.DEPS:
    if d["how"] == "manager" and d["id"] != "poseatlas":   # PoseAtlas is not in the ComfyUI registry
        check(bool(d.get("cnr")), f"registry id for Manager install: {d['id']}")
    if d["how"] == "hf":
        check(bool(d.get("size")), f"size shown on the Download button: {d['id']}")
check("pack_present" in js and "/deps/precheck" in js, "install waits for the pack folder and checks requirements first")
for p, n in (("csd/nodes.py", 6), ("csd/imaging.py", 1)):
    check(read(p).count("Setup page") >= n, f"missing-file errors point to the Setup page ({p})")
check("PANEL_MIN_W = 1340" in js and "NODE_MIN_W = PANEL_MIN_W + 40" in js and "node.onConfigure" in js, "minimum width 1340 + widget margins, clamped on load too")
check(not re.search(r"\.csd\{[^}]*min-width", js), "panel root has no min-width (it would stick out of the node)")
check("ComfyUI-GGUF" in {d["name"] for d in D.DEPS} and "h3vae" in {d["id"] for d in D.DEPS}, "GGUF pack and H3 video VAE listed")

print(f"{len(oks)} passed, {len(fails)} failed")
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
