# H3MD Character Sheet Designer (ComfyUI-H3MD-Character-Sheet-Designer)

Character reference sheets with **Qwen Image 2.1**, made in one point-and-click panel inside ComfyUI: pick a layout,
drop in a face picture (and clothes, a background, poses), press Run. Every view of the sheet shows the same person in
the same clothes in the same place.

**中文说明 / Chinese: [README.zh-CN.md](README.zh-CN.md)**

Copyright (C) 2026 YJ · License: AGPL-3.0-or-later (see [License](#license))

> This package does **not** include any Qwen Image 2.1 weights. The model has its own license — see [NOTICE.md](NOTICE.md).

## Gallery

| Hero + 4 | Turnaround |
|---|---|
| ![Hero + 4](docs/images/hero4.jpg) | ![Turnaround](docs/images/turnaround.jpg) |

| Head 2×2 (half body) | Full body 2×2 with poses |
|---|---|
| ![Head 2x2](docs/images/head22.jpg) | ![Full body 2x2 with poses](docs/images/body22_poses.jpg) |

| Single portrait |
|---|
| <img src="docs/images/portrait.jpg" width="420" alt="Single portrait"> |

---

## What it does

- **Eight layouts**: Single portrait, Hero + 4, Head 2×2, Full body 2×2, Turnaround, Expressions 2×3, Closeups 2×2,
  Closeups 2×2 (Adult, behind an 18+ switch).
- **One base picture, every other cell changed from it.** The first cell is drawn from your pictures as a whole body
  (your face picture, the outfit, the background). The other views — 45°, profile, back, or a pose you picked — are
  changed from that base, so the clothes, the size and the background stay the same.
- **Whole body first, then cut.** Head 2×2 (half body), Expressions 2×3, the Hero + 4 bust and the Single portrait are
  cut from whole-body pictures, measured on the body skeleton (DWPose), so every cell shows the figure at the same
  height. Cuts smaller than their place are enlarged with VOSR2.
- **Close-ups** (eyes, mouth, hands, feet) are cut from a base of their own on a plain light-grey backdrop; the shoes
  come from your outfit picture (bare feet without one).
- **Pose library and wardrobe** built in (poses and starter outfits ship in `libraries/`). Drag a pose onto a
  whole-body cell. If **ComfyUI-PoseAtlas** is installed, its whole-body poses and its outfits appear as one more group.
- **Expressions**: drop an expression on a face cell; it is put on the finished cell with the face engine
  (LivePortrait), with 17 fine-tuning sliders.
- **Redraw one cell** (✎ rewrite / ↻ redraw) from the result, **4K** from a 1440p result (VOSR2 or SeedVR2), and
  **H3 RefMod export** for MiniMax H3 / H3MD Director.
- Every run is kept with its cells, its settings and a report of exactly what was sent to the model.

## Install

Tested on **Windows and Linux with NVIDIA graphics cards**. macOS is not tested.
This node runs on the standard **Qwen Image 2.1** setup (base model, text encoder, VAE and the official prompt
enhancer). If you already run Qwen Image 2.1 editing in ComfyUI, you have most of it.

1. Put the folder into `ComfyUI/custom_nodes/`:
   - `git clone https://github.com/1113800942/ComfyUI-H3MD-Character-Sheet-Designer` in `ComfyUI/custom_nodes/`, or
   - download the zip from Hugging Face (<https://huggingface.co/yj0942/H3MD-Character-Sheet-Designer>) and unzip it there.
2. Restart ComfyUI and drag `example_workflows/H3MD_Character_Sheet_Designer_0.17.json` into it.
3. Press **🧰 Setup** in the panel's top bar. It lists everything the node uses, marks what is missing, and has a
   button for each missing item: **Download** (models, from Hugging Face, into the right folder), **Install** (node
   packs, through ComfyUI Manager) or **Open page** (Civitai, which needs a sign-in). Restart ComfyUI after installing
   a node pack.

### Minimum to run

- Node packs: **comfyui_controlnet_aux**. Python: **llama-cpp-python** (multimodal build, see the
  ComfyUI-Prompt-Enhancer README for the build that matches your CUDA). Since 0.16 the prompt enhancer is built in;
  the ComfyUI-Prompt-Enhancer node pack is no longer needed.
- Models: the base model for your speed (UC BF16 for 2 / 25 steps, Turbo BF16 for 8 steps), the text encoder, the
  VAE, the prompt-enhancer models, the default LoRAs, the BFS body swap LoRA and the SegFormer clothes model.

### Better results / more features

- **ComfyUI-VOSR2**: detail pass and 4K. **SeedVR2** 4K: built into ComfyUI 0.28 or newer, plus its two models.
- **ComfyUI-KJNodes** (Sage attention), **ComfyUI-MiniMaxH3Mod** (RefMod export), **ComfyUI-PoseAtlas** (more poses
  and outfits), the 2-step LoRA (2-step speed) and the Anime consistency LoRA.

Every model is a slot: if you already have a file under another name or in another version, just pick it on the
Setup page or in Settings - no renaming needed.

The full list — recommended file names, download links, folders and sizes — is in
**[MODELS_AND_NODES.md](MODELS_AND_NODES.md)**. In mainland China, replace `huggingface.co` with `hf-mirror.com`
(for the Setup page: set the environment variable `HF_ENDPOINT=https://hf-mirror.com` before starting ComfyUI).

## Quick start

1. **References** page: add the face picture (and an outfit, a background, props if you like).
2. Pick a **layout**, a **speed** (2 / 8 / 25 steps) and a **resolution** (720p / 1080p / 1440p).
3. Press **Run**. The sheet appears under **Result**; each cell has ✎ (write the prompt again) and ↻ (draw again).
4. **4K** (orange button) enlarges a finished 1440p sheet. **Save to output** keeps a run for good.

## Known limits

- First release (0.1.0): every function has been tried, small flaws remain.
- A picture printed on the outfit image (for example a bag) is not always kept out by words; crop it out of the picture.
- Runs from earlier development builds of Head 2×2 / Expressions cannot be redrawn cell by cell — run the sheet again.

## License

AGPL-3.0-or-later. Third-party parts and their licenses: [NOTICE.md](NOTICE.md).
Part of the H3MD tool line (H3MD Director, H3MD Expression); installs and runs on its own.
