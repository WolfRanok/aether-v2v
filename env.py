"""Video2Video 项目全局配置。

API Key 不得写入本文件。请通过环境变量、项目根目录密钥文件，或
EXTERNAL_CONFIG_PATH 指向的外部 Markdown 配置提供凭据。
"""

from __future__ import annotations

import os
from pathlib import Path


# ---------------------------------------------------------------------------
# 路径与凭据
# ---------------------------------------------------------------------------

# 项目根目录由 env.py 位置自动确定，从任意工作目录启动时输出路径不变。
PROJECT_ROOT = Path(__file__).resolve().parent

# 运行产物默认写入该目录；按 output/日期/数据集_编号/视频名/ 组织。
OUTPUT_ROOT = PROJECT_ROOT / "output"

# 默认源视频目录；最后一级目录名作为数据集名称。
INPUT_ROOT = PROJECT_ROOT / "data" / "dataset_test"

# 识别为源视频的文件扩展名（小写，含点）。
V2V_VIDEO_EXTENSIONS = (".mp4", ".mov", ".webm", ".mkv", ".avi")

# 批次摘要/断点状态文件名（写在批次输出目录根下）。
V2V_BATCH_SUMMARY_FILENAME = "batch_summary.json"

# 样本目录内指令 JSON 文件名。
V2V_INSTRUCTION_FILENAME = "instruction.json"

# 样本目录内结果视频文件名。
V2V_RESULT_FILENAME = "result.mp4"

# 样本目录内源视频副本的文件名（不含扩展名）；扩展名沿用源文件（必要时规范为 .mp4）。
# 目录名已是视频 stem，故副本统一叫 original。
# 若源时长超出模型上限，落盘的 original 即为裁剪后的版本（不再保留未裁剪完整版）。
V2V_ORIGINAL_STEM = "original"

# 源视频最短时长（秒）。采购要求 ≥5s；短于此的视频不进入工作流。
# 同时满足 Kling O1 video_list.base 下限（文档为约 3s，本项目按采购收紧为 5s）。
V2V_KLING_MIN_DURATION_SECONDS = float(os.getenv("V2V_KLING_MIN_DURATION_SECONDS", "5"))

# Kling O1 video_list.base 源视频最长时长（秒）；超长则裁剪后写入 original。
V2V_KLING_MAX_DURATION_SECONDS = float(os.getenv("V2V_KLING_MAX_DURATION_SECONDS", "10"))


# Qwen 与 ToAPIs 使用独立密钥文件；环境变量优先，文件均被 .gitignore 排除。
API_KEY_FILE = PROJECT_ROOT / "APIKEY.txt"
TOAPIS_API_KEY_FILE = PROJECT_ROOT / "TOAPIS_APIKEY.txt"

# 外部 Markdown 配置路径，默认指向工作区共享的「配置.md」。
EXTERNAL_CONFIG_PATH = Path(
    os.getenv(
        "V2V_EXTERNAL_CONFIG",
        str(PROJECT_ROOT.parent.parent / "配置.md"),
    )
)


# ---------------------------------------------------------------------------
# Qwen 视觉语言模型（理解视频、生成编辑指令）
# 切换模型：直接改 V2V_VL_MODEL，或设置同名环境变量。
# ---------------------------------------------------------------------------

# DashScope OpenAI 兼容接口 Base URL。
QWEN_BASE_URL = os.getenv(
    "QWEN_BASE_URL",
    "https://dashscope.aliyuncs.com/compatible-mode/v1",
)

# 用于视频理解与指令生成的 VL 模型名称（可手动切换）。
V2V_VL_MODEL = os.getenv("V2V_VL_MODEL", "qwen3.7-plus")

# 传给 VL 的视频预览最长边像素上限，降低 token 与带宽开销。
V2V_VL_VIDEO_MAX_EDGE = int(os.getenv("V2V_VL_VIDEO_MAX_EDGE", "768"))

# 单次 VL 请求超时秒数。
V2V_VL_TIMEOUT_SECONDS = int(os.getenv("V2V_VL_TIMEOUT_SECONDS", "180"))

# VL 阶段最大并发（同时进行的 Qwen 视觉请求数）。
# 批次 workers 会与本值取较小者，避免冲爆 VL。
V2V_VL_CONCURRENCY = int(os.getenv("V2V_VL_CONCURRENCY", "20"))

# 指令生成采样温度；越高越多样，默认 0.7 减轻同质化。
V2V_VL_TEMPERATURE = float(os.getenv("V2V_VL_TEMPERATURE", "0.7"))

# nucleus sampling；与温度配合控制多样性。
V2V_VL_TOP_P = float(os.getenv("V2V_VL_TOP_P", "0.95"))

# 单次 VL 调用生成的候选指令条数；落盘前再随机选 1 条。
V2V_VL_INSTRUCTION_CANDIDATES = int(os.getenv("V2V_VL_INSTRUCTION_CANDIDATES", "3"))


# ---------------------------------------------------------------------------
# ToAPIs 视频生成（执行编辑后的目标视频）
# 切换模型：直接改 V2V_VIDEO_MODEL，或设置同名环境变量。
# ---------------------------------------------------------------------------

# ToAPIs 服务根地址。
TOAPIS_BASE_URL = os.getenv("TOAPIS_BASE_URL", "https://toapis.com")

# 视频生成 REST 端点（相对 base 的路径在客户端内拼接）。
TOAPIS_VIDEO_GENERATIONS_PATH = "/v1/videos/generations"

# 图片上传端点；图生视频时需先把首帧/参考图上传换取 URL。
TOAPIS_IMAGE_UPLOAD_PATH = "/v1/uploads/images"

# 视频上传端点；真·视频编辑前须先上传整段源视频换取 URL。
TOAPIS_VIDEO_UPLOAD_PATH = "/v1/uploads/videos"

# 视频生成/编辑模型（可手动切换）。主路径：Kling Video O1 真·视频编辑。
# video_list.refer_type=base；源视频需 ≥5s 且 ≤10s（不足 5s 不进工作流，超长裁剪写入 original）。
V2V_VIDEO_MODEL = os.getenv("V2V_VIDEO_MODEL", "kling-video-o1")

# Kling 生成模式：std=720P，pro=1080P。交付默认 pro。
V2V_KLING_MODE = os.getenv("V2V_KLING_MODE", "pro")

# 参考视频角色：base=待编辑源视频（主路径固定）。
V2V_KLING_REFER_TYPE = os.getenv("V2V_KLING_REFER_TYPE", "base")

# 是否保留源视频原声：yes / no。
V2V_KLING_KEEP_ORIGINAL_SOUND = os.getenv("V2V_KLING_KEEP_ORIGINAL_SOUND", "no")

# 默认生成时长（秒）；仅文生探针等无 video_list 场景使用。
V2V_VIDEO_DURATION = int(os.getenv("V2V_VIDEO_DURATION", "5"))

# 默认宽高比；探测失败时回退。
# 可选：16:9 / 9:16 / 1:1。
V2V_VIDEO_ASPECT_RATIO = os.getenv("V2V_VIDEO_ASPECT_RATIO", "16:9")

# Kling 宽高比候选。
V2V_ALLOWED_ASPECT_RATIOS = (
    "16:9",
    "9:16",
    "1:1",
)

# 文档/摘要用分辨率标签；Kling 实际由 V2V_KLING_MODE 决定（pro→1080p）。
V2V_VIDEO_RESOLUTION = os.getenv("V2V_VIDEO_RESOLUTION", "1080p")

# 提交视频任务后首次轮询前的等待秒数。
V2V_VIDEO_POLL_INITIAL_SECONDS = int(os.getenv("V2V_VIDEO_POLL_INITIAL_SECONDS", "5"))

# 视频任务轮询间隔秒数。
V2V_VIDEO_POLL_INTERVAL_SECONDS = int(os.getenv("V2V_VIDEO_POLL_INTERVAL_SECONDS", "10"))

# 视频任务最长等待秒数；Kling 编辑通常数分钟，留足余量。
V2V_VIDEO_POLL_TIMEOUT_SECONDS = int(os.getenv("V2V_VIDEO_POLL_TIMEOUT_SECONDS", "900"))

# 批量样本并发数（每条样本从 original→VL→Kling→下载占一个 worker）。
# 实际 workers = min(本值, V2V_VL_CONCURRENCY)；可用 --workers 覆盖。
# ToAPIs default 档提交约 5 RPS / 300 RPM，查询约 50 RPS；默认 5 偏保守。
V2V_VIDEO_CONCURRENCY = int(os.getenv("V2V_VIDEO_CONCURRENCY", "5"))

# HTTP 请求通用超时秒数（上传、查询等非 VL 调用）。
V2V_API_TIMEOUT_SECONDS = int(os.getenv("V2V_API_TIMEOUT_SECONDS", "120"))

# 下载结果视频时的超时秒数。
V2V_DOWNLOAD_TIMEOUT_SECONDS = int(os.getenv("V2V_DOWNLOAD_TIMEOUT_SECONDS", "300"))


# ---------------------------------------------------------------------------
# 连通性自检
# ---------------------------------------------------------------------------

# 自检时用于 ToAPIs 文生视频的探针 prompt，应简短且合规。
V2V_PROBE_VIDEO_PROMPT = os.getenv(
    "V2V_PROBE_VIDEO_PROMPT",
    "平静的海面，轻微波浪，电影感镜头，无人物",
)

# 自检探针视频时长（秒）；Kling 文生最短 3 秒。
V2V_PROBE_VIDEO_DURATION = int(os.getenv("V2V_PROBE_VIDEO_DURATION", "3"))

# 自检探针分辨率标签（Kling 探针使用 mode=std，与此字段无关，仅作摘要）。
V2V_PROBE_VIDEO_RESOLUTION = os.getenv("V2V_PROBE_VIDEO_RESOLUTION", "720p")
