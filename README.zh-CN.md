# H3MD 角色设定表 · H3MD Character Sheet Designer

在 ComfyUI 里用 **Qwen Image 2.1** 做角色设定表，全部在一个面板里点选完成：选版式，放人物图（还有服装、背景、姿势），点运行。
设定表里每一格都是同一个人、同一身衣服、同一个场景。

**English: [README.md](README.md)**

Copyright (C) 2026 YJ · 许可证：AGPL-3.0-or-later（见[许可证](#许可证)）

> 本插件**不包含** Qwen Image 2.1 的模型权重，模型有它自己的许可证，见 [NOTICE.md](NOTICE.md)。

## 效果图

| 主视图 + 4 | 三视图 |
|---|---|
| ![主视图+4](docs/images/hero4.jpg) | ![三视图](docs/images/turnaround.jpg) |

| 头像 2×2（半身） | 全身 2×2（放了姿势） |
|---|---|
| ![头像2x2](docs/images/head22.jpg) | ![全身2x2](docs/images/body22_poses.jpg) |

| 单张肖像 |
|---|
| <img src="docs/images/portrait.jpg" width="420" alt="单张肖像"> |

---

## 能做什么

- **8 个版式**：单张肖像、主视图 + 4、头像 2×2、全身 2×2、三视图、表情 2×3、特写 2×2、特写 2×2（成人，要打开 18+ 开关）。
- **一张底图，其他格都从它改。** 第 1 格用您的图（人物、服装、背景）画一张全身；其他角度（45°、侧面、背面）和您选的姿势，
  都从这张底图改出来，所以衣服、大小、背景都一致。
- **先画全身再切。** 头像 2×2（半身）、表情 2×3、主视图 + 4 的胸像、单张肖像，都从全身图上按骨架（DWPose）量好再切，
  每格里的人一样高；切下来比格子小的，用 VOSR2 放大。
- **特写**（眼睛、嘴、手、脚）从一张专用底图切出来，背景是淡灰纯色；有服装图就带上那双鞋，没有就光脚。
- **自带姿势库和衣橱**（图片都在 `libraries/` 里）。把姿势拖到全身格上就行。本机装了 **ComfyUI-PoseAtlas** 的，
  姿势页和衣橱页会多一组 PoseAtlas 的全身姿势和服饰。
- **表情**：把表情拖到有脸的格子上，用改脸引擎（LivePortrait）加在出好的图上，有 17 个微调滑块。
- 结果页每格可以**单格重画**（✎ 重写提示词 / ↻ 重新抽图）；1440p 的结果可以**放大到 4K**（VOSR2 或 SeedVR2）；
  可以**导出 H3 RefMod**，给 MiniMax H3 / H3MD 导演台用。
- 每次运行都会保存各格图片、设置，以及一份报告，写明实际送给模型的内容。

## 安装

1. 把插件放进 `ComfyUI/custom_nodes/`：
   - 在 `ComfyUI/custom_nodes/` 里执行 `git clone https://github.com/1113800942/ComfyUI-H3MD-Character-Sheet-Designer`，或者
   - 从 Hugging Face 下载压缩包（<https://huggingface.co/yj0942/H3MD-Character-Sheet-Designer>），解压到这里。
   - 国内下载：把网址里的 `huggingface.co` 换成 `hf-mirror.com`。
2. 装上要用到的节点（ComfyUI 管理器里搜）：
   - **ComfyUI-Prompt-Enhancer**（Qwen Image 2.1 PE Loader (GGUF) 和 Qwen Image 2.1 Prompt Enhancer）以及它的 qwenimage-pe GGUF 模型 —— 必装。
   - **comfyui_controlnet_aux**（DWPose）—— 先画全身再切的版式要用，必装。
   - **TE-Speed-VOSR2** —— 细节处理和放大切图；4K 选 SeedVR2 时还要 **TE-Speed-SeedVR2**。
   - 可选：**ComfyUI-KJNodes**（Sage 加速）、**ComfyUI-MiniMaxH3Mod**（导出 RefMod）、**ComfyUI-PoseAtlas**（更多姿势和服饰）。
3. 重启 ComfyUI，把 `example_workflows/H3MD_Character_Sheet_Designer_0.13.json` 拖进去。

## 模型

| 文件 | 放在 | 用途 |
|---|---|---|
| `qwen-image-2.1-UC-BF16_bf16.safetensors` | `diffusion_models` | 2 步、25 步 |
| `qwen_image_2.1_turbo_bf16.safetensors` | `diffusion_models` | 8 步 |
| `Qwqen21 2 step lora v1.5 pytorch_lora_weights_v1_5.safetensors` | `loras` | 2 步 |
| `qwen3-vl-8b-heretic-1.3.0-int8convrot.safetensors`（或 `qwen3vl_8b_int8_convrot.safetensors`） | `text_encoders` | 文本编码器 |
| `qwen_image_2.1_vae_bf16.safetensors` | `vae` | VAE |
| `qwen2-1-detailer-v1-elusarcas.safetensors`（0.6） | `loras` | 默认 LoRA |
| `Qwen2.1_Low_Resolution_Slider_V1-3-3.safetensors`（−2） | `loras` | 默认 LoRA |
| `qwen-image-2.1-uncensored-lora.safetensors`（[Qwen-Image-2.1-Uncensored-GGUF](https://huggingface.co/karljsamuel/Qwen-Image-2.1-Uncensored-GGUF)） | `loras` | 8 步默认 LoRA（1.0） |
| `bfs_body_swap_v1.0_qwen_2.1.safetensors`（[BFS-Best-Face-Swap](https://huggingface.co/Alissonerdx/BFS-Best-Face-Swap)，MIT） | `loras` | 设置的 LoRA 列表里，只用在姿势格和侧面格（1.0）；缺了不让运行 |
| `Qwen2.1_Anime_consistency.safetensors`（[Qwen-Image-2.1-LoRAs](https://huggingface.co/WarmBloodAban/Qwen-Image-2.1-LoRAs)，Apache-2.0） | `loras` | 设置的 LoRA 列表里，只用在姿势格和侧面格（1.0）；缺了就跳过 |
| [segformer_b2_clothes](https://huggingface.co/mattmdjaga/segformer_b2_clothes) 的 `config.json`、`model.safetensors`（NVIDIA Source Code License） | `segformer_b2_clothes` | 姿势格和侧面格抠头发+脸；缺了不让运行 |
| `qwenimage-pe/pe_i2i_heretic-Q4_K_M.gguf`、`pe_t2i_heretic-Q4_K_M.gguf`、`pe_i2i_heretic.mmproj-bf16.gguf` | 照 ComfyUI-Prompt-Enhancer 的要求 | 提示词增强器 |

缺哪个文件，运行报告里会写出名字；LoRA 列表可以在设置页里改。

## 快速上手

1. **参考图**页：放人物图（需要的话再放服装、背景、道具）。
2. 选**版式**、**速度**（2 / 8 / 25 步）、**分辨率**（720p / 1080p / 1440p）。
3. 点**运行**。设定表出现在**结果**里，每格右下角有 ✎（重写提示词）和 ↻（重新抽图）。
4. 橙色的 **4K** 按钮把做好的 1440p 设定表放大到 4K；**保存到 output** 把这次结果长期保存。

## 已知限制

- 第一个版本（0.1.0）：每个功能都试过，还有些小瑕疵，之后慢慢改。
- 服装图上画着的东西（比如包），光靠文字不一定拦得住，最稳是把图上的包裁掉。
- 开发版做出来的头像 2×2、表情 2×3 旧结果不能单格重画，请重跑整张。

## 许可证

AGPL-3.0-or-later。第三方部分及其许可证见 [NOTICE.md](NOTICE.md)。
属于 H3MD 系列（H3MD 导演台、H3MD Expression），可以单独安装使用。
