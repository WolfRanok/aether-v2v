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

以下样例均为本流水线产出（原片 → 编辑结果）。GitHub 网页可直接播放；若预览失败请点击文件下载本地查看。

### 01 · 增加实体 — 自然加入一名人物

> *在画面左侧自然增加一名成年女性……光影、色调与原片一致。*

| Original | Result |
|:--------:|:------:|
| <video src="docs/showcase/01_add_person/original.mp4" controls width="100%"></video> | <video src="docs/showcase/01_add_person/result.mp4" controls width="100%"></video> |

[Original](docs/showcase/01_add_person/original.mp4) · [Result](docs/showcase/01_add_person/result.mp4)

### 02 · 材质修改 — 磨砂琥珀花瓶

> *将透明玻璃花瓶改为半透明磨砂琥珀色树脂，在背光下透出温暖光晕。*

| Original | Result |
|:--------:|:------:|
| <video src="docs/showcase/02_amber_vase/original.mp4" controls width="100%"></video> | <video src="docs/showcase/02_amber_vase/result.mp4" controls width="100%"></video> |

[Original](docs/showcase/02_amber_vase/original.mp4) · [Result](docs/showcase/02_amber_vase/result.mp4)

### 03 · 增加视觉特效 — 暖光漂浮落叶

> *在背景林木周围增加半透明暖黄发光落叶，随风缓缓飘落并与人物产生轻微互动。*

| Original | Result |
|:--------:|:------:|
| <video src="docs/showcase/03_glowing_leaves/original.mp4" controls width="100%"></video> | <video src="docs/showcase/03_glowing_leaves/result.mp4" controls width="100%"></video> |

[Original](docs/showcase/03_glowing_leaves/original.mp4) · [Result](docs/showcase/03_glowing_leaves/result.mp4)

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
2. Qwen VL 生成 `instruction_zh` / `instruction_en`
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
| `V2V_VL_INSTRUCTION_CANDIDATES` | `3` | 候选条数后随机选用 |

源视频须 **≥5 秒**；不足则跳过。Kling 上限约 **10 秒**，超长裁剪后写入 `original`。

---

## Design notes

- **禁止首帧图生视频主路径** — 编辑输入始终是整段源视频。
- 指令侧仅落盘 `instruction_zh` / `instruction_en`，便于对齐采购验收。
- 专项测试：`python test/test_kling_add_person.py`（全视频「增加人物」）。

## Reference

- [Kling Video O1 · ToAPIs](https://docs.toapis.com/docs/cn/api-reference/videos/kling-video-o1/generation)
