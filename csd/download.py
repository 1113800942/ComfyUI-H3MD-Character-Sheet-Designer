"""Download buttons of the Setup page: one model entry of deps.DEPS at a time, from Hugging Face, in a background
thread. Files land as <name>.part and are renamed when complete, so a stopped download never leaves a broken model.
Uses `requests`, which ComfyUI itself requires - nothing new to install."""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from . import deps as D
from .version import TAG

_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def progress() -> dict[str, Any]:
    with _lock:
        return {k: dict(v) for k, v in _jobs.items()}


def cancel(dep_id: str) -> None:
    with _lock:
        if dep_id in _jobs:
            _jobs[dep_id]["cancel"] = True


def _refresh_lists() -> None:
    """Let ComfyUI see the new file without a restart."""
    try:
        import folder_paths
        cache = getattr(folder_paths, "filename_list_cache", None)
        if isinstance(cache, dict):
            cache.clear()
    except Exception:
        pass


def _fetch(job: dict, url: str, dest: str) -> None:
    import requests
    headers = {}
    tok = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    if have:
        headers["Range"] = f"bytes={have}-"
    with requests.get(url, headers=headers, stream=True, timeout=60, allow_redirects=True) as r:
        if r.status_code == 416:   # the .part is already complete
            os.replace(part, dest)
            return
        r.raise_for_status()
        resumed = r.status_code == 206
        if not resumed:
            have = 0
        total = int(r.headers.get("Content-Length") or 0) + have
        with _lock:
            job["file_total"] = total
        with open(part, "ab" if resumed else "wb") as f:
            for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                if job.get("cancel"):
                    raise InterruptedError("cancelled")
                f.write(chunk)
                have += len(chunk)
                with _lock:
                    job["file_done"] = have
    os.replace(part, dest)


def _run(dep: dict, job: dict) -> None:
    try:
        files = dep.get("files") or []
        for i, (name, path) in enumerate(files):
            folder = D.target_dir(dep, i)
            if not folder or not path:
                raise RuntimeError(f"no download for {name}")
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, name)
            with _lock:
                job.update(file=name, index=i + 1, count=len(files), file_done=0, file_total=0, folder=folder)
            if os.path.isfile(dest):
                continue
            print(f"{TAG} downloading {name} -> {folder}")
            _fetch(job, D.hf_url(dep["hf"], path), dest)
        _refresh_lists()
        with _lock:
            job["state"] = "done"
        print(f"{TAG} downloaded {dep['name']}")
    except InterruptedError:
        with _lock:
            job["state"] = "cancelled"
    except Exception as e:   # noqa: BLE001 - shown on the Setup page
        with _lock:
            job.update(state="failed", error=str(e))
        print(f"{TAG} download of {dep['name']} failed: {e}")
    finally:
        with _lock:
            job["ended"] = time.time()


def start(dep_id: str) -> dict[str, Any]:
    dep = D.by_id(dep_id)
    if dep is None or dep.get("how") != "hf":
        return {"error": f"{dep_id}: not a Hugging Face download"}
    with _lock:
        cur = _jobs.get(dep_id)
        if cur and cur.get("state") == "running":
            return {"state": "running"}
        job = {"state": "running", "name": dep["name"], "started": time.time()}
        _jobs[dep_id] = job
    threading.Thread(target=_run, args=(dep, job), daemon=True, name=f"csd-dl-{dep_id}").start()
    return {"state": "running"}
