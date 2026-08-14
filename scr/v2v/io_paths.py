"""输入输出路径：扫视频、批次编号、样本目录。"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import env


_BATCH_DIR_RE = re.compile(r"^(.+)_(\d+)$")


def dataset_name_from_input(input_dir: Path) -> str:
    """取输入目录最后一级作为数据集名称。"""

    name = input_dir.resolve().name.strip()
    if not name:
        raise ValueError(f"无法从输入目录解析数据集名: {input_dir}")
    return name


def list_source_videos(input_dir: Path) -> list[Path]:
    """列出输入目录下（非递归）的全部源视频，按文件名排序。"""

    if not input_dir.is_dir():
        raise FileNotFoundError(f"输入目录不存在: {input_dir}")

    videos = [
        path
        for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in env.V2V_VIDEO_EXTENSIONS
    ]
    return sorted(videos, key=lambda p: p.name.casefold())


def today_output_dir(day: date | None = None) -> Path:
    """返回当日输出根目录 output/YYYY-MM-DD。"""

    target_day = day or date.today()
    return env.OUTPUT_ROOT / target_day.isoformat()


def next_batch_index(day_dir: Path, dataset_name: str) -> int:
    """扫描当日已有 {dataset_name}_N 目录，返回下一个编号（从 1 起）。"""

    if not day_dir.is_dir():
        return 1

    max_index = 0
    for child in day_dir.iterdir():
        if not child.is_dir():
            continue
        match = _BATCH_DIR_RE.match(child.name)
        if match is None:
            continue
        if match.group(1) != dataset_name:
            continue
        max_index = max(max_index, int(match.group(2)))
    return max_index + 1


def allocate_batch_dir(
    input_dir: Path,
    *,
    day: date | None = None,
) -> tuple[Path, str, int]:
    """分配并创建当日批次目录，返回 (batch_dir, dataset_name, index)。"""

    dataset_name = dataset_name_from_input(input_dir)
    day_dir = today_output_dir(day)
    day_dir.mkdir(parents=True, exist_ok=True)
    index = next_batch_index(day_dir, dataset_name)
    batch_dir = day_dir / f"{dataset_name}_{index}"
    batch_dir.mkdir(parents=False, exist_ok=False)
    return batch_dir, dataset_name, index


def sample_dir_for_video(
    batch_dir: Path,
    video_path: Path,
    *,
    exist_ok: bool = False,
) -> Path:
    """在批次目录下为单个源视频创建以其 stem 命名的样本子目录。"""

    stem = video_path.stem.strip() or "unnamed"
    sample_dir = batch_dir / stem
    sample_dir.mkdir(parents=False, exist_ok=exist_ok)
    return sample_dir


def parse_batch_dir_name(batch_dir: Path) -> tuple[str, int]:
    """从批次目录名解析 (dataset_name, batch_index)。"""

    match = _BATCH_DIR_RE.match(batch_dir.name)
    if match is None:
        raise ValueError(
            f"无法解析批次目录名（期望 {{数据集}}_{{编号}}）: {batch_dir.name}"
        )
    return match.group(1), int(match.group(2))
