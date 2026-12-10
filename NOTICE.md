# NOTICE / 第三方说明

H3MD Character Sheet Designer — Copyright (C) 2026 YJ — AGPL-3.0-or-later.

## Models / 模型
Qwen Image 2.1 and every other model this package calls (text encoder, VAE, LoRAs, prompt-enhancer GGUF models, VOSR2,
SeedVR2, DWPose, LivePortrait) are **not included**. Each has its own license; read it before you download or use it.
本插件**不包含**任何模型（Qwen Image 2.1、文本编码器、VAE、LoRA、提示词增强器 GGUF、VOSR2、SeedVR2、DWPose、LivePortrait）。
每个模型有自己的许可证，下载或使用前请先阅读。

## Prompt enhancer / 提示词增强器
`csd/pe.py` and `csd/pe_prompts/` take the official Qwen Image 2.1 system prompts, the edit task settings and the
answer parsing from ComfyUI-Prompt-Enhancer by xiaowuapple-pixel (https://github.com/xiaowuapple-pixel/ComfyUI-Prompt-Enhancer),
MIT License - full text in [csd/pe_prompts/LICENSE_ComfyUI-Prompt-Enhancer.txt](csd/pe_prompts/LICENSE_ComfyUI-Prompt-Enhancer.txt).
`csd/pe.py` 和 `csd/pe_prompts/` 的官方系统提示词、编辑任务参数和答案解析取自 ComfyUI-Prompt-Enhancer（xiaowuapple-pixel，MIT 许可），许可全文见上面的链接。

## Bundled code / 内含代码
The face engine under `csd/expr/` (LivePortrait network code, MIT; YuNet face detector, MIT) — details and licenses in
[csd/expr/THIRD_PARTY_NOTICES.md](csd/expr/THIRD_PARTY_NOTICES.md).
`csd/expr/` 下的改脸引擎（LivePortrait 网络代码，MIT；YuNet 人脸检测，MIT），详情和许可证见上面的文件。

## Bundled pictures / 内含图片
`libraries/pose/`, `libraries/costume/`: our own generated reference pictures.
`libraries/angle/`: angle mannequins rendered with Blender from the MakeHuman / MPFB base mesh (CC0).
`libraries/pose/`、`libraries/costume/`：我们自己生成的参考图。`libraries/angle/`：用 Blender 以 MakeHuman / MPFB 基础人体（CC0）渲染的角度人偶。

## ComfyUI-PoseAtlas
Not included and not required. When it is installed, its pictures are read from its own folder; they belong to their
authors (see that package).
不包含、也不是必需的。本机装了它时，图片从它自己的文件夹读取，版权归原作者（见该插件）。

## Ideas / 思路
The panel layout and the close-up framings follow the idea of 5tar5ystem MMH3 Character Sheet Builder (GPL-3.0); no code
is copied. 面板布局和特写取景参考了 5tar5ystem MMH3 Character Sheet Builder（GPL-3.0）的思路，没有复制代码。
