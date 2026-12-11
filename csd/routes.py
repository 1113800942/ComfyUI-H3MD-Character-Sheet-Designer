"""HTTP routes the panel uses. Read-only in step 1: the lists the panel draws its cards from, the model status,
and the language pack. Nothing here touches the GPU."""
from __future__ import annotations

import json
import os

from . import models as M
from . import wardrobe as W
from . import spec as S
from .version import ROUTE, TAG, VERSION

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ("en", "zh")


def load_strings(lang: str) -> dict:
    """English is the base; another language only overrides keys it has (a missing key shows in English,
    never as a mixed label)."""
    def read(code):
        p = os.path.join(_HERE, "locales", code, "panel.json")
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}
    out = read("en")
    if lang in LANGS and lang != "en":
        out.update(read(lang))
    return out


def register_routes():
    try:
        from aiohttp import web
        from server import PromptServer
        routes = PromptServer.instance.routes
    except Exception as e:  # imported outside ComfyUI (tests): nothing to register
        print(f"{TAG} routes not registered: {e}")
        return

    @routes.get(f"{ROUTE}/meta")
    async def meta(request):
        return web.json_response({"version": VERSION, **S.public_meta()})

    @routes.get(f"{ROUTE}/models")
    async def model_status(request):
        from . import deps as D
        return web.json_response({**M.status_for_panel(), "recommended": D.recommended()})

    @routes.get(f"{ROUTE}/deps")
    async def deps_status(request):
        """Setup page: every node pack and model this node uses, installed or not (deps.DEPS)."""
        import asyncio
        from . import deps as D
        from . import download as DL
        rows = await asyncio.get_running_loop().run_in_executor(None, D.status)
        return web.json_response({"items": rows, "jobs": DL.progress(), "recommended": D.recommended()})

    @routes.post(f"{ROUTE}/deps/status")
    async def deps_status_for(request):
        """0.17: the Setup page for the slots of the node it is opened from (its Settings: models, loras)."""
        import asyncio
        from . import deps as D
        from . import download as DL
        body = await request.json()
        models = {k: str(v) for k, v in (body.get("models") or {}).items() if isinstance(v, str)}
        loras = None
        if isinstance(body.get("loras"), list):
            spec, _ = S.parse_payload(json.dumps({"loras": body["loras"]}))
            loras = spec.loras
        speed = str(body["speed"]) if str(body.get("speed", "")) in S.SPEEDS else S.DEFAULT_SPEED
        rows = await asyncio.get_running_loop().run_in_executor(None, D.status, models, loras, speed)
        return web.json_response({"items": rows, "jobs": DL.progress(), "recommended": D.recommended()})

    @routes.post(f"{ROUTE}/deps/download")
    async def deps_download(request):
        from . import download as DL
        body = await request.json()
        return web.json_response(DL.start(str(body.get("id", ""))))

    @routes.post(f"{ROUTE}/deps/precheck")
    async def deps_precheck(request):
        import asyncio
        from . import deps as D
        body = await request.json()
        d = D.by_id(str(body.get("id", "")))
        if d is None or d.get("kind") != "node":
            return web.json_response({"error": "unknown pack"}, status=400)
        res = await asyncio.get_running_loop().run_in_executor(None, D.precheck, d)
        return web.json_response(res)

    @routes.get(f"{ROUTE}/deps/pack_present")
    async def deps_pack_present(request):
        from . import deps as D
        d = D.by_id(request.query.get("id", ""))
        return web.json_response({"present": bool(d) and D.pack_folder_present(d)})

    @routes.post(f"{ROUTE}/deps/cancel")
    async def deps_cancel(request):
        from . import download as DL
        body = await request.json()
        DL.cancel(str(body.get("id", "")))
        return web.json_response({"ok": True})

    @routes.post(f"{ROUTE}/report")
    async def report(request):
        """Diagnostic report (header button): a .zip saved to output/H3MD_reports and downloaded (see report.py)."""
        import asyncio
        import urllib.parse
        from . import report as R
        try:
            body = await request.json()

            def job():
                r = R.build(body.get("sheet") or {}, body.get("run"))
                data = R.write_zip(r)
                return data, R.save(data), r
            data, name, r = await asyncio.get_running_loop().run_in_executor(None, job)
        except Exception as e:   # noqa: BLE001 - shown in the panel
            return web.json_response({"error": str(e)}, status=400)
        return web.Response(body=data, content_type="application/zip", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(name),
            "X-CSD-Findings": str(len(r["findings"])), "X-CSD-Saved": f"output/{R.REPORT_SUBDIR}/{name}"})

    @routes.get(f"{ROUTE}/poses")
    async def poses(request):
        """Bundled full-body poses for the Poses page."""
        from . import poses as PZ
        return web.json_response(PZ.catalog())

    def _thumb_response(path):
        if not path:
            return web.Response(status=404)
        return web.FileResponse(path)

    @routes.get(f"{ROUTE}/pose_thumb/{{name}}")
    async def pose_thumb(request):
        from . import poses as PZ
        n = PZ._safe_id(request.match_info["name"])
        return _thumb_response(PZ.thumb_path(n) if n else None)

    @routes.get(f"{ROUTE}/costume_thumb/{{name}}")
    async def costume_thumb(request):
        from . import wardrobe as W
        n = W._safe_id(request.match_info["name"])
        return _thumb_response(W.costume_thumb_path(n) if n else None)

    @routes.get(f"{ROUTE}/history")
    async def history(request):
        """The latest runs, newest first (temp ones and saved ones), with small pictures only."""
        from .imaging import list_runs
        import asyncio
        limit = max(1, min(30, int(request.query.get("limit", "12"))))
        items = await asyncio.get_running_loop().run_in_executor(None, list_runs, limit)
        return web.json_response({"items": items})

    @routes.get(f"{ROUTE}/settings")
    async def get_settings(request):
        """The save folder (Settings): the folder inside output/ and its full path on this machine."""
        from . import imaging as IM
        return web.json_response({"saveDir": IM.save_dir(), "path": IM.output_root()})

    @routes.post(f"{ROUTE}/settings")
    async def set_settings(request):
        from . import imaging as IM
        try:
            body = await request.json()
            sub = IM.set_save_dir(str(body.get("saveDir", "")))
            return web.json_response({"saveDir": sub, "path": IM.output_root()})
        except Exception as e:   # noqa: BLE001 - shown in the panel
            return web.json_response({"error": str(e)}, status=400)

    @routes.post(f"{ROUTE}/save")
    async def save(request):
        """The Save button: copy a run from the temp folder to output/h3md_csd/."""
        from .imaging import save_run
        try:
            body = await request.json()
            return web.json_response({"path": save_run(str(body.get("run", "")))})
        except Exception as e:   # noqa: BLE001
            return web.json_response({"error": str(e)}, status=400)

    for kind in ("wardrobe", "props"):
        def make(kind):
            async def lst(request):
                return web.json_response({"items": W.list_items(kind)})

            async def add(request):
                try:
                    body = await request.json()
                    return web.json_response({"item": W.add_item(body.get("file", ""), body.get("name", ""),
                                                                 body.get("slot", "outfit"), body.get("note", ""), kind)})
                except (ValueError, OSError) as e:
                    return web.json_response({"error": str(e)}, status=400)

            async def rm(request):
                W.remove_item(request.match_info["item_id"], kind)
                return web.json_response({"ok": True})
            return lst, add, rm
        lst, add, rm = make(kind)
        routes.get(f"{ROUTE}/{kind}")(lst)
        routes.post(f"{ROUTE}/{kind}")(add)
        routes.delete(f"{ROUTE}/{kind}/{{item_id}}")(rm)

    @routes.get(f"{ROUTE}/expressions")
    async def expr_list(request):
        from . import expressions as X
        return web.json_response({"items": X.catalog()})

    @routes.get(f"{ROUTE}/expr_thumb/{{name}}")
    async def expr_thumb(request):
        from . import expressions as X
        n = os.path.basename(request.match_info["name"])
        p = os.path.join(X.THUMBS, n)
        if not n.endswith(".jpg") or not os.path.isfile(p):
            return web.Response(status=404)
        return web.FileResponse(p)

    @routes.post(f"{ROUTE}/expressions")
    async def expr_save(request):
        from . import expressions as X
        try:
            body = await request.json()
            return web.json_response({"item": X.save_csd(body.get("name", ""), body.get("label", ""), body.get("cell", {}))})
        except (ValueError, OSError, KeyError) as e:
            return web.json_response({"error": str(e)}, status=400)

    @routes.post(f"{ROUTE}/expr_preview")
    async def expr_preview(request):
        """Live preview while adjusting: the expression on a saved result's finished cell or on the face
        picture, with the face engine only (no Qwen run). -> JPEG."""
        import asyncio
        import io
        from PIL import Image
        from . import expressions as X
        from . import imaging as IM
        try:
            body = await request.json()
            cfg = body.get("cfg") or {}
            if body.get("run"):
                d = IM.run_dir(str(body["run"]))
                i = int(body.get("cell", 0)) + 1
                src = os.path.join(d, f"cell_{i}.png")   # the finished cell: Apply puts the expression on it
            else:
                import folder_paths
                root = os.path.normpath(folder_paths.get_input_directory())
                src = os.path.normpath(os.path.join(root, str(body.get("file", ""))))
                if not src.startswith(root + os.sep):
                    raise ValueError("bad picture path")
            img = Image.open(src).convert("RGB")
            img.thumbnail((2048, 2048))   # full detail: in a wider cell the face is small

            def work():
                import numpy as np
                a = np.asarray(img)
                out, box = X.apply(a, cfg, with_box=True) if cfg.get("expr") else (a, None)
                im = Image.fromarray(out)
                if box is None and body.get("box"):
                    box = tuple(body["box"])
                if box:   # the face, a little wider, so the change can be seen
                    x0, y0, x1, y1 = box
                    cx, cy, half = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * 0.75
                    im = im.crop((int(max(0, cx - half)), int(max(0, cy - half * 1.15)),
                                  int(min(im.width, cx + half)), int(min(im.height, cy + half * 1.15))))
                im.thumbnail((720, 720))
                if body.get("run"):   # graded like the sheet, so the preview has the colour Apply will give
                    im = IM.grade(im, IM.run_colour(str(body["run"]), body.get("colour")))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=88)
                return buf.getvalue()
            data = await asyncio.get_running_loop().run_in_executor(None, work)
            return web.Response(body=data, content_type="image/jpeg")
        except Exception as e:   # noqa: BLE001 - shown in the panel (e.g. no face found)
            return web.json_response({"error": str(e)}, status=400)

    @routes.post(f"{ROUTE}/rebuild")
    async def rebuild(request):
        """Assemble a saved run again (name, labels, colour); no GPU."""
        from . import imaging as IM
        try:
            body = await request.json()
            ec = {int(k): v for k, v in (body.get("exprCells") or {}).items() if isinstance(v, dict)}
            fn = IM.rebuild
            if ec:   # the face engine is a few seconds of work: off the server's event loop
                import asyncio
                import functools
                saved = await asyncio.get_running_loop().run_in_executor(None, functools.partial(
                    IM.rebuild, str(body.get("run", "")), str(body.get("name", ""))[:80], bool(body.get("labels", True)),
                    body.get("colour") or {}, ec))
                return web.json_response({"saved": saved})
            saved = fn(str(body.get("run", "")), str(body.get("name", ""))[:80], bool(body.get("labels", True)),
                       body.get("colour") or {})
            return web.json_response({"saved": saved})
        except Exception as e:   # noqa: BLE001 - shown in the panel
            return web.json_response({"error": str(e)}, status=400)

    @routes.get(f"{ROUTE}/strings")
    async def strings(request):
        lang = request.query.get("lang", "en").split("-")[0].lower()
        return web.json_response(load_strings(lang if lang in LANGS else "en"))
