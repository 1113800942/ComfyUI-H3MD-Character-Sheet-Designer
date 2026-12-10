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

在 **Windows 和 Linux + NVIDIA 显卡**上测试。苹果电脑（macOS）未测试。
本节点跑的是标准的 **Qwen Image 2.1** 链路（底模、文本编码器、VAE、官方提示词增强器）。已经在 ComfyUI 里用 Qwen Image 2.1 改图的，大部分东西都已经有了。

1. 把插件放进 `ComfyUI/custom_nodes/`：
   - 在 `ComfyUI/custom_nodes/` 里执行 `git clone https://github.com/1113800942/ComfyUI-H3MD-Character-Sheet-Designer`，或者
   - 从 Hugging Face 下载压缩包（<https://huggingface.co/yj0942/H3MD-Character-Sheet-Designer>），解压到这里。
2. 重启 ComfyUI，把 `example_workflows/H3MD_Character_Sheet_Designer_0.16.json` 拖进去。
3. 点面板顶栏的 **🧰 环境**。这一页列出本节点用到的所有东西，标出缺哪些，每个缺的项都有按钮：**下载**（模型，从 Hugging Face 下到对应文件夹）、**安装**（节点包，经 ComfyUI 管理器）、**打开页面**（Civitai，需要登录）。装完节点包后重启 ComfyUI。

### 最少装这些就能跑

- 节点包：**comfyui_controlnet_aux**。Python 包：**llama-cpp-python**（多模态版，按 CUDA 版本选哪个见 ComfyUI-Prompt-Enhancer 的说明）。0.16 起提示词增强器内置，不再需要装 ComfyUI-Prompt-Enhancer 节点包。
- 模型：所选速度的底模（2 步 / 25 步用 UC BF16，8 步用 Turbo BF16）、文本编码器、VAE、提示词增强器模型、默认 LoRA、BFS 换身 LoRA、SegFormer 服装模型。

### 想要更好效果、更多功能再加这些

- **ComfyUI-VOSR2**：细节处理和 4K。**SeedVR2** 4K：ComfyUI 0.28 及以上自带，再加它的两个模型。
- **ComfyUI-KJNodes**（Sage 加速）、**ComfyUI-MiniMaxH3Mod**（导出 RefMod）、**ComfyUI-PoseAtlas**（更多姿势和服饰）、2 步 LoRA（2 步速度）、Anime consistency LoRA。

完整清单（官方文件名、下载地址、放哪个文件夹、大小）见 **[MODELS_AND_NODES.md](MODELS_AND_NODES.md)**。国内下载：把网址里的 `huggingface.co` 换成 `hf-mirror.com`（“环境”页一键下载：启动 ComfyUI 前设置环境变量 `HF_ENDPOINT=https://hf-mirror.com`）。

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
