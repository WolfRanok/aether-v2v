# Aether V2V

**Production-grade Video-to-Video pipeline for local-entity editing.**

用多模态理解生成可验收编辑指令，再以真·视频编辑模型在**完整时间轴**上执行局部实体增改——面向高质量、可交付的 V2V 数据生产。

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img alt="Qwen VL" src="https://img.shields.io/badge/Qwen-VL_Instruction-6B5B95?style=for-the-badge" />
  <img alt="Kling O1" src="https://img.shields.io/badge/Kling-Video_O1_1080P-111111?style=for-the-badge" />
  <img alt="True V2V" src="https://img.shields.io/badge/Mode-True_V2V-C0392B?style=for-the-badge" />
</p>

---

## Why Aether V2V

| 能力 | 说明 |
|------|------|
| **真·视频编辑** | 上传整段源视频（`video_list.base`），而非首帧图生视频 |
| **智能指令合成** | Qwen VL 抽卡类目 + 多样候选，输出双语可验收指令 |
| **画风约束** | 提示词强制贴合原片光影 / 色调 / 透视，抑制突兀硬贴 |
| **可交付工程化** | 批次输出、断点续跑、并发 workers、时长门控（≥5s） |

```text
Source Video ──► VL Instruction Synth ──► Kling O1 True V2V ──► Edited Pair
                 (zh / en JSON)            (pro · 1080P)
```

---

## Showcase

以下样例均为本流水线产出（原片 → 编辑结果）。GitHub README **不支持内嵌 `<video>` 播放**，因此此处展示首帧预览图；完整 MP4 可通过下方链接下载本地查看。

### 01 · 增加实体 — 自然加入一名人物

> *在画面左侧自然增加一名成年女性……光影、色调与原片一致。*

| Original | Result |
|:--------:|:------:|
| ![Original](docs/showcase/01_add_person/original_preview.jpg) | ![Result](docs/showcase/01_add_person/result_preview.jpg) |

[Original.mp4](docs/showcase/01_add_person/original.mp4) · [Result.mp4](docs/showcase/01_add_person/result.mp4)

### 02 · 材质修改 — 磨砂琥珀花瓶

> *将透明玻璃花瓶改为半透明磨砂琥珀色树脂，在背光下透出温暖光晕。*

| Original | Result |
|:--------:|:------:|
| ![Original](docs/showcase/02_amber_vase/original_preview.jpg) | ![Result](docs/showcase/02_amber_vase/result_preview.jpg) |

[Original.mp4](docs/showcase/02_amber_vase/original.mp4) · [Result.mp4](docs/showcase/02_amber_vase/result.mp4)

### 03 · 材质修改 — 流光丝绸衬衫

> *将男子的白色衬衫材质修改为轻薄半透明的流光丝绸材质，随着他的行走，衬衫表面泛起柔和的珠光光泽，同时保持自然的衣物垂坠感。*

| Original | Result |
|:--------:|:------:|
| ![Original](docs/showcase/03_silk_shirt/original_preview.jpg) | ![Result](docs/showcase/03_silk_shirt/result_preview.jpg) |

[Original.mp4](docs/showcase/03_silk_shirt/original.mp4) · [Result.mp4](docs/showcase/03_silk_shirt/result.mp4)

---

## Quick Start

```bash
cd video2video_v1
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

建议安装 **FFmpeg**（可选）；未安装时时长探测与裁剪回退到 OpenCV。

### Credentials

优先级：**环境变量 > 项目根目录密钥文件 > 外部 Markdown**。

| 文件 | 用途 |
|------|------|
| `APIKEY.txt` | Qwen / DashScope API Key（单行） |
| `TOAPIS_APIKEY.txt` | ToAPIs API Key（单行） |

也可用 `DASHSCOPE_API_KEY` / `TOAPIS_API_KEY`。密钥已在 `.gitignore`；整包移植时请手动带上。

自检：

```bash
python pipeline.py check-config --skip-video-probe
```

---

## Video Technical Filter

通用视频筛选器与 V2V 生成流水线相互独立。每次必须提供数据集目录；脚本递归读取其中
的常见视频格式，并将技术合格的视频平铺写入 `data/<输入目录最后一级名称>/`。

```bash
# 筛选 acav100m，本次新增 20 个合格视频
python filter.py --input "download_data/acav100m" --count 20

# 递归处理 uco3d 中全部尚未判定的视频
python filter.py --input "download_data/uco3d"

# 从任意位置指定输入、输出和并发数
python /path/to/video2video_v1/filter.py --input /path/to/dataset --output /path/to/filtered --count 100 --workers 4
```

递归发现 MP4、MOV、WebM、MKV 和 AVI；当前交付标准仍要求 MP4，因此其他格式会写入
状态库并记录为格式不合格，不会自动转码。其余条件为 H.264、CFR、≥24 FPS、5～15 秒、完整可解码、无持续明显黑帧；
原生 1920×1080 直接复制。更高分辨率素材可居中裁剪并缩小，但禁止放大，且裁掉的
总画面面积不得超过 5%。

断点状态保存在 `data/<数据集名称>/.state/filter.sqlite3`。新增源视频后直接再次运行；
已完成视频会跳过，失败项会重试。递归目录中的同名文件平铺输出时依次使用原名、
`_2`、`_3` 等后缀，并避开真实文件名、历史输出和未知文件，不会覆盖已有内容。
运行摘要位于同一 `.state/runs/` 目录。

如需继续沿用旧 SA-V 筛选状态，请保持原输入根和输出目录不变：
`python filter.py --input "download_data/SA-V/sav_train" --output "data/SA-V"`。

> 当前入口只做技术筛选，不调用 Qwen，也不自动判断主体、水印、字幕、内容安全、年龄或授权；
> 输出视频仍须完成人工内容与权利审核。

---

## Video Dataset Downloader

视频分片下载器与筛选、V2V 生成相互独立。当前已注册 `acav100m`、`uco3d`、
`openvidhd` 和 `sav` 四个来源；下载器动态读取来源清单，已完成分片会跳过，压缩包
不会自动解压。

```bash
# 本次新增 3 个分片；已完整下载的分片会跳过且不计入数量
python download_videos.py --count 3

# 显式指定来源和并发数
python download_videos.py --source acav100m --count 10 --workers 2

# 下载全部剩余分片
python download_videos.py --source acav100m

# uCO3D：本次新增 1 个 RGB ZIP 分片（单片最高约 20 GB）
python download_videos.py --source uco3d --count 1

# OpenVidHD：本次新增 1 个完整可解压的逻辑 ZIP（单包约 50 GB）
python download_videos.py --source openvidhd --count 1

# SA-V：从本次手动提供的签名链接表新增 3 个 TAR 分片
python download_videos.py --source sav --count 3 --links "docs/html/下载链接.txt"

# 临时覆盖输出目录
python download_videos.py --source acav100m --count 1 --output D:/datasets/acav100m
```

脚本会同时显示总体分片进度和当前文件的字节进度。带远端大小元数据的来源只有在本地
大小一致时才视为完成；尺寸异常的同名文件会重新获取。中断后重新运行即可沿用来源的
断点数据。公开 Hugging Face 仓库无需密钥；私有来源可使用官方 `HF_TOKEN` 环境变量。

uCO3D 只下载官方 `facebook/uco3d` 仓库中的 `part_rgb_videos_XXXX.zip`，保存到
`download_data/uco3d/`；不会下载深度、掩码、点云、Gaussian Splat 或 metadata。
`--count N` 表示新增 N 个 RGB ZIP 分片，不表示 N 条视频。由于 567 个 RGB 分片合计
约 7.59 TB，uCO3D 强制要求显式传入 `--count`，避免误触发全量下载。

OpenVidHD 保存到 `download_data/openvidhd/`。`--count N` 表示新增 N 个完整逻辑 ZIP，
不是 N 个 Hugging Face 物理文件：远端未拆分的 ZIP 直接保存；`part_aa`、`part_ab` 等
分段会全部下载后流式合并为 `OpenVidHD_part_N.zip`，校验成功后删除物理分段。官方
`OpenVidHD.json` 映射表会自动保存且不计入数量。中断或失败时隐藏临时目录中的客户端
断点与已下载分段会保留，重新运行即可继续。该来源约 4.91 TB、当前有 98 个逻辑 ZIP，
因此必须显式传入 `--count`；默认 `--workers 1`，提高并发会同时增加带宽和临时磁盘占用。

OpenVidHD 数据集说明其约 43.3 万条素材为 1080p，但下载器不会自动验证横屏
`1920×1080`、5～15 秒、CFR、主体清晰度、水印或内容安全，解压后仍须运行技术筛选并
完成人工审核。仓库标注 CC BY 4.0，同时数据集说明偏研究/非商业用途且素材来自多个
上游数据集；采购、训练或商用前必须继续核对每项上游许可证和来源权利。

SA-V 使用 `--source sav`，并且每次都必须同时显式提供 `--count N` 与 `--links PATH`。
链接表必须是包含 `file_name`、`cdn_link` 两列的 TSV，并完整列出 `sav_000.tar`～
`sav_055.tar`；签名链接过期后直接刷新该文件并重新运行。`--count N` 表示按编号升序
新增 N 个完整 TAR，已有非空正式 TAR 会跳过且不计数。未完成内容保存在 `.part`，
断点信息保存在 `.part.meta.json`，只记录大小、ETag 和 Last-Modified，不保存签名 URL。
默认输出为 `download_data/SA-V/`，下载器不会自动解压 TAR。

新增网站时在 `scr/video_download/sources/` 实现统一的“发现分片 + 下载单分片”接口，
再加入来源注册表，无需修改入口或通用编排逻辑。

---

## Usage

```bash
# 新批次：处理全部合格视频
python pipeline.py

# 字典序前 N 条
python pipeline.py --limit 3

# 并发（默认约 5）
python pipeline.py --workers 8

# 断点续跑
python pipeline.py --resume output/2026-07-27/dataset_test_1

# 指定输入目录
python pipeline.py --input data/dataset_test --limit 10
```

运行时显示**批次进度条**（完成数 / 总数）。

### Pipeline

1. 写出 `original`（必要时裁剪到 ≤10s）
2. Qwen VL 生成 `instruction_zh` / `instruction_en`（并落盘抽卡 `operation` / `category`）
3. 上传完整视频 → Kling O1 `video_list.base` + `<<<video_1>>>`
4. 下载 `result.mp4`

### Output layout

```text
output/{日期}/{数据集}_{N}/
  batch_summary.json
  {视频stem}/
    original.mp4
    instruction.json
    result.mp4
```

### Key settings (`env.py`)

| 变量 | 默认 | 说明 |
|------|------|------|
| `V2V_VL_MODEL` | `qwen3.7-plus` | 指令生成 |
| `V2V_VIDEO_MODEL` | `kling-video-o1` | 视频编辑 |
| `V2V_KLING_MODE` | `pro` | `std`=720P，`pro`=1080P |
| `V2V_VIDEO_CONCURRENCY` | `5` | 样本并发 |
| `V2V_VL_TEMPERATURE` | `0.9` | 指令多样性 |
| `V2V_VL_INSTRUCTION_CANDIDATES` | `4` | 候选条数后随机选用 |

源视频须 **≥5 秒**；不足则跳过。Kling 上限约 **10 秒**，超长裁剪后写入 `original`。

---

## Design notes

- **禁止首帧图生视频主路径** — 编辑输入始终是整段源视频。
- 指令侧落盘 `instruction_zh` / `instruction_en` 以及抽卡 `operation` / `category`（标黄类目加权约 70%；每次 4 候选随机选用）。
- 专项测试：`python test/test_kling_add_person.py`（全视频「增加人物」）。

## Reference

- [Kling Video O1 · ToAPIs](https://docs.toapis.com/docs/cn/api-reference/videos/kling-video-o1/generation)
