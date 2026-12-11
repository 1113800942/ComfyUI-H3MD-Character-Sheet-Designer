# Models and node packs - H3MD Character Sheet Designer 0.17

Everything this node uses that is not in the package. The **Setup** page in the panel (🧰 button) checks all of
it and has a Download / Install button for each missing item. Written from `csd/deps.py`.

Every model is a **slot**: the file names below are the recommended files, not a requirement. Any file works
in its slot (another name, a newer version, int8, GGUF, a merge, your own fine-tune) - pick it in Settings or
on the Setup page.

Tested on Windows and Linux with NVIDIA graphics cards. macOS is not tested.

## Node packs

| Name | Need | Link | What it is for |
|---|---|---|---|
| llama-cpp-python (multimodal build) | required | [github.com/xiaowuapple-pixel/ComfyUI-Prompt-Enhancer#readme](https://github.com/xiaowuapple-pixel/ComfyUI-Prompt-Enhancer#readme) | The sheet's own prompt enhancer runs the qwenimage-pe GGUF models on it. Install the build that matches your CUDA, as the linked README says. |
| comfyui_controlnet_aux | required | [github.com/Fannovel16/comfyui_controlnet_aux](https://github.com/Fannovel16/comfyui_controlnet_aux) | DWPose: the head, bust and close-up cells are cut from whole-body pictures with it. |
| ComfyUI-VOSR2 | optional | [github.com/ylchen333/ComfyUI-VOSR2](https://github.com/ylchen333/ComfyUI-VOSR2) | VOSR 2.0: the detail pass and 4K. Its weights (about 7 GB) download on first use. |
| SeedVR2 (built into ComfyUI 0.28 or newer) | optional | [docs.comfy.org/tutorials/utility/seedvr2](https://docs.comfy.org/tutorials/utility/seedvr2) | 4K with SeedVR2 instead of VOSR2. No node pack: update ComfyUI. |
| ComfyUI-KJNodes | optional | [github.com/kijai/ComfyUI-KJNodes](https://github.com/kijai/ComfyUI-KJNodes) | Sage attention: faster runs when SageAttention is installed. |
| ComfyUI-MiniMaxH3Mod | optional | [github.com/Luisacaotica/ComfyUI-MiniMaxH3Mod](https://github.com/Luisacaotica/ComfyUI-MiniMaxH3Mod) | H3 RefMod export (also needs the MiniMax H3 video VAE in models/vae). |
| ComfyUI-PoseAtlas | optional | [github.com/mugicha-AI/ComfyUI-PoseAtlas](https://github.com/mugicha-AI/ComfyUI-PoseAtlas) | More poses and outfits on the Poses and Wardrobe pages. |
| ComfyUI-GGUF | optional | [github.com/city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | Only if you pick a GGUF base model in Settings (for small graphics cards). |

## Models and LoRAs

| File | Need | Folder | Size | Download | What it is for |
|---|---|---|---|---|---|
| `qwen-image-2.1-UC-BF16_bf16.safetensors` | required at 2 / 25 steps | `diffusion_models` | 14.2 GB | [dh123456789123/Qwen-Image-2.1-Uncensored-BF16-SafeTensor](https://huggingface.co/dh123456789123/Qwen-Image-2.1-Uncensored-BF16-SafeTensor/blob/main/qwen-image-2.1-UC-BF16_bf16.safetensors) | Needed only when 2 or 25 steps is picked. Recommended: Qwen Image 2.1 Uncensored BF16; the official Qwen Image 2.1 base model or any other Qwen Image 2.1 base model works too. |
| `qwen_image_2.1_turbo_bf16.safetensors` | required at 8 steps | `diffusion_models` | 14.2 GB | [Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/blob/main/diffusion_models/qwen_image_2.1_turbo_bf16.safetensors) | Needed only when 8 steps (the default speed) is picked. Recommended: Qwen Image 2.1 Turbo BF16; any other Qwen Image 2.1 turbo base model works too. |
| `qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors` | required | `text_encoders` | 11.0 GB | [craftingmod/Qwen3-VL-8B-Heretic-INT8](https://huggingface.co/craftingmod/Qwen3-VL-8B-Heretic-INT8/blob/main/qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors) | Text encoder. The official qwen3vl_8b_int8_convrot.safetensors (Comfy-Org/Qwen-Image-2.1) also works. |
| `qwen_image_2.1_vae_bf16.safetensors` | required | `vae` | 676 MB | [Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/blob/main/vae/qwen_image_2.1_vae_bf16.safetensors) | VAE. |
| `pytorch_lora_weights_v1_5.safetensors` | optional | `loras` | 67 MB | [linoyts/Qwen-Image-2.1-DMD2-2steps](https://huggingface.co/linoyts/Qwen-Image-2.1-DMD2-2steps/blob/main/pytorch_lora_weights_v1_5.safetensors) | Needed for the 2-step speed only. |
| `qwen2-1-detailer-v1-elusarcas.safetensors` | required | `loras` | - | [civitai.com/models/2956730](https://civitai.com/models/2956730) | Default LoRA (0.6) at every speed. Civitai: download it on the page and put it in models/loras. |
| `Qwen2.1_Low_Resolution_Slider_V1-3-3.safetensors` | required | `loras` | - | [civitai.com/models/2955448](https://civitai.com/models/2955448) | Default LoRA (-2) at every speed. Civitai (sign-in needed): download it on the page into models/loras. |
| `qwen-image-2.1-uncensored-lora.safetensors` | required | `loras` | 34 MB | [KasugaiSakura/Qwen-Image-2.1-Uncensored-Abenzerps-GGUF](https://huggingface.co/KasugaiSakura/Qwen-Image-2.1-Uncensored-Abenzerps-GGUF/blob/main/qwen-image-2.1-uncensored-lora.safetensors) | Default LoRA at 8 steps (1.0). |
| `bfs_body_swap_v1.0_qwen_2.1.safetensors` | required | `loras` | 210 MB | [Alissonerdx/BFS-Best-Face-Swap](https://huggingface.co/Alissonerdx/BFS-Best-Face-Swap/blob/main/bfs_body_swap_v1.0_qwen_2.1.safetensors) | Pose and side cells: the body swap slot (any version). A run with such cells stops when it is empty. |
| `Qwen2.1_Anime_consistency.safetensors` | optional | `loras` | 168 MB | [WarmBloodAban/Qwen-Image-2.1-LoRAs](https://huggingface.co/WarmBloodAban/Qwen-Image-2.1-LoRAs/blob/main/Qwen2.1_Anime_consistency.safetensors) | Pose and side cells (skipped when missing). |
| `pe_i2i_heretic-Q4_K_M.gguf` | required | `models/LLM/qwenimage-pe` | 6.8 GB | [pottokao/Qwen-Image-2.1-PE-I2I-Heretic-GGUF](https://huggingface.co/pottokao/Qwen-Image-2.1-PE-I2I-Heretic-GGUF/blob/main/pe_i2i_heretic-Q4_K_M.gguf) | Prompt enhancer model (with pictures) and its vision part. |
| `pe_i2i_heretic.mmproj-bf16.gguf` | required | `models/LLM/qwenimage-pe` |  | [pottokao/Qwen-Image-2.1-PE-I2I-Heretic-GGUF](https://huggingface.co/pottokao/Qwen-Image-2.1-PE-I2I-Heretic-GGUF/blob/main/pe_i2i_heretic.mmproj-bf16.gguf) |  |
| `config.json` | required | `models/segformer_b2_clothes` | 109 MB | [mattmdjaga/segformer_b2_clothes](https://huggingface.co/mattmdjaga/segformer_b2_clothes/blob/main/config.json) | Cuts the face picture to hair + face for pose and side cells. |
| `model.safetensors` | required | `models/segformer_b2_clothes` |  | [mattmdjaga/segformer_b2_clothes](https://huggingface.co/mattmdjaga/segformer_b2_clothes/blob/main/model.safetensors) |  |
| `seedvr2_3b_int8_convrot.safetensors` | optional | `diffusion_models` | 4.0 GB | [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/blob/main/diffusion_models/seedvr2_3b_int8_convrot.safetensors) | 4K with SeedVR2 only. |
| `seedvr2_ema_vae_fp16.safetensors` | optional | `vae` |  | [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/blob/main/vae/seedvr2_ema_vae_fp16.safetensors) |  |
| `minimax_h3_video_vae_fp16.safetensors` | optional | `vae` | 5.2 GB | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_fp16.safetensors) | H3 RefMod export only (with ComfyUI-MiniMaxH3Mod). |
| LivePortrait weights | optional | `models/liveportrait` | - | [huggingface.co/Kijai/LivePortrait_safetensors](https://huggingface.co/Kijai/LivePortrait_safetensors) | Expressions on cells. Downloaded by this node on first use. |

Folders are ComfyUI model folders (`ComfyUI/models/<folder>`, or the matching path in `extra_model_paths.yaml`). In mainland China, replace `huggingface.co` with `hf-mirror.com` (the Setup page uses the `HF_ENDPOINT` environment variable).
