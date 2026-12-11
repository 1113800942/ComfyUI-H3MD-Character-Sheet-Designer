"""The sheet's own prompt enhancer (0.16, docs/CSD_outline_20261209_001.md).

Same model files, same official system prompts, same chat template and sampling as the official Qwen Image 2.1
prompt enhancer; what changes is how it is driven:
  - loaded once per enhancer node (not once per cell), and only unloaded at the end when Settings say so;
  - when the plan is cut at its limit, "</think>" is written in place and the answer follows in the same turn
    (no restart, no second read of the pictures, no rebuilt vision part);
  - several cells are written side by side: the part of the prompt they share (system prompt + the shared pictures)
    is read once and copied to each cell's sequence, then every step advances all cells by one token.

Parts of this file are taken from ComfyUI-Prompt-Enhancer by xiaowuapple-pixel
(https://github.com/xiaowuapple-pixel/ComfyUI-Prompt-Enhancer), MIT License, Copyright (c) 2026 xiaowuapple-pixel
(full text: pe_prompts/LICENSE_ComfyUI-Prompt-Enhancer.txt): the bundled system prompts (pe_prompts/), the edit
task profile, ANSWER_PREFILL, the picture preparation and the answer parsing (_split_thinking, _balanced_spans,
_as_object, _parse_answer, _answer_tail_closed). That pack itself mirrors the official prompt_rewrite/pe_core.py of
https://github.com/QwenLM/Qwen-Image-2.1.
"""
from __future__ import annotations

import base64
import ctypes
import gc
import hashlib
import io
import json
import os
import time

import numpy as np
from PIL import Image

from .version import TAG

PROMPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pe_prompts")
# the default files of the two enhancer slots (0.17: any file the user picks in Settings, see models.SLOTS)
from .spec import PE_MODEL as MODEL_I2I, PE_MMPROJ as MMPROJ_I2I
ANSWER_PREFILL = '{"rewritten_prompt": "'
# the official edit profile (pe_core.py): presence_penalty 0 for edit
EDIT = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0}
IMAGE_MAX_SIDE = 1024          # as the original node hands the pictures over (JPEG q88, longest side 1024)
NEW_TOKENS_CAP = 8192          # per cell, plan + answer (the original node's budget at its 16384 context)
ANSWER_RESERVE = 1536          # a plan still open this close to the cap is closed so the answer always fits
MAX_SEQ = 8


def log(msg: str):
    print(f"{TAG}{msg}", flush=True)


# ------------------------------------------------------------------------------ from ComfyUI-Prompt-Enhancer (MIT)
def _split_thinking(text):
    if "</think>" in text:
        think, _, answer = text.partition("</think>")
        if "<think>" in think:
            think = think.partition("<think>")[2]
        return think.strip(), answer.strip()
    if "<think>" in text:
        return text.partition("<think>")[2].strip(), ""
    return text.strip(), ""          # the template opens <think>: text without </think> is all plan


def _balanced_spans(answer):
    spans, depth, start, in_string, escaped = [], 0, -1, False, False
    for index, char in enumerate(answer):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start >= 0:
                spans.append(answer[start:index + 1])
    return spans


def _as_object(candidate):
    try:
        obj = json.loads(candidate)
    except json.JSONDecodeError:   # (the original also tries json_repair when installed; not used: no extra package)
        return None
    return obj if isinstance(obj, dict) else None


def _parse_answer(answer):
    answer = (answer or "").strip()
    if '"rewritten_prompt"' not in answer and answer and not answer.startswith("{"):
        answer = ANSWER_PREFILL + answer
    for candidate in reversed(_balanced_spans(answer)):
        obj = _as_object(candidate)
        if obj is None:
            continue
        rewritten = obj.get("rewritten_prompt") or obj.get("rewrited_prompt")
        if isinstance(rewritten, str) and rewritten.strip():
            return {"positive_prompt": rewritten.strip(), "parse_ok": True}
    return {"positive_prompt": answer, "parse_ok": False}


def _answer_tail_closed(body: str) -> bool:
    """True once the answer's top-level JSON object has closed (body = text after </think>)."""
    depth, started, in_string, escaped = 0, False, False, False
    for char in body:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            started = True if depth == 0 else started
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth == 0 and started:
                return True
    return False


def _data_url(tensor) -> str:
    frame = tensor[0] if tensor.ndim == 4 else tensor
    arr = np.clip(frame.detach().cpu().numpy() * 255.0, 0, 255).astype(np.uint8)
    if arr.ndim == 3 and arr.shape[-1] >= 4:
        arr = arr[:, :, :3]
    im = Image.fromarray(arr)
    w, h = im.size
    s = min(float(IMAGE_MAX_SIDE) / max(w, h), 1.0)
    if s < 1.0:
        im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def system_prompt() -> str:
    with open(os.path.join(PROMPT_DIR, "system_prompt_edit.txt"), encoding="utf-8") as f:
        return f.read().strip()


# ------------------------------------------------------------------------------------------------- the engine
def _llm_path(rel: str) -> str:
    from .models import _llm_path as find
    p = find(rel)
    if p is None:
        raise FileNotFoundError(f"{TAG} prompt enhancer: {rel} not found (models/LLM). Pick your file in Settings, "
                                f"or download it on the Setup page.")
    return p


_FILES = {"model": MODEL_I2I, "mmproj": MMPROJ_I2I}   # what the slots hold for this run (set by the node)


class _Engine:
    def __init__(self, n_ctx: int, n_seq: int):
        import comfy.model_management as mm
        from llama_cpp import Llama
        from llama_cpp.llama_chat_format import Qwen35ChatHandler
        t = time.perf_counter()
        mm.unload_all_models()          # once, when the enhancer comes in (the image models are not needed now)
        mm.soft_empty_cache()
        self.files = dict(_FILES)
        self.handler = Qwen35ChatHandler(clip_model_path=_llm_path(self.files["mmproj"]), enable_thinking=True,
                                         image_min_tokens=0, image_max_tokens=0, verbose=False)
        self.llm = Llama(model_path=_llm_path(self.files["model"]), chat_handler=self.handler, n_gpu_layers=-1, n_ctx=n_ctx,
                         n_seq_max=n_seq, kv_unified=True, n_batch=2048, verbose=False)
        self.handler._init_mtmd_context(self.llm)
        self.n_ctx, self.n_seq = n_ctx, n_seq
        self.load_s = time.perf_counter() - t
        log(f"[PE] load n_ctx={n_ctx} seqs={n_seq} {self.load_s:.1f}s")

    def close(self):
        try:
            self.handler.close()
        except Exception:
            pass
        try:
            self.llm.close()
        except Exception:
            pass
        self.llm = self.handler = None
        gc.collect()
        try:
            import comfy.model_management as mm
            mm.soft_empty_cache()
        except Exception:
            pass
        log("[PE] unload")


_ENGINE: _Engine | None = None


def _engine(n_ctx: int, n_seq: int) -> _Engine:
    global _ENGINE
    if _ENGINE is not None and (_ENGINE.n_ctx < n_ctx or _ENGINE.n_seq < n_seq or _ENGINE.files != _FILES):
        _ENGINE.close()
        _ENGINE = None
    if _ENGINE is None:
        _ENGINE = _Engine(n_ctx, n_seq)
    return _ENGINE


def unload():
    global _ENGINE
    if _ENGINE is not None:
        _ENGINE.close()
        _ENGINE = None


def _sampler(lc, seed: int):
    chain = lc.llama_sampler_chain_init(lc.llama_sampler_chain_default_params())
    lc.llama_sampler_chain_add(chain, lc.llama_sampler_init_top_k(EDIT["top_k"]))
    lc.llama_sampler_chain_add(chain, lc.llama_sampler_init_top_p(EDIT["top_p"], 1))
    lc.llama_sampler_chain_add(chain, lc.llama_sampler_init_min_p(EDIT["min_p"], 1))
    lc.llama_sampler_chain_add(chain, lc.llama_sampler_init_temp(EDIT["temperature"]))
    lc.llama_sampler_chain_add(chain, lc.llama_sampler_init_dist(seed & 0xFFFFFFFF))
    return chain


def _cache_dir() -> str:
    import folder_paths
    d = os.path.join(folder_paths.get_user_directory(), "csd_pe_cache")
    os.makedirs(d, exist_ok=True)
    return d


def _cache_key(request: str, urls: list[str], seed: int, plan: int) -> str:
    h = hashlib.sha256()
    for part in (hashlib.sha256(system_prompt().encode()).hexdigest(), _FILES["model"], request, str(seed), str(plan),
                 *[hashlib.sha256(u.encode()).hexdigest() for u in urls]):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:40]


def enhance_many(jobs: list[dict], seed: int, plan: int = -1, think: bool = True, reserve: int = 1) -> list[dict]:
    """jobs: [{"request": str, "images": [IMAGE tensors]}] -> [{"positive_prompt", "parse_ok", ...}] in order.

    plan = the plan length limit in tokens (-1 = none). think=False opens the answer right away (as the original
    node does with thinking off)."""
    from llama_cpp import llama_cpp as lc
    from llama_cpp import mtmd_cpp as mt
    t0 = time.perf_counter()
    sysp = system_prompt()
    out: list[dict | None] = [None] * len(jobs)
    urls = [[_data_url(im) for im in j["images"]] for j in jobs]
    keys = [_cache_key(j["request"], u, seed, plan if think else -2) for j, u in zip(jobs, urls)]
    todo = []
    for i, k in enumerate(keys):
        p = os.path.join(_cache_dir(), k + ".json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                out[i] = {**json.load(f), "cached": True}
            log(f"[PE] cell {jobs[i].get('cell', i + 1)}: cached parse_ok={int(out[i]['parse_ok'])} "
                f"truncated={int(bool(out[i].get('truncated')))}")
        else:
            todo.append(i)
    if not todo:
        return out   # type: ignore[return-value]
    size = max(1, min(MAX_SEQ, max(reserve, len(todo))))   # sized once for the largest group of this sheet
    for start in range(0, len(todo), MAX_SEQ):
        _run_group([(i, jobs[i]["request"], urls[i], jobs[i].get("cell", i + 1))
                    for i in todo[start:start + MAX_SEQ]], sysp, seed, plan, think, out, keys, lc, mt, size)
    log(f"[PE] timing total={time.perf_counter() - t0:.1f}s cells={len(jobs)} written={len(todo)}")
    return out   # type: ignore[return-value]


def _run_group(group, sysp, seed, plan, think, out, keys, lc, mt, size):
    n = len(group)
    eng = _engine(n_ctx=12288 + size * (NEW_TOKENS_CAP + 2048), n_seq=size)
    llm, h = eng.llm, eng.handler
    ctx = llm._ctx.ctx
    mem = lc.llama_get_memory(ctx)
    lc.llama_memory_clear(mem, True)
    vocab = lc.llama_model_get_vocab(llm._model.model)
    t_pre = time.perf_counter()

    # 1. the official template, rendered and tokenized by llama-cpp-python's own Qwen3.5 handler
    parsed = []
    for _, req, u, _c in group:
        content = [{"type": "image_url", "image_url": {"url": x}} for x in u] + [{"type": "text", "text": req}]
        msgs = [{"role": "system", "content": sysp}, {"role": "user", "content": content}]
        # the template opens "<think>\n"; with thinking off the plan is closed at once below (same text as the
        # original node's thinking-off template: "<think>\n\n</think>\n\n" + ANSWER_PREFILL)
        ids, spans, chunks, bmps = h._process_mtmd_prompt(llama=llm, messages=msgs, add_generation_prompt=True)
        parsed.append((ids, spans, chunks, bmps))
    try:
        # 2. the chunks every cell has in common, from the start: read once into sequence 0
        shared = 0
        while all(len(p[1]) > shared for p in parsed):
            ref = parsed[0][0][parsed[0][1][shared][0]:parsed[0][1][shared][1]]
            if all(p[0][p[1][shared][0]:p[1][shared][1]] == ref for p in parsed[1:]) and \
                    all(len(p[1]) > shared + 1 for p in parsed):
                shared += 1
            else:
                break
        new_past = ctypes.c_int32(0)
        n_past = 0
        for k in range(shared):
            rc = mt.mtmd_helper_eval_chunk_single(h.mtmd_ctx, ctx, parsed[0][1][k][2], n_past, 0, llm.n_batch,
                                                  False, ctypes.byref(new_past))
            if rc != 0:
                raise RuntimeError(f"{TAG} enhancer: reading the shared part failed ({rc})")
            n_past = new_past.value
        shared_tok = parsed[0][1][shared - 1][1] if shared else 0
        for s in range(1, n):
            lc.llama_memory_seq_cp(mem, 0, s, -1, -1)
        log(f"[PE] prefix tokens={shared_tok} chunks={shared} seqs={n}")

        # 3. each cell's own part (its own pictures and words), then its first token
        smp = [_sampler(lc, seed) for _ in range(n)]
        pos, first = [0] * n, [0] * n
        for s in range(n):
            spans = parsed[s][1]
            p = n_past
            for k in range(shared, len(spans)):
                rc = mt.mtmd_helper_eval_chunk_single(h.mtmd_ctx, ctx, spans[k][2], p, s, llm.n_batch,
                                                      k == len(spans) - 1, ctypes.byref(new_past))
                if rc != 0:
                    raise RuntimeError(f"{TAG} enhancer: reading cell {group[s][3]} failed ({rc})")
                p = new_past.value
            first[s] = lc.llama_sampler_sample(smp[s], ctx, -1)
            pos[s] = p
        t_dec = time.perf_counter()
        prefill_s = t_dec - t_pre

        # 4. all cells one token per step
        end_think = llm.tokenize(("\n</think>\n\n" + ANSWER_PREFILL).encode("utf-8"), add_bos=False, special=True)
        plan_b = [b"" for _ in range(n)]          # the plan as written (kept apart: never checked token by token)
        ans_b = [b"" for _ in range(n)]           # from "</think>" on
        thinking = [True] * n
        plan_n, new_n = [0] * n, [0] * n
        # thinking off: the plan is closed before the first token, as the original thinking-off template does
        forced: list[list[int]] = [[] if think else list(end_think) for _ in range(n)]
        done, trunc = [False] * n, [False] * n
        nxt = list(first)
        batch = lc.llama_batch_init(n, 0, n)
        try:
            while True:
                feed = []
                for s in range(n):
                    if done[s]:
                        continue
                    was_forced = bool(forced[s])
                    tok = forced[s].pop(0) if was_forced else nxt[s]
                    if not was_forced and lc.llama_vocab_is_eog(vocab, tok):
                        done[s] = True
                        continue
                    piece = llm.detokenize([tok], special=True)
                    new_n[s] += 1
                    if thinking[s]:
                        plan_b[s] += piece
                        if b"</think>" in plan_b[s][-32:]:
                            head, _, tail = plan_b[s].rpartition(b"</think>")
                            plan_b[s], ans_b[s], thinking[s] = head, tail, False
                        else:
                            plan_n[s] += 1
                            if not forced[s] and (0 <= plan <= plan_n[s]
                                                  or new_n[s] >= NEW_TOKENS_CAP - ANSWER_RESERVE):
                                forced[s] = list(end_think)          # close the plan in place, answer follows
                                trunc[s] = think
                    else:
                        ans_b[s] += piece
                        if not forced[s] and _answer_tail_closed(ans_b[s].decode("utf-8", "ignore")):
                            done[s] = True
                            continue
                    if new_n[s] >= NEW_TOKENS_CAP:
                        done[s] = True
                        continue
                    feed.append((s, tok))
                if not feed:
                    break
                batch.n_tokens = len(feed)
                for j, (s, tok) in enumerate(feed):
                    batch.token[j] = tok
                    batch.pos[j] = pos[s]
                    batch.n_seq_id[j] = 1
                    batch.seq_id[j][0] = s
                    batch.logits[j] = True
                    pos[s] += 1
                if lc.llama_decode(ctx, batch) != 0:
                    raise RuntimeError(f"{TAG} enhancer: decode failed")
                for j, (s, _) in enumerate(feed):
                    if not forced[s]:             # while the closing text is fed, nothing is sampled
                        nxt[s] = lc.llama_sampler_sample(smp[s], ctx, j)
        finally:
            lc.llama_batch_free(batch)
            for c in smp:
                lc.llama_sampler_free(c)
        decode_s = time.perf_counter() - t_dec

        # 5. answers
        for s, (i, req, u, cell) in enumerate(group):
            answer = ans_b[s].decode("utf-8", "ignore")   # starts after "</think>"; the plan is never used
            res = {**_parse_answer(answer), "plan_tokens": plan_n[s], "new_tokens": new_n[s], "truncated": trunc[s]}
            out[i] = res
            with open(os.path.join(_cache_dir(), keys[i] + ".json"), "w", encoding="utf-8") as f:
                json.dump({"request": req, **res}, f, ensure_ascii=False, indent=1)
            log(f"[PE] cell {cell}: think={plan_n[s]} new={new_n[s]} parse_ok={int(res['parse_ok'])} "
                f"truncated={int(trunc[s])} answer_chars={len(res['positive_prompt'])}")
        rate = sum(new_n) / decode_s if decode_s > 0 else 0
        log(f"[PE] timing load={eng.load_s:.1f}s prefill={prefill_s:.1f}s decode={decode_s:.1f}s seqs={n} "
            f"tokens={sum(new_n)} ({rate:.0f} tok/s all cells)")
        eng.load_s = 0.0
    finally:
        for _, _, chunks, bmps in parsed:
            try:
                mt.mtmd_input_chunks_free(chunks)
            except Exception:
                pass
            for b in bmps or []:
                try:
                    mt.mtmd_bitmap_free(b)
                except Exception:
                    pass


# --------------------------------------------------------------------------------------------------- the node
MAX_JOBS = 16
MAX_IMAGES = 24


class CSDEnhance:
    """Enhance one or several cells in one go. `jobs` = JSON list of {"request": str, "images": [slot numbers]};
    the pictures come in as image_1..image_N, each slot read once even when several cells use it."""
    CATEGORY = "MiniMax H3/H3MD/Character Sheet/internal"
    RETURN_TYPES = ("STRING",) * MAX_JOBS
    RETURN_NAMES = tuple(f"prompt_{i}" for i in range(1, MAX_JOBS + 1))
    FUNCTION = "run"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"jobs": ("STRING", {"multiline": True}), "settings": ("STRING", {"multiline": True})},
                "optional": {f"image_{i}": ("IMAGE",) for i in range(1, MAX_IMAGES + 1)}}

    def run(self, jobs, settings, **images):
        jl = json.loads(jobs or "[]")
        st = json.loads(settings or "{}")
        log(f"[PE] node jobs={len(jl)} unload={int(bool(st.get('unload', True)))} plan={st.get('plan', -1)} "
            f"think={int(bool(st.get('think', True)))} reserve={st.get('reserve', len(jl))}")
        # 0.17: the enhancer slots (Settings); a sheet built before 0.17 has none -> the default files
        _FILES.update(model=st.get("model") or MODEL_I2I, mmproj=st.get("mmproj") or MMPROJ_I2I)
        todo = [{"request": j["request"], "images": [images[f"image_{k}"] for k in j["images"]],
                 "cell": j.get("cell", n + 1)} for n, j in enumerate(jl)]
        try:
            res = enhance_many(todo, int(st.get("seed", 0)), int(st.get("plan", -1)), bool(st.get("think", True)),
                               reserve=int(st.get("reserve", len(todo))))
        finally:
            if st.get("unload", True):
                unload()
        prompts = [r["positive_prompt"] for r in res]
        return tuple(prompts + [""] * (MAX_JOBS - len(prompts)))


NODE_CLASS_MAPPINGS = {"CSDEnhance": CSDEnhance}
NODE_DISPLAY_NAME_MAPPINGS = {"CSDEnhance": "CSD Prompt Enhancer (internal)"}
