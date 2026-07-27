"""批量编辑对流水线编排（含断点续跑与并发）。"""

from __future__ import annotations

import json
import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from tqdm import tqdm

import env
from v2v.config import load_qwen_config, load_toapis_config, public_qwen_config, public_toapis_config
from v2v.io_paths import (
    allocate_batch_dir,
    list_source_videos,
    parse_batch_dir_name,
    sample_dir_for_video,
)
from v2v.media import filter_videos_by_min_duration, materialize_original_video
from v2v.progress import log, sample_pipeline_bar
from v2v.prompts import build_video_edit_prompt
from v2v.video_generator import (
    download_file,
    submit_kling_video_edit,
    upload_video,
    wait_for_video_task,
)
from v2v.vl_client import generate_edit_instructions_detailed


@dataclass
class SampleResult:
    """单条样本处理结果。"""

    source_path: str
    sample_dir: str | None = None
    ok: bool = False
    error: str | None = None
    skipped: bool = False


@dataclass
class BatchResult:
    """整批处理结果摘要。"""

    batch_dir: str
    dataset_name: str
    batch_index: int
    input_dir: str = ""
    limit: int | None = None
    total: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    samples: list[SampleResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.total > 0 and self.failed == 0


def _resolve_batch_workers(workers: int | None = None) -> int:
    """实际批次并发数。

    - 未传 --workers：min(V2V_VIDEO_CONCURRENCY, V2V_VL_CONCURRENCY)
    - 传入 --workers：使用该值（至少 1）
    """

    if workers is None:
        return max(1, min(int(env.V2V_VIDEO_CONCURRENCY), int(env.V2V_VL_CONCURRENCY)))
    if workers <= 0:
        raise ValueError(f"--workers 必须为正整数，收到: {workers}")
    return workers


def _summary_path(batch_dir: Path) -> Path:
    return batch_dir / env.V2V_BATCH_SUMMARY_FILENAME


def _sample_has_original(sample_dir: Path) -> bool:
    return any(
        path.is_file() and path.stat().st_size > 0
        for path in sample_dir.glob(f"{env.V2V_ORIGINAL_STEM}.*")
    )


def is_sample_complete(sample_dir: Path) -> bool:
    """样本是否已成功完成（可跳过续跑）。"""

    if not sample_dir.is_dir():
        return False
    result = sample_dir / env.V2V_RESULT_FILENAME
    instruction = sample_dir / env.V2V_INSTRUCTION_FILENAME
    if not result.is_file() or result.stat().st_size <= 0:
        return False
    if not instruction.is_file() or instruction.stat().st_size <= 0:
        return False
    return _sample_has_original(sample_dir)


def _reset_incomplete_sample_dir(sample_dir: Path) -> None:
    """清空未完成样本目录，准备重跑（不触碰其他样本）。"""

    if sample_dir.is_dir():
        shutil.rmtree(sample_dir)
    sample_dir.mkdir(parents=True, exist_ok=True)


def _write_batch_summary(summary: BatchResult, planned: list[dict[str, str]]) -> Path:
    """将批次状态写入 batch_summary.json（每条样本后增量更新，供断点续跑）。"""

    path = _summary_path(Path(summary.batch_dir))
    payload = {
        "batch_dir": summary.batch_dir,
        "dataset_name": summary.dataset_name,
        "batch_index": summary.batch_index,
        "input_dir": summary.input_dir,
        "limit": summary.limit,
        "planned": planned,
        "total": summary.total,
        "succeeded": summary.succeeded,
        "failed": summary.failed,
        "skipped": summary.skipped,
        "samples": [
            {
                "source_path": item.source_path,
                "sample_dir": item.sample_dir,
                "ok": item.ok,
                "error": item.error,
                "skipped": item.skipped,
            }
            for item in summary.samples
        ],
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _load_batch_summary(batch_dir: Path) -> dict:
    path = _summary_path(batch_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"batch_summary.json 损坏，无法续跑: {path} ({exc})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"batch_summary.json 格式无效: {path}")
    return data


def _resolve_source_dir_for_resume(
    batch_dir: Path,
    state: dict,
    input_dir: Path | None,
) -> Path:
    if input_dir is not None:
        return input_dir.resolve()
    stored = state.get("input_dir")
    if isinstance(stored, str) and stored.strip():
        path = Path(stored)
        if path.is_dir():
            return path.resolve()
    for item in state.get("samples") or []:
        if not isinstance(item, dict):
            continue
        source = item.get("source_path")
        if isinstance(source, str) and source.strip():
            parent = Path(source).parent
            if parent.is_dir():
                return parent.resolve()
    raise FileNotFoundError(
        f"续跑无法确定源视频目录；请同时传入 --input。"
        f" 批次目录: {batch_dir}"
    )


def _planned_videos_from_state(
    state: dict,
    source_dir: Path,
) -> list[Path] | None:
    def _resolve_item(item: dict) -> Path | None:
        source = item.get("source_path")
        if isinstance(source, str) and source.strip():
            path = Path(source)
            if path.is_file():
                return path.resolve()
            candidate = source_dir / path.name
            if candidate.is_file():
                return candidate.resolve()
        stem = item.get("stem")
        if isinstance(stem, str) and stem.strip():
            matches = [p for p in list_source_videos(source_dir) if p.stem == stem]
            if matches:
                return matches[0]
        sample_dir = item.get("sample_dir")
        if isinstance(sample_dir, str) and sample_dir.strip():
            stem_name = Path(sample_dir).name
            matches = [p for p in list_source_videos(source_dir) if p.stem == stem_name]
            if matches:
                return matches[0]
        return None

    for key in ("planned", "samples"):
        entries = state.get(key)
        if not isinstance(entries, list) or not entries:
            continue
        videos: list[Path] = []
        seen: set[str] = set()
        for item in entries:
            if not isinstance(item, dict):
                continue
            path = _resolve_item(item)
            if path is None:
                continue
            marker = str(path)
            if marker in seen:
                continue
            seen.add(marker)
            videos.append(path)
        if videos:
            return videos
    return None


def _build_generation_prompt(instruction_zh: str, instruction_en: str) -> str:
    """拼接中英指令与画风约束；必须包含 <<<video_1>>>。"""

    return build_video_edit_prompt(instruction_zh, instruction_en)


def process_one_video(
    source_path: Path,
    sample_dir: Path,
    *,
    qwen_config,
    toapis_config,
    show_sample_bar: bool = True,
) -> None:
    """处理单个源视频：写出（必要时裁剪的）original、VL 指令、Kling 编辑、落盘结果。"""

    with sample_pipeline_bar(source_path.name, enabled=show_sample_bar) as (
        set_stage,
        set_generate_progress,
        finish,
    ):
        set_stage("original")
        original_path, duration, trimmed = materialize_original_video(source_path, sample_dir)
        if trimmed:
            log(
                f"  [{source_path.name}] 源时长超限，已裁剪并写入 original（{duration:.2f}s，"
                f"允许范围 {env.V2V_KLING_MIN_DURATION_SECONDS:.0f}–"
                f"{env.V2V_KLING_MAX_DURATION_SECONDS:.0f}s）"
            )
        else:
            log(f"  [{source_path.name}] 已写入 original（{duration:.2f}s）")

        set_stage("vl")
        generation = generate_edit_instructions_detailed(qwen_config, original_path)
        instructions = generation.selected
        instruction_path = sample_dir / env.V2V_INSTRUCTION_FILENAME
        instruction_path.write_text(
            json.dumps(instructions.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        log(f"  [{source_path.name}] 抽卡: {generation.draw.summary()}")
        log(
            f"  [{source_path.name}] 候选 {len(generation.candidates)} 条，"
            f"随机选用 #{generation.selected_index + 1}"
        )
        for index, candidate in enumerate(generation.candidates, start=1):
            mark = "←选用" if index - 1 == generation.selected_index else ""
            log(f"  [{source_path.name}] 候选{index}: {candidate.instruction_zh} {mark}")
        log(f"  [{source_path.name}] VL zh={instructions.instruction_zh}")
        log(f"  [{source_path.name}] VL en={instructions.instruction_en}")

        set_stage("upload")
        source_url = upload_video(toapis_config, original_path)

        set_stage("generate")
        prompt = _build_generation_prompt(
            instructions.instruction_zh,
            instructions.instruction_en,
        )
        log(
            f"  [{source_path.name}] 提交 Kling "
            f"(model={toapis_config.model}, mode={env.V2V_KLING_MODE})…"
        )
        task = submit_kling_video_edit(
            toapis_config,
            prompt=prompt,
            video_url=source_url,
        )
        task_id = str(task.get("id") or "")
        if not task_id:
            raise RuntimeError(f"提交视频任务未返回 id: {task}")
        log(f"  [{source_path.name}] 任务已提交: {task_id}")

        result = wait_for_video_task(
            toapis_config,
            task_id,
            on_progress=set_generate_progress,
        )

        set_stage("download")
        result_path = sample_dir / env.V2V_RESULT_FILENAME
        download_file(result.video_url, result_path)
        finish()


def _select_videos(
    source_dir: Path,
    *,
    limit: int | None,
) -> tuple[list[Path], list[tuple[Path, float, str]]]:
    videos = list_source_videos(source_dir)
    if not videos:
        raise FileNotFoundError(
            f"输入目录中没有可处理的视频（扩展名 {env.V2V_VIDEO_EXTENSIONS}）: {source_dir}"
        )

    total_found = len(videos)
    videos, skipped = filter_videos_by_min_duration(videos, show_progress=True)
    if skipped:
        log(
            f"时长筛选：跳过 {len(skipped)}/{total_found} 个 "
            f"（要求 ≥{env.V2V_KLING_MIN_DURATION_SECONDS:.0f}s，不进入工作流）"
        )
        for path, duration, reason in skipped:
            label = f"{duration:.2f}s" if duration >= 0 else "未知"
            log(f"  跳过 {path.name}（{label}）: {reason}")
    if not videos:
        raise FileNotFoundError(
            f"时长筛选后无可用视频（要求 ≥{env.V2V_KLING_MIN_DURATION_SECONDS:.0f}s）: {source_dir}"
        )

    total_available = len(videos)
    if limit is not None:
        if limit <= 0:
            raise ValueError(f"--limit 必须为正整数，收到: {limit}")
        if limit < total_available:
            videos = videos[:limit]
            log(f"按字典序选取前 {limit}/{total_available} 个合格视频")
        else:
            log(f"--limit={limit} ≥ 合格数量 {total_available}，将处理全部合格视频")
    return videos, skipped


def _upsert_sample(summary: BatchResult, sample: SampleResult) -> None:
    """按 source_path 更新或追加样本记录。"""

    for index, existing in enumerate(summary.samples):
        if existing.source_path == sample.source_path:
            summary.samples[index] = sample
            break
    else:
        summary.samples.append(sample)


def _recompute_counters(summary: BatchResult) -> None:
    summary.succeeded = sum(1 for s in summary.samples if s.ok)
    summary.failed = sum(1 for s in summary.samples if not s.ok)
    summary.skipped = sum(1 for s in summary.samples if s.skipped)


def _prepare_sample_dir(batch_dir: Path, video_path: Path) -> Path:
    sample_dir = batch_dir / video_path.stem
    if sample_dir.exists() and not is_sample_complete(sample_dir):
        log(f"  [{video_path.name}] 发现未完成样本目录，清空后重跑")
        _reset_incomplete_sample_dir(sample_dir)
    elif not sample_dir.exists():
        sample_dir = sample_dir_for_video(batch_dir, video_path, exist_ok=False)
    return sample_dir


def run_batch(
    input_dir: Path | None = None,
    *,
    limit: int | None = None,
    resume_dir: Path | None = None,
    workers: int | None = None,
) -> BatchResult:
    """批量处理源视频；支持 --resume 断点续跑与多 worker 并发。"""

    worker_count = _resolve_batch_workers(workers)
    qwen = load_qwen_config()
    toapis = load_toapis_config()

    planned_meta: list[dict[str, str]]
    pending: list[Path]
    already_done = 0

    if resume_dir is not None:
        batch_dir = resume_dir.resolve()
        if not batch_dir.is_dir():
            raise FileNotFoundError(f"续跑目录不存在: {batch_dir}")

        state = _load_batch_summary(batch_dir)
        try:
            dataset_name, batch_index = parse_batch_dir_name(batch_dir)
        except ValueError:
            dataset_name = str(state.get("dataset_name") or batch_dir.name)
            batch_index = int(state.get("batch_index") or 0)

        source_dir = _resolve_source_dir_for_resume(batch_dir, state, input_dir)
        stored_limit = state.get("limit")
        effective_limit = limit if limit is not None else (
            int(stored_limit) if isinstance(stored_limit, int) else None
        )

        videos = _planned_videos_from_state(state, source_dir)
        if videos is None:
            log("续跑未找到 planned/samples 列表，将按当前输入目录重建任务清单")
            videos, _ = _select_videos(source_dir, limit=effective_limit)

        planned_meta = [
            {"stem": path.stem, "source_path": str(path)} for path in videos
        ]

        summary = BatchResult(
            batch_dir=str(batch_dir),
            dataset_name=dataset_name,
            batch_index=batch_index,
            input_dir=str(source_dir),
            limit=effective_limit,
            total=len(videos),
        )

        pending = []
        for video_path in videos:
            sample_dir = batch_dir / video_path.stem
            if is_sample_complete(sample_dir):
                sample = SampleResult(
                    source_path=str(video_path),
                    sample_dir=str(sample_dir),
                    ok=True,
                    skipped=True,
                )
                _upsert_sample(summary, sample)
                already_done += 1
            else:
                pending.append(video_path)

        _recompute_counters(summary)
        log(f"断点续跑: {batch_dir}")
        log(f"已完成 {already_done}/{len(videos)}，待处理 {len(pending)}")
        if not pending:
            summary_path = _write_batch_summary(summary, planned_meta)
            log(f"无需继续，全部已完成。摘要 {summary_path}")
            return summary
    else:
        source_dir = (input_dir or env.INPUT_ROOT).resolve()
        videos, _ = _select_videos(source_dir, limit=limit)
        batch_dir, dataset_name, batch_index = allocate_batch_dir(source_dir)
        planned_meta = [
            {"stem": path.stem, "source_path": str(path)} for path in videos
        ]
        summary = BatchResult(
            batch_dir=str(batch_dir),
            dataset_name=dataset_name,
            batch_index=batch_index,
            input_dir=str(source_dir),
            limit=limit,
            total=len(videos),
        )
        pending = list(videos)
        _write_batch_summary(summary, planned_meta)

    log(f"输入目录: {source_dir}")
    log(f"Qwen: {public_qwen_config(qwen)}")
    log(f"ToAPIs: {public_toapis_config(toapis)}")
    log(f"Kling mode: {env.V2V_KLING_MODE}（pro=1080P）")
    log(
        f"时长门槛: ≥{env.V2V_KLING_MIN_DURATION_SECONDS:.0f}s "
        f"（>{env.V2V_KLING_MAX_DURATION_SECONDS:.0f}s 将裁剪后写入 original）"
    )
    log(
        f"并发: {worker_count} "
        f"（env video={env.V2V_VIDEO_CONCURRENCY}, vl={env.V2V_VL_CONCURRENCY}）"
    )
    log(f"批次目录: {batch_dir}")

    batch_bar = tqdm(
        total=summary.total,
        initial=already_done,
        desc="批次进度",
        unit="个",
        dynamic_ncols=True,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}] {postfix}",
    )
    batch_bar.set_postfix(ok=summary.succeeded, fail=summary.failed, workers=worker_count)

    summary_lock = threading.Lock()
    show_sample_bar = worker_count == 1

    def _handle_one(video_path: Path) -> SampleResult:
        log(f"\n开始处理: {video_path.name}")
        sample_dir = _prepare_sample_dir(batch_dir, video_path)
        sample_result = SampleResult(
            source_path=str(video_path),
            sample_dir=str(sample_dir),
        )
        try:
            process_one_video(
                video_path,
                sample_dir,
                qwen_config=qwen,
                toapis_config=toapis,
                show_sample_bar=show_sample_bar,
            )
            sample_result.ok = True
            log(f"  完成 → {sample_dir}")
        except Exception as exc:  # noqa: BLE001 - 单条失败不中断整批
            sample_result.ok = False
            sample_result.error = str(exc)
            log(f"  失败 [{video_path.name}]: {exc}")
            traceback.print_exc()

        with summary_lock:
            _upsert_sample(summary, sample_result)
            _recompute_counters(summary)
            batch_bar.set_postfix(
                ok=summary.succeeded,
                fail=summary.failed,
                workers=worker_count,
            )
            batch_bar.update(1)
            _write_batch_summary(summary, planned_meta)
        return sample_result

    if worker_count == 1:
        for video_path in pending:
            _handle_one(video_path)
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(_handle_one, path) for path in pending]
            for future in as_completed(futures):
                future.result()

    batch_bar.close()

    summary_path = _write_batch_summary(summary, planned_meta)
    log(
        f"\n批次结束：成功 {summary.succeeded}/{summary.total}，"
        f"失败 {summary.failed}，续跑跳过 {summary.skipped}，摘要 {summary_path}"
    )
    return summary
