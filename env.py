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


# ---------------------------------------------------------------------------
# 多数据集视频技术筛选
# ---------------------------------------------------------------------------

# 视频筛选默认输出根目录；实际目录为 data/<输入目录最后一级名称>。
VIDEO_FILTER_OUTPUT_ROOT = PROJECT_ROOT / "data"

# 递归识别为候选视频的扩展名；非 MP4 会按当前采购标准记录为格式不合格。
VIDEO_FILTER_EXTENSIONS = (".mp4", ".mov", ".webm", ".mkv", ".avi")

# 筛选状态、运行摘要和临时文件目录，位于输出目录内以便整包迁移。
VIDEO_FILTER_STATE_DIRNAME = ".state"

# 当前阶段要求的输出视频宽度（像素），后续可通过环境变量扩展。
VIDEO_FILTER_TARGET_WIDTH = int(os.getenv("VIDEO_FILTER_TARGET_WIDTH", "1920"))

# 当前阶段要求的输出视频高度（像素），后续可通过环境变量扩展。
VIDEO_FILTER_TARGET_HEIGHT = int(os.getenv("VIDEO_FILTER_TARGET_HEIGHT", "1080"))

# 源视频允许的最短时长（秒，含边界）。
VIDEO_FILTER_MIN_DURATION_SECONDS = float(
    os.getenv("VIDEO_FILTER_MIN_DURATION_SECONDS", "5")
)

# 源视频允许的最长时长（秒，含边界）。
VIDEO_FILTER_MAX_DURATION_SECONDS = float(
    os.getenv("VIDEO_FILTER_MAX_DURATION_SECONDS", "15")
)

# 优先筛选时长区间下限（秒，含边界）。
VIDEO_FILTER_PREFERRED_MIN_DURATION_SECONDS = float(
    os.getenv("VIDEO_FILTER_PREFERRED_MIN_DURATION_SECONDS", "8")
)

# 优先筛选时长区间上限（秒，含边界）。
VIDEO_FILTER_PREFERRED_MAX_DURATION_SECONDS = float(
    os.getenv("VIDEO_FILTER_PREFERRED_MAX_DURATION_SECONDS", "12")
)

# 源视频最低帧率；当前明确拒绝 23.976 FPS。
VIDEO_FILTER_MIN_FPS = float(os.getenv("VIDEO_FILTER_MIN_FPS", "24"))

# 居中裁剪允许丢弃的最大画面面积比例；0.05 表示 5%。
VIDEO_FILTER_MAX_CROP_FRACTION = float(
    os.getenv("VIDEO_FILTER_MAX_CROP_FRACTION", "0.05")
)

# 技术探测与完整解码的默认并发数。
VIDEO_FILTER_WORKERS = int(os.getenv("VIDEO_FILTER_WORKERS", "4"))

# FFmpeg 转换高分辨率素材时使用的 H.264 CRF；数值越小质量越高、文件越大。
VIDEO_FILTER_FFMPEG_CRF = int(os.getenv("VIDEO_FILTER_FFMPEG_CRF", "18"))

# FFmpeg H.264 编码速度与压缩率预设。
VIDEO_FILTER_FFMPEG_PRESET = os.getenv("VIDEO_FILTER_FFMPEG_PRESET", "medium")

# 连续黑画面达到该时长（秒）时判定为明显黑帧缺陷。
VIDEO_FILTER_BLACK_DURATION_SECONDS = float(
    os.getenv("VIDEO_FILTER_BLACK_DURATION_SECONDS", "0.25")
)

# 感知近重复比较允许的最大时长差（秒）；近重复只标记，不自动淘汰。
VIDEO_FILTER_NEAR_DUP_DURATION_TOLERANCE = float(
    os.getenv("VIDEO_FILTER_NEAR_DUP_DURATION_TOLERANCE", "0.5")
)

# 三张关键帧 dHash 的平均汉明距离阈值；越小表示判定越严格。
VIDEO_FILTER_NEAR_DUP_HAMMING_THRESHOLD = float(
    os.getenv("VIDEO_FILTER_NEAR_DUP_HAMMING_THRESHOLD", "8")
)


# ---------------------------------------------------------------------------
# 视频数据分片下载
# ---------------------------------------------------------------------------

# 各下载来源的统一根目录；入口从任意工作目录启动时仍定位到项目根目录。
VIDEO_DOWNLOAD_ROOT = PROJECT_ROOT / "download_data"

# 下载入口未传 --source 时使用的数据源名称；名称必须已在下载器注册表中注册。
VIDEO_DOWNLOAD_DEFAULT_SOURCE = os.getenv("VIDEO_DOWNLOAD_DEFAULT_SOURCE", "acav100m")

# 同时下载的分片数量；单个 ACAV100M 分片约 2 GB，默认 1 避免抢占磁盘和带宽。
VIDEO_DOWNLOAD_WORKERS = int(os.getenv("VIDEO_DOWNLOAD_WORKERS", "1"))

# 获取远端归档清单时允许等待的最长秒数。
VIDEO_DOWNLOAD_MANIFEST_TIMEOUT_SECONDS = int(
    os.getenv("VIDEO_DOWNLOAD_MANIFEST_TIMEOUT_SECONDS", "60")
)

# ACAV100M 在 Hugging Face 上的数据集仓库标识。
ACAV100M_REPO_ID = os.getenv("ACAV100M_REPO_ID", "mignonjia/acav100m")

# ACAV100M 下载所使用的分支、标签或提交；默认跟随 main 的当前远端清单。
ACAV100M_REVISION = os.getenv("ACAV100M_REVISION", "main")

# ACAV100M 分片完整路径匹配规则；第一个捕获组用作数字排序键。
ACAV100M_SHARD_PATTERN = os.getenv(
    "ACAV100M_SHARD_PATTERN",
    r"^shard_(\d{4})\.tar\.gz$",
)

# ACAV100M 原始压缩分片的落盘目录；下载器不会自动解压或删除压缩包。
ACAV100M_DOWNLOAD_DIR = VIDEO_DOWNLOAD_ROOT / "acav100m"

# uCO3D 官方完整数据在 Hugging Face 上的仓库标识。
UCO3D_REPO_ID = os.getenv("UCO3D_REPO_ID", "facebook/uco3d")

# uCO3D 下载所使用的 Hugging Face 分支、标签或提交。
UCO3D_REVISION = os.getenv("UCO3D_REVISION", "main")

# uCO3D 官方归档清单；用于动态取得 RGB 分片名称、大小及类别归属。
UCO3D_ARCHIVE_MANIFEST_URL = os.getenv(
    "UCO3D_ARCHIVE_MANIFEST_URL",
    "https://raw.githubusercontent.com/facebookresearch/uco3d/main/"
    "dataset_download/category_to_archives.json",
)

# uCO3D RGB 视频 ZIP 分片匹配规则；第一个捕获组用作数字排序键。
UCO3D_RGB_SHARD_PATTERN = os.getenv(
    "UCO3D_RGB_SHARD_PATTERN",
    r"^part_rgb_videos_(\d{4})\.zip$",
)

# uCO3D 原始 RGB ZIP 分片目录；下载器只保存压缩包，不自动解压。
UCO3D_DOWNLOAD_DIR = VIDEO_DOWNLOAD_ROOT / "uco3d"

# SA-V 训练集 TAR 分片的默认落盘目录，与解压后的 sav_train 同处一层。
SAV_DOWNLOAD_DIR = VIDEO_DOWNLOAD_ROOT / "SA-V"

# SA-V 训练集最小分片编号（含边界）。
SAV_DOWNLOAD_MIN_SHARD = int(os.getenv("SAV_DOWNLOAD_MIN_SHARD", "0"))

# SA-V 训练集最大分片编号（含边界）。
SAV_DOWNLOAD_MAX_SHARD = int(os.getenv("SAV_DOWNLOAD_MAX_SHARD", "55"))

# SA-V TAR 文件名匹配规则；第一个捕获组作为分片编号。
SAV_DOWNLOAD_SHARD_PATTERN = os.getenv(
    "SAV_DOWNLOAD_SHARD_PATTERN",
    r"^sav_(\d{3})\.tar$",
)

# SA-V CDN 建立 HTTP 连接时允许等待的最长秒数。
SAV_DOWNLOAD_CONNECT_TIMEOUT_SECONDS = float(
    os.getenv("SAV_DOWNLOAD_CONNECT_TIMEOUT_SECONDS", "20")
)

# SA-V CDN 单次读取数据时允许等待的最长秒数。
SAV_DOWNLOAD_READ_TIMEOUT_SECONDS = float(
    os.getenv("SAV_DOWNLOAD_READ_TIMEOUT_SECONDS", "120")
)

# SA-V 单个分片失败后的额外重试次数；3 表示首次请求外最多再试 3 次。
SAV_DOWNLOAD_RETRIES = int(os.getenv("SAV_DOWNLOAD_RETRIES", "3"))

# SA-V 下载重试的基础退避秒数，后续重试按指数倍增。
SAV_DOWNLOAD_BACKOFF_SECONDS = float(
    os.getenv("SAV_DOWNLOAD_BACKOFF_SECONDS", "2")
)

# SA-V 流式下载每次写入磁盘的字节数，避免大 TAR 占用内存。
SAV_DOWNLOAD_CHUNK_SIZE = int(
    os.getenv("SAV_DOWNLOAD_CHUNK_SIZE", str(8 * 1024 * 1024))
)

# OpenVidHD 在 Hugging Face 上的数据集仓库标识。
OPENVIDHD_REPO_ID = os.getenv("OPENVIDHD_REPO_ID", "nkp37/OpenVid-1M")

# OpenVidHD 下载所使用的分支、标签或提交。
OPENVIDHD_REVISION = os.getenv("OPENVIDHD_REVISION", "main")

# OpenVidHD 远端文件所在的仓库子目录。
OPENVIDHD_REPO_PATH = os.getenv("OPENVIDHD_REPO_PATH", "OpenVidHD")

# OpenVidHD 未拆分 ZIP 的完整路径规则；第一个捕获组是逻辑分片编号。
OPENVIDHD_DIRECT_SHARD_PATTERN = os.getenv(
    "OPENVIDHD_DIRECT_SHARD_PATTERN",
    r"^OpenVidHD/OpenVidHD_part_(\d+)\.zip$",
)

# OpenVidHD 大 ZIP 的物理分段规则；捕获组依次为逻辑编号和分段后缀。
OPENVIDHD_SPLIT_SHARD_PATTERN = os.getenv(
    "OPENVIDHD_SPLIT_SHARD_PATTERN",
    r"^OpenVidHD/OpenVidHD_part_(\d+)_part_([a-z]+)$",
)

# OpenVidHD 分片到视频文件名的官方映射文件路径；该文件不计入 --count。
OPENVIDHD_MANIFEST_PATH = os.getenv(
    "OPENVIDHD_MANIFEST_PATH",
    "OpenVidHD/OpenVidHD.json",
)

# OpenVidHD 完整逻辑 ZIP 的落盘目录；下载器不会自动解压。
OPENVIDHD_DOWNLOAD_DIR = VIDEO_DOWNLOAD_ROOT / "openvidhd"

# OpenVidHD 物理分段和拼接中间文件的隐藏目录名；成功后删除实际分段文件。
OPENVIDHD_TEMP_DIRNAME = os.getenv("OPENVIDHD_TEMP_DIRNAME", ".openvidhd_parts")

# 合并 OpenVidHD 分段时每次读写的字节数，避免把约 50 GB 归档读入内存。
OPENVIDHD_MERGE_BUFFER_BYTES = int(
    os.getenv("OPENVIDHD_MERGE_BUFFER_BYTES", str(16 * 1024 * 1024))
)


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

# 单次 VL 调用生成的候选指令条数；落盘前再随机选 1 条。默认 4。
V2V_VL_INSTRUCTION_CANDIDATES = int(os.getenv("V2V_VL_INSTRUCTION_CANDIDATES", "4"))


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
