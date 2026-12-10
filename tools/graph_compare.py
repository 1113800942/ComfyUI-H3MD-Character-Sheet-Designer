"""0.15 vs 0.16, cell by cell, without the GPU (asked by the user 2026-12-09 23:20: "did the picture numbers follow
through to the other cells - the ones without the enhancer, 45 degrees, back, the ones that cannot change pose?").

Builds the whole graph of several sheets with both versions (only built, nothing runs) and compares, for every
picture step (TextEncodeQwenImage21), what it is finally given:
  - a cell that goes straight to the encoder (no enhancer): sentence and picture order identical to 0.15;
  - a cell that goes through the enhancer: the same pictures, and the same request once the 图N numbers are mapped
    to the new order (plus the 0.16 prop rule); the encoder gets the pictures in the order the enhancer saw them.

  python tools/graph_compare.py              -> runs both versions in their own process, prints PASS / FAIL
  python tools/graph_compare.py dump <root>  -> (internal) prints the graph summary of the package at <root>
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

COMFY = r"D:\Comfy-Desktop\ComfyUI-Installs\ComfyUI (1)\ComfyUI"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = os.path.join(os.path.dirname(HERE), "_main_wt")
FACE = "h3md_csd/abby-half.png"
# a picture of its own for the prop (2026-12-10): with the face file reused, the prop picture could not be told apart
PROP = "h3md_csd/2cbdc08a95c1433f5ac5cb387a23103bd2db1056_2_500x500.jpeg"
PROP_NOTE = "手上托着香水瓶"
RULE = "如果图{n}的道具在这个姿势或角度里看不见，就忽略它，不要硬画出来"
FIRST = "道具怎么拿以图{n}的说明为准，姿势里那只手如果在撑地或做别的，就改成拿道具，其他部位照姿势不变"


def scenarios(poses: list[str]) -> list[tuple[str, dict]]:
    face = {"file": FACE, "role": "face", "note": "", "slot": "outfit"}
    outfit = {"file": "", "role": "outfit", "note": "", "slot": "outfit", "library": "costume",
              "lib_id": "underwear_women_01"}
    prop = {"file": PROP, "role": "prop", "note": PROP_NOTE, "slot": "outfit"}
    bg = {"file": FACE, "role": "background", "note": "", "slot": "outfit"}
    base = {"speed": "8", "resolution": "1440p", "background": "light", "labels": True, "seed": 12345,
            "pose": "Neutral", "peUnload": False}
    out = []
    for lay in ("single", "hero4", "head22", "body22", "turn3", "expr23", "close22"):
        out.append((f"{lay}/plain", {**base, "layout": lay, "refs": [face, outfit]}))
        out.append((f"{lay}/prop+bg", {**base, "layout": lay, "refs": [face, outfit, prop, bg]}))
    cells_body = {"c2": {"pose": poses[0]}, "c3": {"pose": poses[1]}, "c4": {"pose": poses[2]}}
    for lay in ("body22", "hero4", "turn3"):
        out.append((f"{lay}/poses", {**base, "layout": lay, "refs": [face, outfit, prop], "cells": cells_body}))
    out.append(("body22/pose-first", {**base, "layout": "body22", "refs": [face, outfit],
                                      "cells": {"c1": {"pose": poses[0]}, "c2": {"pose": poses[1]}}}))
    out.append(("adult22/plain", {**base, "layout": "adult22", "adult": True, "refs": [face]}))
    return out


def dump(root: str):
    sys.path.insert(0, COMFY)
    os.chdir(COMFY)
    import folder_paths  # noqa: F401
    from utils.extra_config import load_extra_path_config
    for y in ("extra_model_paths.yaml",):
        if os.path.isfile(y):
            load_extra_path_config(y)
    import nodes as comfy_nodes  # noqa: F401
    sys.path.insert(0, root)
    from csd import nodes as N, models as M, poses as PZ, spec as S
    M.node_available = lambda *a, **k: True          # only the graph is built: other packs need not be loaded
    cat = PZ.catalog()
    ids = [p["id"] for p in cat.get("items", []) if isinstance(p, dict) and p.get("id")]
    if len(ids) < 3:
        raise SystemExit("FAIL: fewer than 3 poses in the library - the pose scenarios would test nothing")
    res = {}
    for name, data in scenarios(ids[:3]):
        cells = {c.id for c in S.parse_payload(json.dumps({**data, "cells": {}}))[0].layout_obj().cells}
        if "cells" in data:
            data = {**data, "cells": {k: v for k, v in data["cells"].items() if k in cells}}
        try:
            out = N.H3MDCharacterSheetDesigner().run(json.dumps(data, ensure_ascii=False))
            graph = out["expand"]
            graph = graph if isinstance(graph, dict) and all(isinstance(v, dict) for v in graph.values()) else graph
            res[name] = summarise(graph)
        except Exception as e:   # recorded, compared too: both versions must fail the same way
            res[name] = {"error": f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"}
    print("@@JSON@@" + json.dumps(res, ensure_ascii=False))


def summarise(g: dict) -> list:
    def label(link):
        if not isinstance(link, list):
            return f"value:{link}"
        n = g[str(link[0])]
        c, i = n["class_type"], n["inputs"]
        if c == "LoadImage":
            return "load:" + str(i.get("image"))
        if c == "CSDLoadLibraryImage":
            return "lib:" + os.path.basename(str(i.get("path")))
        if c in ("CSDFaceCut", "CSDLoadRunImage", "EmptyImage", "CSDFrame"):
            return c
        if c in ("ImageScaleToTotalPixels", "ImageScale", "CSDRGB") and isinstance(i.get("image"), list):
            inner = label(i["image"])
            return inner if inner.startswith(("load:", "lib:")) else "drawn"
        return "drawn"

    def text(link):
        if not isinstance(link, list):
            return {"kind": "raw", "request": link, "images": None}
        n = g[str(link[0])]
        c, i = n["class_type"], n["inputs"]
        if c == "StringConcatenate":
            t = text(i["string_b"])
            t["trigger"] = i.get("string_a")
            return t
        if c == "QwenImage21PromptEnhancer":
            imgs = [label(i[f"Image {k}"]) for k in range(1, 17) if f"Image {k}" in i]
            return {"kind": "pe", "request": i["Prompt"], "images": imgs}
        if c == "CSDEnhance":
            job = json.loads(i["jobs"])[link[1]]
            return {"kind": "pe", "request": job["request"], "images": [label(i[f"image_{k}"]) for k in job["images"]]}
        return {"kind": "other:" + c, "request": None, "images": None}

    rows = []
    for nid in sorted(g, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = g[nid]
        if n["class_type"] != "TextEncodeQwenImage21":
            continue
        i = n["inputs"]
        enc_imgs = [label(i[f"images.image_{k}"]) for k in range(1, 17) if f"images.image_{k}" in i]
        rows.append({**text(i["prompt"]), "encoder_images": enc_imgs})
    return rows


def renumber(req: str, old: list, new: list) -> str:
    """The old request with each 图N moved to where that picture now is."""
    used = [False] * len(new)
    mapping = {}
    for k, lab in enumerate(old, start=1):
        for j, l2 in enumerate(new):
            if not used[j] and l2 == lab:
                used[j] = True
                mapping[k] = j + 1
                break
    return re.sub(r"图(\d+)", lambda m: f"图{mapping.get(int(m.group(1)), m.group(1))}", req)


def strip_prop_rule(req: str) -> str:
    rule = r"如果图\d+的道具在这个姿势或角度里看不见，就忽略它，不要硬画出来"
    return re.sub(f"，{rule}|{rule}。", "", req)   # the clause form ("，...") or the sentence form ("...。")


def compare():
    py = sys.executable
    got = {}
    for tag, root in (("0.15", MAIN), ("0.16", HERE)):
        p = subprocess.run([py, "-X", "utf8", os.path.abspath(__file__), "dump", root], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        line = next((l for l in p.stdout.splitlines() if l.startswith("@@JSON@@")), None)
        if line is None:
            print(p.stdout[-3000:], p.stderr[-3000:])
            sys.exit(f"FAIL: could not build the graphs of {tag}")
        got[tag] = json.loads(line[8:])
    fails, n_cells = [], 0
    for name in got["0.15"]:
        a, b = got["0.15"][name], got["0.16"].get(name)
        if isinstance(a, dict) or isinstance(b, dict):
            if a != b:
                fails.append(f"{name}: build differs: {a} vs {b}")
            continue
        if len(a) != len(b):
            fails.append(f"{name}: {len(a)} picture steps in 0.15, {len(b)} in 0.16")
            continue
        for k, (x, y) in enumerate(zip(a, b), start=1):
            n_cells += 1
            where = f"{name} step {k}"
            if x["kind"] != y["kind"]:
                fails.append(f"{where}: {x['kind']} -> {y['kind']}")
                continue
            if x.get("trigger") != y.get("trigger"):
                fails.append(f"{where}: trigger words changed")
            if x["kind"] == "raw":
                if x["request"] != y["request"] or x["encoder_images"] != y["encoder_images"]:
                    fails.append(f"{where} (no enhancer): changed\n   0.15 {x['encoder_images']} {x['request']}\n"
                                 f"   0.16 {y['encoder_images']} {y['request']}")
                continue
            # 0.16 (user 2026-12-10 00:31): a changed cell the enhancer writes (图1 = the drawn first cell) is also
            # given the user's prop picture, right after 图1, and the user's note word for word + the hidden rule
            yreq, yimgs = y["request"], list(y["images"])
            changed = bool(x["images"]) and x["images"][0] == "drawn"
            prop_lab = "load:" + PROP
            has_prop = "/prop" in name or name.endswith("/poses")   # the scenarios that carry the prop picture
            if changed and has_prop:
                if len(yimgs) < 2 or yimgs[1] != prop_lab:
                    fails.append(f"{where}: changed cell without the prop picture as 图2: {yimgs}")
                else:
                    clause = f"，图2：{PROP_NOTE}，" + FIRST.format(n=2) + "，" + RULE.format(n=2)
                    if not yreq.endswith(clause):
                        fails.append(f"{where}: changed cell without the user's prop note + rule at the end: {yreq}")
                    yreq = yreq[: -len(clause)] if yreq.endswith(clause) else yreq
                    yimgs = yimgs[:1] + yimgs[2:]
                    yreq = re.sub(r"图(\d+)", lambda m: f"图{int(m.group(1)) - 1}" if int(m.group(1)) > 2 else m.group(0), yreq)
            elif prop_lab in yimgs and prop_lab not in x["images"]:
                fails.append(f"{where}: prop picture added to a cell that is not a changed enhancer cell")
            if sorted(x["images"]) != sorted(yimgs):
                fails.append(f"{where}: pictures differ {x['images']} vs {y['images']}")
            if y["encoder_images"] != y["images"]:
                fails.append(f"{where}: the encoder's picture order {y['encoder_images']} is not the enhancer's {y['images']}")
            if strip_prop_rule(yreq) != strip_prop_rule(renumber(x["request"], x["images"], yimgs)):
                fails.append(f"{where} (enhancer): request differs beyond the numbers\n   0.15 {x['images']} {x['request']}\n"
                             f"   0.16 {y['images']} {y['request']}")
    for f in fails:
        print("[FAIL]", f)
    print(f"\n{'PASS' if not fails else 'FAIL'}: {len(got['0.15'])} sheets, {n_cells} picture steps compared, "
          f"{len(fails)} differences")
    return 1 if fails else 0


def show():
    """Every sheet's picture steps of 0.16, short: kind[pictures] (to see what the comparison covered)."""
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "dump", HERE], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    d = json.loads(next(l for l in p.stdout.splitlines() if l.startswith("@@JSON@@"))[8:])
    short = lambda x: x.replace("load:" + FACE, "FACE").replace("lib:underwear_women_01.png", "OUTFIT")
    for k, v in d.items():
        print(k, "ERROR " + v["error"] if isinstance(v, dict) else
              " | ".join(f"{r['kind']}[{','.join(short(x) for x in r['encoder_images'])}]" for r in v))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "dump":
        dump(sys.argv[2])
    elif len(sys.argv) > 1 and sys.argv[1] == "show":
        show()
    else:
        sys.exit(compare())
