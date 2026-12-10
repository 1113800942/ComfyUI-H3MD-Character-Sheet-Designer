"""Acceptance check for CSD 0.16 (own prompt enhancer, see docs/CSD_outline_20261209_001.md).

Written BEFORE the code, from the outline and the user's decisions of 2026-12-09. Nothing is handed over or
run as "done" unless every FAIL here is gone.

  python tools/check_pe_speed.py static                 # code checks, no GPU
  python tools/check_pe_speed.py run <run_dir> <log>    # after one sheet run: log + outputs + visual sign-off

Exit code 0 = PASS, 1 = FAIL. WARN lines never pass silently: they are listed in the report for the user.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSD = os.path.join(ROOT, "csd")
OFFICIAL_PE = r"D:\Comfy-Desktop\ComfyUI-Installs\ComfyUI (1)\ComfyUI\custom_nodes\ComfyUI-Prompt-Enhancer"
# packages the new enhancer may import (no server, no new dependency)
ALLOWED_IMPORTS = {"llama_cpp", "numpy", "PIL", "torch", "comfy", "folder_paths", "os", "re", "io", "gc", "json",
                   "time", "math", "hashlib", "ctypes", "typing", "dataclasses", "threading", "pathlib", "base64",
                   "contextlib", "__future__", "logging", "struct", "functools", "itertools", "collections"}

results: list[tuple[str, str, str]] = []   # (status, item, detail)


def check(ok: bool, item: str, detail: str = "", warn: bool = False):
    results.append(("PASS" if ok else ("WARN" if warn else "FAIL"), item, detail))


def read(p: str) -> str:
    with open(p, encoding="utf-8") as f:
        return f.read()


def sha(p: str) -> str:
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# --------------------------------------------------------------------------------------------- static checks
def static():
    ver = read(os.path.join(CSD, "version.py"))
    check('VERSION = "0.16"' in ver, "S1 version is 0.16", "csd/version.py")

    pe = os.path.join(CSD, "pe.py")
    check(os.path.isfile(pe), "S2 own enhancer csd/pe.py exists")
    if os.path.isfile(pe):
        src = read(pe)
        check("ComfyUI-Prompt-Enhancer" in src and "MIT" in src, "S3 MIT source credited in pe.py")
        mods = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                mods.add(node.module.split(".")[0])
        bad = sorted(m for m in mods if m not in ALLOWED_IMPORTS)
        check(not bad, "S4 no new dependency (imports)", ", ".join(bad) or "ok")
        check(not re.search(r"llama.server|subprocess|requests\.|urllib|http\.client|Popen", src),
              "S5 no server / subprocess / network in pe.py")
        check("unload_all_models" not in src.split("def load_once")[-1] if "def load_once" in src else True,
              "S6 no unload_all_models between cells")
        check(bool(re.search(r"llama_memory_seq_cp", src)), "S7 shared prefix copied to each cell (seq_cp)")
        check("</think>" in src, "S8 plan closed in place with </think> (no restart, no re-read)")
        check(not re.search(r"swap_thinking|_reset_runtime", src), "S9 no handler rebuild / memory wipe between plan and answer")
        for tag in ("[PE] load", "[PE] prefix", "[PE] cell", "[PE] unload", "[PE] timing"):
            check(tag in src, f"S10 log line '{tag}' printed (needed by the run check)")

    # bundled official system prompts, byte-identical
    for name in ("system_prompt_edit.txt", "system_prompt_t2i.txt"):
        mine = os.path.join(CSD, "pe_prompts", name)
        off = os.path.join(OFFICIAL_PE, "pe_prompts", name)
        if os.path.isfile(off):
            check(os.path.isfile(mine) and sha(mine) == sha(off), f"S11 {name} identical to the official one")
        else:
            check(os.path.isfile(mine), f"S11 {name} bundled", "official copy not found to compare", warn=True)

    # thinking: on, no limit, by default (user 2026-12-09 22:30)
    spec = read(os.path.join(CSD, "spec.py"))
    check(re.search(r"pe_plan:\s*int\s*=\s*-1", spec) is not None, "S12 default plan length = -1 (no limit)")
    check(re.search(r"pe_think:\s*bool\s*=\s*True", spec) is not None, "S13 default thinking = on")
    check('data.get("pePlan", -1)' in spec, "S14 a spec without pePlan reads as no limit")
    js = "".join(read(os.path.join(dp, f)) for dp, _, fs in os.walk(os.path.join(ROOT, "web"))
                 for f in fs if f.endswith(".js")) if os.path.isdir(os.path.join(ROOT, "web")) else ""
    m = re.search(r"pePlan\s*[:=]\s*(-?\d+)", js)
    check(m is None or m.group(1) == "-1", "S15 panel default pePlan = -1", m.group(0) if m else "not in JS")

    # the old enhancer node is no longer used by the sheet
    nodes = read(os.path.join(CSD, "nodes.py"))
    check("QwenImage21PromptEnhancer" not in nodes and "QwenImage21PELoaderGGUF" not in nodes,
          "S16 nodes.py no longer builds the old enhancer nodes")
    deps = read(os.path.join(CSD, "deps.py"))
    pe_dep = re.search(r'\{"id":\s*"pe".*?"need":\s*"(\w+)"', deps, re.S)
    check(pe_dep is None or pe_dep.group(1) != "required", "S17 ComfyUI-Prompt-Enhancer not required any more")
    check(re.search(r'"id":\s*"llama_cpp".*?"need":\s*"required"', deps, re.S) is not None,
          "S18 llama_cpp still listed as required (unchanged dependency)")

    # derived cells: 图1 first cell, 图2 face cut, 图3 pose / angle mannequin (fixed first, changing last)
    sys.path.insert(0, ROOT)
    try:
        import importlib
        P = importlib.import_module("csd.prompts")
        check(getattr(P, "DERIVED_ORDER", None) == ("base", "prop", "face_cut", "pose"),
              "S19 DERIVED_ORDER = base, prop, face_cut, pose (prop: user 2026-12-10 00:31)")
        # the mannequin sentences take its number ({p}); with the face cut as 图2 the mannequin is 图3
        ok20 = all("{p}" in t and "图2的姿势" not in t for t in (P.POSE_SWAP_ZH, P.POSE_PLAIN_ZH, P.ANGLE45_ZH)) and \
            "图3的姿势" in P.POSE_SWAP_ZH.format(p=3) and "图3的姿势" in P.ANGLE45_ZH.format(p=3)
        check(ok20, "S20 pose / angle sentences name the mannequin by its number (图3 after the face cut)")
        check("图2只提供长相" in P.FACE_CUT_ZH.format(n=2), "S21 face-cut sentence names 图2")
        # (S21b, a text search for where nodes.py puts the face cut, was replaced by S25, which builds every cell)
        hidden = getattr(P, "PROP_HIDDEN_ZH", "")
        check("{n}" in hidden, "S22 prop-invisible rule text exists (PROP_HIDDEN_ZH, with the prop's number)")
        face = {"role": "face", "file": "a.png"}
        prop = {"role": "prop", "file": "p.png", "note": "手上托着香水瓶"}
        with_prop = P.cell_request("full_front", [face, prop])
        without = P.cell_request("full_front", [face])
        check(hidden.format(n=2) in with_prop and "看不见" not in without, "S23 prop rule only when a prop picture is given")
    except Exception as e:   # the module needs ComfyUI: run with ComfyUI's python
        check(False, "S19-S23 prompts module checks", f"import failed: {e}")

    # first cell unchanged: every first-cell request equals main's, apart from the added prop rule
    try:
        old_src = subprocess.run(["git", "show", "main:csd/prompts.py"], cwd=ROOT, capture_output=True,
                                 text=True, encoding="utf-8", check=True).stdout
        import types
        old = types.ModuleType("csd.prompts_main")
        old.__dict__["__package__"] = "csd"
        exec(compile(old_src, "prompts_main.py", "exec"), old.__dict__)
        roles = [[{"role": "face"}], [{"role": "face"}, {"role": "outfit", "slot": "outfit"}],
                 [{"role": "face"}, {"role": "outfit", "slot": "top,shoes"}, {"role": "background"}],
                 [{"role": "face"}, {"role": "outfit", "slot": "dress"}, {"role": "prop", "note": "拿着伞"},
                  {"role": "background"}]]
        diff = []
        for view in ("full_front", "full_45_right", "full_profile_left", "full_back", "bust"):
            for pics in roles:
                a = old.cell_request(view, pics)
                b = P.cell_request(view, pics)
                for k in range(1, 6):
                    b = b.replace("，" + getattr(P, "PROP_HIDDEN_ZH", "\0{n}").format(n=k), "")
                if a != b:
                    diff.append(f"{view} {[r['role'] for r in pics]}")
        check(not diff, "S24 first-cell requests identical to 0.15 (except the prop rule)", "; ".join(diff[:5]))
    except Exception as e:
        check(False, "S24 first-cell requests identical to 0.15", f"could not compare: {e}")

    # every branch of every cell, built as a graph with 0.15 and 0.16 (user 2026-12-09 23:20: a change in one branch
    # must not break the others): tools/graph_compare.py
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "tools", "graph_compare.py")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    last = [l for l in p.stdout.splitlines() if l.startswith(("PASS:", "FAIL:"))]
    check(p.returncode == 0, "S25 every cell of 19 sheets: no-enhancer cells identical to 0.15, enhancer cells "
          "differ only in the picture numbers", (last[-1] if last else p.stdout[-300:] + p.stderr[-300:]))


# ------------------------------------------------------------------------------------------------ run checks
def run(run_dir: str, log_path: str):
    log = read(log_path)
    pe_lines = [l for l in log.splitlines() if "[PE]" in l]
    loads = [l for l in pe_lines if "[PE] load" in l]
    nodes = [l for l in pe_lines if "[PE] node" in l]
    # the first cell has its own enhancer node (its picture must be drawn before the changed cells are written):
    # with "unload after use" off the enhancer is loaded once per sheet; with it on, at most once per node
    unload_on = any("unload=1" in l for l in nodes)
    check(len(loads) <= max(1, len(nodes)) and (unload_on or len(loads) == 1),
          "R1 enhancer loaded once per sheet (unload off) / at most once per enhancer node (unload on)",
          f"{len(loads)} loads, {len(nodes)} nodes, unload={'on' if unload_on else 'off'}")
    unloads = [l for l in pe_lines if "[PE] unload" in l]
    check(len(unloads) <= (len(nodes) if unload_on else 0), "R2 unloads only where Settings ask (per node / none)",
          f"{len(unloads)}")
    cells = [l for l in pe_lines if "[PE] cell" in l]
    check(bool(cells), "R3 every enhanced cell logged", f"{len(cells)} cells")
    check(all("parse_ok=1" in l for l in cells), "R4 every answer parsed", "; ".join(l for l in cells if "parse_ok=1" not in l)[:300])
    check(all("truncated=0" in l for l in cells), "R5 no plan cut short (no limit by default)", warn=True)
    pre = [l for l in pe_lines if "[PE] prefix" in l]
    seqs = [int(m.group(1)) for l in pre for m in [re.search(r"seqs=(\d+)", l)] if m]
    jobs = [int(m.group(1)) for l in nodes for m in [re.search(r"jobs=(\d+)", l)] if m]
    many = any(j >= 2 for j in jobs)
    check(not many or any(s >= 2 for s in seqs), "R6 changed cells written side by side (seqs>=2)",
          f"node jobs {jobs}, prefix seqs {seqs}" + (" - fell back to one by one" if many and seqs and max(seqs) < 2 else ""))
    rd = [l for l in pe_lines if "reread" in l.lower()]
    check(not rd, "R7 no picture read twice for one cell", "; ".join(rd)[:200])
    t = [l for l in pe_lines if "[PE] timing" in l]
    check(bool(t), "R8 timing summary printed", t[-1] if t else "")

    st = json.load(open(os.path.join(run_dir, "run.json"), encoding="utf-8"))
    st = st.get("settings", st)          # run.json keeps views / prompts under "settings"
    n = len(st.get("views", []))
    check(n > 0, "R0 run.json lists the cells (views)", f"{n} cells")
    missing = [i for i in range(1, n + 1) if not os.path.isfile(os.path.join(run_dir, f"cell_{i}.png"))]
    check(n > 0 and not missing, "R9 every cell drawn and saved", f"missing {missing}")
    prompts = st.get("prompts") or {}
    bad = [k for k, v in prompts.items() if not v.strip() or "<think>" in v or "</think>" in v]
    check(not bad, "R10 prompts non-empty, no thinking text in them", f"cells {bad}")

    # visual check (HARD RULE 2026-12-02): crops are made here, the verdicts are written by the inspector after
    # looking at every crop zoomed in; without a verdict for every cell this check fails
    from PIL import Image
    qa = os.path.join(run_dir, "_qa")
    os.makedirs(qa, exist_ok=True)
    for i in range(1, n + 1):
        p = os.path.join(run_dir, f"cell_{i}.png")
        if os.path.isfile(p):
            im = Image.open(p).convert("RGB")
            w, h = im.size
            for k, (x0, y0) in enumerate(((0, 0), (w // 2, 0), (0, h // 2), (w // 2, h // 2))):
                im.crop((x0, y0, x0 + w // 2, y0 + h // 2)).resize((w, h)).save(os.path.join(qa, f"cell_{i}_q{k + 1}.png"))
    vp = os.path.join(run_dir, "qa_visual.json")
    verdict = json.load(open(vp, encoding="utf-8")) if os.path.isfile(vp) else {}
    verdict = {k: v for k, v in verdict.items() if isinstance(v, dict)}   # "_notes" and the like are free text
    need = ("hands", "feet", "limbs", "outfit", "colour", "prop")
    lacking = [i for i in range(1, n + 1) if str(i) not in verdict or any(k not in verdict[str(i)] for k in need)]
    check(n > 0 and not lacking, "R11 every cell inspected zoomed in (hands, feet, limbs, outfit, colour, prop)",
          f"no verdict for cells {lacking} - crops in {qa}")
    fails = {c: [k for k, v in d.items() if v != "ok"] for c, d in verdict.items() if any(v != "ok" for v in d.values())}
    check(not fails, "R12 no defect found in the visual check", json.dumps(fails, ensure_ascii=False))


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("static", "run"):
        print(__doc__)
        return 2
    static() if sys.argv[1] == "static" else run(sys.argv[2], sys.argv[3])
    for s, item, d in results:
        print(f"[{s}] {item}" + (f" -- {d}" if d else ""))
    nfail = sum(s == "FAIL" for s, _, _ in results)
    nwarn = sum(s == "WARN" for s, _, _ in results)
    print(f"\n{'PASS' if not nfail else 'FAIL'}: {nfail} fail, {nwarn} warn, {len(results)} checks")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
