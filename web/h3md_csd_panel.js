// H3MD Character Sheet Designer - the panel inside the node (step 1: shell).
// Everything the user picks is written into the node's hidden `sheet_data` widget as JSON, so a saved workflow
// (locally or on RunningHub) carries the whole sheet. Language follows ComfyUI's Comfy.Locale (zh* -> Chinese,
// anything else -> English); the EN / 中文 switch in the header overrides it for this browser. Never mixed labels.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE = "H3MDCharacterSheetDesigner";
const ROUTE = "/h3md_csd";
const PANEL_MIN_W = 1340;   // 420 preview + 440 editor + 430 results + borders and padding (0.15 checklist)
const NODE_MIN_W = PANEL_MIN_W + 40;   // + the DOM widget's margins inside the node (user 2026-12-08: the panel stuck out on the right)
const LS_LANG = "h3md_csd.lang";

// ------------------------------------------------------------------ helpers
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
const newSeed = () => Math.floor(Math.random() * 2 ** 48) + 1;
const viewURL = (file) => {
  const i = file.lastIndexOf("/");
  const sub = i >= 0 ? file.slice(0, i) : "", name = i >= 0 ? file.slice(i + 1) : file;
  return api.apiURL(`/view?filename=${encodeURIComponent(name)}&subfolder=${encodeURIComponent(sub)}&type=input`);
};
const refURL = (r) => {
  if (r?.thumb) return api.apiURL(r.thumb);
  if (r?.library === "costume" && r.lib_id) return api.apiURL(`${ROUTE}/costume_thumb/${r.lib_id}.jpg`);
  if (r?.library === "pose" && r.lib_id) return api.apiURL(`${ROUTE}/pose_thumb/${r.lib_id}.jpg`);
  if (r?.file) return viewURL(r.file);
  return "";
};
async function uploadPicture(file) {
  const body = new FormData();
  body.append("image", file);
  body.append("subfolder", "h3md_csd");
  body.append("type", "input");
  const r = await api.fetchApi("/upload/image", { method: "POST", body });
  if (!r.ok) throw new Error(`upload failed: ${r.status}`);
  const j = await r.json();
  return j.subfolder ? `${j.subfolder}/${j.name}` : j.name;
}
const viewOut = (file) => {
  const i = file.lastIndexOf("/");
  return api.apiURL(`/view?filename=${encodeURIComponent(file.slice(i + 1))}&subfolder=${encodeURIComponent(file.slice(0, i))}&type=output`);
};
// a file of a run: runs live in ComfyUI's temp folder until saved (type "temp"), saved ones in output/h3md_csd
// it.sub: the run's folder inside output/ or temp/ as the server reports it (the save folder can be changed in Settings)
const runURL = (it, name) => api.apiURL(`/view?filename=${encodeURIComponent(name)}&subfolder=${encodeURIComponent(it.sub || `h3md_csd/${it.run}`)}&type=${it.type || "output"}`);
const W = (node, name) => node.widgets?.find((w) => w.name === name);

function comfyLang() {
  let l = "";
  try { l = app.extensionManager?.setting?.get?.("Comfy.Locale") || app.ui?.settings?.getSettingValue?.("Comfy.Locale") || ""; } catch { /* ignore */ }
  return String(l).toLowerCase().startsWith("zh") ? "zh" : "en";
}
function currentLang() {
  try { const v = localStorage.getItem(LS_LANG); if (v === "en" || v === "zh") return v; } catch { /* ignore */ }
  return comfyLang();
}

async function getJSON(path) {
  const r = await api.fetchApi(ROUTE + path, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

// ------------------------------------------------------------------ LoRA picking on RunningHub
// From H3MD Director 0.6.91 (h3md_lora_pick.js): RunningHub does not list its LoRA files to ComfyUI, so a dropdown
// would be empty. RunningHub's own front end opens its model library through
// window.parent.handleOpenResourceModal("choice", "LORA") and hands the picked name to
// window.currentPickCKPTNode.onLoRASelect(versionId, name); the same calls are used here. Elsewhere with an empty
// list the file name is typed. Local ComfyUI keeps its dropdown.
function rhShell() {
  try {
    const shell = window.parent;
    if (shell && shell !== window && typeof shell.handleOpenResourceModal === "function") return shell;
  } catch { /* another origin */ }
  return null;
}
// Base models the same way with kind "UNET" (RunningHub's shell: handleOpenResourceModal(e, t) sets its UNET flag
// for t === "UNET"; checked 2026-12-02). Which callback RunningHub calls for a UNET pick is taken either way:
// onLoRASelect or onCKPTSelect, both resolve with the picked name.
function pickModel(kind, current, T) {
  const shell = rhShell();
  if (shell) {
    return new Promise((resolve) => {
      const take = (_v, name) => resolve(String(name || "").trim() || null);
      window.currentPickCKPTNode = { onLoRASelect: take, onCKPTSelect: take, onUNETSelect: take };
      try { shell.handleOpenResourceModal("choice", kind); } catch (e) { console.warn("[H3MD CSD] model library did not open", e); resolve(null); }
    });
  }
  const v = window.prompt(T(kind === "LORA" ? "set.lora.typed" : "set.model.typed"), current || "");
  return Promise.resolve(String(v || "").trim() || null);
}
const pickLora = (current, T) => pickModel("LORA", current, T);

const S_LAYOUT = (meta, id) => (meta?.layouts || []).find((l) => l.id === id);

// ------------------------------------------------------------------ file picker with a search box
// A long file list (LoRAs, base models) as a button; a click opens a list with a text box on top: typing a few
// characters keeps only the names that contain them (like ComfyUI's own combo filter), Enter takes the first, Esc
// closes. The list is built only while it is open, so a long list costs nothing while the panel redraws.
const base = (f) => String(f || "").split(/[\\/]/).pop().toLowerCase();
function filePick(items, current, onPick, opts = {}) {
  const btn = el("button", { class: "csd-pick", title: `${current || ""}${opts.title ? "\n" + opts.title : ""}`,
    style: "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px" + (opts.missing ? ";color:#ffb0b0" : ""),
    onclick: (e) => { e.preventDefault(); e.stopPropagation(); open(); } },
    `${current || opts.empty || "…"}${opts.missing ? ` · ${opts.missing}` : ""}  ▾`);
  function open() {
    document.querySelector(".csd-pop")?.remove();
    const r = btn.getBoundingClientRect();
    const pop = el("div", { class: "csd-pop", style: `position:fixed;z-index:10000;left:${Math.round(r.left)}px;top:${Math.round(r.bottom + 2)}px;width:${Math.max(320, Math.round(r.width))}px;max-height:360px;display:flex;flex-direction:column;background:#1d2d37;border:1px solid rgba(160,200,225,.45);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.5);font:12px/1.35 Inter,'Segoe UI','Microsoft YaHei UI',system-ui,sans-serif;color:#fff` });
    const input = el("input", { type: "text", placeholder: opts.placeholder || "Filter…", autocomplete: "off",
      style: "margin:6px;padding:5px 8px;border-radius:6px;border:1px solid rgba(150,190,215,.4);background:rgba(12,19,25,.8);color:#fff;font:inherit" });
    const list = el("div", { style: "overflow:auto;flex:1;padding:0 4px 6px" });
    let shown = [];
    const fill = () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      shown = items.filter((f) => words.every((w) => String(f).toLowerCase().includes(w)));
      list.replaceChildren(...shown.slice(0, 400).map((f) => el("div", { class: "csd-pop-it",
        style: `padding:4px 8px;border-radius:5px;cursor:pointer;word-break:break-all;${base(f) === base(current) ? "background:#3f6fa8" : ""}`,
        onclick: () => { close(); onPick(f); } }, f)),
        shown.length > 400 ? el("div", { style: "padding:4px 8px;color:#b9c7d3" }, `+${shown.length - 400}…`) : el("span"));
    };
    const close = () => { pop.remove(); document.removeEventListener("pointerdown", outside, true); };
    const outside = (e) => { if (!pop.contains(e.target)) close(); };
    input.addEventListener("input", fill);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") close();
      if (e.key === "Enter" && shown.length) { close(); onPick(shown[0]); }
      e.stopPropagation();   // keep ComfyUI's canvas shortcuts out of the box
    });
    pop.append(input, list);
    document.body.append(pop);
    fill();
    setTimeout(() => { input.focus(); document.addEventListener("pointerdown", outside, true); }, 0);
  }
  btn.openPicker = open;
  return btn;
}

// ------------------------------------------------------------------ styles (Director skin colours)
const CSS = `
.csd{--acc:#9cc9ff;--acc2:#3f6fa8;--mint:#9be7c4;--line:rgba(190,220,235,.18);--card:rgba(52,72,86,.4);--btn:rgba(70,98,118,.35);
 --bd:rgba(160,200,225,.3);--mut:#b9c7d3;--txt:#fff;display:flex;flex-direction:column;height:100%;box-sizing:border-box;
 background:linear-gradient(160deg,#26404d 0%,#1d2d37 45%,#18232b 100%);color:var(--txt);border:1px solid rgba(150,190,215,.35);
 border-radius:14px;overflow:hidden;font:12px/1.4 Inter,"Segoe UI","Microsoft YaHei UI","PingFang SC",system-ui,sans-serif}
.csd *{box-sizing:border-box}
.csd button{font:inherit;cursor:pointer;color:var(--txt);background:var(--btn);border:1px solid var(--bd);border-radius:6px;padding:5px 10px}
.csd button:hover{border-color:var(--mint)}
.csd button:disabled{opacity:.45;cursor:not-allowed}
.csd .on{background:var(--acc)!important;color:#0e1a22!important;border-color:var(--acc)!important}
.csd-head{display:flex;align-items:center;gap:10px;padding:8px 14px;border-bottom:1px solid var(--line);background:linear-gradient(180deg,rgba(40,58,70,.85),rgba(30,44,54,.85))}
.csd-title{font-size:15px;font-weight:700;background:linear-gradient(90deg,#9be7c4,#9cc9ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.csd-ver{font-size:11px;color:var(--mut);border:1px solid var(--bd);border-radius:10px;padding:1px 8px}
.csd-seg{display:flex;border:1px solid var(--bd);border-radius:7px;overflow:hidden}
.csd-seg button{border:none;border-radius:0;background:var(--card);display:flex;flex-direction:column;align-items:flex-start;line-height:1.2;padding:5px 11px}
.csd-seg small{font-size:10px;opacity:.85}
.csd-body{flex:1;display:flex;min-height:0}
.csd-rail{width:52px;border-right:1px solid var(--line);display:flex;flex-direction:column;align-items:center;gap:6px;padding-top:10px;background:rgba(12,19,25,.35)}
.csd-rail button{width:36px;height:36px;padding:0;border:none;background:none;display:flex;align-items:center;justify-content:center;border-radius:8px;color:#cfdbe5}
.csd-rail button.sel{background:rgba(63,111,168,.55);color:var(--mint)}
.csd-stage{flex:1;min-width:420px;overflow:hidden;display:flex;flex-direction:column;padding:12px;gap:8px}
.csd-col,.csd-res-col{flex:none}
.csd-setup .row{border:1px solid var(--bd);border-radius:8px;padding:8px 10px;display:flex;flex-direction:column;gap:4px;background:rgba(12,19,25,.35)}
.csd-setup .top{display:flex;align-items:center;gap:8px}.csd-setup .top b{flex:1;min-width:0}
.csd-setup .tag{font-size:10px;border-radius:8px;padding:1px 7px;border:1px solid var(--bd)}
.csd-setup .ok{color:#9be7c4}.csd-setup .no{color:#ffb0b0}.csd-setup .use{font-size:11px;color:var(--mut)}
.csd-setup .meta{font-size:10.5px;color:var(--mut);word-break:break-all}
.csd-setup .bar{height:6px;border-radius:3px;background:rgba(255,255,255,.12);overflow:hidden}.csd-setup .bar i{display:block;height:100%;background:var(--mint)}
.csd-setup pre{white-space:pre-wrap;word-break:break-all;background:#0e161c;border-radius:6px;padding:6px;font-size:10.5px;margin:0}
.csd-badge{background:#e2554f;color:#fff;border-radius:8px;padding:0 6px;font-size:10px;margin-left:4px}
.csd-paper{flex:1;min-height:0;background:#d9d9dc;border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:6px;color:#26262c}
.csd-grid{flex:1;min-height:0;display:grid;gap:8px}
.csd-sheetbox>.csd-grid{position:absolute;inset:0}
.csd-cell{border-radius:6px;background:#c4c4c8;display:flex;flex-direction:column;justify-content:flex-end;padding:8px;min-height:0;border:2px solid transparent}
.csd-cell b{font-size:12px}.csd-cell span{font-size:11px;color:#45454d}
.csd-col{width:440px;border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.csd-tabs{display:flex;gap:4px;padding:10px 12px 0;border-bottom:1px solid var(--line)}
.csd-tabs button{flex:1;border-bottom:none;border-radius:8px 8px 0 0;background:rgba(52,72,86,.3);color:var(--mut);font-weight:600;padding:8px 6px}
.csd-tabs button.sel{background:rgba(156,201,255,.22);color:#fff;border-color:rgba(156,201,255,.6);box-shadow:inset 0 2px 0 var(--mint)}
.csd-scroll{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:14px}
.csd-h{font-size:11px;font-weight:600;letter-spacing:.08em;color:var(--mut);margin-bottom:8px;display:flex;align-items:center;gap:8px}
.csd-h .grow{flex:1}
.csd-cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.csd-card{background:var(--card)!important;text-align:left;display:flex!important;flex-direction:column;gap:5px;padding:6px!important}
.csd-card.sel{border-color:var(--acc)!important}
.csd-mini{height:42px;display:grid;gap:2px}.csd-mini i{background:#5b7280;border-radius:2px}
.csd-chips{display:flex;flex-wrap:wrap;gap:6px}
.csd-chips button{border-radius:14px;background:var(--card);padding:4px 10px;font-size:11px}
.csd-sw{display:inline-block;width:13px;height:13px;border-radius:3px;border:1px solid #55555f;vertical-align:-2px;margin-right:5px}
.csd-res{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.csd-res button{background:var(--card);display:flex;flex-direction:column;align-items:center;padding:7px 4px}
.csd-res button.sel{background:rgba(63,111,168,.45);border-color:var(--acc)}
.csd-k4{margin-top:6px;display:flex;align-items:center;gap:10px;font-size:11px;color:var(--mut)}
.csd-foot{display:flex;align-items:center;gap:8px;padding:10px 14px;border-top:1px solid var(--line);background:linear-gradient(180deg,rgba(40,58,70,.85),rgba(30,44,54,.85))}
.csd-ok{font-size:11px;border-radius:12px;padding:3px 9px;white-space:nowrap}
.csd-run{background:linear-gradient(180deg,#ffb347,#f0a020)!important;color:#1a1306!important;border:none!important;font-weight:700;font-size:13px;width:120px;min-height:38px}
.csd-soon{color:var(--mut);padding:18px;text-align:center}
.csd-res-col{width:430px;border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.csd-drop{border:2px dashed rgba(160,200,225,.45);border-radius:10px;padding:16px;text-align:center;color:#dde6ee;cursor:pointer;background:rgba(12,19,25,.25)}
.csd-drop.over{border-color:var(--mint);background:rgba(155,231,196,.1)}
.csd-refs{display:flex;flex-direction:column;gap:8px;margin-top:8px}
.csd-ref{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:8px;display:flex;gap:10px;position:relative}
.csd-ref>img{width:104px;height:132px;flex:none;object-fit:cover;border-radius:6px;background:#111}
.csd-ref .side{flex:1;min-width:0;display:flex;flex-direction:column;gap:6px}
.csd-ref textarea{width:100%;min-height:54px;resize:vertical;background:rgba(12,19,25,.7);color:#fff;border:1px solid rgba(156,201,255,.45);border-radius:6px;padding:6px 8px;font-family:inherit;font-size:12px;line-height:1.4}
.csd-ref textarea::placeholder{color:#8fa2b2}
.csd-ref .lbl{font-size:11px;font-weight:600;color:var(--mint)}
.csd-in{background:rgba(12,19,25,.7);color:#fff;border:1px solid rgba(150,190,215,.3);border-radius:6px;padding:5px 8px;font:inherit}
.csd-wr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.csd-wr .it{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:6px;display:flex;flex-direction:column;gap:5px}
.csd-wr img{width:100%;height:150px;object-fit:cover;border-radius:6px;background:#111}
.csd-cells{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.csd-cells .c{position:relative;height:86px;border-radius:6px;overflow:hidden;background:#111;border:1px solid var(--bd)}
.csd-cells img{width:100%;height:100%;object-fit:cover}
.csd-cells button{position:absolute;right:4px;bottom:4px;padding:2px 8px;font-size:10.5px;background:rgba(12,19,25,.85)}
.csd-ref .x{position:absolute;top:12px;left:12px;width:24px;height:24px;padding:0;border-radius:12px;background:rgba(12,19,25,.8)}
.csd-roles{display:flex;flex-wrap:wrap;gap:3px}
.csd-roles button{flex:1;padding:3px 4px;font-size:10.5px;border-radius:5px;background:rgba(12,19,25,.5)}
.csd-hist{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.csd-hist button{padding:0;height:86px;position:relative;overflow:hidden;border-radius:6px;background:#111}
.csd-hist button.sel{border-color:var(--acc);border-width:2px}
.csd-hist img{width:100%;height:100%;object-fit:cover}
.csd-hist .tag{position:absolute;left:3px;top:3px;font-size:9.5px;font-weight:700;border-radius:4px;padding:0 4px;background:#9cc9ff;color:#0e1a22}
.csd-hist .tag.b{background:#ffb347}
.csd-hist .sv{position:absolute;right:3px;bottom:3px;font-size:9.5px;border-radius:4px;padding:0 4px;background:rgba(155,231,196,.9);color:#0e1a22}
.csd-lib{display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:6px}
.csd-lib .it{padding:3px;display:flex;flex-direction:column;gap:3px;align-items:stretch;background:#f4f4f6}
.csd-lib .it img{width:100%;aspect-ratio:3/4;object-fit:contain}
.csd-lib .it span{font-size:9.5px;line-height:1.2;color:#223;max-height:2.4em;overflow:hidden;text-align:left}
.csd-lib .it.on{outline:3px solid var(--mint)}
.csd-ab{position:relative;flex:1;min-height:0;border-radius:8px;overflow:hidden;background:#111;cursor:ew-resize}
.csd-ab img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;pointer-events:none}
.csd-ab .line{position:absolute;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 4px rgba(0,0,0,.8);pointer-events:none}
.csd-ab .lab{position:absolute;top:8px;font-size:11px;font-weight:700;padding:2px 8px;border-radius:5px;pointer-events:none}
.csd-cmp{position:relative;flex:1;min-height:0;border-radius:8px;overflow:hidden;background:#111}
.csd-cmp img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
.csd-toggle{display:flex;align-items:center;gap:6px;background:none!important;border:none!important;padding:0!important;font-size:11px}
.csd-track{width:28px;height:16px;border-radius:8px;position:relative;display:inline-block}
.csd-ex{display:flex;gap:6px;overflow-x:auto;padding:4px 0 2px}
.csd-sheetwrap{flex:1;min-height:0;container-type:size;display:flex;align-items:center;justify-content:center}
.csd-sheetbox{position:relative;aspect-ratio:var(--ar);width:min(100cqw,calc(100cqh * var(--ar)))}
.csd-sheetbox>img{position:absolute;inset:0;width:100%;height:100%}
.csd-hit{position:absolute;border:3px solid transparent;border-radius:4px;box-sizing:border-box}
.csd-hit.face{cursor:pointer}.csd-hit.face:hover{border-color:rgba(156,231,196,.6)}
.csd-hit.sel{border-color:#9be7c4;box-shadow:0 0 0 2px rgba(0,0,0,.35)}
.csd-full{position:absolute;right:6px;top:6px;background:rgba(12,19,25,.8);color:#fff;border-radius:6px;padding:2px 8px;text-decoration:none;font-size:13px}
.csd-cmp .csd-full{z-index:2}
.csd-redo{position:absolute;right:4px;bottom:4px;z-index:2;display:flex;gap:4px}
.csd-redo button{background:rgba(12,19,25,.82);color:#fff;border:1px solid rgba(150,190,215,.4);border-radius:6px;padding:1px 7px;font-size:13px;cursor:pointer}
.csd-redo button:hover{background:#3f6fa8}.csd-redo button:disabled{opacity:.4;cursor:default}
.csd-ex.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(106px,1fr));overflow-x:visible;justify-items:center}
.csd-ex .e{flex:none;width:106px;display:flex;flex-direction:column;align-items:center;gap:3px;padding:4px!important;font-size:11px;line-height:1.15;text-align:center;cursor:grab}
.csd-ex .e .fz{width:96px;height:96px;border-radius:6px;overflow:hidden;background:#111}
.csd-ex .e .fz img{width:100%;height:100%;object-fit:cover;transform:scale(1.6);transform-origin:50% 44%}
.csd-ex .e .t{width:96px;height:96px;border-radius:6px;background:rgba(63,111,168,.4);display:flex;align-items:center;justify-content:center;font-size:30px}
.csd-cell.img{background-size:cover;background-position:center top;background-color:#c4c4c8}
.csd-cell.img b,.csd-cell.img span:not(.csd-chip){color:#fff;text-shadow:0 1px 3px rgba(0,0,0,.85)}
.csd-ed .row{display:flex;gap:10px}.csd-ed .pv{width:170px;flex:none;display:flex;flex-direction:column;gap:4px}
.csd-ed .pv img{width:170px;height:200px;object-fit:cover;border-radius:6px;background:#111}
.csd-ed .pv small{font-size:10px;color:var(--mut)}
.csd-cell.face{cursor:pointer}.csd-cell.sel{border-color:#9be7c4}.csd-cell.drop{border-color:#ffb347;border-style:dashed}
.csd-cell .csd-chip,.csd-chip{align-self:flex-start;background:#1f4f86;color:#fff;font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.35);border-radius:10px;padding:2px 8px;font-size:11px;margin-bottom:auto}
.csd-ed{background:rgba(12,19,25,.45);border:1px solid var(--bd);border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px}
.csd-sl{display:grid;grid-template-columns:96px 1fr 44px;gap:6px;align-items:center;font-size:11px;color:#dde6ee}
.csd-sl input{accent-color:#9be7c4;width:100%}
.csd-help h4{margin:10px 0 4px;font-size:12px;color:var(--mint)}.csd-help p,.csd-help li{font-size:11.5px;color:#dde6ee;margin:2px 0}
.csd-track i{position:absolute;top:2px;width:12px;height:12px;border-radius:6px;background:#fff}
`;
function injectCSS() {
  if (document.getElementById("h3md-csd-css")) return;
  document.head.append(el("style", { id: "h3md-csd-css" }, CSS));
}

const ICONS = {
  sheet: "M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM13 13h8v8h-8z",
  references: "M3 4h18v16H3zM21 17l-5-5-9 8",
  results: "M5 12l4 4 10-10",
  settings: "M4 7h10M18 7h2M4 17h4M12 17h8",
  help: "M12 3a9 9 0 110 18 9 9 0 010-18zM9.5 9.5a2.5 2.5 0 015 0c0 2-2.5 2-2.5 4M12 17h.01",
};
const icon = (d) => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("width", "18"); s.setAttribute("height", "18"); s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.8");
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", d); s.append(p);
  return s;
};

// ------------------------------------------------------------------ the panel
const DEFAULTS = { layout: "hero4", speed: "8", resolution: "1440p", upscaler: "vosr2", background: "light",
  pose: "Neutral", character: "", labels: true, adult: false, peUnload: true, pePlan: -1, peThink: true, seed: 0, seedFixed: false, redo: null, extraPrompt: "", refs: [], wardrobe: {}, prop: null, cells: {}, models: {} };

class Panel {
  constructor(node) {
    this.node = node;
    this.dataW = W(node, "sheet_data");
    if (this.dataW) this.dataW.hidden = true;
    this.state = { ...DEFAULTS, ...this.readData() };
    if (!this.state.seed) { this.state.seed = newSeed(); }
    this.state.redo = null;
    this.write();
    this.view = "layout";
    this.colTab = "sheet";
    this.meta = null; this.models = null; this.t = {};
    injectCSS();
    this.root = el("div", { class: "csd" });
    for (const ev of ["pointerdown", "wheel", "keydown"]) this.root.addEventListener(ev, (e) => e.stopPropagation(), { passive: true });
    this.widget = node.addDOMWidget("h3md_csd_panel", "h3md_csd_panel", this.root, {
      serialize: false, hideOnZoom: false, getValue: () => undefined, setValue: () => {},
      getMinHeight: () => 680,
    });
    this.widget.serialize = false;
    if (!node.size || node.size[0] < 1480) node.setSize?.([1520, 800]);
    // the panel never gets narrower than its three columns (0.14: a narrow node let the preview spill over the
    // middle column - user report 2026-12-08)
    // clamp on resize, on load from a saved workflow (its stored width comes after this constructor) and now
    const clamp = () => { if (node.size && node.size[0] < NODE_MIN_W) node.setSize?.([NODE_MIN_W, node.size[1]]); };
    const prevResize = node.onResize;
    node.onResize = function (size) {
      if (size && size[0] < NODE_MIN_W) size[0] = NODE_MIN_W;
      return prevResize?.apply(this, arguments);
    };
    const prevConfigure = node.onConfigure;
    node.onConfigure = function () {
      const r = prevConfigure?.apply(this, arguments);
      clamp();
      return r;
    };
    clamp();
    this.load();
  }

  readData() {
    try {
      const v = JSON.parse(this.dataW?.value || "{}");
      if (!v || typeof v !== "object") return {};
      // the detailer LoRA is 0.6 (user 2026-12-04 22:02); sheets saved before that still carry the old 0.7 (user 2026-12-05 10:06)
      if (Array.isArray(v.loras)) v.loras.forEach((l) => {
        if (l && /qwen2-1-detailer-v1-elusarcas/i.test(String(l.file || "")) && Number(l.strength) === 0.7) l.strength = 0.6;
      });
      return v;
    } catch { return {}; }
  }
  write() {
    if (this.dataW) this.dataW.value = JSON.stringify(this.state);
    this.node.setDirtyCanvas?.(true, true);
  }
  set(patch) {
    Object.assign(this.state, patch); this.write(); this.render();
    // 0.17: the Setup page shows this node's slots - check again when a slot changes
    if ("models" in patch || "loras" in patch || "speed" in patch) { clearTimeout(this.depsSoon); this.depsSoon = setTimeout(() => this.loadDeps(), 300); }
  }
  T(k) { return this.t[k] ?? k; }

  async load() {
    this.lang = currentLang();
    try {
      const [meta, models, t] = await Promise.all([getJSON("/meta"), getJSON("/models"), getJSON(`/strings?lang=${this.lang}`)]);
      this.meta = meta; this.models = models; this.t = t;
      this.loadDeps();
    } catch (e) {
      this.error = String(e);
    }
    this.write();
    this.render();
    this.loadHistory();
  }

  layout() { return this.meta?.layouts.find((l) => l.id === this.state.layout) || this.meta?.layouts[0]; }

  render() {
    this.root.replaceChildren();
    if (!this.meta) {
      this.root.append(el("div", { class: "csd-soon" }, this.error ? `Could not load the panel: ${this.error}` : "Loading…"));
      return;
    }
    this.root.append(this.header(), el("div", { class: "csd-body" }, this.preview(), this.editor(), this.results()), this.footer());
  }

  header() {
    const s = this.state;
    // every speed can always be picked: the check of the default models greyed out speeds that the user's own picked
    // models serve; a missing file is reported when Run is pressed (user 2026-12-07 09:41)
    const tiers = this.meta.speeds.map((sp) => el("button", {
        class: s.speed === sp.id ? "on" : "",
        onclick: () => this.set({ speed: sp.id }),
      }, el("b", {}, this.T(`speed.${sp.id}`)), el("small", {}, this.T(`speed.${sp.id}.sub`))));
    const langBtn = (code, label) => el("button", {
      class: this.lang === code ? "on" : "",
      onclick: async () => { try { localStorage.setItem(LS_LANG, code); } catch { /* ignore */ } await this.load(); },
    }, label);
    return el("div", { class: "csd-head" },
      el("div", { class: "csd-title" }, "H3MD Character Sheet Designer"),
      el("div", { class: "csd-ver" }, `v${this.meta.version}`),
      el("div", { style: "flex:1" }),
      el("button", { class: this.colTab === "setup" ? "on" : "", title: this.T("setup.tip"), "aria-label": this.T("setup.btn"),
        onclick: () => { this.colTab = this.colTab === "setup" ? "sheet" : "setup"; if (this.colTab === "setup") this.loadDeps(); this.render(); } },
        `🧰 ${this.T("setup.btn")}`, this.depsMissing() ? el("span", { class: "csd-badge", title: this.T("setup.missingCount").replace("{n}", this.depsMissing()) }, String(this.depsMissing())) : null),
      el("button", { class: this.colTab === "settings" ? "on" : "", title: this.T("tab.settings"), "aria-label": this.T("tab.settings"),
        onclick: () => { this.colTab = this.colTab === "settings" ? "sheet" : "settings"; this.render(); } }, `⚙ ${this.T("tab.settings")}`),
      el("button", { title: this.T("report.tip"), disabled: !!this.reporting, onclick: () => this.makeReport() },
        this.reporting ? "…" : `🩺 ${this.T("report.btn")}`),
      el("button", { class: this.colTab === "help" ? "on" : "", title: this.T("tab.help"), "aria-label": this.T("tab.help"),
        onclick: () => { this.colTab = this.colTab === "help" ? "sheet" : "help"; this.render(); } }, `? ${this.T("tab.help")}`),
      el("div", { class: "csd-seg", role: "group", "aria-label": "Language" }, langBtn("en", "EN"), langBtn("zh", "中文")),
      el("div", { class: "csd-seg", role: "group", "aria-label": "Speed" }, ...tiers));
  }

  // ---------------- left: preview (the layout before a run, the finished sheet after it, or a compare)
  preview() {
    const L = this.layout(), s = this.state;
    const showing = this.view === "result" && this.current ? "result" : (this.view === "compare" && this.current && this.compareWith ? "compare" : "layout");
    const seg = el("div", { class: "csd-seg" },
      ...[["layout", "view.layout"], ["result", "view.result"], ["compare", "view.compare"]].map(([id, k]) =>
        el("button", { class: showing === id ? "on" : "", disabled: id !== "layout" && !this.current,
          onclick: () => { this.view = id; this.render(); } }, this.T(k))));
    const head = el("div", { class: "csd-h" }, el("span", { class: "grow" }, `${this.T("sec.preview")} · ${this.T(`layout.${L.id}`)}`), seg);
    let body;
    if (showing === "result" && this.exprEdit) {
      body = this.exprStage();
    } else if (showing === "result") {
      body = el("div", { style: "flex:1;display:flex;flex-direction:column;gap:8px;min-height:0" },
        this.resultSheet());
    } else if (showing === "compare") {
      // A/B: both whole sheets on top of each other; moving the mouse moves the dividing line (A left, B right)
      const pct = this.split ?? 50, A = this.current, B = this.compareWith;
      const top = el("img", { src: runURL(A, "preview.jpg"), style: `clip-path:inset(0 ${100 - pct}% 0 0)` });
      const line = el("div", { class: "line", style: `left:${pct}%` });
      const box = el("div", { class: "csd-ab",
        onmousemove: (e) => { const r = box.getBoundingClientRect(); this.split = Math.max(0, Math.min(100, (e.clientX - r.left) / r.width * 100));
          top.style.clipPath = `inset(0 ${100 - this.split}% 0 0)`; line.style.left = `${this.split}%`; } },
        el("img", { src: runURL(B, "preview.jpg") }), top, line,
        el("span", { class: "lab", style: "left:8px;background:#9cc9ff;color:#0e1a22" }, `A · ${A.time || A.run}`),
        el("span", { class: "lab", style: "right:8px;background:#ffb347;color:#1a1306" }, `B · ${B.time || B.run}`));
      body = el("div", { style: "flex:1;display:flex;flex-direction:column;gap:6px;min-height:0" }, box,
        el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("cmp.tip")));
    } else {
      const grid = el("div", { class: "csd-grid",
        style: `grid-template-columns:${L.colWeights.map((w) => `${w}fr`).join(" ")};grid-template-rows:repeat(${L.rows},1fr)` });
      for (const c of L.cells) {
        const [r0, c0, r1, c1] = c.area;
        const cfg = s.cells?.[c.id] || {};
        const res = this.onResult(), ci = L.cells.indexOf(c);
        const bgi = res ? `;background-image:url("${runURL(res, `cell_${ci + 1}_thumb.jpg`)}"),url("${runURL(res, `cell_${ci + 1}.png`)}")` : "";
        const poseable = (this.meta.poseViews || []).includes(c.view);   // a pose only fits a whole-body cell
        const face = this.faceOK(c.view, cfg);   // a pose on a whole-body cell (the back too) lets it take an expression
        const cell = el("div", { class: `csd-cell${face ? " face" : ""}${res ? " img" : ""}${this.selCell === c.id ? " sel" : ""}`,
          style: `grid-area:${r0 + 1}/${c0 + 1}/${r1 + 1}/${c1 + 1}${bgi}`,
          title: [face ? this.T("expr.celltip") : this.T("expr.noface"), poseable ? this.T("pz.celltip") : ""].filter(Boolean).join("\n"),
          onclick: () => { if (face || poseable) { this.selCell = this.selCell === c.id ? null : c.id; this.render(); } },
          ondragover: (e) => { e.preventDefault(); cell.classList.add("drop"); },
          ondragleave: () => cell.classList.remove("drop"),
          ondrop: (e) => { e.preventDefault(); cell.classList.remove("drop");
            const k = e.dataTransfer?.getData("text/plain") || this.dragging;
            if (k) this.dropOnCell(c, k); } },
          cfg.expr ? el("span", { class: "csd-chip", title: this.T("expr.remove"),
            onclick: (e) => { e.stopPropagation(); this.setCell(c.id, { expr: "", extra: "" }); } }, `☺ ${this.exprLabel(cfg.expr)} ✕`) : null,
          cfg.pose ? el("span", { class: "csd-chip", style: cfg.expr ? "top:26px" : "", title: this.T("pz.clear"),
            onclick: (e) => { e.stopPropagation(); this.setCell(c.id, { pose: "" }); } }, `🧍 ${this.poseName(cfg.pose)} ✕`) : null,
          // a pose replaces the cell's own view, so its name takes the view's place (user 2026-12-05 02:26)
          s.labels ? el("b", {}, poseable && cfg.pose ? this.poseName(cfg.pose) : this.T(`view.${c.view}`)) : null,
          s.labels && !(poseable && cfg.pose) ? el("span", {}, poseable ? this.T("pz.neutral") : "—") : null);
        grid.append(cell);
      }
      body = el("div", { style: "flex:1;display:flex;flex-direction:column;gap:8px;min-height:0" },
        // the grid keeps the real sheet's shape (it stretched to the panel's height: square cells came out as tall strips, 2026-12-03)
        el("div", { class: "csd-paper" }, s.labels && s.character ? el("div", { style: "font-size:15px;font-weight:700" }, s.character) : null,
          el("div", { class: "csd-sheetwrap" }, el("div", { class: "csd-sheetbox", style: `--ar:${L.aspect || 1};display:grid` }, grid))),
        null);
    }
    return el("div", { class: "csd-stage" }, head, body);
  }

  // ---------------- middle: editing (tabs; reference pictures at the bottom of the Sheet tab)
  editor() {
    const tab = (id) => el("button", { class: this.colTab === id ? "sel" : "", onclick: () => { this.colTab = id; this.render(); } }, this.T(`tab.${id}`));
    const body = this.colTab === "sheet" ? this.sheetTab() : this.colTab === "wardrobe" ? this.libraryTab("wardrobe")
      : this.colTab === "props" ? this.libraryTab("props") : this.colTab === "poses" ? this.posesTab()
      : this.colTab === "expr" ? this.exprTab()
      : this.colTab === "setup" ? this.setupTab()
      : this.colTab === "settings" ? this.settingsTab() : this.helpTab();
    return el("div", { class: "csd-col" }, el("div", { class: "csd-tabs", role: "tablist" }, tab("sheet"), tab("poses"), tab("wardrobe"), tab("props"), tab("expr")),
      el("div", { class: "csd-scroll" }, body));
  }

  // ---------------- right: results (auto-saved runs, history, compare)
  results() {
    const items = this.history || [];
    const name = el("div", { style: "display:flex;flex-direction:column;gap:6px" },
      el("label", { style: "display:flex;flex-direction:column;gap:4px;font-size:11px;color:#dde6ee" }, this.T("label.character"),
        el("input", { value: this.state.character, style: "background:rgba(12,19,25,.7);color:#fff;border:1px solid rgba(150,190,215,.3);border-radius:6px;padding:5px 8px",
          oninput: (e) => { this.state.character = e.target.value; this.write(); } })),
      el("label", { style: "display:flex;gap:6px;align-items:center;font-size:11px;color:#dde6ee" },
        el("input", { type: "checkbox", checked: this.state.labels, onchange: (e) => this.set({ labels: e.target.checked }) }), this.T("label.labels")));
    const cur = this.current;
    const latest = cur
      ? el("div", { style: "display:flex;flex-direction:column;gap:6px" },
          el("button", { style: "padding:0;height:270px;overflow:hidden;background:#111", onclick: () => { this.view = "result"; this.render(); } },
            el("img", { src: runURL(cur, "preview.jpg"), style: "width:100%;height:100%;object-fit:contain" })),
          cur.saved
            ? el("div", { style: "font-size:10.5px;color:#c9f3df;word-break:break-all" }, `✓ ${this.T("saved.to")} ${cur.savedTo || `output/h3md_csd/${cur.run}`}`)
            : el("button", { class: "on", disabled: this.saving_run === cur.run, onclick: () => this.saveRun(cur) }, `⤓ ${this.T("btn.save")}`),
          cur.saved ? null : el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("save.tip")),
          el("a", { href: runURL(cur, "workflow_api.json"), download: `${cur.run}_workflow_api.json`, title: this.T("export.wf.tip"),
            style: "font-size:11px;color:#9cc9ff;text-decoration:underline" }, `⤓ ${this.T("export.wf")}`),
          cur.settings?.report ? el("details", { style: "font-size:10.5px;color:#dde6ee" }, el("summary", { style: "cursor:pointer;color:var(--mut)" }, this.T("run.info")),
            el("pre", { style: "white-space:pre-wrap;margin:4px 0 0;font:10.5px/1.4 ui-monospace,Consolas,monospace" }, cur.settings.report)) : null)
      : el("div", { class: "csd-soon", style: "padding:24px 8px" }, this.T("results.empty"));
    // the cell list with its Redo buttons is gone: the ↻ on each cell of the big result does it (user 2026-12-05 02:27)
    const hist = el("div", { class: "csd-hist" }, ...items.map((it) => el("button", {
      class: (this.current && it.run === this.current.run) || (this.compareWith && it.run === this.compareWith.run) ? "sel" : "",
      title: `${it.time} · ${it.settings?.layout || ""} · ${it.settings?.speed || ""} · seed ${it.settings?.seed ?? ""}\n${this.T("history.tip")}`,
      onclick: (e) => {
        if (e.shiftKey || this.view === "compare") { if (it.run !== this.current?.run) { this.compareWith = it; this.view = "compare"; } }
        else { this.current = it; this.view = "result"; }
        this.render();
      } },
      el("img", { src: runURL(it, "thumb.jpg"), loading: "lazy" }),
      this.current && it.run === this.current.run ? el("span", { class: "tag" }, "A") : null,
      this.compareWith && it.run === this.compareWith.run ? el("span", { class: "tag b" }, "B") : null,
      it.saved ? el("span", { class: "sv" }, "✓") : null)));
    if (rhShell()) return el("div", { class: "csd-res-col" },
      el("div", { class: "csd-scroll" },
        el("div", {}, el("div", { class: "csd-h" }, this.T("sec.results")),
          el("div", { class: "csd-soon", style: "padding:16px 8px" }, this.T("results.rh"))),
        el("div", {}, el("div", { class: "csd-h" }, this.T("sec.labels")), name),
        this.colourSection(),
        this.exportSection()));
    return el("div", { class: "csd-res-col" },
      el("div", { class: "csd-scroll" },
        el("div", {}, el("div", { class: "csd-h" }, this.T("sec.results")), latest),
        el("div", {}, el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("sec.history")),
          el("button", { style: "padding:2px 8px;font-size:10.5px", onclick: () => this.loadHistory() }, this.T("refresh"))),
          items.length ? hist : el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("history.empty")),
          items.length > 1 ? el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:6px" }, this.T("history.tip")) : null),
        el("div", {}, el("div", { class: "csd-h" }, this.T("sec.labels")), name),
        this.colourSection(),
        this.exportSection()));
  }

  // the colour the sheet is graded with: the default chain of the user's workflow plus any slider changes
  // (an empty state.colour means "default", never "no grading": Apply / Rebuild came out yellow, 2026-12-02)
  effColour() {
    return { temperature: 15, brightness: 1, contrast: 1, saturation: 1.1, gamma: 1, ...(this.meta.colourDefault || {}), ...(this.state.colour || {}) };
  }

  colourSection() {
    const c = this.effColour();
    const sl = (k, min, max, step) => el("label", { class: "csd-sl", style: "grid-template-columns:80px 1fr 36px" }, this.T(`col.${k}`),
      el("input", { type: "range", min, max, step, value: c[k], oninput: (e) => { e.target.nextSibling.textContent = e.target.value; },
        onchange: (e) => this.set({ colour: { ...c, [k]: Number(e.target.value) } }) }), el("span", {}, String(c[k])));
    const cur = this.current;
    return el("div", {},
      el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("sec.colour")),
        el("button", { style: "padding:2px 8px;font-size:10.5px", onclick: () => this.set({ colour: {} }) }, this.T("col.reset"))),
      sl("temperature", -100, 100, 1), sl("brightness", 0.5, 1.5, 0.01), sl("contrast", 0.5, 1.5, 0.01),
      sl("saturation", 0, 2, 0.01), sl("gamma", 0.5, 2, 0.01),
      rhShell() ? null : el("button", { style: "width:100%;margin-top:6px", disabled: !cur || this.rebuilding, title: this.T("rebuild.tip"),
        onclick: () => this.rebuild() }, this.rebuilding ? "…" : this.T("btn.rebuild")));
  }

  async saveRun(it) {
    this.saving_run = it.run; this.render();
    try {
      const r = await api.fetchApi(`${ROUTE}/save`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ run: it.run }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      it.saved = true;
    } catch (err) { alert(String(err)); }
    this.saving_run = null;
    await this.loadHistory();
  }

  // ---------------- expression editing on a finished result (Result view): the stage shows the cell's face, live
  // with every slider move, always made from the cell as it came out of the run (never on top of an earlier edit);
  // Apply saves it as a new result and the editor stays open for more changes
  openExprEdit(run, index, expr) {
    const views = run.settings?.views || [], L = S_LAYOUT(this.meta, run.settings?.layout);
    const cid = L?.cells?.[index]?.id;
    const had = (run.settings?.cells || {})[cid] || {};
    const base = run.settings?.expr_base || run.run;   // an edited result: keep working from its original
    this.exprEdit = { run: base, src: run.run, index, cid, view: views[index], cfg: expr ? { expr, strength: 1, tune: {}, extra: "" }
      : { expr: had.expr || "", strength: had.strength ?? 1, tune: { ...(had.tune || {}) }, extra: had.extra || "" }, url: null, err: null };
    this.view = "result";
    this.colTab = "expr";   // the expressions stay beside the editor, in the middle column
    if (!this.exprs) this.loadExpressions();
    this.render();
    this.exprPreview();
  }

  exprPreview() {
    const E = this.exprEdit;
    if (!E) return;
    clearTimeout(this._eeT);
    this._eeT = setTimeout(async () => {
      const seq = (this._eeSeq = (this._eeSeq || 0) + 1);
      // the face engine takes a few seconds on a whole-body cell: say so, or it looks as if nothing happened (user 03:39)
      const m0 = this.root.querySelector(".csd-ee-msg"), i0 = this.root.querySelector(".csd-ee-img");
      if (m0) { m0.textContent = this.T("expr.preview.busy"); m0.style.color = "#9cc9ff"; }
      if (i0) i0.style.opacity = .5;
      try {
        const r = await api.fetchApi(`${ROUTE}/expr_preview`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ run: E.run, cell: E.index, cfg: E.cfg, colour: this.effColour() }) });
        if (seq !== this._eeSeq || this.exprEdit !== E) return;
        if (!r.ok) { const j = await r.json().catch(() => ({})); E.err = j.error || String(r.status); }
        else { if (E.url) URL.revokeObjectURL(E.url); E.url = URL.createObjectURL(await r.blob()); E.err = null; }
      } catch (err) { E.err = String(err); }
      const img = this.root.querySelector(".csd-ee-img");
      if (img && E.url) { img.src = E.url; img.style.opacity = 1; }
      const msg = this.root.querySelector(".csd-ee-msg");
      if (msg) { msg.textContent = E.err ? `${this.T("expr.preview.err")} ${E.err}` : ""; msg.style.color = "#ffb0b0"; }
    }, 120);
  }

  // under the result picture: which face cell (when there are several) and the expressions; a click on an expression
  // opens the editor on that cell with it - adjust, or just Apply to keep it as it is
  // the finished sheet; a cell where the face is the subject is clicked right on the picture to put an expression
  // on it (no row of small pictures to choose from, 2026-12-03)
  resultSheet() {
    const cur = this.current, views = cur.settings?.views || [], rects = cur.rects || [];
    const faceIdx = views.map((v, i) => (this.runFaceOK(cur, i) ? i : -1)).filter((i) => i >= 0);
    const full = el("a", { class: "csd-full", href: runURL(cur, "sheet.png"), target: "_blank", title: this.T("open.full") }, "↗");
    const [W, H] = cur.size || [1, 1];
    if (!rects.length || !(W > 0 && H > 0)) {   // no cell positions (a run from an older version): the picture only
      return el("div", { class: "csd-cmp" }, el("img", { src: runURL(cur, "preview.jpg") }), full);
    }
    const boxes = rects.map(([x, y, w, h], i) => {
      const face = faceIdx.includes(i);
      return el("div", { class: `csd-hit${face ? " face" : ""}${face && this.exprCell === i ? " sel" : ""}`,
        style: `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%`,
        title: face ? `${this.T(`view.${views[i]}`)} · ${this.T("ee.clickcell")}` : "",
        onclick: face ? () => { this.exprCell = i; this.colTab = "expr"; this.render(); } : null },
        // redraw only this cell with a new seed (draw again, user 2026-12-05 02:24)
        cur.redo ? el("div", { class: "csd-redo" },
          // ✎ = the enhancer writes this cell's prompt again (user 2026-12-05 03:13); ↻ = draw again with the saved prompt
          el("button", { disabled: !!this.busy, title: this.T("redo.rewrite.tip"),
            onclick: (e) => { e.stopPropagation(); this.redoCell(cur.run, i, true); } }, "✎"),
          el("button", { disabled: !!this.busy, title: this.T("redo.tip"),
            onclick: (e) => { e.stopPropagation(); this.redoCell(cur.run, i); } }, "↻")) : null);
    });
    return el("div", { class: "csd-sheetwrap" },
      el("div", { class: "csd-sheetbox", style: `--ar:${W / H}` }, el("img", { src: runURL(cur, "preview.jpg") }), ...boxes, full));
  }

  // the Expressions tab, next to Wardrobe and Props: the result's faces, then every expression as a big face picture;
  // a click opens the editor on the left (a strip under the result made the page taller and taller, 2026-12-03)
  exprTab() {
    const cur = this.current;
    if (!cur) return el("div", { class: "csd-soon" }, this.T("ee.nores"));
    if (this.exprs == null) { this.loadExpressions(); return el("div", { class: "csd-soon" }, "…"); }
    const views = cur.settings?.views || [];
    const faces = views.map((v, i) => (this.runFaceOK(cur, i) ? i : -1)).filter((i) => i >= 0);
    if (!faces.length) return el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("ee.noface"));
    if (!faces.includes(this.exprCell)) this.exprCell = faces[0];
    if (this.exprEdit && faces.includes(this.exprEdit.index)) this.exprCell = this.exprEdit.index;
    const pick = el("div", { style: "font-size:12px;color:#dde6ee" },
      `☺ ${this.T(`view.${views[this.exprCell]}`)} · ${this.T("ee.cell")} ${this.exprCell + 1}`,
      faces.length > 1 ? el("span", { style: "color:var(--mut);font-size:11px" }, ` — ${this.T("ee.otherface")}`) : null);
    const editing = this.exprEdit && this.exprEdit.index === this.exprCell ? this.exprEdit.cfg.expr : null;
    const chips = this.exprs.map((x) => el("button", { class: `e${editing === x.key ? " on" : ""}`, title: x.en, onclick: () => this.openExprEdit(cur, this.exprCell, x.key) },
      x.thumb ? el("div", { class: "fz" }, el("img", { src: api.apiURL(`${ROUTE}/expr_thumb/${x.thumb}`), loading: "lazy" })) : el("span", { class: "t" }, "☺"),
      el("span", {}, this.lang === "zh" ? x.title_zh : x.title)));
    return el("div", { style: "display:flex;flex-direction:column;gap:6px" },
      el("div", { class: "csd-h", style: "margin:0" }, el("span", { class: "grow" }, this.T("sec.expr")),
        el("span", { style: "letter-spacing:0;font-weight:400" }, this.T("ee.tip"))),
      pick, el("div", { class: "csd-ex grid" }, ...chips));
  }

  exprStage() {
    const E = this.exprEdit, cfg = E.cfg;
    const set = (patch) => { Object.assign(cfg, patch); this.exprPreview(); };
    const slider = (label, key, val, min, max, step, onv) => el("label", { class: "csd-sl", style: "grid-template-columns:110px 1fr 40px" }, label,
      el("input", { type: "range", min, max, step, value: val, disabled: !cfg.expr,
        oninput: (e) => { e.target.nextSibling.textContent = e.target.value; onv(Number(e.target.value)); } }), el("span", {}, String(val)));
    const tune = cfg.tune;
    const nameIn = el("input", { class: "csd-in", placeholder: this.T("expr.newname"), style: "flex:1;min-width:0" });
    return el("div", { style: "flex:1;display:flex;flex-direction:column;gap:8px;min-height:0" },
      el("div", { style: "display:flex;align-items:center;gap:8px" },
        el("b", { style: "flex:1" }, `☺ ${this.T(`view.${E.view}`)} · ${this.T("ee.cell")} ${E.index + 1}${cfg.expr ? " · " + this.exprLabel(cfg.expr) : ""}`)),
      el("div", { style: "flex:1;min-height:220px;display:flex;align-items:center;justify-content:center;background:#111;border-radius:8px;overflow:hidden" },
        el("img", { class: "csd-ee-img", src: E.url || runURL({ run: E.run, type: this.current?.type }, `cell_${E.index + 1}_thumb.jpg`),
          style: `max-width:100%;max-height:100%;object-fit:contain;opacity:${E.url ? 1 : .5}` })),
      el("div", { class: "csd-ee-msg", style: "font-size:11px;color:#ffb0b0;min-height:14px" }, E.err || ""),
      el("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:4px 16px" },
        slider(this.T("expr.strength"), "strength", cfg.strength ?? 1, 0, 1.5, 0.05, (v) => set({ strength: v }))),
      // every fine-tuning control of H3MD Expression Studio, by face part (user 2026-12-05 05:09: pucker was missing)
      ...(this.meta.tuneGroups || []).map(([gen, gzh, items]) => el("div", {},
        el("div", { style: "font-size:10.5px;color:var(--mut);margin:2px 0" }, this.lang === "zh" ? gzh : gen),
        el("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:4px 16px" },
          ...items.map(([k, en, zh, a, b, st]) => slider(this.lang === "zh" ? zh : en, k, tune[k] ?? 0, a, b, st,
            (v) => { tune[k] = v; this.exprPreview(); }))))),
      el("textarea", { rows: 2, class: "csd-in", style: "width:100%;resize:vertical", placeholder: this.T("expr.words.ph"),
        onchange: (e) => { cfg.extra = e.target.value; } }, cfg.extra || ""),
      el("div", { style: "display:flex;gap:6px;flex-wrap:wrap;align-items:center" },
        el("button", { class: "on", disabled: !cfg.expr || this.rebuilding, title: this.T("expr.apply.tip"),
          onclick: () => this.applyExpr(E.src || E.run, E.index, { ...cfg, tune: { ...tune } }) }, this.rebuilding ? "…" : this.T("expr.apply")),
        cfg.expr ? el("button", { onclick: () => { cfg.expr = ""; cfg.tune = {}; this.render(); } }, this.T("expr.remove")) : null,
        // at the bottom next to Apply: the editor is tall on a portrait screen and the top was out of reach (2026-12-03)
        el("button", { onclick: () => { this.exprEdit = null; this.render(); } }, `← ${this.T("ee.back")}`),
        el("div", { style: "display:flex;gap:6px;flex:1;min-width:220px" }, nameIn, el("button", { disabled: !cfg.expr, onclick: async () => {
          try {
            const r = await api.fetchApi(`${ROUTE}/expressions`, { method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ name: nameIn.value, label: nameIn.value, cell: cfg }) });
            const j = await r.json();
            if (!r.ok) throw new Error(j.error || r.status);
            Object.assign(cfg, { expr: j.item.key, strength: 1, extra: "" }); cfg.tune = {};
            await this.loadExpressions(); this.exprPreview();
          } catch (err) { alert(String(err)); }
        } }, this.T("expr.save")))));
  }

  // diagnostic report for a bug report: downloaded as a .zip (also saved to output/H3MD_reports)
  async makeReport() {
    this.reporting = true; this.render();
    try {
      const r = await api.fetchApi(`${ROUTE}/report`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sheet: this.state, run: this.current?.run || null }) });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || r.status); }
      const blob = await r.blob();
      const m = /filename\*=UTF-8''([^;]+)/.exec(r.headers.get("Content-Disposition") || "");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = m ? decodeURIComponent(m[1]) : "CSD_report.zip";
      document.body.append(a); a.click(); a.remove();
      this.flash = `${this.T("report.saved")} ${r.headers.get("X-CSD-Saved") || ""}`;
    } catch (err) { this.flash = `${this.T("report.failed")} ${err.message || err}`; }
    this.reporting = false; this.render();
  }

  // the expression put straight on a finished cell with the face engine (no Qwen run), saved as a new result
  async applyExpr(run, index, cfg) {
    this.rebuilding = true; this.render();
    try {
      const r = await api.fetchApi(`${ROUTE}/rebuild`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run, name: this.state.character, labels: this.state.labels, colour: this.effColour(),
          exprCells: { [index]: cfg } }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      this.rebuilding = false;
      await this.loadHistory();
      this.current = this.history.find((h) => h.run === j.saved.run) || this.history[0];
      if (this.exprEdit) this.exprEdit.src = j.saved.run;   // the next Apply builds on this result: earlier edits stay
      this.flash = this.T("ee.saved");   // the editor stays open on the same cell for more changes
    } catch (err) { this.rebuilding = false; alert(String(err)); }
    this.render();
  }

  async rebuild() {
    if (!this.current) return;
    this.rebuilding = true; this.render();
    try {
      const r = await api.fetchApi(`${ROUTE}/rebuild`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run: this.current.run, name: this.state.character, labels: this.state.labels, colour: this.effColour() }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      this.rebuilding = false;
      await this.loadHistory();
      this.current = this.history.find((h) => h.run === j.saved.run) || this.history[0];
      this.view = "result";
    } catch (err) { this.rebuilding = false; alert(String(err)); }
    this.render();
  }

  // the prompt enhancer: unload after each cell or keep it loaded (user 2026-12-05 02:22)
  peBox() {
    const on = this.state.peUnload !== false, think = this.state.peThink !== false, plan = this.state.pePlan ?? -1;
    const toggle = (val, key, label) => el("button", { class: "csd-toggle", "aria-pressed": String(val), onclick: () => this.set({ [key]: !val }) },
      el("span", { class: "csd-track", style: `background:${val ? "#3f6fa8" : "rgba(160,200,225,.3)"}` }, el("i", { style: `left:${val ? 14 : 2}px` })), this.T(label));
    return el("div", {}, el("div", { class: "csd-h" }, this.T("set.pe")),
      // 0.17: the two enhancer model slots (any .gguf under models/LLM)
      this.slotPick("pe_model", "slot.pe_model"), this.slotPick("pe_mmproj", "slot.pe_mmproj"),
      // speed (user 2026-12-05 04:03): plan length and thinking
      el("div", { style: "font-size:11px;color:#dde6ee;margin:2px 0 4px" }, this.T("set.pe.plan")),
      el("div", { class: "csd-chips" }, ...[[-1, "set.pe.plan.all"], [800, "set.pe.plan.800"], [400, "set.pe.plan.400"]].map(([v, k]) =>
        el("button", { class: plan === v ? "on" : "", disabled: !think, onclick: () => this.set({ pePlan: v }) }, this.T(k)))),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin:4px 0 8px" }, this.T("set.pe.plan.tip")),
      toggle(think, "peThink", "set.pe.think"),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin:4px 0 8px" }, this.T("set.pe.think.tip")),
      el("button", { class: "csd-toggle", "aria-pressed": String(on), onclick: () => this.set({ peUnload: !on }) },
        el("span", { class: "csd-track", style: `background:${on ? "#3f6fa8" : "rgba(160,200,225,.3)"}` }, el("i", { style: `left:${on ? 14 : 2}px` })),
        this.T("set.pe.unload")),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:4px" }, this.T("set.pe.unload.tip")));
  }

  exportSection() {
    if (rhShell()) return null;   // RunningHub: RefMod export hidden (user 2026-12-06 11:52), the file would stay on its server
    const ok = !!this.models?.refmod, on = !!this.state.exportRefmod && ok;
    return el("div", {}, el("div", { class: "csd-h" }, this.T("sec.export")),
      el("button", { class: "csd-toggle", disabled: !ok, "aria-pressed": String(on), title: ok ? this.T("export.tip") : this.T("export.missing"),
        onclick: () => this.set({ exportRefmod: !on }) },
        el("span", { class: "csd-track", style: `background:${on ? "#3f6fa8" : "rgba(160,200,225,.3)"}` }, el("i", { style: `left:${on ? 14 : 2}px` })),
        this.T("export.refmod")),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:4px" }, ok ? this.T("export.tip") : this.T("export.missing")));
  }

  async loadHistory() {
    if (rhShell()) { this.history = []; this.render(); return; }   // RunningHub: results come out of the Save Image nodes only
    try {
      const j = await getJSON("/history?limit=12");
      this.history = j.items || [];
      if (this.current) this.current = this.history.find((h) => h.run === this.current.run) || this.current;
      if (!this.current && this.history.length) this.current = this.history[0];
      if (this.current && !this.compareWith && this.history.length > 1) this.compareWith = this.history[1];
    } catch { this.history = []; }
    this.render();
  }

  sheetTab() {
    const s = this.state, M = this.meta;
    const cards = M.layouts.filter((l) => !l.adult || s.adult).map((l) => {
      const mini = el("div", { class: "csd-mini", style: `grid-template-columns:${l.colWeights.map((w) => `${w}fr`).join(" ")};grid-template-rows:repeat(${l.rows},1fr)` },
        ...l.cells.map((c) => el("i", { style: `grid-area:${c.area[0] + 1}/${c.area[1] + 1}/${c.area[2] + 1}/${c.area[3] + 1}` })));
      return el("button", { class: `csd-card${s.layout === l.id ? " sel" : ""}`, onclick: () => { this.view = "layout"; this.switchLayout(l.id); } },
        mini, el("b", { style: "font-size:11px" }, this.T(`layout.${l.id}`)),
        el("span", { style: "font-size:10px;color:var(--mut)" }, `${l.cells.length} ${this.T(l.cells.length > 1 ? "cells" : "cell")}`));
    });
    const adultToggle = el("button", { class: "csd-toggle", "aria-pressed": String(s.adult),
      onclick: () => this.set({ adult: !s.adult, layout: s.adult && this.layout().adult ? "hero4" : s.layout }) },
      el("span", { class: "csd-track", style: `background:${s.adult ? "#c94b4b" : "rgba(160,200,225,.3)"}` }, el("i", { style: `left:${s.adult ? 14 : 2}px` })),
      this.T("adult.switch"));
    if (!this.poseLib) this.loadPoses();   // names of the poses on the cells
    const bgs = M.backgrounds.map((b) => el("button", { class: s.background === b.id ? "on" : "", onclick: () => this.set({ background: b.id }) },
      el("span", { class: "csd-sw", style: `background:${b.color || "linear-gradient(135deg,#6b8fb5,#c9a46b)"}` }), this.T(`bg.${b.id}`)));
    if (s.resolution === "4K") s.resolution = "1440p";   // a sheet saved with 4K: it now runs at 1440p
    const res = M.resolutions.filter((r) => r.id !== "4K").map((r) => el("button", { class: s.resolution === r.id ? "sel" : "", onclick: () => this.set({ resolution: r.id }),
      title: r.id === "4K" ? this.T("res.4k.sub") : "" },
      el("b", { style: "font-size:13px" }, r.id), el("span", { style: "font-size:10px;color:var(--mut)" }, `${r.long_edge} px`)));
    const ups = M.upscalers.map((u) => el("button", { class: s.upscaler === u ? "on" : "", disabled: this.models?.upscalers?.[u] === false,
      title: this.models?.upscalers?.[u] === false ? this.T(`up.${u}.missing`) : "", style: "border:none;border-radius:0;display:flex;flex-direction:column;align-items:center;line-height:1.15",
      onclick: (e) => { e.stopPropagation(); this.set({ upscaler: u }); } },
      el("b", {}, this.T(`up.${u}`)), el("small", {}, this.T(`up.${u}.sub`))));
    return el("div", { style: "display:flex;flex-direction:column;gap:14px" },
      el("div", {}, el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("sec.layout")), adultToggle), el("div", { class: "csd-cards" }, ...cards)),
      el("div", {}, el("div", { class: "csd-h" }, this.T("sec.background")), el("div", { class: "csd-chips" }, ...bgs)),
      el("div", {}, el("div", { class: "csd-h" }, this.T("sec.extra")),
        el("textarea", { rows: 3, class: "csd-in", style: "width:100%;resize:vertical;font-family:inherit", placeholder: this.T("extra.ph"),
          onchange: (e) => this.set({ extraPrompt: e.target.value }) }, s.extraPrompt || ""),
        el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:3px" }, this.T("extra.tip"))),
      el("div", {}, el("div", { class: "csd-h" }, this.T("sec.resolution")), el("div", { class: "csd-res" }, ...res,
          // 4K is a button (user 2026-12-05 05:17 / 05:18, orange): upscales the shown 1440p result, else a warning.
          // Hidden on RunningHub (2026-12-06): it reads the last run from temp/, which the RH page cannot reach (E1)
          rhShell() ? null : el("button", { disabled: !!this.busy, title: this.T("k4.tip"), onclick: () => this.make4K(this.current),
            style: "background:#e8892b;border-color:#e8892b;color:#1a1208" },
            el("b", { style: "font-size:13px" }, "4K"), el("span", { style: "font-size:10px" }, this.T("k4.btn")))),
        rhShell() ? null : el("div", { class: "csd-k4" }, el("span", { style: "flex:1" }, this.T("res.4k.how")), el("div", { class: "csd-seg" }, ...ups))),
      this.refsSection());
  }

  async addFiles(files) {
    const s = this.state;
    for (const f of files) {
      if (!f.type?.startsWith("image/")) continue;
      if (s.refs.length >= this.meta.maxPictures) break;
      try {
        const file = await uploadPicture(f);
        s.refs.push({ file, role: s.refs.some((r) => r.role === "face") ? "outfit" : "face", note: "", enabled: true });
      } catch (err) { alert(String(err)); }
    }
    this.set({});
  }

  refsSection() {
    const s = this.state, roles = ["face", "outfit", "background", "prop"];
    const picker = el("input", { type: "file", accept: "image/*", multiple: true, style: "display:none",
      onchange: (e) => this.addFiles([...e.target.files]) });
    const drop = el("div", { class: "csd-drop", role: "button", tabindex: "0", onclick: () => picker.click(),
      ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
      ondragleave: () => drop.classList.remove("over"),
      ondrop: (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.remove("over"); this.addFiles([...(e.dataTransfer?.files || [])]); } },
      el("div", { style: "font-size:13px;font-weight:600" }, this.T("ref.drop")), el("div", { style: "font-size:11px;color:var(--mut);margin-top:3px" }, this.T("ref.drop.sub")));
    const tiles = s.refs.map((r, i) => {
      const side = el("div", { class: "side" },
        el("div", { class: "csd-roles" }, ...roles.map((ro) => el("button", { class: r.role === ro ? "on" : "",
          onclick: () => { s.refs[i].role = ro; this.set({}); } }, this.T(`role.${ro}`)))),
        r.role === "outfit" ? el("div", { class: "csd-roles" }, ...this.meta.wardrobeSlots.map((sl) => el("button", {
          class: (r.slot || "outfit").split(",").includes(sl) ? "on" : "", onclick: () => {
            // several pieces per picture (user 2026-12-05): toggle a piece; 整套 clears the pieces; none left = 整套
            const cur = (r.slot || "outfit").split(",").filter((p) => p && p !== "outfit");
            const nxt = sl === "outfit" ? [] : (cur.includes(sl) ? cur.filter((p) => p !== sl) : [...cur, sl]);
            s.refs[i].slot = this.meta.wardrobeSlots.filter((p) => nxt.includes(p)).join(",") || "outfit"; this.set({}); } }, this.T(`slot.${sl}`)))) : null,
        el("div", { class: "lbl" }, this.T("ref.note.title")),
        el("textarea", { rows: 3, placeholder: this.T(`ref.note.ph.${r.role}`),
          oninput: (e) => { s.refs[i].note = e.target.value; this.write(); } }, r.note || ""),
        r.role === "outfit" || r.role === "prop" ? this.librarySaver(r, i) : null);
      return el("div", { class: "csd-ref" },
        el("img", { src: refURL(r) }),
        side,
        el("button", { class: "x", title: this.T("ref.remove"), "aria-label": this.T("ref.remove"), onclick: () => { s.refs.splice(i, 1); this.set({}); } }, "×"));
    });
    return el("div", {},
      el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("sec.references")), el("span", { style: "letter-spacing:0;font-weight:400" }, `${s.refs.length} / ${this.meta.maxPictures}`)),
      drop, picker, s.refs.length ? el("div", { class: "csd-refs" }, ...tiles) : null);
  }

  // ---------------- wardrobe / props libraries (same handling; kind = "wardrobe" | "props")
  librarySaver(r, i) {
    if (r.library || r.lib_id) return null;
    const kind = r.role === "prop" ? "props" : "wardrobe", pre = kind === "props" ? "pr" : "wr";
    if (this.saving !== i) {
      const done = this.savedFile === r.file;
      return el("button", { style: "align-self:flex-start", disabled: done, onclick: () => { this.saving = i; this.render(); } },
        done ? `✓ ${this.T(`${pre}.saved`)}` : `＋ ${this.T(`${pre}.save`)}`);
    }
    const name = el("input", { class: "csd-in", placeholder: this.T("wr.name"), style: "flex:1;min-width:0" });
    return el("div", { style: "display:flex;gap:6px;align-items:center" }, name,
      el("button", { class: "on", onclick: async () => {
        try {
          const res = await api.fetchApi(`${ROUTE}/${kind}`, { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ file: r.file, name: name.value, slot: r.slot || "outfit", note: r.note || "" }) });
          const j = await res.json();
          if (!res.ok) throw new Error(j.error || res.status);
          this.savedFile = r.file; this.saving = null; this.lib = {};
        } catch (err) { alert(String(err)); }
        this.render();
      } }, this.T("wr.confirm")),
      el("button", { onclick: () => { this.saving = null; this.render(); } }, this.T("wr.cancel")));
  }

  async loadLibrary(kind) {
    this.lib = this.lib || {};
    try { this.lib[kind] = (await getJSON(`/${kind}`)).items || []; } catch { this.lib[kind] = []; }
    this.render();
  }

  libraryTab(kind) {
    this.lib = this.lib || {};
    const items0 = this.lib[kind], pre = kind === "props" ? "pr" : "wr";
    if (items0 == null) { this.loadLibrary(kind); return el("div", { class: "csd-soon" }, "…"); }
    const s = this.state;
    const head = el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T(`sec.${kind}`)),
      el("button", { style: "padding:2px 8px;font-size:10.5px", onclick: () => this.loadLibrary(kind) }, this.T("refresh")));
    if (!items0.length) return el("div", {}, head, el("div", { class: "csd-soon" }, this.T(`${pre}.empty`)));
    // the wardrobe opens on its categories, as the Poses tab does (user 2026-12-05 02:43); user-saved clothes = "mine"
    let chips = null, shown = items0;
    if (kind === "wardrobe") {
      const cats = [];
      for (const it of items0) {
        const key = it.builtin ? it.category : "_mine";
        if (!cats.some((c) => c.key === key)) cats.push({ key, names: it.builtin ? it.category_names : null });
      }
      if (!cats.some((c) => c.key === this.wrCat)) this.wrCat = cats[0]?.key;
      const nm = (c) => c.key === "_mine" ? this.T("wr.mine") : ((this.lang === "zh" ? c.names?.zh : c.names?.en) || c.names?.en || c.key);
      chips = el("div", { class: "csd-chips" }, ...cats.map((c) => el("button", { class: this.wrCat === c.key ? "on" : "",
        onclick: () => { this.wrCat = c.key; this.render(); } }, nm(c))));
      shown = items0.filter((it) => (it.builtin ? it.category : "_mine") === this.wrCat);
    }
    const items = shown.map((it) => {
      const used = s.refs.some((r) => (it.lib_id && r.lib_id === it.lib_id) || (it.file && r.file === it.file));
      return el("div", { class: "it" },
        el("img", { src: it.thumb ? api.apiURL(it.thumb) : viewURL(it.file), loading: "lazy" }),
        el("b", { style: "font-size:12px" }, it.name, it.builtin ? el("span", { style: "margin-left:6px;font-size:10px;color:var(--mut);font-weight:normal" }, this.T("wr.builtin")) : null),
        el("span", { style: "font-size:10.5px;color:var(--mut)" }, (kind === "props" ? "" : (it.slot || "outfit").split(",").map((p) => this.T(`slot.${p}`)).join("、")) + (it.note ? `${kind === "props" ? "" : " · "}${it.note}` : "")),
        el("div", { style: "display:flex;gap:6px" },
          el("button", { class: used ? "on" : "", style: "flex:1", disabled: used || s.refs.length >= this.meta.maxPictures,
            onclick: () => { s.refs.push({ file: it.file || "", role: kind === "props" ? "prop" : "outfit", slot: it.slot, note: it.note || "", enabled: true, library: it.library, lib_id: it.lib_id, thumb: it.thumb || "" }); this.set({}); } },
            this.T(used ? "wr.inuse" : "wr.use")),
          it.builtin ? null : el("button", { title: this.T("wr.delete"), onclick: async () => {
            if (this.delSure !== it.id) { this.delSure = it.id; this.render(); return; }
            this.delSure = null;
            await api.fetchApi(`${ROUTE}/${kind}/${encodeURIComponent(it.id)}`, { method: "DELETE" });
            this.loadLibrary(kind);
          } }, this.delSure === it.id ? this.T("wr.delete.sure") : "×")));
    });
    return el("div", { style: "display:flex;flex-direction:column;gap:8px" }, head,
      el("div", { style: "font-size:11px;color:var(--mut)" }, this.T(`${pre}.tip`)),
      chips,
      el("div", { class: "csd-wr" }, ...items));
  }

  // ---------------- model slots (0.17, user 2026-12-10): every model is a slot the user fills with any file - another
  // name, a newer version, int8, GGUF, a merge, their own fine-tune. Above each slot: the file we recommend and where to
  // get it (a hint against putting a wrong file in; anyone who knows better ignores it).
  slotChoices(kind) { const m = this.models || {}; return kind === "lora" ? (m.loraFiles || []) : (m.choices?.[kind] || []); }
  recLine(key) {
    const r = (this.models?.recommended || this.deps?.recommended || {})[key];
    if (!r) return null;
    return el("div", { style: "font-size:10.5px;color:var(--mut);word-break:break-all" }, `${this.T("slot.rec")}: ${r.name}`,
      r.page ? el("a", { href: r.page, target: "_blank", rel: "noopener", style: "color:var(--acc);margin-left:6px" }, this.T("slot.get")) : null);
  }
  slotFound(key) {
    const m = this.models || {}, s = this.state, picked = s.models?.[key], kind = m.slots?.[key]?.kind;
    if (!picked) return !!m.slots?.[key]?.auto;
    const b = (f) => String(f).split(/[\\/]/).pop().toLowerCase();
    return this.slotChoices(kind).some((f) => kind === "llm" || kind === "dir" ? f === picked : b(f) === b(picked));
  }
  setSlot(key, v) { const models = { ...(this.state.models || {}) }; if (v) models[key] = v; else delete models[key]; this.set({ models }); }
  slotPick(key, label) {
    const m = this.models || {}, s = this.state, sl = m.slots?.[key] || {};
    const cur = s.models?.[key] || sl.auto || "", found = this.slotFound(key);
    const items = this.slotChoices(sl.kind);
    const ctl = items.length
      ? filePick(items, cur, (f) => this.setSlot(key, f), { empty: this.T("slot.empty"), missing: found ? "" : this.T("slot.missing"), placeholder: this.T("pick.filter"), title: this.T("pick.tip") })
      : el("span", { style: "flex:1;font-size:11px;color:#ffb0b0" }, `${cur || this.T("slot.empty")} · ${this.T("slot.none")}`);
    return el("div", { style: "display:flex;flex-direction:column;gap:3px;padding:4px 0;border-bottom:1px solid var(--line)" },
      label ? el("div", { style: "font-size:11px;color:var(--mut)" }, this.T(label)) : null,
      this.recLine(key),
      el("div", { style: "display:flex;gap:6px;align-items:center" }, ctl,
        s.models?.[key] ? el("button", { onclick: () => this.setSlot(key, "") }, this.T("set.lora.reset")) : null));
  }

  // ---------------- settings / help (middle column)
  settingsTab() {
    const m = this.models || {}, s = this.state;
    const row = (k, v, ok = true) => el("div", { style: "display:flex;gap:8px;font-size:11.5px;padding:3px 0;border-bottom:1px solid var(--line)" },
      el("span", { style: "width:120px;color:var(--mut);flex:none" }, k), el("span", { style: `word-break:break-all;color:${ok ? "#dde6ee" : "#ffb0b0"}` }, v));
    return el("div", { style: "display:flex;flex-direction:column;gap:14px" },
      el("div", {}, el("div", { class: "csd-h" }, this.T("set.models")),
        this.modelRow("uc"), this.modelRow("turbo"),
        el("div", { style: "font-size:10.5px;color:var(--mut);padding:3px 0" }, this.T(m.gguf ? "set.model.gguf" : "set.model.nogguf")),
        this.slotPick("vae", "set.vae"),
        // the hair + face cut model of the pose and side cells (0.17: a slot; empty = those cells go without the cut)
        this.slotPick("face_cut", "set.facecut")),
      el("div", {}, el("div", { class: "csd-h" }, this.T("set.clip")), this.slotPick("clip", "")),
      this.loraList(),
      this.peBox(),
      this.saveDirBox(),
      el("div", {}, el("div", { class: "csd-h" }, this.T("set.extras")),
        row("VOSR2 (4K)", this.T(m.upscalers?.vosr2 ? "set.installed" : "set.notinstalled"), !!m.upscalers?.vosr2),
        el("button", { class: "csd-toggle", disabled: !m.upscalers?.vosr2, "aria-pressed": String(s.detailPass !== false && !!m.upscalers?.vosr2),
          title: this.T("set.detail.tip"), style: "margin:4px 0", onclick: () => this.set({ detailPass: s.detailPass === false }) },
          el("span", { class: "csd-track", style: `background:${s.detailPass !== false && m.upscalers?.vosr2 ? "#3f6fa8" : "rgba(160,200,225,.3)"}` },
            el("i", { style: `left:${s.detailPass !== false && m.upscalers?.vosr2 ? 14 : 2}px` })), this.T("set.detail")),
        row("Sage attention", this.T(m.sage ? "set.installed" : "set.notinstalled"), true),
        row("SeedVR2 (4K)", this.T(m.upscalers?.seedvr2 ? "set.installed" : "set.notinstalled"), !!m.upscalers?.seedvr2),
        this.slotPick("seedvr2_dit", "slot.seedvr2_dit"), this.slotPick("seedvr2_vae", "slot.seedvr2_vae"),
        row("H3 RefMod", m.refmod ? `${this.T("set.installed")} · ${m.h3vae}` : this.T("set.notinstalled"), !!m.refmod),
        this.slotPick("h3vae", "slot.h3vae")),
      el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("set.note")));
  }

  // Settings: where the Save button puts results - a folder inside ComfyUI's output folder (ComfyUI and cloud
  // platforms such as RunningHub hand out files from output/ only). On RunningHub results come from the Save Image nodes.
  saveDirBox() {
    if (rhShell()) return el("div", {}, el("div", { class: "csd-h" }, this.T("set.save")),
      el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("set.save.rh")));
    if (this.saveCfg === undefined) {
      this.saveCfg = null;
      getJSON("/settings").then((j) => { this.saveCfg = j; this.render(); }).catch(() => { this.saveCfg = { saveDir: "h3md_csd", path: "" }; this.render(); });
    }
    const c = this.saveCfg || { saveDir: "h3md_csd", path: "" };
    const inp = el("input", { class: "csd-in", value: c.saveDir, style: "flex:1;min-width:0", "aria-label": this.T("set.save") });
    const apply = async () => {
      try {
        const r = await api.fetchApi(`${ROUTE}/settings`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ saveDir: inp.value }) });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || r.status);
        this.saveCfg = j; this.flash = this.T("set.save.done");
        await this.loadHistory();
      } catch (err) { alert(String(err)); }
      this.render();
    };
    return el("div", {}, el("div", { class: "csd-h" }, this.T("set.save")),
      el("div", { style: "display:flex;gap:6px;align-items:center" },
        el("span", { style: "font-size:11.5px;color:var(--mut)" }, "output /"), inp,
        el("button", { onclick: apply }, this.T("set.save.apply"))),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:4px;word-break:break-all" },
        c.path ? `${this.T("set.save.now")} ${c.path}` : ""),
      el("div", { style: "font-size:10.5px;color:var(--mut);margin-top:2px" }, this.T("set.save.tip")));
  }

  // Settings: the LoRA list (change, add, remove; which speeds each one is used at)
  loraList() {
    const m = this.models || {}, s = this.state;
    const list = (s.loras || m.defaultLoras || []).map((l) => ({ ...l, tiers: [...(l.tiers || [])] }));
    const files = m.loraFiles || [];
    const save = () => this.set({ loras: list });
    const base = (f) => String(f).split(/[\\/]/).pop().toLowerCase();
    // a LoRA is there under its name or another name it is known under (the body swap LoRA)
    const have = (f) => [f, ...((m.loraAliases || {})[String(f).split(/[\\/]/).pop()] || [])].some((n) => files.some((x) => base(x) === base(n)));
    const rows = list.map((l, i) => {
      const sel = !files.length ? el("button", { style: "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px",
        title: `${l.file}\n${this.T(rhShell() ? "set.lora.pick.rh" : "set.lora.pick.typed")}`,
        onclick: async () => { const n = await pickLora(l.file, (k) => this.T(k)); if (n) { list[i].file = n; save(); } } }, l.file || this.T("set.lora.choose"))
      : filePick(files, l.file, (f) => { list[i].file = f; save(); },
          { missing: have(l.file) ? "" : this.T("tier.missing"), placeholder: this.T("pick.filter"), title: this.T("pick.tip") });
      return el("div", { style: "display:flex;flex-direction:column;gap:4px;padding:6px;border:1px solid var(--bd);border-radius:7px;background:var(--card)" },
        el("div", { style: "display:flex;gap:6px;align-items:center" },
          el("input", { type: "checkbox", checked: l.on !== false, "aria-label": this.T("set.lora.on"), onchange: (e) => { list[i].on = e.target.checked; save(); } }),
          sel,
          el("button", { title: this.T("wr.delete"), "aria-label": this.T("wr.delete"), onclick: () => { list.splice(i, 1); save(); } }, "×")),
        // the pose-cell LoRAs (user 2026-12-06 21:20): used only on the pose and side cells changed from the first one
        l.dep ? this.recLine(l.dep) : null,
        l.role === "swap" ? el("div", { style: "font-size:10.5px;color:#ffd08a" }, this.T("slot.swap")) : null,
        l.cells === "pose" ? el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("set.lora.posecells")) : null,
        el("div", { style: "display:flex;gap:6px;align-items:center;font-size:11px;color:var(--mut)" },
          this.T("set.lora.strength"),
          el("input", { class: "csd-in", type: "number", step: "0.05", min: "-10", max: "10", value: String(l.strength ?? 1), style: "width:70px",
            onchange: (e) => { list[i].strength = Number(e.target.value); save(); } }),
          el("span", { style: "margin-left:8px" }, this.T("set.lora.tiers")),
          ...this.meta.speeds.map((sp) => el("button", { class: l.tiers.includes(sp.id) ? "on" : "", style: "padding:2px 8px;font-size:10.5px",
            onclick: () => { list[i].tiers = l.tiers.includes(sp.id) ? l.tiers.filter((t) => t !== sp.id) : [...l.tiers, sp.id]; save(); } },
            this.T(`speed.${sp.id}`)))));
    });
    return el("div", { style: "display:flex;flex-direction:column;gap:6px" },
      // the Defaults button is hidden (user 2026-12-06 21:20)
      el("div", { class: "csd-h", style: "margin:0" }, el("span", { class: "grow" }, this.T("set.loras"))),
      ...rows,
      el("button", { disabled: list.length >= 12, onclick: async () => {
        const f = files.length ? files[0] : await pickLora("", (k) => this.T(k));
        if (f) { list.push({ file: f, strength: 1, tiers: ["2"], on: true }); save(); } } }, `＋ ${this.T("set.lora.add")}`),
      this.stepLoraRow(),
      el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("set.lora.tip")),
      this.triggerBox());
  }

  // fixed trigger words (from the user's Qwen editor workflow), put unchanged in front of every prompt when ticked
  triggerBox() {
    const s = this.state, def = this.meta.loraTrigger || "", on = s.triggerOn !== false;
    const text = typeof s.loraTrigger === "string" ? s.loraTrigger : def;
    return el("div", { style: "display:flex;flex-direction:column;gap:4px;margin-top:8px;padding:6px;border:1px solid var(--bd);border-radius:7px;background:var(--card)" },
      el("label", { style: "display:flex;gap:6px;align-items:center;font-size:11px;color:#dde6ee" },
        el("input", { type: "checkbox", checked: on, onchange: (e) => this.set({ triggerOn: e.target.checked }) }),
        el("span", { class: "grow" }, this.T("set.trigger")),
        text !== def ? el("button", { style: "padding:2px 8px;font-size:10.5px", onclick: () => { const t = { ...s }; delete t.loraTrigger; this.state = t; this.write(); this.render(); } }, this.T("set.lora.reset")) : null),
      el("textarea", { rows: 5, class: "csd-in", disabled: !on, style: "width:100%;resize:vertical;font:11px/1.35 inherit;opacity:" + (on ? 1 : .5),
        onchange: (e) => this.set({ loraTrigger: e.target.value }) }, text),
      el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("set.trigger.tip")));
  }

  // a base model (UC: 2 and 25 steps; Turbo: 8 steps): a dropdown of the installed files, or RunningHub's library
  modelRow(slot) {
    const m = this.models || {}, s = this.state, files = m.unetFiles || [];
    const def = this.meta.modelSlots?.[slot]?.default || "", key = `unet_${slot}`, cur = s.models?.[key] || def;
    const tiers = this.meta.modelSlots?.[slot]?.tiers || [];
    const found = !!m.unets?.[tiers[0]] && !s.models?.[key] ? true : files.some((f) => f.split(/[\\/]/).pop().toLowerCase() === cur.split(/[\\/]/).pop().toLowerCase());
    const setIt = (v) => { const models = { ...(s.models || {}) }; if (!v || v === def) delete models[key]; else models[key] = v; this.set({ models }); };
    const ctl = files.length && !rhShell()
      ? filePick(files, cur, setIt, { missing: found ? "" : this.T("tier.missing"), placeholder: this.T("pick.filter"), title: this.T("pick.tip") })
      : el("button", { style: "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px",
          title: `${cur}\n${this.T(rhShell() ? "set.model.pick.rh" : "set.lora.pick.typed")}`,
          onclick: async () => { const n = await pickModel("UNET", cur, (k) => this.T(k)); if (n) setIt(n); } }, cur);
    return el("div", { style: "display:flex;flex-direction:column;gap:3px;padding:4px 0;border-bottom:1px solid var(--line)" },
      el("div", { style: "font-size:11px;color:var(--mut)" }, `${this.T(`set.model.${slot}`)} · ${tiers.map((t) => this.T(`speed.${t}`)).join(", ")}`),
      this.recLine(key),
      el("div", { style: "display:flex;gap:6px;align-items:center" }, ctl,
        cur !== def ? el("button", { onclick: () => setIt("") }, this.T("set.lora.reset")) : null));
  }

  // the 2-step speed LoRA: its name may differ on another server (RunningHub), so it can be picked like the others
  stepLoraRow() {
    const m = this.models || {}, s = this.state, files = m.loraFiles || [];
    const def = m.stepLoras?.["2"] || "", cur = s.models?.step_lora_2 || def;
    const setIt = (v) => { const models = { ...(s.models || {}) }; if (!v || v === def) delete models.step_lora_2; else models.step_lora_2 = v; this.set({ models }); };
    const ctl = files.length
      ? filePick(files, cur, setIt, { missing: this.slotFound("step_lora_2") ? "" : this.T("slot.missing"), placeholder: this.T("pick.filter"), title: this.T("pick.tip") })
      : el("button", { style: "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px",
          title: `${cur}\n${this.T(rhShell() ? "set.lora.pick.rh" : "set.lora.pick.typed")}`,
          onclick: async () => { const n = await pickLora(cur, (k) => this.T(k)); if (n) setIt(n); } }, cur);
    return el("div", { style: "display:flex;flex-direction:column;gap:4px;margin-top:6px" },
      el("div", { style: "font-size:11px;color:var(--mut)" }, this.T("set.steplora")),
      this.recLine("step_lora_2"),
      el("div", { style: "display:flex;gap:6px;align-items:center" }, ctl,
        cur !== def ? el("button", { onclick: () => setIt("") }, this.T("set.lora.reset")) : null));
  }

  // ---------------- Setup page: every node pack and model this node uses (csd/deps.py), with buttons
  async loadDeps() {
    // 0.17: the slots of this node (its Settings), not fixed file names
    try { this.deps = await this.depsPost("/deps/status", { models: this.state.models || {}, loras: this.state.loras || this.models?.defaultLoras || [], speed: this.state.speed || "" }); }
    catch (e) { this.deps = { items: [], jobs: {}, error: String(e) }; }
    const running = Object.values(this.deps.jobs || {}).some((j) => j.state === "running");
    clearTimeout(this.depsTimer);
    if (running) this.depsTimer = setTimeout(() => this.loadDeps(), 1500);
    this.render();
  }
  depsMissing() { return (this.deps?.items || []).filter((d) => d.need === "required" && d.state === "missing").length; }
  async depsPost(path, body) {
    const r = await api.fetchApi(`${ROUTE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.json();
  }
  async installPack(d) {
    // 1. dependency check first (global rule 12): a conflict is shown and nothing is installed
    this.installMsg = { ...(this.installMsg || {}), [d.id]: { state: "checking" } }; this.render();
    let pre = {};
    try { pre = await this.depsPost("/deps/precheck", { id: d.id }); } catch { pre = {}; }
    if (pre.conflicts?.length) { this.installMsg[d.id] = { state: "conflict", list: pre.conflicts }; this.render(); return; }
    if (!d.cnr) { this.installMsg[d.id] = { state: "manual" }; this.render(); return; }
    // 2. ComfyUI Manager by the pack's registry id: the new manager (/v2) first, then the classic one
    const uid = `csd-${d.id}-${Date.now()}`;
    const params = { id: d.cnr, version: "latest", selected_version: "latest", mode: "remote", channel: "default" };
    const post = (url, body) => api.fetchApi(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const tries = [
      async () => { const r = await post("/v2/manager/queue/task", { ui_id: uid, client_id: api.clientId || "csd", kind: "install", params });
        if (!r.ok) return false; await post("/v2/manager/queue/start", {}); return true; },
      async () => { const r = await post("/manager/queue/install", { ...params, ui_id: uid, skip_post_install: false });
        if (!r.ok) return false; await post("/manager/queue/start", {}); return true; },
    ];
    let queued = false;
    for (const t of tries) { try { queued = await t(); } catch { queued = false; } if (queued) break; }
    if (!queued) { this.installMsg[d.id] = { state: "manual" }; this.render(); return; }
    // 3. success only when the pack's folder shows up in custom_nodes; after 3 minutes without it -> manual box
    this.installMsg[d.id] = { state: "installing" }; this.render();
    const t0 = Date.now();
    const poll = async () => {
      let present = false;
      try { present = (await getJSON(`/deps/pack_present?id=${encodeURIComponent(d.id)}`)).present; } catch { present = false; }
      if (present) { this.installMsg[d.id] = { state: "restart" }; this.render(); return; }
      if (Date.now() - t0 > 180000) { this.installMsg[d.id] = { state: "manual" }; this.render(); return; }
      setTimeout(poll, 3000);
    };
    setTimeout(poll, 3000);
  }
  setupTab() {
    const D = this.deps;
    if (!D) return el("div", {}, "…");
    const jobs = D.jobs || {};
    const size = (b) => (!b ? "" : b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`);
    const row = (d) => {
      const job = jobs[d.id];
      const state = d.state === "off" ? el("span", { class: "use" }, this.T("setup.off"))
        : d.installed ? el("span", { class: "ok" }, `✓ ${this.T("setup.ok")}`) : el("span", { class: "no" }, `✗ ${this.T("setup.missing")}`);
      const tag = el("span", { class: "tag" }, this.T(d.need === "required" ? "setup.required" : "setup.optional"));
      let action = null;
      if (!d.installed) {
        if (job?.state === "running") {
          const pct = job.file_total ? Math.min(100, (100 * (job.file_done || 0)) / job.file_total) : 0;
          action = el("div", {}, el("div", { class: "meta" }, `${job.file || ""} ${job.count > 1 ? `(${job.index}/${job.count})` : ""} ${size(job.file_done)} / ${size(job.file_total)}`),
            el("div", { class: "bar" }, el("i", { style: `width:${pct.toFixed(1)}%` })),
            el("button", { onclick: async () => { await this.depsPost("/deps/cancel", { id: d.id }); this.loadDeps(); } }, this.T("setup.cancel")));
        } else if (d.how === "hf") {
          action = el("button", { onclick: async () => {
            const msg = this.T("setup.confirm").replace("{name}", d.name).replace("{size}", size(d.size) || "?").replace("{folder}", d.where || d.folder || "");
            if (!window.confirm(msg)) return;
            // the slot takes the downloaded file: a pick of a file that is gone is cleared (0.17)
            if (d.slots?.length) { const models = { ...(this.state.models || {}) }; d.slots.forEach((x) => delete models[x.key]); this.state.models = models; this.write(); }
            if (d.loraRow && d.loraRow.index >= 0 && d.files?.[0]) { const loras = (this.state.loras || this.models?.defaultLoras || []).map((l) => ({ ...l }));
              loras[d.loraRow.index].file = d.files[0]; this.state.loras = loras; this.write(); }
            await this.depsPost("/deps/download", { id: d.id }); this.loadDeps(); } }, `⬇ ${this.T("setup.download")}${d.size ? ` · ${size(d.size)}` : ""}`);
        } else if (d.how === "manager") {
          const m = this.installMsg?.[d.id]?.state;
          const manual = () => el("div", {}, el("div", { class: "use" }, this.T("setup.manual")),
              el("pre", {}, `${d.repo}\n\ngit clone ${d.repo}\npip install -r ${d.repo.split("/").pop().replace(/\.git$/, "")}/requirements.txt`),
              el("button", { onclick: (e) => { navigator.clipboard?.writeText(d.repo); e.target.textContent = this.T("setup.copied"); } }, this.T("setup.copy")));
          action = m === "manual" ? manual()
            : m === "conflict" ? el("div", {}, el("div", { class: "no", style: "font-size:11px" }, this.T("setup.conflict")),
                el("pre", {}, this.installMsg[d.id].list.join("\n")), manual())
            : m === "checking" ? el("div", { class: "use" }, this.T("setup.checking"))
            : m === "installing" ? el("div", { class: "use" }, this.T("setup.installing"))
            : m === "restart" ? el("div", { class: "ok", style: "font-size:11px" }, this.T("setup.restart"))
            : el("button", { onclick: () => this.installPack(d) }, `⤓ ${this.T("setup.install")}`);
        } else if (d.how === "auto") {
          action = el("div", { class: "use" }, this.T("setup.auto"));
        } else if (d.how === "update") {
          action = el("div", { class: "use" }, this.T("setup.update"));
        }
        if (d.page && d.how !== "auto") action = el("div", { style: "display:flex;gap:6px;flex-wrap:wrap;align-items:center" }, action,
          el("a", { href: d.page, target: "_blank", rel: "noopener", style: "color:var(--acc);font-size:11px" }, this.T("setup.page")));
      } else if (d.how === "auto") {
        action = null;
      }
      if (job?.state === "failed") action = el("div", {}, action, el("div", { class: "no", style: "font-size:11px" }, `${this.T("setup.failed")}: ${job.error || ""}`));
      // 0.17: a model row is a slot - when it is empty the user can put in any file they already have
      let picks = null;
      if (!d.installed && d.slots?.length) {
        picks = el("div", { style: "display:flex;flex-direction:column;gap:4px" }, el("div", { class: "use" }, this.T("setup.own")),
          ...d.slots.map((x) => { const items = this.slotChoices(x.kind);
            return items.length ? el("div", { style: "display:flex" }, filePick(items, x.picked || "", (f) => this.setSlot(x.key, f),
              { empty: this.T("slot.empty"), missing: x.picked ? this.T("slot.missing") : "", placeholder: this.T("pick.filter"), title: this.T("pick.tip") }))
              : el("div", { class: "meta" }, this.T("slot.none")); }));
      } else if (!d.installed && d.loraRow?.index >= 0) {
        const list = (this.state.loras || this.models?.defaultLoras || []).map((l) => ({ ...l, tiers: [...(l.tiers || [])] }));
        const items = this.slotChoices("lora");
        picks = items.length ? el("div", { style: "display:flex;flex-direction:column;gap:4px" }, el("div", { class: "use" }, this.T("setup.own")),
          el("div", { style: "display:flex" }, filePick(items, d.loraRow.file, (f) => { list[d.loraRow.index].file = f; this.set({ loras: list }); },
            { missing: this.T("slot.missing"), placeholder: this.T("pick.filter"), title: this.T("pick.tip") }))) : null;
      }
      return el("div", { class: "row" },
        el("div", { class: "top" }, el("b", {}, d.name), tag, state),
        el("div", { class: "use" }, d.use),
        d.files?.length ? el("div", { class: "meta" }, `${this.T(d.kind === "model" ? "slot.rec" : "setup.files")}: ${d.files.join(", ")}${(d.where || d.folder) ? ` · ${this.T("setup.folder")}: ${d.where || d.folder}` : ""}`) : null,
        action, picks);
    };
    const group = (kind, title) => {
      const items = (D.items || []).filter((d) => (kind === "node" ? d.kind !== "model" : d.kind === "model"))
        .sort((a, b) => (a.installed - b.installed) || ((a.need === "required" ? 0 : 1) - (b.need === "required" ? 0 : 1)));
      return el("div", { style: "display:flex;flex-direction:column;gap:6px" }, el("div", { class: "csd-h" }, this.T(title)), ...items.map(row));
    };
    return el("div", { class: "csd-setup", style: "display:flex;flex-direction:column;gap:12px" },
      el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("setup.title")),
        el("button", { onclick: () => this.loadDeps() }, `↻ ${this.T("setup.refresh")}`)),
      el("div", { class: "use", style: "font-size:11px;color:var(--mut)" }, this.T("setup.intro")),
      D.error ? el("div", { class: "no" }, D.error) : null,
      group("node", "setup.nodes"), group("model", "setup.models"));
  }

  helpTab() {
    const sec = (k) => el("div", {}, el("h4", {}, this.T(`help.${k}.t`)), ...String(this.T(`help.${k}`)).split(/\\n|\n/).map((l) => el("p", {}, l)));
    return el("div", { class: "csd-help" }, ...["start", "refs", "expr", "redo", "models", "4k"].map(sec));
  }

  // ---------------- Poses page: the bundled pose library; the picked pose goes in as one more numbered picture
  poseName(id) {
    const p = (this.poseLib?.items || []).find((x) => x.id === id);
    const n = p?.names || {};
    return (this.lang === "zh" ? n.zh : n.en) || n.en || id;
  }

  async loadPoses() {
    try { this.poseLib = await getJSON("/poses"); } catch { this.poseLib = { installed: false, items: [], categories: [] }; }
    // poses left on cells by an older sheet (PoseAtlas ids) are not in the bundled library: take them off
    const known = new Set((this.poseLib.items || []).map((x) => x.id)), cells = { ...(this.state.cells || {}) };
    let stale = 0;
    if (this.poseLib.installed) for (const [cid, c] of Object.entries(cells)) {
      if (c?.pose && !known.has(c.pose)) {
        const { pose, ...rest } = c; stale++;
        if (Object.keys(rest).length) cells[cid] = rest; else delete cells[cid];
      }
    }
    if (stale) { this.flash = this.T("pz.stale"); this.set({ cells }); return; }
    this.render();
  }

  posesTab() {
    const s = this.state, lib = this.poseLib;
    if (!lib) { this.loadPoses(); return el("div", { class: "csd-soon" }, "…"); }
    const head = el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("pz.how"));
    if (!lib.installed) return el("div", { style: "display:flex;flex-direction:column;gap:12px" }, head,
      el("div", { class: "csd-soon", style: "padding:16px 8px" }, this.T("pz.noatlas")));
    const cats = lib.categories || [];
    this.poseCat = this.poseCat || cats[0]?.key;
    const nm = (o) => (this.lang === "zh" ? o?.zh : o?.en) || o?.en || "";
    const chips = el("div", { class: "csd-chips" }, ...cats.map((k) => el("button", { class: this.poseCat === k.key ? "on" : "",
      onclick: () => { this.poseCat = k.key; this.render(); } }, nm(k.names) || k.key)));
    const items = lib.items.filter((p) => p.category === this.poseCat);
    const L = this.layout(), sel = L.cells.find((c) => c.id === this.selCell);
    const onSel = sel ? (s.cells?.[sel.id] || {}).pose : null;
    const grid = el("div", { class: "csd-lib" }, ...items.map((p) => el("button", { class: `it${onSel === p.id ? " on" : ""}`,
      title: `${nm(p.names)}\n${p.id}`, draggable: "true",
      ondragstart: (e) => { this.dragging = `pose:${p.id}`; e.dataTransfer?.setData("text/plain", `pose:${p.id}`); },
      ondragend: () => { this.dragging = null; },
      onclick: () => { if (sel) this.dropOnCell(sel, `pose:${p.id}`); else { this.flash = this.T("pz.pickcell"); this.render(); } } },
      el("img", { src: api.apiURL(p.thumb), loading: "lazy", alt: "" }), el("span", {}, nm(p.names)))));
    return el("div", { style: "display:flex;flex-direction:column;gap:12px" }, head,
      el("div", {}, el("div", { class: "csd-h" }, el("span", { class: "grow" }, this.T("pz.library")),
        onSel ? el("button", { style: "padding:2px 8px;font-size:10.5px", onclick: () => this.setCell(sel.id, { pose: "" }) }, this.T("pz.clear")) : null),
        chips),
      grid,
      el("div", { style: "font-size:10.5px;color:var(--mut)" }, this.T("pz.tip")));
  }

  // ---------------- expressions (strip under the preview; drag onto a face cell, or select a cell and click)
  async loadExpressions() {
    try { this.exprs = (await getJSON("/expressions")).items || []; } catch { this.exprs = []; }
    this.render();
  }

  exprLabel(key) {
    const e = (this.exprs || []).find((x) => x.key === key);
    return e ? (this.lang === "zh" ? e.title_zh : e.title) : key;
  }

  // a cell takes an expression on an expression view, or on a whole-body cell with a pose (user 2026-12-05 03:55)
  faceOK(view, cfg) {
    return (this.meta.exprViews || []).includes(view) || ((this.meta.poseViews || []).includes(view) && !!cfg?.pose);
  }

  runFaceOK(run, i) {
    const v = (run.settings?.views || [])[i], L = S_LAYOUT(this.meta, run.settings?.layout);
    return this.faceOK(v, (run.settings?.cells || {})[L?.cells?.[i]?.id]);
  }

  setCell(cid, patch) {
    const cells = { ...(this.state.cells || {}) };
    const c = { ...(cells[cid] || {}), ...patch };
    if (!c.pose) delete c.pose;
    if (!c.expr && !String(c.extra || "").trim() && !c.pose) delete cells[cid]; else cells[cid] = c;
    this.flash = "";
    this.set({ cells });
  }

  // a new layout builds its own cells (as the 5tar5ystem presets do): a cell keeps what was put on it only when the
  // new layout has a cell of that id with the same view, and only what that view can show (expression on a face
  // view, pose on a whole-body view)
  switchLayout(id) {
    const oldL = this.layout(), newL = (this.meta.layouts || []).find((l) => l.id === id);
    const cells = {};
    for (const c of newL?.cells || []) {
      const was = oldL.cells.find((x) => x.id === c.id), cfg = (this.state.cells || {})[c.id];
      if (!cfg || !was || was.view !== c.view) continue;
      const keep = { ...cfg };
      if (!this.faceOK(c.view, keep)) { delete keep.expr; delete keep.extra; delete keep.strength; delete keep.tune; }
      if (!(this.meta.poseViews || []).includes(c.view)) delete keep.pose;
      if (keep.expr || String(keep.extra || "").trim() || keep.pose) cells[c.id] = keep;
    }
    this.selCell = null; this.flash = "";
    this.set({ layout: id, cells });
  }

  // what was dropped (or clicked with a cell selected) onto one cell: an expression on a face cell, a pose on a
  // whole-body cell (as in the 5tar5ystem builder: the pose belongs to the cell, and only a whole-body view shows it)
  dropOnCell(c, k) {
    const poseable = (this.meta.poseViews || []).includes(c.view);
    if (String(k).startsWith("pose:")) {
      if (!poseable) { this.flash = this.T("pz.notbody"); this.render(); return; }
      this.selCell = c.id; this.setCell(c.id, { pose: k.slice(5) }); return;
    }
    if (!this.faceOK(c.view, (this.state.cells || {})[c.id])) { this.flash = this.T("expr.noface"); this.render(); return; }
    this.selCell = c.id; this.setCell(c.id, { expr: k });
  }



  // the shown result, when it has the layout being edited (expressions are then adjusted on its cells)
  onResult() {
    const cur = this.current, L = this.layout();
    return cur && cur.settings?.layout === L.id && cur.cells === L.cells.length ? cur : null;
  }

  async queue(patch) {
    // a prop picture needs the user's words on how it is placed (user 2026-12-05 22:59): no words, no run
    const bareProp = !patch?.upscale && (this.state.refs || []).some((r) => r && r.role === "prop" && r.enabled !== false
      && (r.file || r.lib_id) && !String(r.note || "").trim());
    if (bareProp) { this.flash = this.T("prop.neednote"); alert(this.T("prop.neednote")); this.busy = null; this.render(); return; }
    Object.assign(this.state, patch);
    this.write();
    try { await app.queuePrompt(0, 1); }
    finally { this.state.redo = null; this.state.upscale = null; this.write(); this.render(); }
  }

  run() {
    this.busy = null;
    this.queue({ redo: null, seed: this.state.seedFixed && this.state.seed ? this.state.seed : newSeed() });
  }

  make4K(cur) {
    if (cur?.settings?.resolution !== "1440p") {
      this.flash = this.T("k4.need1440"); alert(this.T("k4.need1440")); this.render(); return;
    }
    this.busy = this.T("status.k4");
    this.queue({ upscale: { run: cur.run }, redo: null });
  }

  redoCell(run, index, rewrite = false) {
    this.busy = this.T("status.redo");
    this.queue({ redo: { run, index, rewrite }, seed: newSeed() });
  }

  footer() {
    // no model check in the panel (user 2026-12-07 09:41 / 09:43): it knew only our default file names, so it blocked
    // users' own models; Run reports any missing file itself
    const s = this.state;
    const note = this.busy || this.flash || (this.layout().adult ? this.T("adult.note") : this.T("status.ready"));
    const fixed = el("button", { class: "csd-toggle", "aria-pressed": String(!!s.seedFixed), title: this.T("seed.fixed.tip"),
      onclick: () => this.set({ seedFixed: !s.seedFixed, seed: s.seed || newSeed() }) },
      el("span", { class: "csd-track", style: `background:${s.seedFixed ? "#3f6fa8" : "rgba(160,200,225,.3)"}` }, el("i", { style: `left:${s.seedFixed ? 14 : 2}px` })),
      this.T("seed.fixed"));
    const seedIn = s.seedFixed ? el("input", { class: "csd-in", value: String(s.seed), style: "width:150px", "aria-label": this.T("seed"),
      onchange: (e) => { const v = Number(e.target.value); if (Number.isFinite(v) && v > 0) { s.seed = Math.floor(v); this.write(); } } }) : null;
    return el("div", { class: "csd-foot" }, el("div", { style: "flex:1;font-size:11px;color:var(--mut)" }, note), fixed, seedIn,
      el("button", { class: "csd-run", disabled: !s.refs.length, title: s.refs.length ? "" : this.T("ref.need"), onclick: () => this.run() }, this.T("btn.run")));
  }
}

api.addEventListener("h3md_csd.done", (e) => {
  for (const n of app.graph?._nodes || []) {
    if (n.type !== NODE || !n._csd) continue;
    n._csd.busy = null;
    n._csd.loadHistory().then(() => { n._csd.current = n._csd.history?.[0] || null; n._csd.view = "result"; n._csd.render(); });
  }
});

api.addEventListener("execution_error", () => {
  for (const n of app.graph?._nodes || []) if (n.type === NODE && n._csd?.busy) { n._csd.busy = null; n._csd.render(); }
});

app.registerExtension({
  name: "h3md.character_sheet_designer",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = created?.apply(this, arguments);
      this._csd = new Panel(this);
      return r;
    };
    const configured = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = configured?.apply(this, arguments);
      // 0.16: the version shows only in the panel header (user 2026-12-10); a workflow saved with an older
      // versioned node title ("... v0.14") gets the plain title back
      if (typeof this.title === "string" && /\sv\d+(\.\d+)+$/.test(this.title)) this.title = this.title.replace(/\sv\d+(\.\d+)+$/, "");
      if (this._csd) { this._csd.state = { ...DEFAULTS, ...this._csd.readData(), redo: null }; this._csd.write(); this._csd.render(); }
      return r;
    };
  },
});
