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

1. Put the folder into `ComfyUI/custom_nodes/`:
   - `git clone https://github.com/1113800942/ComfyUI-H3MD-Character-Sheet-Designer` in `ComfyUI/custom_nodes/`, or
   - download the zip from Hugging Face (<https://huggingface.co/yj0942/H3MD-Character-Sheet-Designer>) and unzip it there.
2. Install the nodes it uses (ComfyUI Manager):
   - **ComfyUI-Prompt-Enhancer** (Qwen Image 2.1 PE Loader (GGUF) + Qwen Image 2.1 Prompt Enhancer) and its qwenimage-pe GGUF models — required.
   - **comfyui_controlnet_aux** (DWPose) — required for the layouts that are cut from whole bodies.
   - **TE-Speed-VOSR2** — the detail pass and enlarging cuts; **TE-Speed-SeedVR2** only if you pick SeedVR2 for 4K.
   - Optional: **ComfyUI-KJNodes** (Sage attention), **ComfyUI-MiniMaxH3Mod** (RefMod export), **ComfyUI-PoseAtlas** (more poses and outfits).
3. Restart ComfyUI and drag `example_workflows/H3MD_Character_Sheet_Designer_0.14.json` into it.

## Models

| File | Folder | Used for |
|---|---|---|
| `qwen-image-2.1-UC-BF16_bf16.safetensors` | `diffusion_models` | 2 steps and 25 steps |
| `qwen_image_2.1_turbo_bf16.safetensors` | `diffusion_models` | 8 steps |
| `Qwqen21 2 step lora v1.5 pytorch_lora_weights_v1_5.safetensors` | `loras` | 2 steps |
| `qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors` (or `qwen3vl_8b_int8_convrot.safetensors`) | `text_encoders` | text encoder |
| `qwen_image_2.1_vae_bf16.safetensors` | `vae` | VAE |
| `qwen2-1-detailer-v1-elusarcas.safetensors` (0.6) | `loras` | default LoRA |
| `Qwen2.1_Low_Resolution_Slider_V1-3-3.safetensors` (−2) | `loras` | default LoRA |
| `qwen-image-2.1-uncensored-lora.safetensors` ([Qwen-Image-2.1-Uncensored-GGUF](https://huggingface.co/karljsamuel/Qwen-Image-2.1-Uncensored-GGUF)) | `loras` | default LoRA at 8 steps (1.0) |
| `bfs_body_swap_v1.0_qwen_2.1.safetensors` ([BFS-Best-Face-Swap](https://huggingface.co/Alissonerdx/BFS-Best-Face-Swap), MIT) | `loras` | in the LoRA list, pose and side cells only (1.0); a missing file stops the run |
| `Qwen2.1_Anime_consistency.safetensors` ([Qwen-Image-2.1-LoRAs](https://huggingface.co/WarmBloodAban/Qwen-Image-2.1-LoRAs), Apache-2.0) | `loras` | in the LoRA list, pose and side cells only (1.0); a missing file is skipped |
| `config.json`, `model.safetensors` of [segformer_b2_clothes](https://huggingface.co/mattmdjaga/segformer_b2_clothes) (NVIDIA Source Code License) | `segformer_b2_clothes` | hair + face cut for the pose and side cells; a missing model stops the run |
| `qwenimage-pe/pe_i2i_heretic-Q4_K_M.gguf`, `pe_t2i_heretic-Q4_K_M.gguf`, `pe_i2i_heretic.mmproj-bf16.gguf` | as ComfyUI-Prompt-Enhancer asks | prompt enhancer |

Missing files are named in the run's report; the LoRA list can be changed on the Settings page.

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
