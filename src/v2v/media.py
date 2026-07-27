"""本地媒体工具：分辨率探测、宽高比映射、首帧抽取。

优先使用系统 PATH 中的 ffmpeg/ffprobe；若不可用则回退到 OpenCV。
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import env


class MediaToolError(RuntimeError):
    """媒体处理相关错误。"""


def _which(name: str) -> str | None:
    return shutil.which(name)


def probe_video_size(video_path: Path) -> tuple[int, int]:
    """读取视频宽高；优先 ffprobe，否则 OpenCV。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    ffprobe = _which("ffprobe")
    if ffprobe:
        command = [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            str(video_path),
        ]
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            payload = json.loads(completed.stdout or "{}")
            streams = payload.get("streams") or []
            if streams:
                width = int(streams[0].get("width") or 0)
                height = int(streams[0].get("height") or 0)
                if width > 0 and height > 0:
                    return width, height
        except (subprocess.CalledProcessError, ValueError, json.JSONDecodeError):
            pass

    return _probe_size_opencv(video_path)


def _probe_size_opencv(video_path: Path) -> tuple[int, int]:
    import cv2

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise MediaToolError(f"无法打开视频: {video_path}")
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    finally:
        capture.release()
    if width <= 0 or height <= 0:
        raise MediaToolError(f"无效分辨率 {width}x{height}: {video_path}")
    return width, height


def nearest_aspect_ratio(width: int, height: int) -> str:
    """将源分辨率映射到 SeeDance 支持的最近宽高比。"""

    source = width / height
    best = env.V2V_VIDEO_ASPECT_RATIO
    best_delta = math.inf
    for label in env.V2V_ALLOWED_ASPECT_RATIOS:
        left, right = label.split(":")
        candidate = int(left) / int(right)
        delta = abs(math.log(source / candidate))
        if delta < best_delta:
            best_delta = delta
            best = label
    return best


def detect_aspect_ratio(video_path: Path) -> str:
    """探测源视频宽高比；失败时回退到 env 默认值。"""

    try:
        width, height = probe_video_size(video_path)
        return nearest_aspect_ratio(width, height)
    except (MediaToolError, FileNotFoundError, ValueError, json.JSONDecodeError):
        return env.V2V_VIDEO_ASPECT_RATIO


def probe_video_duration(video_path: Path) -> float:
    """读取视频时长（秒）；优先 ffprobe，否则 OpenCV。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    ffprobe = _which("ffprobe")
    if ffprobe:
        command = [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ]
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            payload = json.loads(completed.stdout or "{}")
            duration = float((payload.get("format") or {}).get("duration") or 0)
            if duration > 0:
                return duration
        except (subprocess.CalledProcessError, ValueError, json.JSONDecodeError, TypeError):
            pass

    import cv2

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise MediaToolError(f"无法打开视频: {video_path}")
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
        frames = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        capture.release()
    if fps <= 0 or frames <= 0:
        raise MediaToolError(f"无法探测时长: {video_path}")
    return frames / fps


def trim_video(video_path: Path, output_path: Path, *, max_seconds: float) -> Path:
    """将视频裁到不超过 max_seconds，优先 ffmpeg 流拷贝，否则 OpenCV 重编码。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")
    if max_seconds <= 0:
        raise ValueError("max_seconds 必须为正数")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _which("ffmpeg")
    if ffmpeg:
        command = [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-t",
            f"{max_seconds:.3f}",
            "-c",
            "copy",
            str(output_path),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if output_path.is_file() and output_path.stat().st_size > 0:
                return output_path
        except subprocess.CalledProcessError:
            pass

    return _trim_video_opencv(video_path, output_path, max_seconds=max_seconds)


def _trim_video_opencv(video_path: Path, output_path: Path, *, max_seconds: float) -> Path:
    import cv2

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise MediaToolError(f"无法打开视频: {video_path}")
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps <= 0 or width <= 0 or height <= 0:
            raise MediaToolError(f"无法读取视频参数: {video_path}")

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(output_path), fourcc, fps, (width, height))
        if not writer.isOpened():
            raise MediaToolError(f"无法创建裁剪输出: {output_path}")

        max_frames = int(max_seconds * fps)
        written = 0
        try:
            while written < max_frames:
                ok, frame = capture.read()
                if not ok or frame is None:
                    break
                writer.write(frame)
                written += 1
        finally:
            writer.release()
    finally:
        capture.release()

    if written <= 0 or not output_path.is_file() or output_path.stat().st_size <= 0:
        raise MediaToolError(f"裁剪视频失败: {output_path}")
    return output_path


def materialize_original_video(
    source_path: Path,
    sample_dir: Path,
) -> tuple[Path, float, bool]:
    """将源视频写入样本目录的 original.{ext}。

    若时长超过 Kling O1 上限则先裁剪再写入；落盘的 original 即为最终保留的源视频。
    返回 (original_path, duration_seconds, was_trimmed)。
    """

    if not source_path.is_file():
        raise FileNotFoundError(f"视频不存在: {source_path}")

    suffix = source_path.suffix.lower()
    if suffix not in {".mp4", ".mov"}:
        suffix = ".mp4"
    original_path = sample_dir / f"{env.V2V_ORIGINAL_STEM}{suffix}"
    sample_dir.mkdir(parents=True, exist_ok=True)

    duration = probe_video_duration(source_path)
    min_s = env.V2V_KLING_MIN_DURATION_SECONDS
    max_s = env.V2V_KLING_MAX_DURATION_SECONDS

    if duration + 1e-6 < min_s:
        raise MediaToolError(
            f"源视频时长 {duration:.2f}s 短于要求下限 {min_s:.0f}s（采购 ≥5s）: {source_path}"
        )

    if duration <= max_s + 1e-3:
        if source_path.resolve() != original_path.resolve():
            shutil.copy2(source_path, original_path)
        return original_path, duration, False

    target = max(min_s, max_s - 0.05)
    trim_video(source_path, original_path, max_seconds=target)
    trimmed_duration = probe_video_duration(original_path)
    return original_path, trimmed_duration, True


def filter_videos_by_min_duration(
    videos: list[Path],
    *,
    min_seconds: float | None = None,
    show_progress: bool = False,
) -> tuple[list[Path], list[tuple[Path, float, str]]]:
    """按最短时长筛选；不达标者不进入工作流。

    返回 (合格列表, 跳过列表[(path, duration, reason)])。
    """

    threshold = (
        env.V2V_KLING_MIN_DURATION_SECONDS if min_seconds is None else min_seconds
    )
    eligible: list[Path] = []
    skipped: list[tuple[Path, float, str]] = []
    iterator = videos
    if show_progress and videos:
        from tqdm import tqdm

        iterator = tqdm(
            videos,
            desc="时长筛选",
            unit="个",
            dynamic_ncols=True,
            leave=False,
        )
    for path in iterator:
        try:
            duration = probe_video_duration(path)
        except Exception as exc:  # noqa: BLE001 - 探测失败视为不合格并跳过
            skipped.append((path, -1.0, f"无法探测时长: {exc}"))
            continue
        if duration + 1e-6 < threshold:
            skipped.append(
                (
                    path,
                    duration,
                    f"时长 {duration:.2f}s < {threshold:.0f}s（采购要求 ≥5s）",
                )
            )
            continue
        eligible.append(path)
    return eligible, skipped


# 兼容旧名
def prepare_upload_video(
    source_path: Path,
    *,
    sample_dir: Path,
) -> tuple[Path, float, bool]:
    """兼容旧接口：等价于 materialize_original_video。"""

    return materialize_original_video(source_path, sample_dir)


prepare_kling_source_video = prepare_upload_video


def extract_first_frame(video_path: Path, output_path: Path) -> Path:
    """抽取源视频首帧为 JPEG；优先 ffmpeg，否则 OpenCV。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _which("ffmpeg")
    if ffmpeg:
        command = [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output_path),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if output_path.is_file() and output_path.stat().st_size > 0:
                return output_path
        except subprocess.CalledProcessError:
            pass

    return _extract_first_frame_opencv(video_path, output_path)


def _extract_first_frame_opencv(video_path: Path, output_path: Path) -> Path:
    import cv2

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise MediaToolError(f"无法打开视频: {video_path}")
    try:
        ok, frame = capture.read()
    finally:
        capture.release()
    if not ok or frame is None:
        raise MediaToolError(f"无法读取首帧: {video_path}")
    if not cv2.imwrite(str(output_path), frame):
        raise MediaToolError(f"写入首帧失败: {output_path}")
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise MediaToolError(f"首帧文件未生成: {output_path}")
    return output_path
